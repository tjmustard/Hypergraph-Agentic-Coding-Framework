"""`warrant_source` in apply-review, and the read-only `review-check` (v069-kit-ops C-10).

Synthetic projects live under `tmp_path`, with an isolated HOME, XDG_* and a fake `rig`. Nothing
here reads or writes this repository's lore, and no export here came from a person.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import hyper_lore
import pytest
import yaml
from test_lore_review_apply import (
    BATCH_ID,
    BATCHES,
    GRAPH,
    OFF_SCRIPT,
    PENDING,
    SCRIPT,
    Host,
    apply,
    body_sha,
    cli,
    graph,
    make_export,
    manifest,
    node,
    record,
    run_tty,
    save,
    stamp,
)

EXAMPLE = "Approved: CANON-0003 Gamma waits"
MISMATCH = "the example warrant does not match"
TYPED_EXAMPLE = "marked typed but it is the example"


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    """Return the two-project host, without outer git or engine variables."""
    for key in list(os.environ):
        if key.startswith("GIT_") or key in ("HACF_OUTBOX", "HACF_AUTONOMOUS"):
            monkeypatch.delenv(key)
    made = Host(tmp_path)
    made.env["HOME"] = str(tmp_path / "home")
    for repo in (made.a, made.b):
        (repo.path / ".gitignore").write_text(".agents/state/\n", encoding="utf-8")
    return made


def decide(export: dict, node_id: str, **values: str) -> dict:
    """Change one decision of the first project."""
    (item,) = [d for d in export["projects"][0]["decisions"] if d["id"] == node_id]
    item.update(values)
    return export


def pair(host: Host) -> dict:
    """CANON-0003 approve plus STORY-0001 reject in alpha."""
    return make_export([(host.a, {"CANON-0003": "approve", "STORY-0001": "reject"})])


# ---------------------------------------------------------------------------
# warrant_source in apply-review (MR 2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "decision", "warrant"),
    [
        ("example", "approve", EXAMPLE),
        ("typed", "approve", "Approved: CANON-0003 Gamma waits, after the last run."),
        ("typed", "reject", "Not needed."),
        ("none", "keep", ""),
    ],
)
def test_each_warrant_source_is_accepted_and_stored(
    host: Host, source: str, decision: str, warrant: str
) -> None:
    """example, typed and none pass the schema; an applied node's history keeps the value."""
    export = decide(pair(host), "CANON-0003", decision=decision, warrant=warrant)
    decide(export, "CANON-0003", warrant_source=source)
    count = 1 if decision == "keep" else 2
    code, shown = apply(host, export, count)
    assert code == 0, shown
    assert node(host.a, "STORY-0001")["history"][-1]["review"]["warrant_source"] == "typed"
    if decision == "keep":
        assert f"kept {host.a.path}:CANON-0003 (nothing is written)" in shown
    else:
        assert node(host.a, "CANON-0003")["history"][-1]["review"]["warrant_source"] == source
    assert cli(host, host.a, "validate").returncode == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.pop("warrant_source"), "make a new page"),
        (lambda d: d.update(warrant_source="picked"), "warrant_source must be one of"),
        (lambda d: d.update(warrant_source=None), "warrant_source must be one of"),
        (lambda d: d.update(warrant_source=["typed"]), "warrant_source must be one of"),
    ],
    ids=["missing", "unknown", "null", "list"],
)
def test_a_missing_or_unknown_warrant_source_exits_2(host: Host, change, message: str) -> None:
    """A usage error; an older page's export says to make a new page. Nothing is written."""
    export = pair(host)
    change(export["projects"][0]["decisions"][0])
    before = (host.a.path / GRAPH).read_bytes()
    code, shown = run_tty(host, save(host, export))
    assert code == 2, shown
    assert "apply-review: the export " in shown and message in shown
    assert (host.a.path / GRAPH).read_bytes() == before


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({"decision": "reject", "warrant": EXAMPLE, "warrant_source": "example"}, MISMATCH),
        ({"decision": "keep", "warrant": EXAMPLE, "warrant_source": "example"}, MISMATCH),
        ({"warrant": f"{EXAMPLE}!", "warrant_source": "example"}, MISMATCH),
        ({"warrant": "Approved: CANON-0003 Old title", "warrant_source": "example"}, MISMATCH),
        ({"warrant": EXAMPLE, "warrant_source": "typed"}, TYPED_EXAMPLE),
        ({"warrant": f"  {EXAMPLE}\n", "warrant_source": "typed"}, TYPED_EXAMPLE),
    ],
    ids=["not-approve", "keep", "altered", "old-title", "typed-exact", "typed-padded"],
)
def test_a_warrant_source_that_does_not_match_is_skipped(
    host: Host, values: dict, reason: str
) -> None:
    """The node is skipped with the reason; the other node still applies."""
    export = decide(pair(host), "CANON-0003", **values)
    before = node(host.a, "CANON-0003")
    code, shown = apply(host, export, 1)
    assert code == 0, shown
    assert f"skipped {host.a.path}:CANON-0003: {reason}\n" in shown
    assert node(host.a, "CANON-0003") == before
    assert node(host.a, "STORY-0001")["status"] == "REJECTED"


@pytest.mark.parametrize("value", ["picked", "", None])
def test_validate_refuses_a_history_record_with_a_bad_warrant_source(
    host: Host, value: str | None
) -> None:
    """The stored value is one of the three."""
    assert apply(host, pair(host), 2)[0] == 0
    data = graph(host.a)
    entry = next(n for n in data["nodes"] if n["id"] == "STORY-0001")["history"][-1]
    if value is None:
        del entry["review"]["warrant_source"]
    else:
        entry["review"]["warrant_source"] = value
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    done = cli(host, host.a, "validate")
    assert done.returncode == 1, done.stdout
    assert "review" in done.stdout + done.stderr


# ---------------------------------------------------------------------------
# review-check (MR 3)
# ---------------------------------------------------------------------------


def check(
    host: Host,
    export: dict | Path,
    cwd: Path | None = None,
    env: dict | None = None,
    script: tuple[str, ...] = (sys.executable, str(SCRIPT)),
) -> subprocess.CompletedProcess:
    """Run the shipped script's (or `script`'s) review-check, with no terminal."""
    path = export if isinstance(export, Path) else save(host, export)
    return subprocess.run(
        [script[0], "-B", *script[1:], "review-check", str(path)],
        cwd=cwd or host.elsewhere,
        env={**host.env, **(env or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def run_line(path: Path) -> str:
    """The one line the check prints."""
    command = "python3 .agents/scripts/hyper_lore.py apply-review"
    return f"run in your own terminal: {command} {shlex.quote(str(path))}"


def refused(done: subprocess.CompletedProcess, *needles: str) -> None:
    """Exit 1, every needle, and no line to run."""
    assert done.returncode == 1, done.stdout + done.stderr
    for needle in needles:
        assert needle in done.stdout, (needle, done.stdout)
    assert "run in your own terminal" not in done.stdout


def snapshot(root: Path) -> dict:
    """Every path under root with its bytes (or link target) and mtime."""
    seen = {}
    for folder, dirs, files in os.walk(root):
        for name in [*dirs, *files, "."]:
            path = Path(folder) / name
            info = path.lstat()
            data = path.read_bytes() if path.is_file() and not path.is_symlink() else None
            seen[str(path)] = (info.st_mode, info.st_mtime_ns, data)
    return seen


def test_review_check_reports_in_order_and_prints_the_line(host: Host) -> None:
    """Export, projects, decisions, count, the line, then the switch-off note."""
    export = make_export(
        [
            (host.a, {"ADR-0001": "approve", "STORY-0001": "keep"}),
            (host.b, {"CANON-0003": "modify"}),
        ]
    )
    long = "Because\n" + "x" * 200
    export["projects"][1]["decisions"][0]["warrant"] = long
    path = host.tmp / "an export.json"
    path.write_text(json.dumps(export), encoding="utf-8")
    done = check(host, path, script=OFF_SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    shown = ("Because " + "x" * 200)[:80]
    assert done.stdout.splitlines() == [
        f"export: {path}",
        f"sha256: {manifest(export)}",
        f"manifest prefix: {manifest(export)[:8]}",
        f"project {host.a.path}: nonce valid",
        "  would apply ADR-0001 approve [supersedes: CANON-0001, CANON-0002] "
        "warrant (typed): Because ADR-0001 is right.",
        "  would keep STORY-0001",
        f"project {host.b.path}: nonce valid",
        f"  would apply CANON-0003 modify warrant (typed): {shown}",
        "would apply 2 decisions in 2 projects",
        run_line(path),
        f"note: apply-review refuses for now: {hyper_lore.GATE_OFF}",
    ]


@pytest.mark.parametrize("variable", ["HACF_AUTONOMOUS", "HACF_OUTBOX"])
def test_review_check_runs_in_an_engine_run(host: Host, variable: str) -> None:
    """It writes nothing, so neither variable refuses it; no outbox entry appears."""
    value = "1" if variable == "HACF_AUTONOMOUS" else str(host.tmp / "outbox")
    done = check(host, pair(host), env={variable: value})
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (host.tmp / "outbox").exists()


def edit_record(host: Host, **values: object) -> None:
    """Change alpha's batch record."""
    stored = record(host.a)
    stored.update(values)
    (host.a.path / BATCHES / f"{BATCH_ID}.json").write_text(json.dumps(stored), encoding="utf-8")


def test_review_check_names_a_used_batch(host: Host) -> None:
    """The status reads used at <t>."""
    export = pair(host)
    edit_record(host, used_at="2026-12-02T10:00:00+00:00")
    refused(check(host, export), f"project {host.a.path}: used at 2026-12-02T10:00:00+00:00")


def test_review_check_names_an_expired_batch(host: Host) -> None:
    """The status reads expired at <t>."""
    export = make_export([(host.a, {"CANON-0003": "approve"})], expires=-timedelta(seconds=5))
    refused(check(host, export), f"expired at {export['expires_at']}")


@pytest.mark.parametrize("key", ["nonce", "created_at", "expires_at"])
def test_review_check_names_the_key_that_differs(host: Host, key: str) -> None:
    """The status names the differing key."""
    export = pair(host)
    export[key] = "f" * 32 if key == "nonce" else stamp(timedelta(hours=48))
    refused(check(host, export), f"differs from the batch record ({key})")


def test_review_check_names_a_missing_record(host: Host) -> None:
    """One project without a record refuses the whole batch."""
    export = make_export([(host.a, {"CANON-0003": "approve"}), (host.b, {"CANON-0003": "approve"})])
    (host.b.path / BATCHES / f"{BATCH_ID}.json").unlink()
    done = check(host, export)
    refused(done, f"project {host.a.path}: nonce valid", f"project {host.b.path}: no batch record")
    assert "apply-review would refuse the whole batch" in done.stdout


def test_review_check_names_a_root_that_is_not_a_work_tree_top(host: Host) -> None:
    """The root cannot be read, so every decision skips."""
    export = pair(host)
    export["projects"][0]["root"] = str(host.elsewhere)
    refused(
        check(host, export),
        f"project {host.elsewhere}: not a git work-tree top here",
        "would skip CANON-0003: not a git work-tree top here",
    )


def test_review_check_names_a_missing_git_identity(host: Host) -> None:
    """apply-review's own refusal is a batch refusal here too."""
    export = pair(host)
    host.a.git("config", "--unset", "user.email")
    host.env["GIT_CONFIG_GLOBAL"] = os.devnull
    host.env["GIT_CONFIG_SYSTEM"] = os.devnull
    refused(check(host, export), "git config user.email is not set")


def test_review_check_skips_a_changed_body(host: Host) -> None:
    """The body differs from the export."""
    export = pair(host)
    body = host.a.path / "lore/proposed/CANON-0003.md"
    body.write_text(body.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    done = check(host, export)
    assert done.returncode == 0, done.stdout
    assert "  would skip CANON-0003: changed since the export\n" in done.stdout
    assert "would apply 1 decisions in 1 projects" in done.stdout


def test_review_check_skips_a_sha_the_page_did_not_show(host: Host) -> None:
    """The batch record holds another sha."""
    export = pair(host)
    stored = record(host.a)["nodes"]
    stored["CANON-0003"] = "0" * 64
    edit_record(host, nodes=stored)
    done = check(host, export)
    assert "would skip CANON-0003: changed since the review page was made\n" in done.stdout


def test_review_check_skips_a_node_that_is_not_proposed(host: Host) -> None:
    """A stale CANON node the page listed; nothing left means exit 1 and no line."""
    export = make_export([(host.a, {"CANON-0001": "approve"})])
    refused(
        check(host, export),
        "would skip CANON-0001: not PROPOSED",
        "would apply 0 decisions in 0 projects",
    )


def test_review_check_skips_a_supersede_pair(host: Host) -> None:
    """Both ends."""
    data = graph(host.a)
    next(n for n in data["nodes"] if n["id"] == "STORY-0001")["supersedes"] = ["CANON-0003"]
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    export = make_export([(host.a, {"STORY-0001": "approve", "CANON-0003": "approve"})])
    refused(
        check(host, export),
        "would skip STORY-0001: supersede pair inside this batch",
        "would skip CANON-0003: supersede pair inside this batch",
    )


def test_review_check_skips_a_pending_request_and_keeps_it(host: Host) -> None:
    """A pending single-node request."""
    export = pair(host)
    pending = host.a.path / PENDING / "CANON-0003.json"
    pending.parent.mkdir(parents=True)
    pending.write_text(
        json.dumps(
            {
                "schema": "hacf.lore-pending/v1",
                "id": "CANON-0003",
                "title": "Gamma waits",
                "content_sha256": body_sha(host.a, "CANON-0003"),
                "nonce": "a" * 32,
                "created_at": stamp(),
                "expires_at": stamp(timedelta(minutes=30)),
                "affects": {"supersedes": [], "retires": [], "reanchors": []},
            }
        )
    )
    done = check(host, export)
    assert "would skip CANON-0003: a single-node approval request is pending\n" in done.stdout
    assert pending.exists()


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({"warrant": "Gamma waits"}, "the warrant is empty or only repeats the title"),
        ({"warrant": EXAMPLE}, TYPED_EXAMPLE),
        ({"warrant": "Other.", "warrant_source": "example"}, MISMATCH),
    ],
    ids=["title-only", "typed-example", "altered-example"],
)
def test_review_check_gives_apply_reviews_warrant_reasons(
    host: Host, values: dict, reason: str
) -> None:
    """The same reasons apply-review prints."""
    done = check(host, decide(pair(host), "CANON-0003", **values))
    assert f"  would skip CANON-0003: {reason}\n" in done.stdout, done.stdout


@pytest.mark.parametrize("text", ["not json", "[]", "{}"])
def test_review_check_exits_2_on_a_malformed_export(host: Host, text: str) -> None:
    """load_review's errors."""
    path = host.tmp / "export.json"
    path.write_text(text, encoding="utf-8")
    done = check(host, path)
    assert done.returncode == 2 and "apply-review: the export " in done.stderr, done.stderr
    assert "run in your own terminal" not in done.stdout


def test_review_check_warns_when_the_export_is_not_ignored(host: Host) -> None:
    """A path inside a work tree that git would track; an ignored one draws no warning."""
    export = pair(host)
    loose = host.a.path / "export.json"
    loose.write_text(json.dumps(export), encoding="utf-8")
    done = check(host, loose)
    assert done.returncode == 0, done.stdout
    assert f"warning: {loose} is not git-ignored\n" in done.stdout
    kept = host.a.path / ".agents/state/lore/review-exports" / f"{BATCH_ID}.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps(export), encoding="utf-8")
    done = check(host, kept, cwd=host.a.path)
    assert "is not git-ignored" not in done.stdout
    assert run_line(kept) in done.stdout
    assert "is not git-ignored" not in check(host, export).stdout  # outside any work tree


@pytest.mark.parametrize("state", ["valid", "used", "expired"])
def test_review_check_writes_nothing(host: Host, state: str) -> None:
    """Bytes and mtimes of both projects, state dir and .git included, are unchanged."""
    expires = timedelta(seconds=-5 if state == "expired" else 3600)
    alpha = {"CANON-0003": "approve", "STORY-0001": "modify"}
    export = make_export([(host.a, alpha), (host.b, {"ADR-0001": "keep"})], expires=expires)
    if state == "used":
        edit_record(host, used_at=stamp())
    stale = host.a.path / PENDING / "STORY-0001.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}", encoding="utf-8")  # an unreadable request is left where it is
    kept = host.a.path / ".agents/state/lore/review-exports" / f"{BATCH_ID}.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps(export), encoding="utf-8")
    before = (snapshot(host.a.path), snapshot(host.b.path))
    done = check(host, kept, cwd=host.a.path)
    assert done.returncode == (0 if state == "valid" else 1), done.stdout + done.stderr
    assert (snapshot(host.a.path), snapshot(host.b.path)) == before
    assert ("used_at" in record(host.a)) is (state == "used")
    assert not (host.tmp / "state").exists() and host.rig_calls() == []
