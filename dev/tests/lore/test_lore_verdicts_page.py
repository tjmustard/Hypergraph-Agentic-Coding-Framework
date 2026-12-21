"""`hyper_lore.py review-page --remote --verdicts` and `--only` (v0619 slice 01, P437).

Every lore store is written by the test under `tmp_path`, on the remote page tests' host (a fake
host.yml, never-read file and payload scanner). Nothing here reads this repository's lore. The
goldens under fixtures/verdicts/ were recorded from the script as it was before this slice.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import hyper_lore
import pytest
import test_lore_remote_apply as applying
import test_lore_remote_page as remote
import yaml
from test_lore_review_apply import GRAPH, Host, add_node, consolidated_project, graph, node
from test_lore_review_page import Page

GOLDENS = Path(__file__).resolve().parent / "fixtures" / "verdicts"
SHIPPED = remote.driver(draft=True, consolidate=True)
host = remote.host


def capture(made: Host, case: str) -> dict:
    """Run one no-new-flag page command and return every byte it shows or writes."""
    remote.synthetic(made)
    remote.list_remote(made)
    args = {"plain": [], "exclude": ["--exclude", "STORY-0001"], "max": ["--max", "1"]}.get(case)
    if args is None:
        drafts = made.tmp / "drafts.json"
        drafts.write_text(json.dumps({"ADR-0001": "It keeps the two readers apart."}))
        args = ["--drafts", str(drafts)]
    before = {p for p in made.a.path.rglob("*") if p.is_file()}
    out = made.tmp / "remote.html"
    done: subprocess.CompletedProcess = remote.run_remote(
        made, "--out", str(out), *args, script=SHIPPED
    )
    wrote = sorted({p for p in made.a.path.rglob("*") if p.is_file()} - before)

    def plain(text: str) -> str:
        return text.replace(str(made.tmp), "<TMP>")

    return {
        "exit": done.returncode,
        "stdout": plain(done.stdout),
        "stderr": plain(done.stderr),
        "page": plain(out.read_text(encoding="utf-8")),
        "files": {
            p.relative_to(made.a.path).as_posix(): plain(p.read_text(encoding="utf-8"))
            for p in wrote
        },
    }


@pytest.mark.parametrize("case", ["plain", "exclude", "drafts", "max"])
def test_t1_a_page_without_the_new_flags_is_unchanged(host: Host, case: str) -> None:
    """US1: the output, page (CSP included), manifest and batch record are as at Start."""
    want = json.loads((GOLDENS / f"start-{case}.json").read_text(encoding="utf-8"))
    assert capture(host, case) == want


# ---------------------------------------------------------------------------
# A store and a verdict file
# ---------------------------------------------------------------------------

DRAFT = "It keeps the two readers apart."
REASON = "A newer rule covers it."
APPROVE_HEAD = "Recommended: approve"
REJECT_HEAD = "Recommended: reject (superseded or obsolete)"
need_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not on PATH")


def store(made: Host, nodes: dict[str, tuple], *, listed: bool = True) -> None:
    """Alpha with exactly these nodes beside its CANON ones: {id: (status, supersedes)}."""
    for node_id, (status, members) in nodes.items():
        kind = "story" if node_id.startswith("STORY") else "decision"
        add_node(made.a, node_id, kind, status, f"Zq title {node_id}", members=members)
    data = graph(made.a)
    base = ("ADR-0001", "STORY-0001", "CANON-0003")
    data["nodes"] = [n for n in data["nodes"] if n["id"] not in base]
    (made.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    made.a.commit("verdict store")
    if listed:
        remote.list_remote(made)


def proposed(*ids: str) -> dict[str, tuple]:
    """PROPOSED nodes that supersede nothing."""
    return {i: ("PROPOSED", ()) for i in ids}


def shas(made: Host) -> dict[str, str]:
    """The page sha of every listed node of alpha."""
    _, data = hyper_lore.read_graph(made.a.path)
    return hyper_lore.page_shas(made.a.path, data)


def entry(value: str, **more: object) -> dict:
    """A verdict of one value with what that value requires."""
    made: dict = {"value": value}
    if value == "approve":
        made["draft"] = DRAFT
    if value in ("obsolete", "replace", "retire"):
        made["reason"] = REASON
    if value == "wait":
        made["missing"] = "a second field report"
    made.update(more)
    return made


def document(verdicts: dict, **top: object) -> dict:
    """A whole verdict document."""
    doc = {
        "schema": "hacf.lore-verdicts/v1",
        "tag": "v0.6.19",
        "mode": "full",
        "selector": "symbols",
        "graph_sha256": "ab" * 32,
        "verdicts": verdicts,
    }
    doc.update(top)
    return doc


def verdict_file(made: Host, verdicts: dict[str, dict], stale: tuple = ()) -> Path:
    """Write a verdict file whose shas are the page's, except those named stale."""
    current = shas(made)
    filled = {
        i: {"sha": "stale" if i in stale else current.get(i, "nested"), **e}
        for i, e in verdicts.items()
    }
    path = made.tmp / "verdicts.json"
    path.write_text(json.dumps(document(filled)), encoding="utf-8")
    return path


def page(
    made: Host, *args: str, name: str = "page.html", script: tuple = SHIPPED
) -> tuple[str, Page, subprocess.CompletedProcess]:
    """Make one remote page."""
    out = made.tmp / name
    done = remote.run_remote(made, "--out", str(out), *args, script=script)
    assert done.returncode == 0, done.stderr + done.stdout
    text = out.read_text(encoding="utf-8")
    return text, Page(text), done


def article_ids(text: str) -> list[str]:
    """The article ids in page order."""
    return re.findall(r'<article data-id="([^"]+)">', text)


def article(text: str, node_id: str) -> str:
    """One article's markup."""
    return text.split(f'<article data-id="{node_id}">', 1)[1].split("</article>", 1)[0]


def section(text: str, title: str) -> str:
    """One section's markup."""
    return text.split(f"<h2>{title}</h2>", 1)[1].split("</section>\n", 1)[0]


def left_off(text: str) -> str:
    """The header's left-off line."""
    return re.search(r"<p>(Left off: [^<]*)</p>", text).group(1)


def manifest_and_record(made: Host, read: Page) -> tuple[dict, dict]:
    """The batch's manifest and batch record."""
    batch_id = read.batch()["batch_id"]
    manifest = remote.manifest_of(made, batch_id)
    return manifest, json.loads(remote.batch_record(made, batch_id))


def refused(made: Host, *args: str, script: tuple = SHIPPED) -> str:
    """Run a page command that must exit 2 and write nothing; return its output."""
    out = made.tmp / "refused.html"
    done = remote.run_remote(made, "--out", str(out), *args, script=script)
    assert done.returncode == 2, done.stdout + done.stderr
    assert not out.exists()
    assert not (made.a.path / remote.REMOTE).exists()
    assert not (made.a.path / remote.BATCHES).exists()
    return done.stdout + done.stderr


def seven(made: Host) -> Path:
    """2 approve, 2 obsolete, 1 wait, 1 unjudged, 1 changed; approvals have the higher ids."""
    store(made, proposed(*[f"ADR-00{n}" for n in range(10, 17)]))
    verdicts = {
        "ADR-0010": entry("obsolete", evidence="CANON-0001 says otherwise"),
        "ADR-0011": entry("approve", evidence="the reader test passes"),
        "ADR-0012": entry("obsolete"),
        "ADR-0013": entry("approve"),
        "ADR-0014": entry("wait"),
        "ADR-0016": entry("approve"),
    }
    return verdict_file(made, verdicts, stale=("ADR-0016",))


# ---------------------------------------------------------------------------
# T2: the two sections and what is left off
# ---------------------------------------------------------------------------


def test_t2_two_sections_and_the_rest_left_off(host: Host) -> None:
    """T2: two sections, ids in order, the left-off nodes nowhere."""
    path = seven(host)
    text, read, _ = page(host, "--verdicts", str(path))
    assert re.findall(r"<h2>(Recommended[^<]*)</h2>", text) == [APPROVE_HEAD, REJECT_HEAD]
    assert "Decide here" not in text
    assert article_ids(section(text, APPROVE_HEAD)) == ["ADR-0011", "ADR-0013"]
    assert article_ids(section(text, REJECT_HEAD)) == ["ADR-0010", "ADR-0012"]
    assert left_off(text) == "Left off: 3 (wait 1, no verdict 1, changed since read 1)"
    manifest, record = manifest_and_record(host, read)
    offered = {"ADR-0010", "ADR-0011", "ADR-0012", "ADR-0013"}
    assert set(manifest["nodes"]) == set(record["nodes"]) == set(read.batch()["nodes"]) == offered
    for gone in ("ADR-0014", "ADR-0015", "ADR-0016"):
        assert gone not in text and gone not in json.dumps([manifest, record])


def test_t2_each_article_shows_its_verdict_and_controls(host: Host) -> None:
    """MR 5-7: read-only lines, controls and approve-only drafts."""
    path = seven(host)
    text, read, _ = page(host, "--verdicts", str(path))
    approve, reject = article(text, "ADR-0011"), article(text, "ADR-0010")
    assert "Recommendation: approve" in approve and "Recommendation: obsolete" in reject
    assert "Evidence (read-only):</strong> the reader test passes" in approve
    assert "Evidence (read-only):</strong> CANON-0001 says otherwise" in reject
    assert "Evidence" not in article(text, "ADR-0012")
    assert f"Draft warrant (read-only):</strong> {DRAFT}" in approve
    why = f"Why the librarian recommends rejecting (read-only):</strong> {REASON}"
    assert why in reject and "Why the librarian" not in approve
    for part, count in ((approve, 1), (reject, 0)):
        assert part.count('class="draft">Use draft<') == count
        assert part.count('class="approve-draft">Approve with this draft<') == count
    assert [part.count('type="radio"') for part in (approve, reject)] == [4, 4]
    assert "checked" not in approve + reject
    drafts = {"ADR-0011": DRAFT, "ADR-0013": DRAFT}
    assert read.batch()["drafts"] == drafts
    manifest, _ = manifest_and_record(host, read)
    assert {i: d["text"] for i, d in manifest["drafts"].items()} == drafts
    assert REASON not in json.dumps([read.batch(), manifest])


def test_t2_the_draft_is_stripped(host: Host) -> None:
    """The page's draft has no outer spaces."""
    store(host, proposed("ADR-0010"))
    path = verdict_file(host, {"ADR-0010": entry("approve", draft=f"  {DRAFT} ")})
    _, read, _ = page(host, "--verdicts", str(path))
    assert read.batch()["drafts"] == {"ADR-0010": DRAFT}


def test_t2_empty_sections_and_a_zero_left_off_line(host: Host) -> None:
    """An empty section says so and the line shows zeros."""
    store(host, proposed("ADR-0010"))
    path = verdict_file(host, {"ADR-0010": entry("approve")})
    text, _, _ = page(host, "--verdicts", str(path))
    assert left_off(text) == "Left off: 0 (wait 0, no verdict 0, changed since read 0)"
    assert "Nothing to decide here." in section(text, REJECT_HEAD)
    assert "Nothing to decide here." not in section(text, APPROVE_HEAD)


def test_t2_canon_nodes_and_unusable_ids_are_not_counted(host: Host) -> None:
    """Only PROPOSED nodes with a lore id are sorted."""
    store(host, proposed("ADR-0010", "ADR-0011"))
    data = graph(host.a)
    next(n for n in data["nodes"] if n["id"] == "ADR-0011")["id"] = "not an id"
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    path = verdict_file(host, {"ADR-0010": entry("approve"), "CANON-0001": entry("keep")})
    text, _, _ = page(host, "--verdicts", str(path))
    assert left_off(text) == "Left off: 0 (wait 0, no verdict 0, changed since read 0)"


# ---------------------------------------------------------------------------
# T3: the one tap (O2's five conditions)
# ---------------------------------------------------------------------------

STUB = r"""
const fs = require("fs");
const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
function make() {
  const state = { active: null, moved: [], copied: null, listeners: {} };
  const element = (name, extra) => Object.assign({
    name, textContent: "", value: "", hidden: false, handlers: {},
    addEventListener(kind, fn) { this.handlers[kind] = fn; },
    click() { this.handlers.click.call(this); },
    focus() { state.active = this.name; },
    scrollIntoView() { state.moved.push(this.name); },
    select() {},
  }, extra || {});
  const articles = spec.articles.map((one) => {
    const radios = ["approve", "reject", "modify", "clarify"].map((value) => {
      let on = false;
      const radio = element(one.id + ":" + value, { value });
      Object.defineProperty(radio, "checked", {
        get: () => on,
        set: (flag) => {
          if (flag) radios.forEach((other) => { if (other !== radio) other.checked = false; });
          on = flag;
        },
      });
      return radio;
    });
    const parts = {
      "textarea": element(one.id + ":box"),
      ".problem": element(one.id + ":problem"),
      ".fit": element(one.id + ":fit"),
      ".title": element(one.id + ":title", { textContent: one.title }),
      ".ask": element(one.id + ":ask"),
      ".stays": element(one.id + ":stays"),
      "button.draft": one.draft ? element(one.id + ":use") : null,
      "button.approve-draft": one.tap ? element(one.id + ":tap") : null,
    };
    return {
      dataset: { id: one.id }, radios, parts,
      querySelector(selector) {
        if (selector === "input[type=radio]:checked") return radios.find((r) => r.checked) || null;
        if (selector === "input[type=radio][value=approve]") return radios[0];
        if (!(selector in parts)) throw new Error("unknown selector " + selector);
        return parts[selector];
      },
    };
  });
  const byId = {};
  ["counter", "length", "message", "prompt", "decisions", "copy"].forEach(
    (id) => { byId[id] = element(id); });
  byId.batch = element("batch", { textContent: spec.batch });
  const document = {
    getElementById: (id) => byId[id],
    querySelectorAll: () => articles,
    addEventListener: (kind, fn) => { state.listeners[kind] = fn; },
    get activeElement() { return state.active; },
  };
  const navigator = { clipboard: { writeText(text) {
    state.copied = text;
    return { then(done) { done(); } };
  } } };
  new Function("document", "navigator", spec.script)(document, navigator);
  const snapshot = () => ({
    nodes: articles.map((a) => [a.dataset.id, a.radios.filter((r) => r.checked).map((r) => r.value),
                                a.parts.textarea.value]),
    active: document.activeElement, moved: state.moved.slice(),
  });
  return { articles, byId, state, snapshot };
}
const tapped = make(), manual = make();
const k = spec.press;
const before = tapped.snapshot();
tapped.articles[k].parts["button.approve-draft"].click();
const after = tapped.snapshot();
tapped.byId.copy.click();
manual.articles[k].radios[0].checked = true;
manual.state.listeners.change();
manual.articles[k].parts["button.draft"].click();
manual.byId.copy.click();
console.log(JSON.stringify({
  before, after, tapped: tapped.state.copied, manual: manual.state.copied,
  counter: tapped.byId.counter.textContent,
}));
"""


@need_node
def test_t3_one_press_changes_one_node_only(host: Host) -> None:
    """O2: one article changes, nothing moves, and the export equals the two-tap one."""
    path = seven(host)
    _, read, _ = page(host, "--verdicts", str(path))
    batch = read.batch()
    ids = ["ADR-0011", "ADR-0013", "ADR-0010", "ADR-0012"]
    spec = {
        "script": read.code(),
        "batch": json.dumps(batch),
        "press": 1,
        "articles": [
            {
                "id": i,
                "title": f"Zq title {i}",
                "draft": i in batch["drafts"],
                "tap": i in batch["drafts"],
            }
            for i in ids
        ],
    }
    (host.tmp / "stub.js").write_text(STUB, encoding="utf-8")
    (host.tmp / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    done = subprocess.run(
        ["node", str(host.tmp / "stub.js"), str(host.tmp / "spec.json")],
        capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    empty = [[i, [], ""] for i in ids]
    assert got["before"] == {"nodes": empty, "active": None, "moved": []}
    empty[1] = ["ADR-0013", ["approve"], DRAFT]
    assert got["after"] == {"nodes": empty, "active": None, "moved": []}
    assert got["counter"] == "1 chosen of 4"
    assert got["tapped"] == got["manual"]
    (decision,) = json.loads(got["tapped"])["decisions"]
    assert decision == {
        "id": "ADR-0013", "decision": "approve", "warrant": DRAFT,
        "warrant_source": "accepted_draft",
    }  # fmt: skip


def test_t3_the_handler_sets_one_radio_and_one_box_only() -> None:
    """Static (runs without node): the whole difference from today's script is the handler."""
    start = '    var tap = node.querySelector("button.approve-draft");\n'
    before, rest = hyper_lore.REMOTE_SCRIPT_VERDICTS.split(start)
    added, after = rest.split('    var button = node.querySelector("button.draft");\n')
    assert hyper_lore.REMOTE_SCRIPT == (
        before + '    var button = node.querySelector("button.draft");\n' + after
    )
    assert [line.strip() for line in added.splitlines()] == [
        "if (tap) {",
        'tap.addEventListener("click", function () {',
        'node.querySelector("input[type=radio][value=approve]").checked = true;',
        'node.querySelector("textarea").value = batch.drafts[node.dataset.id];',
        "refresh();",
        "});",
        "}",
    ]


# ---------------------------------------------------------------------------
# T4: every refusal of the reader
# ---------------------------------------------------------------------------


def reader_store(made: Host) -> None:
    """Two PROPOSED nodes and a REJECTED one."""
    store(
        made,
        {**proposed("ADR-0010", "ADR-0011"), "ADR-0012": ("REJECTED", ())},
    )


def load(made: Host, doc: object) -> dict:
    """Read a document with the one reader."""
    path = made.tmp / "v.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    _, data = hyper_lore.read_graph(made.a.path)
    return hyper_lore.load_verdicts(str(path), data, shas(made))


def one(node_id: str, value: str, **more: object) -> dict:
    """A document of one verdict."""
    return document({node_id: {"sha": "x", **entry(value, **more)}})


def without(doc: dict, key: str) -> dict:
    """The document with a key removed from each verdict."""
    for verdict in doc["verdicts"].values():
        verdict.pop(key, None)
    return doc


LONG = "a" * 201
A, C = "ADR-0010", "CANON-0001"
BAD_FILE = [
    ([], "not a JSON object"),
    (document({}, extra=1), "unknown key extra"),
    (document({}, schema="hacf.lore-verdicts/v2"), "schema is not hacf.lore-verdicts/v1"),
    (document({}, mode="all"), "mode is not"),
    (document({}, selector="lines"), "selector is not"),
    (document({}, graph_sha256="ab" * 31), "graph_sha256 is not 64 hex"),
    (document({}, graph_sha256="g" * 64), "graph_sha256 is not 64 hex"),
    (document({}, graph_sha256=5), "graph_sha256 is not 64 hex"),
    (document({}, report=[]), "report is not an object"),
    (document([]), "verdicts is not an object"),
]
BAD_NODE = [
    ("ADR-0099", one("ADR-0099", "approve"), "not a node in the graph"),
    (A, document({A: "approve"}), "the verdict is not an object"),
    (A, one(A, "approve", note="x"), "unknown key note"),
    (A, one(A, "keep"), "that value is not valid for a PROPOSED node"),
    (C, one(C, "approve"), "that value is not valid for a CANON node"),
    ("ADR-0012", one("ADR-0012", "wait"), "that value is not valid for a REJECTED node"),
    (A, without(one(A, "approve"), "sha"), "sha must be a string"),
    (A, one(A, "approve", sha=1), "sha must be a string"),
    (A, without(one(A, "approve"), "draft"), "approve needs a draft"),
    (A, one(A, "approve", draft=3), "approve needs a draft"),
    (A, one(A, "approve", draft=f"Zq title {A}"), "the draft equals the node's title"),
    (A, one(A, "approve", draft="one\ntwo"), "one sentence of at most 200"),
    (A, one(A, "approve", draft=LONG), "one sentence of at most 200"),
    (A, one(A, "wait", draft=DRAFT), "only approve has a draft"),
    (A, without(one(A, "obsolete"), "reason"), "obsolete needs reason"),
    (C, without(one(C, "replace"), "reason"), "replace needs reason"),
    (C, without(one(C, "retire"), "reason"), "retire needs reason"),
    (A, one(A, "approve", reason="x"), "approve has no reason"),
    (C, one(C, "keep", reason="x"), "keep has no reason"),
    (A, without(one(A, "wait"), "missing"), "wait needs missing"),
    (A, one(A, "approve", missing="x"), "approve has no missing"),
    *[
        (A, one(A, value, **{key: bad}), f"{key} must be one line of 1-200 characters")
        for value, key in (("obsolete", "reason"), ("wait", "missing"), ("approve", "evidence"))
        for bad in (7, "", "  ", LONG, "one\ntwo", "one\u2028two", "one\n")
    ],
    (A, one(A, "obsolete", successor="ADR-0099"), "successor is not a node"),
    (A, one(A, "obsolete", successor=["ADR-0011"]), "successor is not a node"),
    (A, one(A, "approve", **{"with": "ADR-0011"}), "with must list nodes"),
    (A, one(A, "approve", **{"with": ["ADR-0099"]}), "with must list nodes"),
    (A, one(A, "approve", **{"with": [["ADR-0011"]]}), "with must list nodes"),
]


def test_t4_the_file_rules(host: Host) -> None:
    """Each rule about the file itself."""
    reader_store(host)
    for doc, rule in BAD_FILE:
        with pytest.raises(hyper_lore.UsageError) as caught:
            load(host, doc)
        assert str(caught.value).startswith("refused: verdicts file: "), doc
        assert rule in str(caught.value), doc


@pytest.mark.parametrize("raw", [b"\xff\xfe{}", b"{", b"[" * 100000])
def test_t4_an_unreadable_file(host: Host, raw: bytes) -> None:
    """A file that is not UTF-8 JSON, or absent, writes nothing."""
    reader_store(host)
    path = host.tmp / "v.json"
    path.write_bytes(raw)
    assert "refused: verdicts file: not a readable UTF-8 JSON" in refused(
        host, "--verdicts", str(path)
    )
    assert "not a readable" in refused(host, "--verdicts", str(host.tmp / "absent.json"))


def test_t4_the_node_rules_name_the_id_and_the_rule(host: Host) -> None:
    """Each rule about one verdict."""
    reader_store(host)
    for node_id, doc, rule in BAD_NODE:
        with pytest.raises(hyper_lore.UsageError) as caught:
            load(host, doc)
        assert str(caught.value).startswith(f"refused: verdicts {node_id}: "), (rule, caught.value)
        assert rule in str(caught.value), (rule, caught.value)


def test_t4_what_is_accepted(host: Host) -> None:
    """Every value, every optional key, 200 characters, a report and a stale sha."""
    reader_store(host)
    current = shas(host)
    verdicts = {
        A: {"sha": current[A], **entry("approve", evidence="e" * 200, carried_from="v0.6.18",
                                       successor="ADR-0011", **{"with": ["ADR-0011"]})},
        "ADR-0011": {"sha": "old", **entry("wait")},
        C: {"sha": "old", **entry("keep")},
        "CANON-0002": {"sha": "old", **entry("supersede")},
    }  # fmt: skip
    doc = document(verdicts, report={"anything": 1}, mode="place", selector="files")
    got = load(host, doc)
    assert {i: v.current for i, v in got.items()} == {
        A: True, "ADR-0011": False, C: False, "CANON-0002": False,
    }  # fmt: skip
    assert got[A].entry == verdicts[A]
    for value in ("replace", "retire"):
        assert load(host, one(C, value))[C].entry["value"] == value
    assert load(host, document({}, mode="incremental")) == {}
    assert "refused" in refused(host, "--verdicts", str(host.tmp / "absent.json"))


# ---------------------------------------------------------------------------
# T5: supersede pairs (R827 as amended by P437)
# ---------------------------------------------------------------------------

X, Y = "ADR-0021", "ADR-0020"


def pair_store(made: Host, *, x: str = "PROPOSED", y: str = "PROPOSED") -> None:
    """X supersedes Y, beside one other node."""
    store(made, {Y: (y, ()), X: (x, (Y,)), "ADR-0022": ("PROPOSED", ())})


@pytest.mark.parametrize(
    "x_entry, y_entry, rule",
    [
        (entry("approve"), None, "must be obsolete with successor"),
        (entry("approve"), entry("wait"), "must be obsolete with successor"),
        (entry("approve"), entry("obsolete"), "must be obsolete with successor"),
        (entry("approve"), entry("obsolete", successor="ADR-0022"), "must be obsolete"),
        (
            entry("approve"),
            entry("approve", successor="ADR-0021"),
            "must be obsolete with successor",
        ),
        (entry("obsolete"), entry("obsolete"), "decide one now and put the other in wait"),
        (entry("obsolete"), entry("approve"), "decide one now and put the other in wait"),
    ],
)
def test_t5_a_bad_pair_is_refused(
    host: Host, x_entry: dict, y_entry: dict | None, rule: str
) -> None:
    """R827: a pair the page cannot offer."""
    pair_store(host)
    verdicts = {X: x_entry} | ({Y: y_entry} if y_entry else {})
    said = refused(host, "--verdicts", str(verdict_file(host, verdicts)))
    assert f"refused: verdicts {X}: {X} supersedes {Y}" in said and rule in said


@pytest.mark.parametrize(
    "x_value, y_value", [("obsolete", "wait"), ("wait", "approve"), ("obsolete", None)]
)
def test_t5_one_end_on_the_page_is_fine(host: Host, x_value: str, y_value: str | None) -> None:
    """A pair with one end on the page is allowed and holds nothing."""
    pair_store(host)
    verdicts = {X: entry(x_value)} | ({Y: entry(y_value)} if y_value else {})
    text, _, _ = page(host, "--verdicts", str(verdict_file(host, verdicts)))
    assert "held" not in left_off(text) and "stays PROPOSED; reject it" not in text


def test_t5_a_canon_end_is_no_pair(host: Host) -> None:
    """A CANON X makes no pair."""
    pair_store(host, x="CANON")
    load(host, document({X: {"sha": "x", **entry("keep")}, Y: {"sha": "x", **entry("approve")}}))
    store_two = document({X: {"sha": "x", **entry("keep")}})
    assert load(host, store_two)
    assert load(host, one("ADR-0022", "approve"))


def test_t5_a_superseded_canon_target_is_no_pair(host: Host) -> None:
    """A CANON Y is an ordinary effect."""
    pair_store(host, y="CANON")
    got = load(host, one(X, "approve"))
    assert got[X].entry["value"] == "approve"


def test_t5_a_node_that_lists_itself_or_an_absent_one(host: Host) -> None:
    """Neither is a pair."""
    store(host, {X: ("PROPOSED", (X, "ADR-0099"))})
    text, _, _ = page(host, "--verdicts", str(verdict_file(host, {X: entry("approve")})))
    assert article_ids(text) == [X] and "held" not in left_off(text)


def test_t5_y_is_held_and_x_applies(host: Host) -> None:
    """P437: Y is held, X applies, Y stays PROPOSED and is offered later."""
    pair_store(host)
    path = verdict_file(host, {X: entry("approve"), Y: entry("obsolete", successor=X)})
    real = applying.driver(draft=True, consolidate=True)
    text, read, _ = page(host, "--verdicts", str(path), script=real)
    assert article_ids(text) == [X]
    assert left_off(text) == ("Left off: 2 (wait 0, no verdict 1, changed since read 0, held 1)")
    assert f"<p>{Y} stays PROPOSED; reject it on a later page.</p>" in article(text, X)
    assert "Approving this also" not in text
    manifest, record = manifest_and_record(host, read)
    assert set(manifest["nodes"]) == set(record["nodes"]) == set(read.batch()["nodes"]) == {X}
    assert manifest["nodes"][X]["effects"] == []
    export = read.batch()
    decisions = {
        "schema": "hacf.lore-review-decisions/v1",
        "batch_id": export["batch_id"],
        "manifest_sha256": export["manifest_sha256"],
        "decisions": [
            {"id": X, "decision": "approve", "warrant": DRAFT, "warrant_source": "accepted_draft"}
        ],
    }
    saved = host.a.path / remote.REMOTE / f"{export['batch_id']}.decisions.json"
    saved.write_text(json.dumps(decisions), encoding="utf-8")
    switches = {"draft": True, "consolidate": True}
    checked = applying.run(
        host, applying.args(export["batch_id"], saved, "review-check"), **switches
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    applying.hook(host, export["batch_id"], saved)
    done = applying.run(host, applying.args(export["batch_id"], saved), **switches)
    assert done.returncode == 0, done.stdout + done.stderr
    assert node(host.a, X)["status"] == "CANON"
    assert node(host.a, Y)["status"] == "PROPOSED"
    later = verdict_file(host, {Y: entry("obsolete", successor=X)})
    text, _, _ = page(host, "--verdicts", str(later), name="later.html", script=real)
    assert article_ids(section(text, REJECT_HEAD)) == [Y]


def test_t5_a_consolidated_x_keeps_its_nesting(host: Host) -> None:
    """P437: a consolidated X lists its members as before."""
    consolidated_project(host.a)
    remote.list_remote(host)
    x = "ADR-0013"
    verdicts = {
        x: entry("approve"),
        "ADR-0010": entry("obsolete", successor=x),
        "STORY-0012": entry("obsolete"),
    }
    text, read, _ = page(host, "--verdicts", str(verdict_file(host, verdicts)))
    assert x in article_ids(section(text, APPROVE_HEAD))
    assert article_ids(section(text, REJECT_HEAD)) == ["STORY-0012"]
    assert "ADR-0010" not in article_ids(text)
    assert "Member ten words." in article(text, x) and "Approving this also" in article(text, x)
    assert "stays PROPOSED; reject it on a later page" not in article(text, x)
    assert {e["id"] for e in read.batch()["nodes"][x]["effects"]} >= {"ADR-0010"}
    assert "Decide these in your terminal" not in text
    # the base ADR-0001, STORY-0001 and CANON-0003 are the only PROPOSED ones left unjudged
    assert left_off(text) == "Left off: 3 (wait 0, no verdict 3, changed since read 0)"


def test_t5_a_left_off_consolidated_node_gives_its_members_back(host: Host) -> None:
    """A waiting consolidated node's members are sorted."""
    consolidated_project(host.a)
    remote.list_remote(host)
    text, _, _ = page(host, "--verdicts", str(verdict_file(host, {"ADR-0013": entry("wait")})))
    assert left_off(text) == "Left off: 8 (wait 1, no verdict 7, changed since read 0)"


def test_t5_an_invalid_consolidation_holds_like_any_x(host: Host) -> None:
    """A node that only claims to be consolidated (no member table) nests nothing: Y is held."""
    body = "## Decision\n\nNo table.\n"
    add_node(
        host.a, X, "decision", "PROPOSED", "Claims it", members=(Y,), consolidation=True, body=body
    )
    store(host, {Y: ("PROPOSED", ())})
    path = verdict_file(host, {X: entry("approve"), Y: entry("obsolete", successor=X)})
    text, _, _ = page(host, "--verdicts", str(path))
    assert article_ids(text) == [X]
    assert left_off(text).endswith("held 1)")


def test_t5_an_excluded_member_is_not_hidden_by_its_consolidated_node(host: Host) -> None:
    """--exclude of a member still routes X away."""
    consolidated_project(host.a)
    remote.list_remote(host)
    x = "ADR-0013"
    path = verdict_file(host, {x: entry("approve"), "ADR-0010": entry("obsolete", successor=x)})
    text, _, _ = page(host, "--verdicts", str(path), "--exclude", "ADR-0010")
    assert x not in article_ids(text)
    assert f"{x} Consolidated rule: it would change a node left off with --exclude" in text


# ---------------------------------------------------------------------------
# T6: --only
# ---------------------------------------------------------------------------


def test_t6_only_offers_the_named_nodes(host: Host) -> None:
    """T6: --only alone limits the page."""
    store(host, proposed("ADR-0010", "ADR-0011", "ADR-0012"))
    text, read, done = page(host, "--only", "ADR-0012", "--only", "ADR-0010")
    assert article_ids(text) == ["ADR-0010", "ADR-0012"]
    assert "Left off" not in text and "ADR-0011" not in text and "notice" not in done.stdout
    manifest, record = manifest_and_record(host, read)
    assert set(manifest["nodes"]) == set(record["nodes"]) == {"ADR-0010", "ADR-0012"}


def test_t6_only_keeps_a_named_nodes_canon_effect(host: Host) -> None:
    """--only leaves off PROPOSED nodes only: a CANON target is still the named node's effect."""
    store(host, {"ADR-0010": ("PROPOSED", ("CANON-0001",))})
    text, read, _ = page(host, "--only", "ADR-0010")
    assert article_ids(text) == ["ADR-0010"]
    assert [e["id"] for e in read.batch()["nodes"]["ADR-0010"]["effects"]] == ["CANON-0001"]


def test_t6_only_with_verdicts_sorts_only_the_named(host: Host) -> None:
    """--only with --verdicts counts only the named."""
    path = seven(host)
    text, _, _ = page(host, "--verdicts", str(path), "--only", "ADR-0011", "--only", "ADR-0014")
    assert article_ids(text) == ["ADR-0011"]
    assert left_off(text) == "Left off: 1 (wait 1, no verdict 0, changed since read 0)"


def test_t6_only_of_a_canon_id_prints_one_notice(host: Host) -> None:
    """One notice line per unlisted id."""
    store(host, proposed("ADR-0010"))
    text, _, done = page(host, "--only", "CANON-0001", "--only", "CANON-0001", "--only", "ADR-0010")
    assert done.stdout.count("notice: --only CANON-0001: not on the page\n") == 1
    assert done.stdout.count("notice:") == 1 and article_ids(text) == ["ADR-0010"]


def test_t6_only_with_exclude_is_refused(host: Host) -> None:
    """T6: the two flags do not mix."""
    store(host, proposed("ADR-0010", "ADR-0011"))
    said = refused(host, "--only", "ADR-0010", "--exclude", "ADR-0011")
    assert "--only cannot be used with --exclude" in said


# ---------------------------------------------------------------------------
# T7: the command's refusals and the never-read check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("flags", [("--verdicts", "v.json"), ("--only", "ADR-0010")])
def test_t7_the_new_flags_need_remote(host: Host, flags: tuple) -> None:
    """Without --remote both flags are refused."""
    store(host, proposed("ADR-0010"))
    out = host.tmp / "term.html"
    done = subprocess.run(
        [*SHIPPED, "review-page", "--out", str(out), *flags],
        cwd=host.a.path, env=host.env, capture_output=True, text=True, check=False, timeout=120,
    )  # fmt: skip
    assert done.returncode == 2 and "--verdicts and --only need --remote" in done.stderr
    assert not out.exists() and not (host.a.path / remote.BATCHES).exists()


def test_t7_verdicts_with_drafts_is_refused(host: Host) -> None:
    """The verdict file holds the drafts."""
    path = seven(host)
    drafts = host.tmp / "drafts.json"
    drafts.write_text("{}", encoding="utf-8")
    said = refused(host, "--verdicts", str(path), "--drafts", str(drafts))
    assert "--verdicts cannot be used with --drafts" in said


def never(made: Host, *lines: str) -> None:
    """Write the never-read file."""
    text = "".join(f"{line}\n" for line in lines)
    remote.config(made, "never-read.txt").write_text(text, encoding="utf-8")


SHOWN = [
    ("see keys/private", "keys"),
    ("see keys/private:12 now", "keys/private"),
    ("lines keys/private:12-20.", "keys/private"),
    ("lines keys/private:12:5,", "keys/private"),
    ("read `keys/private`;", "keys/private"),
    ("read (keys/private)!", "keys/private"),
    ("from=keys/private on", "keys/private"),
    ("see(keys/private)now", "keys/private"),
    ("the a(b)/private file", "a(b)/private"),
    ("the (a(b)/private) file", "a(b)/private"),
    *[(f"the secret.{ext}:3 file", f"secret.{ext}")
      for ext in ("py", "md", "sh", "yml", "yaml", "json", "toml", "txt")],
]  # fmt: skip


@pytest.mark.parametrize("line, listed", SHOWN)
def test_t7_a_never_read_path_in_evidence(host: Host, line: str, listed: str) -> None:
    """R829: every path shape, by line number only."""
    store(host, proposed("ADR-0010"))
    path = verdict_file(host, {"ADR-0010": entry("approve", evidence=line)})
    never(host, "# a comment", f"{host.a.path}/{listed}")
    said = refused(host, "--verdicts", str(path))
    assert "refused: verdicts ADR-0010: " in said and "(line 2)" in said
    assert listed not in said and "private" not in said and "secret." not in said


@pytest.mark.parametrize("value, key", [("approve", "draft"), ("obsolete", "reason")])
def test_t7_a_never_read_path_in_a_draft_or_reason(host: Host, value: str, key: str) -> None:
    """The draft and the reason are checked too."""
    store(host, proposed("ADR-0010"))
    path = verdict_file(host, {"ADR-0010": entry(value, **{key: "It reads keys/private well."})})
    never(host, f"{host.a.path}/keys")
    assert "refused: verdicts ADR-0010: " in refused(host, "--verdicts", str(path))


def test_t7_home_and_absolute_paths(host: Host) -> None:
    """A home or absolute path is read as written."""
    store(host, proposed("ADR-0010"))
    for line, listed in (("in ~/keys/a today", "~/keys"), ("in /srv/zq/a today", "/srv/zq")):
        path = verdict_file(host, {"ADR-0010": entry("approve", evidence=line)})
        never(host, listed)
        assert "(line 1)" in refused(host, "--verdicts", str(path)), line


def test_t7_a_plain_word_and_an_unshown_line_are_not_checked(host: Host) -> None:
    """Only path-shaped words of shown lines are checked."""
    store(host, proposed("ADR-0010", "ADR-0011", "ADR-0012"))
    verdicts = {
        "ADR-0010": entry("approve", evidence="the private word, not a path"),
        "ADR-0011": entry("wait", missing="keys/private"),
        "ADR-0012": entry("obsolete", evidence="keys/private"),
    }
    never(host, f"{host.a.path}/private", f"{host.a.path}/keys")
    said = refused(host, "--verdicts", str(verdict_file(host, verdicts)))
    assert "verdicts ADR-0012" in said
    text, _, _ = page(host, "--verdicts", str(verdict_file(host, verdicts)), "--max", "1")
    assert article_ids(text) == ["ADR-0010"]


# ---------------------------------------------------------------------------
# T8-T10
# ---------------------------------------------------------------------------


def test_t8_max_cuts_after_sectioning(host: Host) -> None:
    """T8: approvals first, then the cut."""
    ids = [f"ADR-00{n}" for n in range(10, 15)]
    store(host, proposed(*ids))
    values = ["obsolete", "approve", "obsolete", "approve", "approve"]
    path = verdict_file(host, {i: entry(v) for i, v in zip(ids, values, strict=True)})
    text, read, done = page(host, "--verdicts", str(path), "--max", "4")
    assert article_ids(text) == ["ADR-0011", "ADR-0013", "ADR-0014", "ADR-0010"]
    assert "1 more" in done.stdout and "ADR-0012" not in read.batch()["nodes"]


def csp_sha(script: str) -> str:
    """The CSP clause of a script."""
    return f"script-src 'sha256-{remote.base64_sha(script)}'"


def test_t9_each_page_pins_its_own_script(host: Host) -> None:
    """T9: each page's CSP holds its own script's sha."""
    path = seven(host)
    text, read, _ = page(host, "--verdicts", str(path))
    assert read.code() == hyper_lore.REMOTE_SCRIPT_VERDICTS
    assert csp_sha(hyper_lore.REMOTE_SCRIPT_VERDICTS) in text
    # another clock, so the second batch has its own id
    text, read, _ = page(host, name="plain.html", script=applying.driver(draft=True))
    assert read.code() == hyper_lore.REMOTE_SCRIPT and csp_sha(hyper_lore.REMOTE_SCRIPT) in text
    golden = json.loads((GOLDENS / "start-plain.json").read_text(encoding="utf-8"))["page"]
    assert (
        hashlib.sha256(Page(golden).code().encode()).hexdigest()
        == hashlib.sha256(hyper_lore.REMOTE_SCRIPT.encode()).hexdigest()
    )


def test_t10_the_switch_off_refuses_verdicts(host: Host) -> None:
    """T10: the switch comes first."""
    path = seven(host)
    said = refused(host, "--verdicts", str(path), script=remote.driver(remote=False))
    assert remote.OFF_MSG in said


def test_help_names_both_flags(host: Host) -> None:
    """MR 12: parser and module help."""
    done = subprocess.run(
        [*SHIPPED, "review-page", "--help"],
        cwd=host.a.path, env=host.env, capture_output=True, text=True, check=False, timeout=120,
    )  # fmt: skip
    assert "--verdicts F" in done.stdout and "--only ID" in done.stdout
    assert "review-page --remote --verdicts <file> [--only <id>]..." in hyper_lore.__doc__
