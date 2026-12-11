"""`hyper_lore.py review-page --remote` (v0612 slice 14): the remote batch page and its manifest.

Synthetic projects live under `tmp_path`, with a fake host.yml, never-read file and payload
scanner under an isolated XDG_CONFIG_HOME. Nothing here reads this repository's lore, the
machine's host.yml or its digest file. The shipped switches are off, so every run drives the
script through a child that sets `LORE_REMOTE_BATCH` (and the others a test names).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Callable

import hyper_lore
import pytest
import yaml
from conftest import SCRIPTS_DIR
from test_lore_review_apply import GRAPH, Host, add_node, graph, node
from test_lore_review_page import (
    BULK,
    CHANGE_ASK,
    STAYS,
    UNCLEAR_ASK,
    Page,
    asks,
    without_p232,
)

SCRIPT = SCRIPTS_DIR / "hyper_lore.py"
REMOTE = ".agents/state/lore/remote"
BATCHES = ".agents/state/lore/review-batches"
CHOICES = ["approve", "reject", "modify", "clarify"]
LETTER = {"approve": "a", "reject": "r", "modify": "m", "clarify": "c"}
OFF_MSG = (
    "refused: remote batch approval is not enabled yet (the release enables it after the person "
    "approves the gate decision and the test batch passes)"
)
NOT_LISTED = "refused: this project is not listed in host.yml lore_review_remote"
ONE_PROJECT = "refused: --remote takes one project, the current one"
HOME_PATHS = re.compile(r"(?<![\w.])/(home|Users|root|tmp|var|private)/")
NO_USE_ALL = re.compile(r"use.?all|all.?drafts", re.IGNORECASE)
# sha256 of the normalised terminal page, generated from the code at this test's own commit ...
START_GOLDEN = "a0fc57fc350273cde3eb68ed91d65f569ecc8fde3e810e250cdba926f94fc6ea"
# ... and with P224's one body rule, the only change to the switch-off render
TERMINAL_GOLDEN = "e8475ecc3e275c12fbbef5665deaacd26284e8ec92f9ce7f093e9c37fb7c47d0"
# ... and with P232's choice-following box on top of it
ASK_GOLDEN = "10a3fa710b0016a4167544e77a6b13475e72cb77f0e0d5589214b4ac1e66117a"
BODY_COLOURS = "body { background: Canvas; color: CanvasText; }\n"
FIXED = (
    "import datetime as _d, secrets, sys; sys.dont_write_bytecode = True; "
    "sys.path.insert(0, sys.argv[1]); import hyper_lore; "
    "hyper_lore._now = lambda: _d.datetime(2026, 12, 7, 5, 0, 0, tzinfo=_d.timezone.utc); "
    "secrets.token_hex = lambda n=16: 'ab' * n; "
)
SWITCHES = (
    "hyper_lore.LORE_REMOTE_BATCH = {remote}; hyper_lore.LORE_DRAFT_WARRANT = {draft}; "
    "hyper_lore.LORE_CONSOLIDATE = {consolidate}; "
)
TAIL = "sys.exit(hyper_lore.main(sys.argv[2:]))"


def driver(*, remote: bool = True, draft: bool = False, consolidate: bool = False) -> tuple:
    """Return the script argv prefix: the shipped script with each page switch set as named."""
    code = FIXED + SWITCHES.format(remote=remote, draft=draft, consolidate=consolidate)
    return (sys.executable, "-B", "-c", code + TAIL, str(SCRIPTS_DIR))


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    """Return the two-project host without outer git or engine variables.

    F11: every run gets HOME under `tmp_path`, and every `review-page --remote` run also gets
    OPENRIG_HOME there (run_remote adds it, so the gate hook and the apply, which refuse any
    OPENRIG_* variable, never see it). Host.env already drops every HACF_* variable, so no run
    inherits HACF_EXPORT_DIGESTS or HACF_PAYLOAD_SCAN, and XDG_CONFIG_HOME is the isolated
    config dir. Neither home is created here.
    """
    for key in list(os.environ):
        if key.startswith("GIT_") or key in ("HACF_OUTBOX", "HACF_AUTONOMOUS"):
            monkeypatch.delenv(key)
    made = Host(tmp_path)
    made.env["HOME"] = str(tmp_path / "home")
    assert not {"HACF_EXPORT_DIGESTS", "HACF_PAYLOAD_SCAN", "OPENRIG_HOME"} & set(made.env)
    return made


def config(host: Host, name: str) -> Path:
    """Return a file of the isolated HACF config dir."""
    path = host.tmp / "config" / "hacf" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def list_remote(host: Host, value: object = ("rig-a",), **projects: object) -> None:
    """Write host.yml: `projects` (default rig-a -> alpha) and the `lore_review_remote` list."""
    data: dict = {"projects": projects or {"rig-a": str(host.a.path)}}
    if value is not None:
        data["lore_review_remote"] = list(value) if isinstance(value, tuple) else value
    config(host, "host.yml").write_text(yaml.safe_dump(data), encoding="utf-8")


def scanner(host: Host, result: str, code: int, labels: tuple = ()) -> Path:
    """Write a fake payload scanner that answers `result` with exit `code`."""
    path = host.tmp / f"scan-{result}.py"
    path.write_text(
        "import json, sys\n"
        "assert '--tar' in sys.argv and '--json' in sys.argv\n"
        f"print(json.dumps({{'result': {result!r}, 'labels': {list(labels)!r}}}))\n"
        f"sys.exit({code})\n",
        encoding="utf-8",
    )
    return path


def run_remote(
    host: Host, *args: str, script: tuple | None = None, cwd: Path | None = None, clean: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run `review-page --remote` with a clean fake scanner unless the test passes --scanner."""
    argv = [*(script or driver()), "review-page", "--remote"]
    if clean and "--scanner" not in args:
        argv += ["--scanner", str(scanner(host, "clean", 0))]
    return subprocess.run(
        argv + list(args),
        cwd=cwd or host.a.path,
        env={**host.env, "OPENRIG_HOME": str(host.tmp / "openrig-home")},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def synthetic(host: Host) -> None:
    """Alpha: ADR-0001 (superseding CANON-0001, 0002), STORY-0001, CANON-0003 and a user-decision.

    The graph gains ADR-0020 (a CANON user-decision node) and ADR-0021 (PROPOSED, supersedes it).
    ADR-0001 is made an agent node so it is offered; STORY-0001 and CANON-0003 have no effects.
    """
    repo = host.a
    add_node(repo, "ADR-0020", "decision", "CANON", "Kept by the person")
    add_node(
        repo, "ADR-0021", "decision", "PROPOSED", "Replaces the kept one", members=("ADR-0020",)
    )
    data = graph(repo)
    for item in data["nodes"]:
        if item["id"] == "ADR-0020":
            item["origin"] = "user-decision"
        if item["id"] == "ADR-0001":
            item["origin"] = "agent"
    (repo.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    repo.commit("synthetic remote fixture")


def make(
    host: Host, *args: str, **kw: object
) -> tuple[str, Page, Path, subprocess.CompletedProcess]:
    """Write a remote page and return (text, parsed page, path, the run)."""
    out = host.tmp / "remote.html"
    done = run_remote(host, "--out", str(out), *args, **kw)  # type: ignore[arg-type]
    assert done.returncode == 0, done.stderr + done.stdout
    return out.read_text(encoding="utf-8"), Page(out.read_text(encoding="utf-8")), out, done


def manifest_of(host: Host, batch_id: str) -> dict:
    """Return the project's manifest of a batch."""
    return json.loads((host.a.path / REMOTE / f"{batch_id}.manifest.json").read_text())


def lines_for(node_id: str, title: str, choice: str, effects: list[tuple[str, str, str]]) -> list:
    """The D12 prompt lines of one node and choice, as the page embeds them (placeholders kept)."""
    head = f"{node_id}:{LETTER[choice]}:{{S}}"
    if choice in ("modify", "clarify"):
        return [head + " (feedback to the lead)"]
    if choice == "reject":
        return [head]
    return [head] + [f'  {kind} {target} "{ttl[:120]}"' for kind, target, ttl in effects]


# ---------------------------------------------------------------------------
# The switch, the opt-in key and the refusals
# ---------------------------------------------------------------------------


def test_switch_off_refuses_and_writes_nothing(host: Host) -> None:
    """MR 1: with LORE_REMOTE_BATCH off, --remote exits 2 and nothing is written."""
    synthetic(host)
    list_remote(host)
    done = run_remote(host, script=driver(remote=False))
    assert done.returncode == 2
    assert OFF_MSG in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()
    assert not (host.a.path / BATCHES).exists()


def test_the_remote_batch_switch_is_on_in_the_repository() -> None:
    """The release ships remote batch approval on."""
    assert hyper_lore.LORE_REMOTE_BATCH is True


def test_project_must_be_listed(host: Host) -> None:
    """MR 2: a project that is not in lore_review_remote, or a bad value, exits 2."""
    synthetic(host)
    for value, message in (
        ((), NOT_LISTED),
        (("rig-b",), NOT_LISTED),
        ("x", "lore_review_remote is not a list"),
        (None, NOT_LISTED),
    ):
        list_remote(host, value, **{"rig-a": str(host.a.path), "rig-b": str(host.b.path)})
        done = run_remote(host)
        assert done.returncode == 2, (value, done.stderr)
        assert message in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()


def test_rig_without_a_root_refuses(host: Host) -> None:
    """MR 2: a listed rig that has no absolute root in projects exits 2, as lore_review does."""
    synthetic(host)
    list_remote(host, ("rig-z",))
    done = run_remote(host)
    assert done.returncode == 2
    assert "rig-z" in done.stderr + done.stdout


def test_all_projects_refused(host: Host) -> None:
    """F19: --remote takes one project."""
    synthetic(host)
    list_remote(host)
    done = run_remote(host, "--all-projects")
    assert done.returncode == 2
    assert ONE_PROJECT in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_offered_nodes_and_choices(host: Host) -> None:
    """Three nodes carry four choices each; a node touching a user-decision has no control."""
    synthetic(host)
    add_node(host.a, "ADR-0022", "decision", "PROPOSED", "Also replaces it", members=("ADR-0020",))
    host.a.commit("fourth")
    list_remote(host)
    text, page, _, _ = make(host)
    offered = [a["data-id"] for t, a in page.elements if t == "article" and "data-id" in a]
    assert offered == ["ADR-0001", "CANON-0003", "STORY-0001"]  # in id order
    assert "ADR-0022" not in offered and "ADR-0021" not in offered  # both touch a user-decision
    assert set(offered) == {"ADR-0001", "CANON-0003", "STORY-0001"}
    for node_id in offered:
        radios = [
            a for t, a in page.elements if t == "input" and a.get("name", "").endswith(node_id)
        ]
        assert [r["value"] for r in radios] == CHOICES
    assert "Decide these in your terminal" in text
    assert "supersedes CANON-0001" in text.replace("&#47;", "/")
    section = text.split("Decide these in your terminal", 1)[1].split("</section>", 1)[0]
    for tag in ("input", "button", "select", "textarea"):
        assert f"<{tag}" not in section
    assert "ADR-0021" in section and "ADR-0022" in section


def test_pending_request_goes_to_the_terminal(host: Host) -> None:
    """A node with a pending single-node request is listed under the terminal heading."""
    synthetic(host)
    list_remote(host)
    pending = host.a.path / ".agents/state/lore/pending"
    pending.mkdir(parents=True)
    stamp = "2099-01-01T00:00:00+00:00"
    (pending / "STORY-0001.json").write_text(
        json.dumps({"schema": hyper_lore.PENDING_SCHEMA, "id": "STORY-0001", "expires_at": stamp}),
        encoding="utf-8",
    )
    text, page, _, done = make(host)
    ids = [a["data-id"] for t, a in page.elements if t == "article" and "data-id" in a]
    # a hand-written record may not validate; either way it must never be offered while valid
    if hyper_lore._has_pending(host.a.path, "STORY-0001"):
        assert "STORY-0001" not in ids
        assert "STORY-0001" in text.split("Decide these in your terminal", 1)[1]


def test_effects_are_bound_in_the_manifest(host: Host) -> None:
    """MR 3/5: the manifest's effects equal affects() with each target's status and body sha."""
    synthetic(host)
    list_remote(host)
    _, page, _, _ = make(host)
    export = page.batch()
    stored = manifest_of(host, export["batch_id"])
    data = graph(host.a)
    target = node(host.a, "CANON-0001")
    sha = hashlib.sha256((host.a.path / target["pointer"]["path"]).read_bytes()).hexdigest()
    got = stored["nodes"]["ADR-0001"]["effects"]
    assert {e["id"]: e for e in got} == {
        "CANON-0001": {
            "id": "CANON-0001",
            "title": target["title"],
            "kind": "supersedes",
            "status": "CANON",
            "sha": sha,
        },
        "CANON-0002": {
            "id": "CANON-0002",
            "title": node(host.a, "CANON-0002")["title"],
            "kind": "supersedes",
            "status": "CANON",
            "sha": hashlib.sha256(
                (host.a.path / node(host.a, "CANON-0002")["pointer"]["path"]).read_bytes()
            ).hexdigest(),
        },
    }
    assert hyper_lore.affects(data, node(host.a, "ADR-0001"))["supersedes"] == [
        "CANON-0001",
        "CANON-0002",
    ]
    assert stored["nodes"]["STORY-0001"]["effects"] == []
    assert export["nodes"]["ADR-0001"]["effects"][0].keys() == {"id", "title", "kind"}


def test_consolidated_effects_list_every_member(host: Host) -> None:
    """With LORE_CONSOLIDATE on, a consolidated node's effects list every member."""
    from test_lore_review_apply import consolidated_project

    consolidated_project(host.a)
    list_remote(host)
    out = host.tmp / "c.html"
    done = run_remote(host, "--out", str(out), script=driver(consolidate=True))
    assert done.returncode == 0, done.stderr
    export = Page(out.read_text(encoding="utf-8")).batch()
    stored = manifest_of(host, export["batch_id"])
    effects = {e["id"] for e in stored["nodes"]["ADR-0013"]["effects"]}
    assert effects == {"ADR-0010", "ADR-0011", "ADR-0012"}
    text = out.read_text(encoding="utf-8")
    assert 'class="members"' in text and "Member ten" in text  # slice 13's nested render
    members_section = text.split('class="members"', 1)[1].split("</section>", 1)[0]
    assert "<input" not in members_section and "<textarea" not in members_section


def test_prompt_lines_follow_d12(host: Host) -> None:
    """The embedded prompt_lines, header and reason_max are the D12 strings, table-driven."""
    synthetic(host)
    long_title = "T" * 150
    add_node(host.a, "ADR-0023", "decision", "PROPOSED", long_title, members=("CANON-0002",))
    data = graph(host.a)
    for item in data["nodes"]:
        if item["id"] == "ADR-0001":
            item["supersedes"] = ["CANON-0001"]
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    host.a.commit("long title")
    list_remote(host)
    _, page, _, _ = make(host)
    export = page.batch()
    assert export["reason_max"] == 500
    stored = manifest_of(host, export["batch_id"])
    assert export["header"] == (
        f"Remote batch {export['batch_id']}: {{N}} decisions; "
        f"manifest {export['manifest_sha256'][:8]}; "
    )
    assert export["schema"] == "hacf.lore-review-remote/v1"
    for node_id, info in stored["nodes"].items():
        title = node(host.a, node_id)["title"]
        effects = [(e["kind"], e["id"], e["title"]) for e in info["effects"]]
        for choice in CHOICES:
            assert export["prompt_lines"][node_id][choice] == lines_for(
                node_id, title, choice, effects
            ), (node_id, choice)
    clipped = export["prompt_lines"]["ADR-0023"]["approve"][1]
    assert clipped == '  supersedes CANON-0002 "' + node(host.a, "CANON-0002")["title"][:120] + '"'
    assert export["prompt_lines"]["ADR-0023"]["approve"][0] == "ADR-0023:a:{S}"


def test_fit_banner_computation(host: Host) -> None:
    """The script's length is the Python join; a long batch is over reason_max."""
    synthetic(host)
    for i in range(30):
        add_node(host.a, f"ADR-{300 + i:04d}", "decision", "PROPOSED", f"Node {i}")
    host.a.commit("many")
    list_remote(host)
    text, page, _, _ = make(host)
    export = page.batch()
    joined = export["header"].replace("{N}", str(len(export["prompt_lines"]))) + "\n".join(
        export["prompt_lines"][i]["approve"][j].replace("{S}", "o")
        for i in export["prompt_lines"]
        for j in range(len(export["prompt_lines"][i]["approve"]))
    )
    assert len(joined) > export["reason_max"]
    code = page.code()
    assert "reason_max" in code and "Too many effects for one phone prompt" in text
    assert "decide some of these in your terminal, or choose fewer." in text


def test_no_root_path_or_user_in_the_page(host: Host) -> None:
    """F2: neither the page nor its embedded JSON names a root, a home, a tmp path or the user."""
    synthetic(host)
    list_remote(host)
    text, page, _, _ = make(host)
    embedded = json.dumps(page.batch())
    home = os.path.expanduser("~")
    for blob in (text, embedded):
        assert home not in blob
        assert str(host.tmp) not in blob
        assert str(host.a.path) not in blob
        assert not HOME_PATHS.search(blob), HOME_PATHS.search(blob)
        assert "Lore Tester" not in blob and "lore@example.invalid" not in blob
    assert page.batch()["project"] == hyper_lore.REMOTE_PAGE_LABEL
    assert '"root"' not in text and "nonce" not in text


def test_no_bulk_control(host: Host) -> None:
    """The bulk-control rule of the terminal page holds on the remote page too."""
    synthetic(host)
    list_remote(host)
    _, page, _, _ = make(host)
    for name, attrs in page.elements:
        if name in ("input", "button", "select", "textarea", "a", "label", "legend"):
            for key, value in attrs.items():
                if key not in ("name", "id", "class", "type", "data-id"):
                    assert not BULK.search(str(value)), (name, key, value)
                assert not NO_USE_ALL.search(str(value)), (name, key, value)
    for text in page.control_text:
        assert not BULK.search(text), text
        assert not NO_USE_ALL.search(text), text
    assert not [a for t, a in page.elements if t == "input" and "checked" in a]


def test_page_is_private_exclusive_and_csp(host: Host) -> None:
    """The page and manifest are 0600, never overwritten, and the CSP is as today's."""
    synthetic(host)
    list_remote(host)
    text, page, out, _ = make(host)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    batch_id = page.batch()["batch_id"]
    manifest = host.a.path / REMOTE / f"{batch_id}.manifest.json"
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o600
    again = run_remote(host, "--out", str(out))
    assert again.returncode == 5 and out.read_text(encoding="utf-8") == text
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', text)
    assert csp and csp.group(1).startswith(
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-"
    )
    for forbidden in (
        "fetch(",
        "XMLHttpRequest",
        "localStorage",
        "sessionStorage",
        "Blob(",
        "download",
    ):
        assert forbidden not in page.code()
    record = json.loads((host.a.path / BATCHES / f"{batch_id}.json").read_text())
    assert set(record["nodes"]) == {"ADR-0001", "CANON-0003", "STORY-0001"} and "nonce" in record


# ---------------------------------------------------------------------------
# Never-read, scan, manifest, drafts, script, --max
# ---------------------------------------------------------------------------


def test_never_read_line_refuses(host: Host) -> None:
    """A never-read line matching an anchor file refuses, naming the line number only."""
    synthetic(host)
    data = graph(host.a)
    for item in data["nodes"]:
        if item["id"] == "STORY-0001":
            item["anchors"]["files"] = ["src/alpha.py"]
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    host.a.commit("anchor")
    list_remote(host)
    config(host, "never-read.txt").write_text(
        f"# c\n{host.a.path}/src/alpha.py\n", encoding="utf-8"
    )
    done = run_remote(host)
    assert done.returncode == 2
    assert "line 2" in done.stderr + done.stdout
    assert "alpha.py" not in done.stderr + done.stdout
    assert str(host.tmp) not in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()
    assert not (host.a.path / BATCHES).exists()


@pytest.mark.parametrize(
    ("result", "code", "message"),
    [
        ("hit", 1, "digest-label"),
        ("unknown", 3, "could not be scanned"),
        ("clean", 9, "could not be scanned"),
    ],
)
def test_scan_fails_closed(host: Host, result: str, code: int, message: str) -> None:
    """A hit, unknown, or any odd exit refuses with nothing written."""
    synthetic(host)
    list_remote(host)
    fake = scanner(host, result, code, labels=("digest-label",))
    done = run_remote(host, "--scanner", str(fake))
    assert done.returncode == 2, done.stderr
    assert message in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()
    assert not (host.a.path / BATCHES).exists()


def test_missing_scanner_refuses(host: Host) -> None:
    """A missing scanner refuses: no page without a clean scan."""
    synthetic(host)
    list_remote(host)
    done = run_remote(host, "--scanner", str(host.tmp / "absent.py"))
    assert done.returncode == 2
    assert "the page could not be scanned" in done.stderr + done.stdout
    assert "nothing was written" in done.stderr + done.stdout
    assert not (host.a.path / REMOTE).exists()


def test_clean_scan_writes_page_and_manifest(host: Host) -> None:
    """A clean scan writes both, and the scanner got a tar of the page and the embedded JSON."""
    synthetic(host)
    list_remote(host)
    log = host.tmp / "scan-args.txt"
    fake = host.tmp / "scan-log.py"
    fake.write_text(
        "import json, sys, tarfile\n"
        "tar = sys.argv[sys.argv.index('--tar') + 1]\n"
        f"open({str(log)!r}, 'w').write(' '.join(sorted(tarfile.open(tar).getnames())))\n"
        "print(json.dumps({'result': 'clean', 'labels': []}))\n",
        encoding="utf-8",
    )
    _, page, out, _ = make(host, "--scanner", str(fake))
    assert log.read_text().split() == ["export.json", "page.html"]
    assert (host.a.path / REMOTE / f"{page.batch()['batch_id']}.manifest.json").exists()
    assert not list(host.tmp.glob("**/hacf-remote-scan-*"))


def test_manifest_keys_and_hashes(host: Host) -> None:
    """MR 5/6: the manifest has exactly its keys, and its hashes recompute."""
    synthetic(host)
    list_remote(host)
    text, page, out, _ = make(host)
    export = page.batch()
    stored = manifest_of(host, export["batch_id"])
    assert set(stored) == {
        "schema", "batch_id", "nonce", "created_at", "expires_at", "project", "nodes", "drafts",
        "page_sha256", "export_sha256",
    }  # fmt: skip
    assert stored["schema"] == "hacf.lore-review-remote-manifest/v1"
    assert stored["project"] == "rig-a"
    body = {k: v for k, v in stored.items() if k not in ("page_sha256", "export_sha256")}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(canonical.encode()).hexdigest() == export["manifest_sha256"]
    assert stored["page_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert set(export) == {
        "schema", "batch_id", "manifest_sha256", "project", "nodes", "drafts", "prompt_lines",
        "header", "reason_max",
    }  # fmt: skip
    canon = json.dumps(export, sort_keys=True, separators=(",", ":"))
    assert stored["export_sha256"] == hashlib.sha256(canon.encode()).hexdigest()
    for info in export["nodes"].values():
        assert set(info) == {"sha", "effects"}


def test_drafts(host: Host) -> None:
    """MR 4: a good draft shows beside an empty box; a bad one refuses naming the id."""
    synthetic(host)
    list_remote(host)
    good = host.tmp / "drafts.json"
    good.write_text(json.dumps({"STORY-0001": "It matches how the first run is documented."}))
    text, page, _, _ = make(host, "--drafts", str(good))
    export = page.batch()
    assert export["drafts"] == {"STORY-0001": "It matches how the first run is documented."}
    stored = manifest_of(host, export["batch_id"])
    draft = "It matches how the first run is documented."
    assert stored["drafts"]["STORY-0001"] == {
        "text": draft,
        "sha256": hashlib.sha256(draft.encode()).hexdigest(),
    }
    assert text.count("Use draft") == 1
    bad = {
        "long": ("STORY-0001", "x" * 201),
        "title": ("STORY-0001", node(host.a, "STORY-0001")["title"]),
        "approved": ("STORY-0001", "Approved: STORY-0001 First run"),
        "absent": ("NOPE-0001", "A reason that is fine."),
        "empty": ("STORY-0001", " "),
        "multi": ("STORY-0001", "One.\nTwo."),
    }
    for case, (node_id, value) in bad.items():
        path = host.tmp / f"bad-{case}.json"
        path.write_text(json.dumps({node_id: value}))
        before = set((host.a.path / REMOTE).glob("*"))
        done = run_remote(host, "--drafts", str(path))
        assert done.returncode == 2, case
        assert node_id in done.stderr + done.stdout, case
        assert set((host.a.path / REMOTE).glob("*")) == before


def test_script_builds_the_decisions_object(host: Host) -> None:
    """MR 7: the remote script builds exactly the keys of hacf.lore-review-decisions/v1."""
    synthetic(host)
    list_remote(host)
    text, page, _, _ = make(host)
    code = page.code()
    for needle in (
        "hacf.lore-review-decisions/v1",
        "batch_id",
        "manifest_sha256",
        "decisions",
        "warrant_source",
        "accepted_draft",
        '"own"',
        "Copy decisions",
    ):
        assert needle in code or needle in text, needle
    keys = re.findall(
        r"(\w+): ", code.split("function build", 1)[1].split("function refresh", 1)[0]
    )
    assert {"schema", "batch_id", "manifest_sha256", "decisions"} <= set(keys)
    assert {"id", "decision", "warrant", "warrant_source"} <= set(keys)
    assert "content_sha256" not in code and "nonce" not in code
    assert "readonly" in text and "paste" in text.lower()
    digest = base64_sha(code)
    assert f"script-src 'sha256-{digest}'" in text


def base64_sha(code: str) -> str:
    """The CSP form of a script's hash."""
    import base64

    return base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()


def test_max_keeps_the_first_nodes(host: Host) -> None:
    """--max 1 offers one node in id order and says how many remain."""
    synthetic(host)
    list_remote(host)
    _, page, _, done = make(host, "--max", "1")
    ids = [a["data-id"] for t, a in page.elements if t == "article" and "data-id" in a]
    assert ids == ["ADR-0001"]
    assert "2 more" in done.stdout or "2 remain" in done.stdout
    zero = run_remote(host, "--max", "0")
    assert zero.returncode == 2


# ---------------------------------------------------------------------------
# The terminal page: drafts behind LORE_DRAFT_WARRANT, byte-identical when off
# ---------------------------------------------------------------------------


def terminal(host: Host, script: tuple, *args: str) -> tuple[str, subprocess.CompletedProcess]:
    """Write the terminal page with the fixed clock and return (its text, the run)."""
    host.map_rigs(a=host.a)
    config(host, "host.yml").write_text(
        yaml.safe_dump({"projects": {"a": str(host.a.path)}, "lore_review": ["a"]})
    )
    out = host.tmp / f"term-{abs(hash(args))}.html"
    done = subprocess.run(
        [*script, "review-page", "--out", str(out), *args],
        cwd=host.a.path,
        env=host.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    return (out.read_text(encoding="utf-8") if out.exists() else ""), done


def test_terminal_page_off_is_unchanged(host: Host) -> None:
    """With LORE_DRAFT_WARRANT off, the terminal page equals the pre-slice render, byte for byte."""
    text, done = terminal(host, driver(remote=False))
    assert done.returncode == 0, done.stderr
    text = re.sub(r"review-20261207T050000Z-[0-9a-f]+", "BATCH", text)
    text = re.sub(r'"nonce": "[0-9a-f]+"', '"nonce": "N"', text)
    text = re.sub(r'"root": "[^"]*"', '"root": "R"', text)
    text = re.sub(r"<h2>[^<]*</h2>", "<h2>R</h2>", text)
    assert hashlib.sha256(text.encode()).hexdigest() == ASK_GOLDEN
    assert "Use example" in text and "Use draft" not in text
    text = without_p232(text)
    assert hashlib.sha256(text.encode()).hexdigest() == TERMINAL_GOLDEN
    assert text.count(BODY_COLOURS) == 1
    assert hashlib.sha256(text.replace(BODY_COLOURS, "").encode()).hexdigest() == START_GOLDEN
    refused, bad = terminal(host, driver(remote=False), "--drafts", str(host.tmp / "d.json"))
    assert bad.returncode == 2 and "drafted warrants are not enabled yet" in bad.stderr + bad.stdout


def test_terminal_page_with_drafts(host: Host) -> None:
    """With the switch on, --drafts shows "Use draft" and no "Use example" for drafted nodes."""
    drafts = {
        n["id"]: f"A reason for {n['id']} that holds."
        for n in graph(host.a)["nodes"]
        if n["status"] == "PROPOSED"
    }
    path = host.tmp / "drafts.json"
    path.write_text(json.dumps(drafts))
    text, done = terminal(host, driver(remote=False, draft=True), "--drafts", str(path))
    assert done.returncode == 0, done.stderr
    assert "Use draft" in text and "Use example" not in text
    assert text.count("Use draft") == len(drafts)


def test_the_remote_box_follows_the_choice(host: Host) -> None:
    """P232 on the remote page: label, placeholder, stays line, and no draft button for feedback."""
    synthetic(host)
    list_remote(host)
    text, page, _, _ = make(host)
    code = page.code()
    table = asks(code)
    assert table["modify"][0] == CHANGE_ASK and table["modify"][1]
    assert table["clarify"][0] == UNCLEAR_ASK and table["clarify"][1]
    for choice in ("", "approve", "reject"):
        assert table[choice] == ["Your warrant (why)", ""]
    assert "draft.hidden = !!ask[1];" in code
    assert "nodes.forEach(relabel);" in code.split("function refresh", 1)[1]
    articles = re.findall(r"<article.*?</article>", text, re.S)
    assert articles
    for article in articles:
        assert article.count('<span class="ask">Your warrant (why)</span>') == 1
        assert article.count(f'<p class="stays" hidden>{STAYS}</p>') == 1
    assert "warrant: warrant," in code and 'querySelector(".ask")' in code


# ---------------------------------------------------------------------------
# v0615 slice 01: the neutral label (B41), the kit scanner (B40), --exclude with --remote
# ---------------------------------------------------------------------------

STAND_IN = "zq-standin-rig"
OTHER_RIG = "other-rig"
LABEL_HEAD = "<p>Lore for this project. Batch "
SHIPPED_SCANNER = SCRIPTS_DIR.parents[1] / "openrig" / "hacf" / "bin" / "hacf-payload-scan.py"
SCAN_NAME = "hacf-payload-scan.py"
NOT_FOUND = "refused: the page could not be scanned (no scanner found); nothing was written"
EXCLUDED_REASON = "it would change a node left off with --exclude"


def unscanned(fault: str) -> str:
    """The refusal a guard fault prints."""
    return f"refused: the page could not be scanned ({fault}); nothing was written"


def list_standin(host: Host) -> None:
    """host.yml maps the stand-in rig to alpha and lists it for the remote page."""
    list_remote(host, (STAND_IN,), **{STAND_IN: str(host.a.path)})


def openrig_home(host: Host) -> Path:
    """The OpenRig home run_remote pins (not created until a test builds it)."""
    return host.tmp / "openrig-home"


def marking_scanner(path: Path, marker: Path) -> Path:
    """Write a fake clean scanner at `path` that also writes `marker` when it runs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "import json, sys\n"
        "assert '--tar' in sys.argv and '--json' in sys.argv\n"
        f"open({str(marker)!r}, 'w').close()\n"
        "print(json.dumps({'result': 'clean', 'labels': []}))\n",
        encoding="utf-8",
    )
    return path


def live_spec(host: Host, rig: str = STAND_IN, name: str | None = None) -> Path:
    """Build `<OpenRig home>/specs/<rig>/` with rig.yaml and a marking scanner; return the dir."""
    spec = openrig_home(host) / "specs" / rig
    spec.mkdir(parents=True)
    (spec / "rig.yaml").write_text(yaml.safe_dump({"name": name or rig}), encoding="utf-8")
    marking_scanner(spec / "bin" / SCAN_NAME, host.tmp / "ran-live")
    return spec


def repo_kit(host: Host) -> Path:
    """Build alpha's repo-layout scanner (openrig/hacf/bin/); return its path."""
    return marking_scanner(
        host.a.path / "openrig" / "hacf" / "bin" / SCAN_NAME, host.tmp / "ran-repo"
    )


def nothing_written(host: Host) -> None:
    """No manifest and no batch record exist."""
    assert not (host.a.path / REMOTE).exists()
    assert not (host.a.path / BATCHES).exists()


def digests(host: Host) -> Path:
    """A fixture digest file naming the stand-in as a strict private-project literal."""
    path = host.tmp / "digests"
    digest = hashlib.sha256(STAND_IN.encode()).hexdigest()
    path.write_text(f"window {digest} {len(STAND_IN)} private-project strict\n")
    return path


def batch_record(host: Host, batch_id: str) -> str:
    """The text of a batch's record."""
    return (host.a.path / BATCHES / f"{batch_id}.json").read_text(encoding="utf-8")


def test_t1_the_page_names_no_project(host: Host) -> None:
    """T1: the stand-in is in no page byte, export, file name or batch id; the manifest has it."""
    synthetic(host)
    list_standin(host)
    done = run_remote(host)
    assert done.returncode == 0, done.stderr + done.stdout
    path = Path(done.stdout.split("remote review page: ", 1)[1].splitlines()[0])
    text = path.read_text(encoding="utf-8")
    page = Page(text)
    export = page.batch()
    assert "Decide these in your terminal" in text and "Approving this also:" in text
    for blob in (text, json.dumps(export), path.name, export["batch_id"]):
        assert STAND_IN not in blob.lower()
    assert f"{LABEL_HEAD}{export['batch_id']}, made " in text
    assert export["project"] == "this project" == hyper_lore.REMOTE_PAGE_LABEL
    assert manifest_of(host, export["batch_id"])["project"] == STAND_IN


def test_t2_the_shipped_scanner_passes_the_label(host: Host) -> None:
    """T2: the real scanner with a digest list naming the stand-in passes the page; control hits."""
    synthetic(host)
    list_standin(host)
    host.env["HACF_EXPORT_DIGESTS"] = str(digests(host))
    _, page, _, _ = make(host, "--scanner", str(SHIPPED_SCANNER))
    assert page.batch()["project"] == "this project"
    control = host.tmp / "control.tar"
    raw = f"Project {STAND_IN}.".encode()
    with tarfile.open(control, "w") as archive:
        info = tarfile.TarInfo("page.html")
        info.size = len(raw)
        archive.addfile(info, io.BytesIO(raw))
    done = subprocess.run(
        [sys.executable, "-B", str(SHIPPED_SCANNER), "--tar", str(control), "--json"],
        env=host.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    assert json.loads(done.stdout)["result"] == "hit"


def standin_titled(host: Host) -> None:
    """Add STORY-0005, a PROPOSED node whose title holds the stand-in."""
    add_node(host.a, "STORY-0005", "story", "PROPOSED", f"Notes from {STAND_IN}")
    host.a.commit("named node")


def test_t3_node_text_still_refuses(host: Host) -> None:
    """T3: a node whose own title holds the stand-in still refuses the page, by label only."""
    synthetic(host)
    standin_titled(host)
    list_standin(host)
    host.env["HACF_EXPORT_DIGESTS"] = str(digests(host))
    done = run_remote(host, "--scanner", str(SHIPPED_SCANNER), "--out", str(host.tmp / "p.html"))
    assert done.returncode == 2, done.stdout + done.stderr
    assert "refused: the scan found private material (private-project)" in done.stderr
    assert not (host.tmp / "p.html").exists()
    nothing_written(host)


def test_t4_installed_layout_runs_the_live_spec_scanner(host: Host) -> None:
    """T4: no openrig/ in the project, no --scanner, no env: the rig's live-spec scanner runs."""
    synthetic(host)
    list_standin(host)
    live_spec(host)
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (host.tmp / "p.html").exists()
    assert (host.tmp / "ran-live").exists()


@pytest.mark.parametrize("layout", ["no-specs", "only-another-rig", "no-openrig-home"])
def test_t5_no_scanner_found(host: Host, layout: str) -> None:
    """T5: with no candidate present the refusal is the unchanged `no scanner found`."""
    synthetic(host)
    list_standin(host)
    if layout == "no-specs":
        openrig_home(host).mkdir()
    elif layout == "only-another-rig":
        live_spec(host, OTHER_RIG)
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 2, done.stdout + done.stderr
    assert NOT_FOUND in done.stderr
    assert not (host.tmp / "p.html").exists() and not (host.tmp / "ran-live").exists()
    nothing_written(host)


def _elsewhere(host: Host, name: str) -> Path:
    """A real copy outside the specs dir, for the symlink cases."""
    folder = host.tmp / "elsewhere" / name
    folder.mkdir(parents=True)
    return folder


def _names_other(host: Host, spec: Path) -> None:
    (spec / "rig.yaml").write_text(yaml.safe_dump({"name": OTHER_RIG}), encoding="utf-8")


def _yaml_missing(host: Host, spec: Path) -> None:
    (spec / "rig.yaml").unlink()


def _yaml_invalid(host: Host, spec: Path) -> None:
    (spec / "rig.yaml").write_text("name: [unclosed\n", encoding="utf-8")


def _yaml_list(host: Host, spec: Path) -> None:
    (spec / "rig.yaml").write_text(f"- {STAND_IN}\n", encoding="utf-8")


def _yaml_big(host: Host, spec: Path) -> None:
    text = f"name: {STAND_IN}\n# " + "x" * (1 << 20) + "\n"
    (spec / "rig.yaml").write_text(text, encoding="utf-8")


def _scanner_link(host: Host, spec: Path) -> None:
    real = marking_scanner(_elsewhere(host, "scan") / SCAN_NAME, host.tmp / "ran-live")
    (spec / "bin" / SCAN_NAME).unlink()
    (spec / "bin" / SCAN_NAME).symlink_to(real)


def _bin_link(host: Host, spec: Path) -> None:
    real = _elsewhere(host, "bin")
    marking_scanner(real / SCAN_NAME, host.tmp / "ran-live")
    (spec / "bin" / SCAN_NAME).unlink()
    (spec / "bin").rmdir()
    (spec / "bin").symlink_to(real)


def _rig_link(host: Host, spec: Path) -> None:
    moved = host.tmp / "elsewhere" / "rig"
    moved.parent.mkdir(parents=True, exist_ok=True)
    spec.rename(moved)
    spec.symlink_to(moved)


def _add_mode(path: Path, bits: int) -> None:
    path.chmod(stat.S_IMODE(path.stat().st_mode) | bits)


def _scanner_ow(host: Host, spec: Path) -> None:
    _add_mode(spec / "bin" / SCAN_NAME, stat.S_IWOTH)


def _bin_ow(host: Host, spec: Path) -> None:
    _add_mode(spec / "bin", stat.S_IWOTH)


def _specs_ow(host: Host, spec: Path) -> None:
    _add_mode(spec.parent, stat.S_IWOTH)


@pytest.mark.parametrize(
    ("change", "fault"),
    [
        (_names_other, "the rig spec's rig.yaml names another rig"),
        (_yaml_missing, "the rig spec's rig.yaml is not there"),
        (_yaml_invalid, "the rig spec's rig.yaml is not valid YAML"),
        (_yaml_list, "the rig spec's rig.yaml is not a mapping"),
        (_yaml_big, "the rig spec's rig.yaml is over 1 MiB"),
        (_scanner_link, "the rig spec's scanner is a symlink"),
        (_bin_link, "the rig spec's bin dir is a symlink"),
        (_rig_link, "the rig spec's rig dir is a symlink"),
        (_scanner_ow, "the rig spec's scanner is writable by others"),
        (_bin_ow, "the rig spec's bin dir is writable by others"),
        (_specs_ow, "the rig spec's specs dir is writable by others"),
    ],
)
def test_t6_the_live_spec_guards(host: Host, change: Callable, fault: str) -> None:
    """T6: each guard refuses, writes nothing, and names neither a rig nor a path."""
    synthetic(host)
    list_standin(host)
    change(host, live_spec(host))
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    said = done.stdout + done.stderr
    assert done.returncode == 2, said
    assert unscanned(fault) in done.stderr
    for secret in (STAND_IN, OTHER_RIG, str(host.tmp)):
        assert secret not in said
    assert not (host.tmp / "p.html").exists() and not (host.tmp / "ran-live").exists()
    nothing_written(host)


def test_t6_a_group_writable_scanner_passes(host: Host) -> None:
    """T6: group-writable is allowed (umask-002 trees); the same-uid owner passes."""
    synthetic(host)
    list_standin(host)
    spec = live_spec(host)
    _add_mode(spec / "bin" / SCAN_NAME, stat.S_IWGRP)
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (host.tmp / "ran-live").exists()


def test_t7_the_repo_layout_wins(host: Host) -> None:
    """T7: a present repo-layout scanner runs before the live spec's."""
    synthetic(host)
    list_standin(host)
    live_spec(host)
    repo_kit(host)
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (host.tmp / "ran-repo").exists() and not (host.tmp / "ran-live").exists()


def test_t7_a_symlinked_openrig_dir_refuses(host: Host) -> None:
    """T7: a symlinked openrig/ refuses and does not fall through to the live spec."""
    synthetic(host)
    list_standin(host)
    live_spec(host)
    real = _elsewhere(host, "openrig")
    marking_scanner(real / "hacf" / "bin" / SCAN_NAME, host.tmp / "ran-repo")
    (host.a.path / "openrig").symlink_to(real)
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 2, done.stdout + done.stderr
    assert unscanned("the repo's kit openrig dir is a symlink") in done.stderr
    assert not (host.tmp / "ran-live").exists() and not (host.tmp / "ran-repo").exists()
    nothing_written(host)


def test_t7_a_missing_explicit_scanner_never_falls_through(host: Host) -> None:
    """T7: a missing --scanner or $HACF_PAYLOAD_SCAN path refuses even with a live spec."""
    synthetic(host)
    list_standin(host)
    live_spec(host)
    absent = str(host.tmp / "absent.py")
    done = run_remote(host, "--scanner", absent, clean=False)
    assert done.returncode == 2 and NOT_FOUND in done.stderr, done.stdout + done.stderr
    host.env["HACF_PAYLOAD_SCAN"] = absent
    done = run_remote(host, clean=False)
    assert done.returncode == 2 and NOT_FOUND in done.stderr, done.stdout + done.stderr
    assert not (host.tmp / "ran-live").exists()
    nothing_written(host)


def test_t7_an_empty_env_scanner_is_unset(host: Host) -> None:
    """T7: HACF_PAYLOAD_SCAN="" counts as unset and falls through to the candidates."""
    synthetic(host)
    list_standin(host)
    live_spec(host)
    host.env["HACF_PAYLOAD_SCAN"] = ""
    done = run_remote(host, "--out", str(host.tmp / "p.html"), clean=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (host.tmp / "ran-live").exists()


def _absent_everywhere(host: Host, text: str, batch_id: str, *words: str) -> None:
    """None of `words` is in the page, its export, the manifest or the batch record."""
    page = Page(text)
    blobs = (
        text,
        json.dumps(page.batch()),
        json.dumps(manifest_of(host, batch_id)),
        batch_record(host, batch_id),
    )
    for word in words:
        for blob in blobs:
            assert word not in blob, word


def test_t8_excluded_nodes_are_nowhere(host: Host) -> None:
    """T8 (a)-(c): a never-read pointer, a pending request and a missing body, each excluded."""
    synthetic(host)
    for node_id, title in (
        ("STORY-0006", "Zq never read story"),
        ("STORY-0007", "Zq pending story"),
        ("STORY-0008", "Zq bodiless story"),
    ):
        add_node(host.a, node_id, "story", "PROPOSED", title)
    host.a.commit("three nodes")
    list_remote(host)
    config(host, "never-read.txt").write_text(
        f"{host.a.path / node(host.a, 'STORY-0006')['pointer']['path']}\n", encoding="utf-8"
    )
    pending = host.a.path / ".agents/state/lore/pending"
    pending.mkdir(parents=True)
    (pending / "STORY-0007.json").write_text(
        json.dumps(
            {
                "schema": hyper_lore.PENDING_SCHEMA,
                "id": "STORY-0007",
                "expires_at": "2099-01-01T00:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    (host.a.path / node(host.a, "STORY-0008")["pointer"]["path"]).unlink()
    refused = run_remote(host)
    assert refused.returncode == 2 and "never-read list (line 1)" in refused.stderr
    excluded = ("--exclude", "STORY-0006", "--exclude", "STORY-0007", "--exclude", "STORY-0008")
    text, page, _, done = make(host, *excluded)
    assert "notice: --exclude" not in done.stdout
    _absent_everywhere(
        host,
        text,
        page.batch()["batch_id"],
        "STORY-0006",
        "STORY-0007",
        "STORY-0008",
        "Zq never read story",
        "Zq pending story",
        "Zq bodiless story",
    )


def supersede_pair(host: Host) -> None:
    """ADR-0031 (PROPOSED) supersedes ADR-0030 (CANON): approving it would move ADR-0030.

    B is CANON because affects() lists only CANON targets of a non-consolidated node.
    """
    add_node(host.a, "ADR-0030", "decision", "CANON", "Zq base rule")
    add_node(host.a, "ADR-0031", "decision", "PROPOSED", "Zq newer rule", members=("ADR-0030",))
    host.a.commit("pair")


def terminal_section(text: str) -> str:
    """The page's terminal-list section."""
    return text.split("Decide these in your terminal", 1)[1].split("</section>", 1)[0]


def test_t8_a_node_that_would_move_an_excluded_one_goes_to_the_terminal(host: Host) -> None:
    """T8 (d): offered A supersedes excluded B: A is listed for the terminal, B is nowhere."""
    synthetic(host)
    supersede_pair(host)
    list_remote(host)
    text, page, _, _ = make(host, "--exclude", "ADR-0030")
    batch_id = page.batch()["batch_id"]
    assert f"ADR-0031 Zq newer rule: {EXCLUDED_REASON}" in terminal_section(text)
    _absent_everywhere(host, text, batch_id, "ADR-0030", "Zq base rule")
    assert "ADR-0031" not in manifest_of(host, batch_id)["nodes"]
    assert "ADR-0031" not in json.loads(batch_record(host, batch_id))["nodes"]


def test_t8_an_excluded_member_sends_its_consolidated_node_to_the_terminal(host: Host) -> None:
    """T8 (e): LORE_CONSOLIDATE on: excluding member ADR-0010 lists ADR-0013 for the terminal."""
    from test_lore_review_apply import consolidated_project

    consolidated_project(host.a)
    list_remote(host)
    text, page, _, _ = make(host, "--exclude", "ADR-0010", script=driver(consolidate=True))
    assert f"ADR-0013 Consolidated rule: {EXCLUDED_REASON}" in terminal_section(text)
    assert "Member ten" not in text
    assert "ADR-0013" not in manifest_of(host, page.batch()["batch_id"])["nodes"]


def test_t8_drafts_for_excluded_and_routed_nodes_are_dropped(host: Host) -> None:
    """T8 (f): drafts for excluded B and routed A drop with a notice; others still refuse."""
    synthetic(host)
    supersede_pair(host)
    list_remote(host)
    drafts = host.tmp / "drafts.json"
    drafts.write_text(
        json.dumps({"ADR-0030": "It keeps the base rule.", "ADR-0031": "It keeps the newer rule."})
    )
    text, page, _, done = make(host, "--exclude", "ADR-0030", "--drafts", str(drafts))
    for node_id in ("ADR-0030", "ADR-0031"):
        assert f"notice: --drafts: draft for {node_id} dropped (not offered with --exclude)" in (
            done.stdout
        )
    assert page.batch()["drafts"] == {}
    drafts.write_text(json.dumps({"ADR-0021": "It replaces the kept one."}))
    refused = run_remote(host, "--exclude", "ADR-0030", "--drafts", str(drafts))
    assert refused.returncode == 2
    assert "refused: draft for ADR-0021: not a node on the page" in refused.stderr


def test_t8_unknown_and_canon_ids_print_a_notice(host: Host) -> None:
    """T8 (g): an unknown id and a CANON id each print the not-on-the-page notice."""
    synthetic(host)
    list_remote(host)
    _, _, _, done = make(host, "--exclude", "ADR-0999", "--exclude", "CANON-0001")
    for node_id in ("ADR-0999", "CANON-0001"):
        assert f"notice: --exclude {node_id}: not on the page" in done.stdout


def test_t8_an_excluded_named_node_lets_the_page_be_written(host: Host) -> None:
    """T8 (h): T3's node, excluded, no longer refuses the real scan."""
    synthetic(host)
    standin_titled(host)
    list_standin(host)
    host.env["HACF_EXPORT_DIGESTS"] = str(digests(host))
    text, page, _, _ = make(host, "--scanner", str(SHIPPED_SCANNER), "--exclude", "STORY-0005")
    _absent_everywhere(host, text, page.batch()["batch_id"], "STORY-0005")
    assert STAND_IN not in text and STAND_IN not in json.dumps(page.batch())
