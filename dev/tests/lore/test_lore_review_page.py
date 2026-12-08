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
from test_lore_review_apply import (
    BATCHES,
    LORE_OFF_SCRIPT,
    OFF_SCRIPT,
    ON_SCRIPT,
    Host,
    body_sha,
    consolidated_project,
    graph,
    node,
    run_tty,
)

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


def make_page(
    host: Host, *args: str, cwd: Path | None = None, script: tuple | None = None
) -> tuple[str, Page, Path]:
    """Write a page to a new file and return (its text, the parsed page, its path)."""
    out = host.tmp / "page.html"
    extra = {"script": script} if script else {}
    done = run(host, cwd or host.a.path, "--out", str(out), *args, **extra)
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
    _, page, out = make_page(host, script=LORE_OFF_SCRIPT)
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


# --- OPR.99.0.25.3 (v0612 slice 03): the never-read parser follows the carried note ------------


def _never_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str):
    """Write a synthetic never-read file under an isolated XDG_CONFIG_HOME and parse it."""
    path = tmp_path / "xdg" / "hacf" / "never-read.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    return hyper_lore._never_read_lines


def test_never_read_inline_comment_is_stripped_after_whitespace(tmp_path, monkeypatch) -> None:
    """`<path> # note` matches the path alone; a `#` inside a path stays part of it."""
    parse = _never_lines(tmp_path, monkeypatch, "/tmp/x/a.txt # note\n/tmp/x/a#b\n/tmp/x/c\t#t\n")
    assert parse() == [(1, "/tmp/x/a.txt"), (2, "/tmp/x/a#b"), (3, "/tmp/x/c")]


def test_never_read_unbalanced_parentheses_are_refused_by_number(tmp_path, monkeypatch) -> None:
    """Line 3 `/tmp/x/(a` is refused naming its number and not its text."""
    parse = _never_lines(tmp_path, monkeypatch, "# c\n/tmp/x/ok\n/tmp/x/(a\n")
    with pytest.raises(hyper_lore.Refused) as caught:
        parse()
    assert str(caught.value) == "refused: never-read line 3 has unbalanced parentheses"


def test_never_read_classes_spaces_and_balanced_parentheses_are_accepted(
    tmp_path, monkeypatch
) -> None:
    """A `[…]` class, a space and balanced parentheses are left alone."""
    parse = _never_lines(tmp_path, monkeypatch, "/tmp/x/[ab].txt\n/tmp/x/a b.txt\n/tmp/x/(a)\n")
    assert [line for _, line in parse()] == ["/tmp/x/[ab].txt", "/tmp/x/a b.txt", "/tmp/x/(a)"]


def test_never_read_absent_named_path_is_a_note_and_still_used(
    tmp_path, monkeypatch, capsys
) -> None:
    """A glob-free line naming nothing is noted on stderr by number; the line is still used."""
    here = tmp_path / "present.txt"
    here.write_text("x", encoding="utf-8")
    absent = f"{tmp_path}/absent"
    parse = _never_lines(tmp_path, monkeypatch, f"{here}\n{absent}\n{tmp_path}/gl*b\n")
    assert [number for number, _ in parse()] == [1, 2, 3]
    captured = capsys.readouterr()
    assert captured.err == "note: never-read line 2 names no existing path\n"
    assert captured.out == "" and absent not in captured.err


# ---------------------------------------------------------------------------
# Consolidated nodes (slice 13)
# ---------------------------------------------------------------------------

BODY_COLOURS = "body { background: Canvas; color: CanvasText; }\n"
SWITCH_OFF_PAGE = Path(__file__).parent / "fixtures" / "review_page" / "switch_off.html"
PAGE_META = {
    "batch_id": "review-20261207T000000Z-00000000",
    "nonce": "0" * 32,
    "created_at": "2026-12-07T00:00:00+00:00",
    "expires_at": "2026-12-08T00:00:00+00:00",
}
TOP_LEVEL = ["ADR-0001", "ADR-0013", "CANON-0003", "STORY-0001", "STORY-0012"]


def make_on_page(host: Host, *args: str) -> tuple[str, Page, Path]:
    """Write a page with LORE_CONSOLIDATE on, over the consolidated fixture project."""
    out = host.tmp / "page-on.html"
    done = run(host, host.a.path, "--out", str(out), *args, script=ON_SCRIPT)
    assert done.returncode == 0, done.stderr
    return out.read_text(encoding="utf-8"), Page(out.read_text(encoding="utf-8")), out


def members_html(text: str, node_id: str) -> str:
    """Return the nested members section of one article."""
    article = re.search(rf'<article data-project="0" data-id="{node_id}".*?</article>', text, re.S)
    assert article, node_id
    nested = re.search(
        r'<section class="members">.*?</section>\n</section>\n', article.group(), re.S
    )
    assert nested, node_id
    return nested.group()


def test_members_are_nested_read_only_and_off_the_decision_list(host: Host) -> None:
    """MR 1-2: a member has no radio of its own; each is a section with its escaped body."""
    consolidated_project(host.a)
    text, page, _ = make_on_page(host)
    assert sorted(a["data-id"] for a in page.all("article")) == TOP_LEVEL
    names = {a["name"] for a in page.all("input")}
    assert names == {f"d0-{node_id}" for node_id in TOP_LEVEL}
    assert len(page.all("textarea")) == len(TOP_LEVEL)
    nested = members_html(text, "ADR-0013")
    assert nested.index("Members that approval moves to SUPERSEDED (3)") < nested.index("ADR-0010")
    inner = Page(nested)
    assert [tag for tag, _ in inner.elements if tag in CONTROLS] == []
    assert (
        sum(1 for tag, a in inner.elements if tag == "section" and a.get("class") == "member") == 3
    )
    assert [tag for tag, _ in inner.elements if tag == "article"] == []
    for member in ("ADR-0010", "ADR-0011", "ADR-0012"):
        body = (host.a.path / node(host.a, member)["pointer"]["path"]).read_text(encoding="utf-8")
        assert body in inner.text
        assert (
            f"To decide {member} alone, regenerate the page with review-page --exclude ADR-0013."
            in inner.text
        )
    assert "not stale" in inner.text and "the anchor moved" in inner.text
    story = members_html(text, "STORY-0012")
    assert "Story eleven <b>&</b>" in Page(story).text and "<b>" not in story  # escaped
    for member in ("ADR-0010", "STORY-0011"):
        assert f"d0-{member}" not in text


def test_the_page_states_its_load_and_has_no_bulk_control(host: Host) -> None:
    """MR 3 and the no-bulk rule: the load line counts, and BULK finds no control text."""
    consolidated_project(host.a)
    text, page, _ = make_on_page(host)
    assert "5 decisions, 5 member bodies" in page.text
    assert text.index("5 decisions, 5 member bodies") < text.index('id="message"')
    assert not [words for words in page.control_text if BULK.search(words)]
    for tag, attrs in page.elements:
        assert not [key for key in attrs if key.startswith("on")], (tag, attrs)
    assert [a.get("id") for a in page.all("button")][:2] == ["copy", "save"]
    assert len(page.all("button")) == 2 + len(TOP_LEVEL)


def test_the_load_line_without_consolidated_nodes(host: Host) -> None:
    """With no consolidated node on the page the line still appears, with 0 member bodies."""
    _, page, _ = make_on_page(host)
    assert "3 decisions, 0 member bodies" in page.text


def test_the_batch_record_binds_members_and_their_status(host: Host) -> None:
    """The record lists the decision nodes only, plus slice 10's key and P221's status key."""
    consolidated_project(host.a)
    make_on_page(host)
    (stored,) = records(host.a.path)
    assert sorted(stored["nodes"]) == TOP_LEVEL
    members = ["ADR-0010", "ADR-0011", "ADR-0012"]
    assert stored["consolidated"]["ADR-0013"] == {
        "supersedes": members,
        "members": {m: body_sha(host.a, m) for m in members},
    }
    assert stored["consolidated_status"] == {
        "ADR-0013": {"ADR-0010": "PROPOSED", "ADR-0011": "CANON", "ADR-0012": "CANON"},
        "STORY-0012": {"STORY-0010": "PROPOSED", "STORY-0011": "PROPOSED"},
    }


def test_exclude_brings_the_members_back_as_ordinary_entries(host: Host) -> None:
    """MR 4: the node is off the page and the record; its members are decided on their own."""
    consolidated_project(host.a)
    text, page, _ = make_on_page(host, "--exclude", "ADR-0013")
    listed = sorted(a["data-id"] for a in page.all("article"))
    assert listed == ["ADR-0001", "ADR-0010", "ADR-0012", "CANON-0003", "STORY-0001", "STORY-0012"]
    assert {a["name"] for a in page.all("input")} == {f"d0-{n}" for n in listed}
    assert 'data-id="ADR-0013"' not in text
    (stored,) = records(host.a.path)
    assert "ADR-0013" not in stored["nodes"] and "ADR-0013" not in stored["consolidated"]
    assert "STORY-0012" in stored["consolidated"]
    assert "ADR-0013" not in stored["consolidated_status"]


def test_exclude_repeats_and_an_unknown_id_is_a_notice(host: Host) -> None:
    """MR 4: a repeatable option; an id that is not on the page is one notice, not an error."""
    consolidated_project(host.a)
    out = host.tmp / "p.html"
    done = run(
        host,
        host.a.path,
        "--out",
        str(out),
        "--exclude",
        "STORY-0001",
        "--exclude",
        "ADR-9999",
        script=ON_SCRIPT,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.count("notice: --exclude ADR-9999: not on the page\n") == 1
    assert "notice: --exclude STORY-0001" not in done.stdout
    assert 'data-id="STORY-0001"' not in out.read_text(encoding="utf-8")


def test_exclude_works_with_the_switch_off(host: Host) -> None:
    """The option exists with the switch off and only leaves the node off."""
    out = host.tmp / "p.html"
    done = run(host, host.a.path, "--out", str(out), "--exclude", "STORY-0001")
    assert done.returncode == 0, done.stderr
    assert 'data-id="STORY-0001"' not in out.read_text(encoding="utf-8")
    assert 'data-id="CANON-0003"' in out.read_text(encoding="utf-8")


def test_every_dark_capable_page_style_colours_its_body() -> None:
    """P224: a style that allows a dark scheme paints the body itself, in every page mode."""
    for style in (hyper_lore.PAGE_STYLE, hyper_lore.REMOTE_STYLE):
        assert re.search(r"color-scheme:[^;}]*dark", style)
        bodies = " ".join(re.findall(r"(?m)^body \{([^}]*)\}", style))
        assert "background: Canvas;" in bodies and "color: CanvasText;" in bodies


def test_switch_off_page_bytes_equal_start(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    """The page of a fixed project with the switch off is Start's, plus P224 and P232.

    The fixture was rendered by the code at this test's own commit, then gained that rule (P224)
    and the choice-following box (P232): taking each out gives the earlier bytes. {TOP} is the path.
    """
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", False)
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", False)
    consolidated_project(host.a)
    top = host.a.path
    project = hyper_lore._page_project(top, hyper_lore.read_graph(top)[1])
    text = hyper_lore.render_review_page([project], PAGE_META)
    text = text.replace(hyper_lore._page_text(top), "{TOP}")
    text = text.replace(str(top).replace("/", "\\u002f"), "{TOP}")
    assert text == SWITCH_OFF_PAGE.read_text(encoding="utf-8")
    assert text.count(BODY_COLOURS) == 1
    before = without_p232(text)
    assert hashlib.sha256(before.encode()).hexdigest() == (
        "ff5a21df831660202d5f42ce3edf5af9723fb9742bf28f5766a1b9e4d0aed954"
    )
    start = hashlib.sha256(before.replace(BODY_COLOURS, "").encode()).hexdigest()
    assert start == "baa5e5f7f89e619b58df5fe3d19046b8e577549fe46bb3bb05f1b0ccdf16868b"
    assert "member bodies" not in text and 'class="members"' not in text
    assert 'data-id="ADR-0010"' in text  # members are ordinary entries with the switch off


def test_switch_off_batch_record_has_no_consolidated_keys(host: Host) -> None:
    """Off: the record keeps exactly today's keys."""
    consolidated_project(host.a)
    make_page(host, script=LORE_OFF_SCRIPT)
    (stored,) = records(host.a.path)
    assert set(stored) == {"batch_id", "nonce", "created_at", "expires_at", "nodes"}


# ---------------------------------------------------------------------------
# P232: the box under a choice says what the text is for
# ---------------------------------------------------------------------------

CHANGE_ASK = "What should change (sent to the project lead)"
UNCLEAR_ASK = "What is unclear (sent to the project lead)"
STAYS = (
    "This node stays PROPOSED. Your text goes to the project lead: applying saves it to a "
    "feedback file, and sends a queue row only when host.yml maps this project."
)


def without_p232(text: str) -> str:
    """Take the P232 change out of a page: its script lines, its markup and so its CSP hash."""
    text = re.sub(
        r"  var ASK = \{.*?\n  function relabel\(node\) \{\n.*?\n  \}\n", "", text, flags=re.S
    )
    text = re.sub(r" *nodes\.forEach\(relabel\);\n", "", text)
    text = re.sub(r'<span class="ask">(.*?)</span>(?=<textarea)', r"\1", text)
    text = re.sub(r'\n<p class="stays" hidden>.*?</p>', "", text)
    code = text.rsplit("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()
    return re.sub(r"script-src 'sha256-[^']*'", f"script-src 'sha256-{digest}'", text)


def asks(code: str) -> dict:
    """Return the script's table {choice: [label, placeholder]}."""
    return json.loads(re.search(r"var ASK = (\{.*?\});\n", code).group(1))


def test_the_terminal_box_follows_the_choice(host: Host) -> None:
    """Label, placeholder and the stays line per choice; a CANON node keeps its plain box."""
    text, page, _ = make_page(host)
    code = page.code()
    table = asks(code)
    assert table["modify"][0] == CHANGE_ASK and table["modify"][1]
    assert table["clarify"][0] == UNCLEAR_ASK and table["clarify"][1]
    for choice in ("", "approve", "reject", "keep"):
        assert table[choice] == ["Warrant (required unless keep)", ""], choice
    block = handler(code, "function relabel(")
    for needle in (
        'node.querySelector(".ask").textContent = ask[0];',
        'node.querySelector("textarea").placeholder = ask[1];',
        "stays.hidden = !ask[1];",
        "draft.hidden = !!ask[1];",
    ):
        assert needle in block, needle
    assert "nodes.forEach(relabel);" in handler(code, "function count(")
    for article in re.findall(r"<article.*?</article>", text, re.S):
        canon = "<dt>status</dt><dd>CANON</dd>" in article
        assert article.count('<span class="ask">Warrant (required unless keep)</span>') == (
            0 if canon else 1
        )
        assert article.count(f'<p class="stays" hidden>{STAYS}</p>') == (0 if canon else 1)


def test_the_box_is_hidden_by_attribute_not_by_style() -> None:
    """P233: no rule names the new elements, so the phone and dark layouts are as they were.

    The terminal page, with or without drafts, uses PAGE_STYLE; the remote page REMOTE_STYLE.
    """
    for style in (hyper_lore.PAGE_STYLE, hyper_lore.REMOTE_STYLE):
        assert not re.search(r"\.(ask|stays|draft)\b|\[hidden\]", style)
        for selector, rule in re.findall(r"([^{}]+)\{([^}]*)\}", style):
            if "display:" in rule:
                assert selector.strip() == "dl", selector
    for script in (hyper_lore.PAGE_SCRIPT, hyper_lore.PAGE_SCRIPT_DRAFTS, hyper_lore.REMOTE_SCRIPT):
        assert "stays.hidden = !ask[1];" in script and "draft.hidden = !!ask[1];" in script
        assert ".style" not in script
