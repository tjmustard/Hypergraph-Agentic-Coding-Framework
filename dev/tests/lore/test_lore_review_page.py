"""`hyper_lore.py review-page` (v069-kit-ops C-03): the offline page that builds an export.

Synthetic projects live under `tmp_path`, with a fake host.yml and never-read file under an
isolated XDG_CONFIG_HOME. Nothing here reads this repository's lore or the user's config.

`HACF_CANDIDATE_OUTPUT=<dir>` (the builder's, once) also writes the page of a synthetic
three-node project there, for the person to look at.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

import hyper_lore
import pytest
import yaml
from conftest import SCRIPTS_DIR
from test_lore_review_apply import BATCHES, OFF_SCRIPT, Host, body_sha, graph, node, run_tty

SCRIPT = SCRIPTS_DIR / "hyper_lore.py"
NOT_OPTED_IN = "no projects opted in: add lore_review: [<rig>, …] to host.yml"
INSTRUCTIONS = (
    "Then press Copy chosen decisions and paste into your agent session (the agent checks the "
    "export, saves it and prints one line), and run that line in your own terminal."
)
CHOICES = ["approve", "reject", "keep", "modify", "clarify"]
BULK = re.compile(r"select.?all|approve.?all|check.?all|all", re.IGNORECASE)
CONTROLS = ("input", "button", "select", "textarea", "a", "label", "legend", "option", "form")


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    """Return the two-project host of the apply tests, without outer git or engine variables."""
    for key in list(os.environ):
        if key.startswith("GIT_") or key in ("HACF_OUTBOX", "HACF_AUTONOMOUS"):
            monkeypatch.delenv(key)
    return Host(tmp_path)


def config_file(host: Host, name: str) -> Path:
    """Return a file of the isolated HACF config dir."""
    path = host.tmp / "config" / "hacf" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def opt_in(host: Host, rigs: object, **projects: object) -> None:
    """Write host.yml with `projects` and, unless rigs is None, `lore_review`."""
    data: dict = {"projects": {rig: str(root) for rig, root in projects.items()}}
    if rigs is not None:
        data["lore_review"] = rigs
    config_file(host, "host.yml").write_text(yaml.safe_dump(data), encoding="utf-8")


def run(
    host: Host,
    cwd: Path,
    *args: str,
    env: dict | None = None,
    script: tuple[str, ...] = (sys.executable, str(SCRIPT)),
) -> subprocess.CompletedProcess[str]:
    """Run `review-page` in cwd."""
    return subprocess.run(
        [script[0], "-B", *script[1:], "review-page", *args],
        cwd=cwd,
        env={**host.env, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


class Page(HTMLParser):
    """The parsed page: every element, and the text of each control and script."""

    def __init__(self, text: str) -> None:
        """Parse the whole page."""
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict]] = []
        self.control_text: list[str] = []
        self.scripts: list[tuple[dict, str]] = []
        self.text = ""
        self._open: list[str] = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag: str, attrs: list) -> None:
        """Record the element."""
        self.elements.append((tag, dict(attrs)))
        if tag == "script":
            self.scripts.append((dict(attrs), ""))
        if tag not in ("meta", "input", "br"):
            self._open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        """Close the element."""
        if tag in self._open:
            del self._open[len(self._open) - 1 - self._open[::-1].index(tag) :]

    def handle_data(self, data: str) -> None:
        """Keep script bodies apart from page text."""
        if self._open and self._open[-1] == "script":
            attrs, body = self.scripts[-1]
            self.scripts[-1] = (attrs, body + data)
            return
        self.text += data
        if self._open and self._open[-1] in CONTROLS:
            self.control_text.append(data)

    def all(self, tag: str) -> list[dict]:
        """Return the attributes of every `tag` element."""
        return [attrs for name, attrs in self.elements if name == tag]

    def batch(self) -> dict:
        """Return the embedded batch metadata."""
        (body,) = [body for attrs, body in self.scripts if attrs.get("id") == "batch"]
        return json.loads(body)

    def code(self) -> str:
        """Return the one executable script."""
        (body,) = [body for attrs, body in self.scripts if "type" not in attrs]
        return body


def records(root: Path) -> list[dict]:
    """Return a project's batch records."""
    folder = root / BATCHES
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]


def make_page(host: Host, *args: str, cwd: Path | None = None) -> tuple[str, Page, Path]:
    """Write a page to a new file and return (its text, the parsed page, its path)."""
    out = host.tmp / "page.html"
    done = run(host, cwd or host.a.path, "--out", str(out), *args)
    assert done.returncode == 0, done.stderr
    assert f"review page: {out}" in done.stdout
    text = out.read_text(encoding="utf-8")
    return text, Page(text), out


def proposed(host: Host) -> list[str]:
    """Return the PROPOSED ids of the fixture graph."""
    return sorted(n["id"] for n in graph(host.a)["nodes"] if n["status"] == "PROPOSED")


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_every_proposed_node_has_one_unchecked_radio_group(host: Host) -> None:
    """No radio, box or option is checked, selected or defaulted."""
    text, page, _ = make_page(host)
    radios = page.all("input")
    assert not re.search(r"\bchecked\b(?!\"\))", text.split("<script")[0])
    assert all("checked" not in a and "selected" not in a for _, a in page.elements)
    assert all(a["type"] == "radio" and a["autocomplete"] == "off" for a in radios)
    assert page.all("select") == []
    groups: dict[str, list[str]] = {}
    for radio in radios:
        groups.setdefault(radio["name"], []).append(radio["value"])
    assert sorted(groups) == [f"d0-{node_id}" for node_id in proposed(host)]
    assert all(values == CHOICES for values in groups.values())
    assert len(page.all("textarea")) == len(groups)
    assert f"0 chosen of {len(groups)}" in page.text


def test_there_is_no_bulk_control_and_no_shortcut(host: Host) -> None:
    """Copy, the hidden Save file and one Use example per node; no control is a bulk action."""
    _, page, _ = make_page(host)
    buttons = page.all("button")
    assert [a.get("id") for a in buttons] == ["copy", "save"] + [None] * len(proposed(host))
    assert [a.get("class") for a in buttons[2:]] == ["example"] * len(proposed(host))
    for tag, attrs in page.elements:
        if tag in CONTROLS:
            for key in ("id", "name", "class", "value", "title", "aria-label", "accesskey"):
                assert not BULK.search(attrs.get(key) or ""), (tag, key, attrs)
        assert not BULK.search(attrs.get("id") or ""), (tag, attrs)
        assert "accesskey" not in attrs
        assert not [key for key in attrs if key.startswith("on")], (tag, attrs)
    assert not [words for words in page.control_text if BULK.search(words)]
    code = page.code()
    assert not re.search(r"\.checked\s*=|\bkey(down|up|press)\b|\.click\(\)(?!;\n\s*link)", code)
    assert code.count(".click()") == 1  # the download link Save file builds


def test_csp_is_present_and_the_script_hash_matches(host: Host) -> None:
    """default-src 'none', and the one script is the one the policy names."""
    text, page, _ = make_page(host)
    (policy,) = [
        a["content"] for a in page.all("meta") if a.get("http-equiv") == "Content-Security-Policy"
    ]
    (inner,) = re.findall(r"<script>(.*?)</script>", text, re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(inner.encode()).digest()).decode()
    assert policy == (
        f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'"
    )
    assert text.index("Content-Security-Policy") < text.index("<style>")
    assert all("style" not in attrs for _, attrs in page.elements)


def test_there_are_no_urls_even_when_node_text_holds_them(host: Host) -> None:
    """Node text is shown as written, escaped, with no URL bytes and no live markup."""
    body = (
        "See https://example.invalid/x and //host/y.\n"
        '<img src="http://example.invalid/z"></pre></script><b onclick="x()">bold</b>\n'
        "hidden‮mark\n"
    )
    target = host.a.path / node(host.a, "CANON-0003")["pointer"]["path"]
    target.write_text(body, encoding="utf-8")
    text, page, _ = make_page(host)
    assert not re.search(r"https?:|//", text)
    assert page.all("img") == [] and page.all("b") == []
    assert body.replace("‮", "[U+202E]") in page.text
    for tag, attrs in page.elements:
        assert not {"src", "href", "action", "data"} & set(attrs), (tag, attrs)


def test_each_node_shows_its_fields_effects_and_the_apply_line(host: Host) -> None:
    """The fields MR 2 lists are on the page, with the effects of an approval."""
    _, page, _ = make_page(host)
    text = page.text
    for node_id in proposed(host):
        item = node(host.a, node_id)
        assert item["title"] in text
        assert body_sha(host.a, node_id) in text
        assert (host.a.path / item["pointer"]["path"]).read_text() in text
    for label in ("anchors files", "relates to", "supersedes", "origin", "provenance"):
        assert label in text
    supersedes = hyper_lore.affects(graph(host.a), node(host.a, "ADR-0001"))["supersedes"]
    assert supersedes and f"approval would supersede{', '.join(supersedes)}" in text
    assert INSTRUCTIONS in text
    assert "it cannot prove a human chose" in text


def test_stale_canon_nodes_are_listed_and_other_statuses_are_not(host: Host) -> None:
    """A CANON node is listed only when stale, with the line that apply-review skips it."""
    _, page, out = make_page(host)
    listed = [a["data-id"] for a in page.all("article")]
    assert listed == proposed(host)
    assert "will report this CANON node as skipped" not in page.text
    out.unlink()
    changed = node(host.a, "CANON-0001")["pointer"]["path"]
    (host.a.path / changed).write_text("changed after approval\n", encoding="utf-8")
    _, page, _ = make_page(host)
    listed = [a["data-id"] for a in page.all("article")]
    assert sorted(listed) == sorted([*proposed(host), "CANON-0001"])
    assert "will report this CANON node as skipped" in page.text
    assert "CANON-0002" not in listed


def test_a_node_without_a_usable_body_cannot_be_decided(host: Host) -> None:
    """It is shown, with no radio, and the batch record does not name it."""
    (host.a.path / node(host.a, "CANON-0003")["pointer"]["path"]).unlink()
    _, page, _ = make_page(host)
    assert "cannot be decided here" in page.text
    assert not [a for a in page.all("input") if a["name"] == "d0-CANON-0003"]
    (record,) = records(host.a.path)
    assert "CANON-0003" not in record["nodes"]


def articles(text: str) -> list[str]:
    """Return the markup of every decidable article."""
    return re.findall(r"<article data-project=.*?</article>", text, re.DOTALL)


def handler(code: str, marker: str) -> str:
    """Return the script from `marker` to the end of its statement block."""
    start = code.index(marker)
    depth = 0
    for position in range(code.index("{", start), len(code)):
        depth += {"{": 1, "}": -1}.get(code[position], 0)
        if depth == 0:
            return code[start : position + 1]
    raise AssertionError(f"unbalanced block after {marker}")


def test_the_page_copies_to_the_clipboard(host: Host) -> None:
    """The header button copies the built object; there is no execCommand path."""
    text, page, _ = make_page(host)
    code = page.code()
    assert '<button type="button" id="copy">Copy chosen decisions</button>' in text
    assert "navigator.clipboard.writeText(JSON.stringify(data, null, 2))" in code
    assert "execCommand" not in text
    assert "Copied " in code and "Paste them into your agent session." in code
    assert "Could not copy (" in code and "). Use Save file." in code


def test_save_file_is_hidden_until_the_copy_fails(host: Host) -> None:
    """Hidden in the HTML; only the failure branch reveals it; it keeps the download code."""
    text, page, _ = make_page(host)
    (save,) = [a for a in page.all("button") if a.get("id") == "save"]
    assert "hidden" in save
    assert ">Save file</button>" in text
    code = page.code()
    assert code.count("save.hidden = false") == 1
    assert "save.hidden = false" in handler(code, "function failed(")
    saved = handler(code, 'save.addEventListener("click"')
    for needle in ("new Blob(", '"lore-review-" + batch.batch_id + ".json"', '"Exported "'):
        assert needle in saved, needle


def test_each_node_has_one_use_example_with_its_own_text(host: Host) -> None:
    """data-example is `Approved: <id> <title>`, escaped; every warrant box is empty."""
    text, page, _ = make_page(host)
    listed = [a for tag, a in page.elements if tag == "article" and "data-id" in a]
    assert [a["data-example"] for a in listed] == [
        f"Approved: {a['data-id']} {node(host.a, a['data-id'])['title']}" for a in listed
    ]
    blocks = articles(text)
    assert len(blocks) == len(listed) == len(proposed(host))
    for block in blocks:
        assert block.count('<button type="button" class="example">Use example</button>') == 1
        assert re.search(r'<textarea rows="3" autocomplete="off"></textarea>', block)


def test_the_example_is_escaped_like_the_title(host: Host) -> None:
    """Quotes, markup and URL bytes in a title stay inside the attribute."""
    data = graph(host.a)
    title = 'A "quoted" <b> https://x.invalid title'
    next(n for n in data["nodes"] if n["id"] == "STORY-0001")["title"] = title
    (host.a.path / "lore_hypergraph.yml").write_text(
        yaml.safe_dump(data, sort_keys=False), encoding="utf-8"
    )
    text, page, _ = make_page(host)
    assert page.all("b") == [] and not re.search(r"https?:|//", text)
    (item,) = [a for tag, a in page.elements if a.get("data-id") == "STORY-0001"]
    assert item["data-example"] == f"Approved: STORY-0001 {title}"


def test_the_example_handler_writes_only_its_own_box(host: Host) -> None:
    """One listener per node, on that node's button, writing that node's box, approve only."""
    code = make_page(host)[1].code()
    block = handler(code, "function offer(")
    assert 'node.querySelector("button.example")' in block
    assert 'node.querySelector("textarea").value = node.dataset.example' in block
    assert "document." not in block and "nodes" not in block
    assert 'radio.value !== "approve"' in block
    assert "the example is for approve; write your own warrant" in block
    assert code.count(".value = ") == 1
    assert "nodes.forEach(offer);" in code


def test_the_export_says_where_each_warrant_came_from(host: Host) -> None:
    """warrant_source: none for an empty box, example on an exact match, else typed."""
    code = make_page(host)[1].code()
    block = handler(code, "function source(")
    assert 'return "none";' in block
    assert 'warrant === node.dataset.example ? "example" : "typed"' in block
    assert "warrant_source: source(node, warrant)" in code
    assert 'node.querySelector("textarea").value.trim()' in code


def test_review_page_closing_lines_name_the_paste_flow(host: Host) -> None:
    """The command says: copy, paste, the agent checks, the person runs the line."""
    done = run(host, host.a.path, script=OFF_SCRIPT)
    assert done.returncode == 0, done.stderr
    for needle in (
        "press Copy chosen decisions",
        "paste into your agent session",
        ".agents/state/lore/review-exports/",
        "review-check",
        "run the line it prints in your own terminal",
        "apply-review refuses for now",
    ):
        assert needle in done.stdout, needle


# ---------------------------------------------------------------------------
# The batch record and the export
# ---------------------------------------------------------------------------


def test_the_batch_record_is_written_and_equals_the_page(host: Host) -> None:
    """R247's shape; the page embeds the same values; no node changes."""
    before = (host.a.path / "lore_hypergraph.yml").read_bytes()
    _, page, out = make_page(host)
    (record,) = records(host.a.path)
    assert set(record) == {"batch_id", "nonce", "created_at", "expires_at", "nodes"}
    assert record["nodes"] == {node_id: body_sha(host.a, node_id) for node_id in proposed(host)}
    assert re.fullmatch(r"[0-9a-f]{32}", record["nonce"])
    assert hyper_lore.BATCH_ID_RE.fullmatch(record["batch_id"])
    lifetime = datetime.fromisoformat(record["expires_at"]) - datetime.fromisoformat(
        record["created_at"]
    )
    assert lifetime == timedelta(hours=24)
    embedded = page.batch()
    assert {k: embedded[k] for k in record if k != "nodes"} == {
        k: record[k] for k in record if k != "nodes"
    }
    assert embedded["projects"] == [{"root": str(host.a.path), "nodes": record["nodes"]}]
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert (host.a.path / "lore_hypergraph.yml").read_bytes() == before
    assert records(host.b.path) == []


def export_as_the_page_builds_it(page: Page, choices: dict[str, str]) -> dict:
    """Return the object PAGE_SCRIPT's build() makes for these choices (see its comment)."""
    batch = page.batch()
    projects = []
    for project in batch["projects"]:
        decisions = [
            {
                "id": node_id,
                "decision": decision,
                "warrant": "" if decision == "keep" else f"Because {node_id} is right.",
                "content_sha256": project["nodes"][node_id],
                "warrant_source": "none" if decision == "keep" else "typed",
            }
            for node_id, decision in choices.items()
        ]
        projects.append({"root": project["root"], "decisions": decisions})
    head = {k: batch[k] for k in ("batch_id", "nonce", "created_at", "expires_at")}
    return {"kind": "tj-lore-review", "schema": "hacf.lore-review/v1", **head, "projects": projects}


def test_the_script_builds_the_keys_apply_review_takes(host: Host) -> None:
    """The JS object's field names are exactly the export schema's."""
    code = make_page(host)[1].code()
    built = code[code.index("decisions.push({") :]
    for key in hyper_lore.REVIEW_DECISION_KEYS:
        assert re.search(rf"\b{key}:", built[: built.index("});")]), key
    assert re.search(r"projects\.push\(\{ root: [\w.]+, decisions: \w+ \}\)", code)
    returned = code[code.index("return {\n      kind:") :]
    returned = returned[: returned.index("};")]
    assert re.findall(r"(\w+):", returned) == list(hyper_lore.REVIEW_KEYS)


def test_an_export_of_the_page_passes_the_check_and_applies(host: Host) -> None:
    """The page's export passes slice 02's schema check and its apply, switch on."""
    _, page, _ = make_page(host)
    export = export_as_the_page_builds_it(page, {"STORY-0001": "reject"})
    path = host.tmp / "export.json"
    path.write_text(json.dumps(export, indent=2), encoding="utf-8")
    loaded, manifest = hyper_lore.load_review(str(path))
    assert loaded == export
    code, shown = run_tty(host, path, ("1", manifest[:8]))
    assert code == 0, shown
    assert node(host.a, "STORY-0001")["status"] == "REJECTED"
    assert node(host.a, "CANON-0003")["status"] == "PROPOSED"


# ---------------------------------------------------------------------------
# Several projects, and the refusals
# ---------------------------------------------------------------------------


def test_all_projects_lists_each_opted_in_rig_and_no_other(host: Host) -> None:
    """lore_review rigs resolve through projects; the cwd and other mapped rigs do not count."""
    other = host.tmp / "unlisted"
    shutil.copytree(host.a.path, other)
    opt_in(host, ["one", "two"], one=host.a.path, two=host.b.path, three=other)
    _, page, _ = make_page(host, "--all-projects", cwd=host.elsewhere)
    assert [p["root"] for p in page.batch()["projects"]] == [str(host.a.path), str(host.b.path)]
    (first,), (second,) = records(host.a.path), records(host.b.path)
    assert (first["batch_id"], first["nonce"]) == (second["batch_id"], second["nonce"])
    assert records(other) == []
    assert str(other) not in html.unescape((host.tmp / "page.html").read_text())


def test_the_default_page_paths_are_ignored_places(host: Host) -> None:
    """One project: its state dir. Several: the user's state dir, never a project."""
    assert run(host, host.a.path).returncode == 0
    (page,) = (host.a.path / ".agents/state/lore/review-pages").glob("*.html")
    assert page.stem == records(host.a.path)[0]["batch_id"]
    opt_in(host, ["two"], two=host.b.path)
    assert run(host, host.elsewhere, "--all-projects").returncode == 0
    (page,) = (host.tmp / "state" / "hacf" / "lore-review").glob("*.html")
    assert page.stem == records(host.b.path)[0]["batch_id"]
    assert list(host.elsewhere.iterdir()) == []


@pytest.mark.parametrize("rigs", [None, []])
def test_not_opted_in_is_refused(host: Host, rigs: object) -> None:
    """A missing or empty lore_review list."""
    opt_in(host, rigs, one=host.a.path)
    done = run(host, host.a.path, "--all-projects")
    assert done.returncode == 4 and NOT_OPTED_IN in done.stderr, done.stderr
    assert records(host.a.path) == []


def test_no_host_config_is_not_opted_in(host: Host) -> None:
    """No host.yml at all."""
    done = run(host, host.a.path, "--all-projects")
    assert done.returncode == 4 and NOT_OPTED_IN in done.stderr, done.stderr


@pytest.mark.parametrize("rigs", ["one", [1], ["missing"]])
def test_a_bad_lore_review_list_is_refused(host: Host, rigs: object) -> None:
    """Another shape, or a rig that projects does not map."""
    opt_in(host, rigs, one=host.a.path)
    done = run(host, host.a.path, "--all-projects")
    assert done.returncode == 4 and "lore_review" in done.stderr, done.stderr
    assert records(host.a.path) == []


@pytest.mark.parametrize("form", ["{root}", "{parent}/al*", "{parent}", "{root}/", "{root}/*"])
def test_a_never_read_root_is_refused_before_anything_is_written(host: Host, form: str) -> None:
    """The root and the rule are named, and no project of the batch is touched."""
    rule = form.format(root=host.a.path, parent=host.a.path.parent)
    config_file(host, "never-read.txt").write_text(f"# synthetic\n\n{rule}\n", encoding="utf-8")
    opt_in(host, ["two", "one"], one=host.a.path, two=host.b.path)
    for args, cwd in ((("--all-projects",), host.elsewhere), ((), host.a.path)):
        done = run(host, cwd, *args)
        assert done.returncode == 4, done.stderr
        assert "matches the never-read list" in done.stderr
        assert str(host.a.path.parent) in done.stderr and f"line 3: {rule}" in done.stderr
    assert records(host.a.path) == [] and records(host.b.path) == []
    assert not (host.tmp / "state" / "hacf" / "lore-review").exists()


def test_a_symlink_to_a_never_read_root_is_refused(host: Host) -> None:
    """The real path is checked as well as the name."""
    link = host.tmp / "innocent"
    link.symlink_to(host.a.path)
    config_file(host, "never-read.txt").write_text(f"{host.a.path}\n", encoding="utf-8")
    opt_in(host, ["one"], one=link)
    done = run(host, host.elsewhere, "--all-projects")
    assert done.returncode == 4 and "matches the never-read list" in done.stderr, done.stderr
    assert records(host.a.path) == []


@pytest.mark.parametrize("content", [b"relative/line\n", b"\xff\xfe"])
def test_an_unusable_never_read_file_refuses(host: Host, content: bytes) -> None:
    """A list that cannot be judged is never read as empty."""
    config_file(host, "never-read.txt").write_bytes(content)
    done = run(host, host.a.path)
    assert done.returncode == 4 and "never-read" in done.stderr, done.stderr
    assert records(host.a.path) == []


def test_an_existing_out_file_is_never_replaced(host: Host) -> None:
    """Exit 5, the file unchanged, no batch record."""
    out = host.tmp / "mine.html"
    out.write_text("mine", encoding="utf-8")
    done = run(host, host.a.path, "--out", str(out))
    assert done.returncode == 5, done.stderr
    assert out.read_text() == "mine"
    assert records(host.a.path) == []


@pytest.mark.parametrize("hours", ["0", "-1", "999999999999"])
def test_a_bad_ttl_is_refused(host: Host, hours: str) -> None:
    """Exit 2, nothing written."""
    done = run(host, host.a.path, "--ttl-hours", hours)
    assert done.returncode == 2, done.stderr
    assert records(host.a.path) == []


def test_review_page_is_refused_under_an_outbox(host: Host) -> None:
    """An engine run writes no batch record."""
    done = run(host, host.a.path, env={"HACF_OUTBOX": str(host.tmp / "outbox")})
    assert done.returncode == 4, done.stderr
    assert records(host.a.path) == []


# ---------------------------------------------------------------------------
# The novel output (MR 6): a synthetic three-node project, for the person to look at
# ---------------------------------------------------------------------------


def three_node_project(host: Host) -> None:
    """Make alpha's graph hold exactly three PROPOSED nodes."""
    data = graph(host.a)
    data["nodes"] = [n for n in data["nodes"] if n["status"] == "PROPOSED"]
    for entry in data["nodes"]:
        entry["relates_to"] = []
        entry["supersedes"] = []
    assert len(data["nodes"]) == 3, [n["id"] for n in data["nodes"]]
    (host.a.path / "lore_hypergraph.yml").write_text(
        yaml.safe_dump(data, sort_keys=False), encoding="utf-8"
    )


def test_the_three_node_sample_page(host: Host) -> None:
    """The sample holds three decidable nodes; it is written out only when asked."""
    three_node_project(host)
    text, page, _ = make_page(host)
    assert len(page.all("article")) == 3 and "0 chosen of 3" in page.text
    target = os.environ.get("HACF_CANDIDATE_OUTPUT")
    if target:
        Path(target).mkdir(parents=True, exist_ok=True)
        (Path(target) / "sample-three-nodes.html").write_text(text, encoding="utf-8")
