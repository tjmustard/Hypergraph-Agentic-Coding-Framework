"""`hyper_lore.py apply-review` (v069-kit-ops C-02): the lore review export and its checks.

Two synthetic projects live under `tmp_path`. Nothing here reads or writes this repository's lore.

Every confirm goes through the real input path: the child leads its own session with a pty as its
controlling terminal, so `/dev/tty` is that pty and the test types the answers into it. There is no
bypass. The child differs from the shipped script only in `LORE_GATE_V2`, which the driver sets to
True. The switch ships on; a test of the off path runs `OFF_SCRIPT`, which sets it to False.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import termios
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import hyper_lore
import pytest
import yaml
from conftest import FIXTURES_DIR, SCRIPTS_DIR, GitRepo

SCRIPT = SCRIPTS_DIR / "hyper_lore.py"
BASE = FIXTURES_DIR / "lore" / "base"
GRAPH = "lore_hypergraph.yml"
BATCHES = ".agents/state/lore/review-batches"
FEEDBACK = ".agents/state/lore/review-feedback"
PENDING = ".agents/state/lore/pending"
APPROVER = "Lore Tester <lore@example.invalid>"
PROCEDURAL = "procedural: a human-run path; it cannot prove a human chose"
REFUSAL_OFF = (
    "bulk approval is not enabled yet (the release enables it after the person approves the gate "
    "decision)"
)
BATCH_ID = "batch-0001"
NONCE = "0123456789abcdef0123456789abcdef"
COUNT_PROMPT = b"type the number of decisions:"
HASH_PROMPT = b"type the manifest's first 8 characters:"
DRIVER = (
    "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); "
    "import hyper_lore; hyper_lore.LORE_GATE_V2 = True; "
    "sys.exit(hyper_lore.main(sys.argv[2:]))"
)
# the shipped script with the switch off: the same driver, setting False
OFF_DRIVER = DRIVER.replace("LORE_GATE_V2 = True", "LORE_GATE_V2 = False")
OFF_SCRIPT = (sys.executable, "-c", OFF_DRIVER, str(SCRIPTS_DIR))


# ---------------------------------------------------------------------------
# Two synthetic projects and a batch
# ---------------------------------------------------------------------------


def _repo(tmp_path: Path, name: str) -> GitRepo:
    scratch = tmp_path / f"scratch-{name}"
    (scratch / "no-hooks").mkdir(parents=True)
    path = tmp_path / name
    path.mkdir()
    repo = GitRepo(path, scratch)
    repo.git("init", "-q", "-b", "main")
    for key, value in (
        ("commit.gpgsign", "false"),
        ("core.hooksPath", str(scratch / "no-hooks")),
        ("core.excludesFile", os.devnull),
        ("core.attributesFile", os.devnull),
        ("user.name", "Lore Tester"),
        ("user.email", "lore@example.invalid"),
    ):
        repo.git("config", key, value)
    for folder in ("lore", "src"):
        shutil.copytree(BASE / folder, path / folder)
    (path / "spec" / "compiled").mkdir(parents=True)
    shutil.copyfile(BASE / "ledger.yml", path / "spec/compiled/architecture.yml")
    shutil.copyfile(BASE / "graph.yml", path / GRAPH)
    repo.commit("fixture lore")
    return repo


class Host:
    """Two projects, an isolated host config and a fake `rig` that records its argv."""

    def __init__(self, tmp_path: Path) -> None:
        """Build both projects, the isolated env and the fake rig."""
        self.tmp = tmp_path
        self.a = _repo(tmp_path, "alpha")
        self.b = _repo(tmp_path, "beta")
        self.elsewhere = tmp_path / "elsewhere"
        self.elsewhere.mkdir()
        self.rig_log = tmp_path / "rig.jsonl"
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "rig"
        fake.write_text(
            f"#!{sys.executable}\n"
            "import json, sys\n"
            f"with open({str(self.rig_log)!r}, 'a') as log:\n"
            "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        self.env = {
            key: value
            for key, value in self.a.env.items()
            if not key.startswith(("HACF_", "OPENRIG_", "GIT_AUTHOR", "GIT_COMMITTER"))
        }
        self.env.update(
            PATH=f"{bin_dir}{os.pathsep}{self.env['PATH']}",
            XDG_CONFIG_HOME=str(tmp_path / "config"),
            XDG_STATE_HOME=str(tmp_path / "state"),
            XDG_DATA_HOME=str(tmp_path / "data"),
            HACF_HOST_STATE_DIR=str(tmp_path / "host-state"),
            HACF_HEAVY_LOCK_PATH=str(tmp_path / "heavy.lock"),
        )

    def map_rigs(self, **projects: GitRepo) -> None:
        """Write host.yml with `projects: {rig: root}`."""
        config = self.tmp / "config" / "hacf" / "host.yml"
        config.parent.mkdir(parents=True, exist_ok=True)
        mapping = {rig: str(repo.path) for rig, repo in projects.items()}
        config.write_text(yaml.safe_dump({"projects": mapping}), encoding="utf-8")

    def rig_calls(self) -> list[list[str]]:
        """Return the argv of every fake rig call."""
        if not self.rig_log.exists():
            return []
        return [json.loads(line) for line in self.rig_log.read_text().splitlines()]


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    """Return the two-project host, without outer git or engine variables."""
    for key in list(os.environ):
        if key.startswith("GIT_") or key in ("HACF_OUTBOX", "HACF_AUTONOMOUS"):
            monkeypatch.delenv(key)
    return Host(tmp_path)


def graph(repo: GitRepo) -> dict:
    """Return a project's parsed graph."""
    return yaml.safe_load((repo.path / GRAPH).read_text(encoding="utf-8"))


def node(repo: GitRepo, node_id: str) -> dict:
    """Return one node of a project's graph."""
    return next(n for n in graph(repo)["nodes"] if n["id"] == node_id)


def graph_bytes(repo: GitRepo) -> bytes:
    """Return the graph file's bytes."""
    return (repo.path / GRAPH).read_bytes()


def body_sha(repo: GitRepo, node_id: str) -> str:
    """Return the sha256 of a node's body file."""
    path = repo.path / node(repo, node_id)["pointer"]["path"]
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stamp(delta: timedelta = timedelta()) -> str:
    """Return now plus delta as an ISO timestamp."""
    return (datetime.now(timezone.utc).replace(microsecond=0) + delta).isoformat()


def manifest(export: dict) -> str:
    """Return the manifest of an export, as R247 defines it."""
    text = json.dumps(export, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def make_export(
    projects: list[tuple[GitRepo, dict[str, str]]],
    *,
    batch_id: str = BATCH_ID,
    expires: timedelta = timedelta(hours=24),
    record: bool = True,
) -> dict:
    """Return an export and (unless record is False) the batch record in each project."""
    created, expiry = stamp(), stamp(expires)
    export = {
        "kind": "tj-lore-review",
        "schema": "hacf.lore-review/v1",
        "batch_id": batch_id,
        "nonce": NONCE,
        "created_at": created,
        "expires_at": expiry,
        "projects": [],
    }
    for repo, decisions in projects:
        export["projects"].append(
            {
                "root": str(repo.path),
                "decisions": [
                    {
                        "id": node_id,
                        "decision": decision,
                        "warrant": "" if decision == "keep" else f"Because {node_id} is right.",
                        "content_sha256": body_sha(repo, node_id),
                        "warrant_source": "none" if decision == "keep" else "typed",
                    }
                    for node_id, decision in decisions.items()
                ],
            }
        )
        if record:
            write_record(
                repo,
                batch_id=batch_id,
                created=created,
                expiry=expiry,
                nodes={n["id"]: body_sha(repo, n["id"]) for n in graph(repo)["nodes"]},
            )
    return export


def write_record(repo: GitRepo, *, batch_id: str, created: str, expiry: str, nodes: dict) -> None:
    """Write one project's batch record."""
    target = repo.path / BATCHES / f"{batch_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {
                "batch_id": batch_id,
                "nonce": NONCE,
                "created_at": created,
                "expires_at": expiry,
                "nodes": nodes,
            }
        ),
        encoding="utf-8",
    )


def record(repo: GitRepo, batch_id: str = BATCH_ID) -> dict:
    """Return one project's batch record."""
    return json.loads((repo.path / BATCHES / f"{batch_id}.json").read_text(encoding="utf-8"))


def save(host: Host, export: dict) -> Path:
    """Write the export file and return its path."""
    path = host.tmp / "export.json"
    path.write_text(json.dumps(export, indent=2), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# The terminal
# ---------------------------------------------------------------------------


def _take_terminal() -> None:
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)  # fd 0 becomes the controlling terminal: /dev/tty


def run_tty(
    host: Host,
    export_path: Path,
    answers: tuple[str, ...] = (),
    *,
    argv: list[str] | None = None,
    stdin: int | None = None,
    controlling: bool = True,
    env: dict | None = None,
    deadline_s: float = 60,
) -> tuple[int, str]:
    """Run apply-review with a pty as its terminal; type each answer at its prompt.

    Returns (exit code, everything the terminal showed). stderr goes to the same terminal. With
    `stdin`, that descriptor replaces fd 0 and the pty stays the controlling terminal (fd 1).
    """
    master, slave = pty.openpty()

    def controlling_from_stdout() -> None:
        fcntl.ioctl(1, termios.TIOCSCTTY, 0)

    preexec = None
    if controlling:
        preexec = _take_terminal if stdin is None else controlling_from_stdout
    command = argv or [
        sys.executable,
        "-c",
        DRIVER,
        str(SCRIPTS_DIR),
        "apply-review",
        str(export_path),
    ]
    proc = subprocess.Popen(
        command,
        cwd=host.elsewhere,
        env={**host.env, **(env or {})},
        stdin=slave if stdin is None else stdin,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
        preexec_fn=preexec,
    )
    os.close(slave)
    output = b""
    pending = [(COUNT_PROMPT, 0), (HASH_PROMPT, 1)][: len(answers)]
    deadline = time.monotonic() + deadline_s
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:  # EIO: the child closed the terminal
                break
            if not chunk:
                break
            output += chunk
            if pending and pending[0][0] in output:
                os.write(master, (answers[pending.pop(0)[1]] + "\n").encode())
        code = proc.wait(timeout=max(1.0, deadline - time.monotonic()))
    finally:
        if proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        os.close(master)
    return code, output.decode(errors="replace").replace("\r\n", "\n")


def apply(host: Host, export: dict, count: int) -> tuple[int, str]:
    """Run apply-review and type the right count and manifest prefix."""
    return run_tty(host, save(host, export), (str(count), manifest(export)[:8]))


def cli(
    host: Host, repo: GitRepo, *args: str, script: tuple[str, ...] = (sys.executable, str(SCRIPT))
) -> subprocess.CompletedProcess:
    """Run the shipped script (or `script`) in a project, with no terminal."""
    return subprocess.run(
        [*script, *args],
        cwd=repo.path,
        env=host.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def assert_untouched(host: Host, before: tuple[bytes, bytes]) -> None:
    """Assert neither graph changed."""
    assert (graph_bytes(host.a), graph_bytes(host.b)) == before


def both(host: Host) -> tuple[bytes, bytes]:
    """Return both graphs' bytes."""
    return graph_bytes(host.a), graph_bytes(host.b)


# ---------------------------------------------------------------------------
# Applying
# ---------------------------------------------------------------------------


def test_valid_batch_across_two_projects_applies_with_one_confirm(host: Host) -> None:
    """Valid batch across two projects applies with one confirm."""
    export = make_export([(host.a, {"CANON-0003": "approve"}), (host.b, {"STORY-0001": "reject"})])
    code, shown = apply(host, export, 2)
    assert code == 0, shown
    assert shown.count(COUNT_PROMPT.decode()) == 1
    assert shown.count(HASH_PROMPT.decode()) == 1
    assert f"{host.a.path}\n  CANON-0003  approve  Gamma waits\n" in shown
    assert f"{host.b.path}\n  STORY-0001  reject  First run\n" in shown
    assert f"apply 2 decisions in 2 projects (manifest {manifest(export)[:8]})" in shown
    assert "cannot prove a human chose" in shown

    approved = node(host.a, "CANON-0003")
    assert approved["status"] == "CANON"
    assert approved["approval"]["method"] == "apply-review"
    assert approved["approval"]["approved_by"] == APPROVER
    assert approved["approval"]["nonce"] == NONCE
    assert approved["approval"]["warrant"] == "Because CANON-0003 is right."
    assert (host.a.path / "lore/canon/CANON-0003.md").is_file()
    entry = approved["history"][-1]
    assert entry["ref"] == f"applied by apply-review batch {BATCH_ID} ({PROCEDURAL})"
    assert entry["review"] == {
        "batch_id": BATCH_ID,
        "decision": "approve",
        "path": "apply-review",
        "export_sha256": manifest(export),
        "note": PROCEDURAL,
        "warrant_source": "typed",
    }
    rejected = node(host.b, "STORY-0001")
    assert rejected["status"] == "REJECTED"
    assert rejected["history"][-1]["by"] == APPROVER
    assert rejected["history"][-1]["warrant"] == "Because STORY-0001 is right."
    assert rejected["history"][-1]["review"]["decision"] == "reject"
    for repo in (host.a, host.b):
        assert record(repo)["used_at"]
        assert cli(host, repo, "validate").returncode == 0


def test_unchosen_nodes_stay_proposed_and_keep_writes_nothing(host: Host) -> None:
    """Unchosen nodes stay proposed and keep writes nothing."""
    export = make_export([(host.a, {"CANON-0003": "approve", "STORY-0001": "keep"})])
    story, other = node(host.a, "STORY-0001"), node(host.a, "ADR-0001")
    code, shown = apply(host, export, 1)
    assert code == 0, shown
    assert f"kept {host.a.path}:STORY-0001 (nothing is written)" in shown
    assert node(host.a, "STORY-0001") == story
    assert node(host.a, "ADR-0001") == other
    assert node(host.b, "CANON-0003")["status"] == "PROPOSED"


def test_approve_shows_and_applies_the_supersede_effect(host: Host) -> None:
    """Approve shows and applies the supersede effect."""
    export = make_export([(host.a, {"ADR-0001": "approve"})])
    code, shown = apply(host, export, 1)
    assert code == 0, shown
    assert (
        "  ADR-0001  approve  Replace the alpha and beta canon  "
        "[supersedes: CANON-0001, CANON-0002]\n" in shown
    )
    for old in ("CANON-0001", "CANON-0002"):
        assert node(host.a, old)["status"] == "SUPERSEDED"
        assert node(host.a, old)["superseded_by"] == "ADR-0001"


def test_nodes_not_in_the_export_are_never_applied(host: Host) -> None:
    """Nodes not in the export are never applied."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    before = {n["id"]: n for n in graph(host.a)["nodes"] if n["id"] != "CANON-0003"}
    assert apply(host, export, 1)[0] == 0
    assert {n["id"]: n for n in graph(host.a)["nodes"] if n["id"] != "CANON-0003"} == before


# ---------------------------------------------------------------------------
# Skips (phase 1)
# ---------------------------------------------------------------------------


def _skips(host: Host, export: dict, node_id: str, reason: str) -> None:
    """The node is skipped with one line and stays as it was; STORY-0001 still applies."""
    before = node(host.a, node_id)
    code, shown = apply(host, export, 1)
    assert code == 0, shown
    assert f"skipped {host.a.path}:{node_id}: {reason}\n" in shown
    assert node(host.a, node_id) == before
    assert node(host.a, "STORY-0001")["status"] == "REJECTED"


def _two(host: Host) -> dict:
    return make_export([(host.a, {"CANON-0003": "approve", "STORY-0001": "reject"})])


def test_node_changed_after_export_is_skipped(host: Host) -> None:
    """Node changed after export is skipped."""
    export = _two(host)
    body = host.a.path / "lore/proposed/CANON-0003.md"
    body.write_text(body.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    _skips(host, export, "CANON-0003", "changed since the export")


def test_sha_that_differs_from_the_batch_record_is_skipped(host: Host) -> None:
    """Sha that differs from the batch record is skipped."""
    export = _two(host)
    stored = record(host.a)
    stored["nodes"]["CANON-0003"] = "0" * 64
    (host.a.path / BATCHES / f"{BATCH_ID}.json").write_text(json.dumps(stored))
    _skips(host, export, "CANON-0003", "changed since the review page was made")


def test_pending_single_node_request_is_skipped(host: Host) -> None:
    """Pending single node request is skipped."""
    export = _two(host)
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
    _skips(host, export, "CANON-0003", "a single-node approval request is pending")
    assert pending.exists()


@pytest.mark.parametrize("decision", ["approve", "reject", "modify", "clarify"])
def test_non_proposed_node_is_skipped(host: Host, decision: str) -> None:
    """Non proposed node is skipped."""
    export = make_export([(host.a, {"CANON-0001": decision, "STORY-0001": "reject"})])
    _skips(host, export, "CANON-0001", "not PROPOSED")


def test_supersede_pair_is_skipped(host: Host) -> None:
    """Supersede pair is skipped."""
    data = graph(host.a)
    story = next(n for n in data["nodes"] if n["id"] == "STORY-0001")
    story["supersedes"] = ["CANON-0003"]
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    export = make_export(
        [(host.a, {"STORY-0001": "approve", "CANON-0003": "approve", "ADR-0001": "reject"})]
    )
    before = (node(host.a, "STORY-0001"), node(host.a, "CANON-0003"))
    code, shown = apply(host, export, 1)
    assert code == 0, shown
    for node_id in ("STORY-0001", "CANON-0003"):
        assert f"skipped {host.a.path}:{node_id}: supersede pair" in shown
    assert (node(host.a, "STORY-0001"), node(host.a, "CANON-0003")) == before
    assert node(host.a, "ADR-0001")["status"] == "REJECTED"


@pytest.mark.parametrize("warrant", ["", "   ", "Gamma  waits"])
def test_missing_or_title_warrant_is_skipped(host: Host, warrant: str) -> None:
    """Missing or title warrant is skipped."""
    export = _two(host)
    export["projects"][0]["decisions"][0]["warrant"] = warrant
    _skips(host, export, "CANON-0003", "the warrant is empty or only repeats the title")


def test_nothing_to_apply_asks_nothing(host: Host) -> None:
    """Nothing to apply asks nothing."""
    export = make_export([(host.a, {"CANON-0001": "approve"})])
    before = both(host)
    code, shown = run_tty(host, save(host, export))
    assert code == 0, shown
    assert "nothing to apply" in shown
    assert COUNT_PROMPT.decode() not in shown
    assert_untouched(host, before)
    assert "used_at" not in record(host.a)


# ---------------------------------------------------------------------------
# Batch refusals (nothing written)
# ---------------------------------------------------------------------------


def _refused(host: Host, export: dict, code: int, text: str) -> None:
    before = both(host)
    got, shown = run_tty(host, save(host, export))
    assert got == code, shown
    assert text in shown
    assert COUNT_PROMPT.decode() not in shown
    assert_untouched(host, before)


def test_unissued_nonce_is_refused(host: Host) -> None:
    """Unissued nonce is refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    export["nonce"] = "f" * 32
    _refused(host, export, 4, "nonce differs from the batch record")


def test_batch_id_with_no_record_is_refused(host: Host) -> None:
    """F25 (a): a crafted export whose batch id has no record."""
    export = make_export([(host.a, {"CANON-0003": "approve"})], record=False)
    _refused(host, export, 4, "no batch record")


def test_one_project_without_a_record_refuses_the_whole_batch(host: Host) -> None:
    """One project without a record refuses the whole batch."""
    export = make_export([(host.a, {"CANON-0003": "approve"}), (host.b, {"CANON-0003": "approve"})])
    (host.b.path / BATCHES / f"{BATCH_ID}.json").unlink()
    _refused(host, export, 4, "no batch record")


def test_used_nonce_is_refused(host: Host) -> None:
    """Used nonce is refused."""
    export = make_export([(host.a, {"CANON-0003": "modify"})])
    assert apply(host, export, 1)[0] == 0
    _refused(host, export, 4, "already used")


def test_expired_batch_is_refused(host: Host) -> None:
    """Expired batch is refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})], expires=-timedelta(seconds=5))
    _refused(host, export, 4, "expired")


@pytest.mark.parametrize("key", ["created_at", "expires_at"])
def test_export_that_differs_from_its_record_is_refused(host: Host, key: str) -> None:
    """Export that differs from its record is refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    export[key] = stamp(timedelta(hours=48))
    _refused(host, export, 4, f"{key} differs from the batch record")


def _first(export: dict) -> dict:
    return export["projects"][0]["decisions"][0]


MALFORMED = {
    "unknown-top-key": lambda e: e.update(extra=1),
    "unknown-project-key": lambda e: e["projects"][0].update(extra=1),
    "unknown-decision-key": lambda e: _first(e).update(extra=1),
    "all-key-top": lambda e: e.update(all=True),
    "all-key-decision": lambda e: _first(e).update(all=True),
    "wildcard-id": lambda e: _first(e).update(id="CANON-*"),
    "range-id": lambda e: _first(e).update(id="CANON-0001..CANON-0003"),
    "list-id": lambda e: _first(e).update(id="CANON-0001,CANON-0003"),
    "sixth-decision": lambda e: _first(e).update(decision="retire"),
    "missing-sha": lambda e: _first(e).pop("content_sha256"),
    "missing-nonce": lambda e: e.pop("nonce"),
    "wrong-kind": lambda e: e.update(kind="other"),
    "wrong-schema": lambda e: e.update(schema="hacf.lore-review/v2"),
    "batch-id-path": lambda e: e.update(batch_id="../escape"),
    "relative-root": lambda e: e["projects"][0].update(root="alpha"),
    "duplicate-id": lambda e: e["projects"][0]["decisions"].append(dict(_first(e))),
    "duplicate-root": lambda e: e["projects"].append(dict(e["projects"][0])),
    "no-projects": lambda e: e.update(projects=[]),
}


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_malformed_export_exits_2(host: Host, case: str) -> None:
    """Malformed export exits 2."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    MALFORMED[case](export)
    _refused(host, export, 2, "apply-review: the export ")


@pytest.mark.parametrize(
    "text", ["not json", "[]", '{"kind": "tj-lore-review", "kind": "tj-lore-review"}']
)
def test_unreadable_export_exits_2(host: Host, text: str) -> None:
    """Unreadable export exits 2."""
    path = host.tmp / "export.json"
    path.write_text(text, encoding="utf-8")
    code, shown = run_tty(host, path)
    assert code == 2, shown
    assert "apply-review: the export " in shown


# ---------------------------------------------------------------------------
# The confirm
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("wrong", ["count", "hash", "yes", "empty"])
def test_wrong_count_or_hash_writes_nothing(host: Host, wrong: str) -> None:
    """Wrong count or hash writes nothing."""
    export = make_export([(host.a, {"CANON-0003": "approve"}), (host.b, {"STORY-0001": "reject"})])
    good = manifest(export)[:8]
    answers = {
        "count": ("1", good),
        "hash": ("2", "00000000" if good != "00000000" else "11111111"),
        "yes": ("y", "y"),
        "empty": ("", ""),
    }[wrong]
    before = both(host)
    code, shown = run_tty(host, save(host, export), answers)
    assert code == 4, shown
    assert "nothing was written" in shown
    assert_untouched(host, before)
    assert "used_at" not in record(host.a) and "used_at" not in record(host.b)


def test_confirm_is_read_from_dev_tty_not_stdin(host: Host) -> None:
    """The right answers wait on stdin, a second terminal; /dev/tty gets wrong ones."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    other_master, other_slave = pty.openpty()
    os.write(other_master, f"1\n{manifest(export)[:8]}\n".encode())
    before = both(host)
    try:
        code, shown = run_tty(host, save(host, export), ("9", "wrong"), stdin=other_slave)
    finally:
        os.close(other_slave)
        os.close(other_master)
    assert code == 4, shown
    assert "nothing was written" in shown
    assert_untouched(host, before)


def test_piped_answer_is_refused(host: Host) -> None:
    """Piped answer is refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    read_end, write_end = os.pipe()
    os.write(write_end, f"1\n{manifest(export)[:8]}\n".encode())
    os.close(write_end)
    before = both(host)
    try:
        code, shown = run_tty(host, save(host, export), stdin=read_end)
    finally:
        os.close(read_end)
    assert code == 4, shown
    assert "needs a terminal" in shown
    assert_untouched(host, before)


def test_no_controlling_terminal_is_refused(host: Host) -> None:
    """No controlling terminal is refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    before = both(host)
    code, shown = run_tty(host, save(host, export), controlling=False)
    assert code == 4, shown
    assert "/dev/tty" in shown
    assert_untouched(host, before)


def test_dev_tty_opener_is_the_only_source_of_the_answers(monkeypatch) -> None:
    """The opener is a module function with no argument, flag or variable that replaces it."""
    opened = []
    monkeypatch.setattr("builtins.open", lambda *args, **kwargs: opened.append(args[0]))
    hyper_lore.open_tty()
    assert opened == ["/dev/tty"]


@pytest.mark.parametrize("flag", ["--yes", "--all", "-y", "--force"])
def test_there_is_no_skip_flag(host: Host, flag: str) -> None:
    """There is no skip flag."""
    proc = cli(host, host.a, "apply-review", flag, "export.json")
    assert proc.returncode == 2
    assert "usage: hyper_lore.py apply-review" in proc.stderr or "unrecognized" in proc.stderr
    assert "invalid choice" not in proc.stderr


@pytest.mark.parametrize("variable", ["HACF_AUTONOMOUS", "HACF_OUTBOX"])
def test_autonomous_and_outbox_are_refused(host: Host, variable: str) -> None:
    """Autonomous and outbox are refused."""
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    value = "1" if variable == "HACF_AUTONOMOUS" else str(host.tmp / "outbox")
    before = both(host)
    code, shown = run_tty(host, save(host, export), env={variable: value})
    assert code == 4, shown
    assert variable in shown
    assert_untouched(host, before)


# ---------------------------------------------------------------------------
# The switch
# ---------------------------------------------------------------------------


def test_switch_ships_on_and_apply_review_refuses_while_off(host: Host) -> None:
    """Switch ships on; with it off, apply review refuses."""
    assert hyper_lore.LORE_GATE_V2 is True
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    before = both(host)
    code, shown = run_tty(
        host,
        save(host, export),
        argv=[*OFF_SCRIPT, "apply-review", str(host.tmp / "export.json")],
    )
    assert code == 4, shown
    assert REFUSAL_OFF in shown
    assert_untouched(host, before)


def test_switch_off_single_node_approve_is_unchanged(host: Host) -> None:
    """Switch off single node approve is unchanged."""
    proc = cli(host, host.a, "approval-request", "CANON-0003", script=OFF_SCRIPT)
    assert proc.returncode == 0, proc.stderr
    nonce = json.loads((host.a.path / PENDING / "CANON-0003.json").read_text())["nonce"]
    warrant = host.tmp / "warrant.txt"
    warrant.write_text("The person said yes.\n", encoding="utf-8")
    master, slave = pty.openpty()
    child = subprocess.Popen(
        [*OFF_SCRIPT, "approve", "CANON-0003", "--nonce", nonce] + ["--warrant-file", str(warrant)],
        cwd=host.a.path,
        env=host.env,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    output, sent = b"", False
    while select.select([master], [], [], 60)[0]:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        output += chunk
        if not sent and b"to confirm:" in output:
            os.write(master, b"CANON-0003\n")
            sent = True
    assert child.wait(timeout=60) == 0, output
    os.close(master)
    approved = node(host.a, "CANON-0003")
    assert approved["approval"]["method"] == "tty-confirm"
    assert set(approved["history"][-1]) == set(hyper_lore.HISTORY_KEYS)
    listed = json.loads(cli(host, host.a, "list", "--json", script=OFF_SCRIPT).stdout)
    assert all("apply_review_batch" not in row for row in listed)
    assert "apply-review batch" not in cli(host, host.a, "validate", script=OFF_SCRIPT).stdout


# ---------------------------------------------------------------------------
# After the fact, failures and feedback
# ---------------------------------------------------------------------------


def test_validate_prints_one_line_per_applied_batch_and_list_exposes_it(host: Host) -> None:
    """Validate prints one line per applied batch and list exposes it."""
    first = make_export([(host.a, {"CANON-0003": "approve", "STORY-0001": "reject"})])
    assert apply(host, first, 2)[0] == 0
    second = make_export([(host.a, {"ADR-0001": "reject"})], batch_id="batch-0002")
    assert apply(host, second, 1)[0] == 0
    today = node(host.a, "CANON-0003")["history"][-1]["at"][:10]
    proc = cli(host, host.a, "validate")
    assert proc.returncode == 0, proc.stdout
    lines = [line for line in proc.stdout.splitlines() if line.startswith("apply-review batch")]
    assert lines == [
        f"apply-review batch batch-0001: 2 nodes on {today} by {APPROVER}",
        f"apply-review batch batch-0002: 1 nodes on {today} by {APPROVER}",
    ]
    report = json.loads(cli(host, host.a, "validate", "--json").stdout)
    assert [b["batch_id"] for b in report["apply_review_batches"]] == ["batch-0001", "batch-0002"]
    rows = {r["id"]: r for r in json.loads(cli(host, host.a, "list", "--json").stdout)}
    assert rows["CANON-0003"]["apply_review_batch"] == "batch-0001"
    assert rows["ADR-0001"]["apply_review_batch"] == "batch-0002"
    assert "apply_review_batch" not in rows["CANON-0001"]


def test_forced_write_failure_leaves_a_applied_and_exits_1(host: Host) -> None:
    """Forced write failure leaves a applied and exits 1."""
    export = make_export([(host.a, {"CANON-0003": "approve"}), (host.b, {"STORY-0001": "reject"})])
    before = graph_bytes(host.b)
    host.b.path.chmod(0o500)  # the graph's temp file cannot be created
    try:
        code, shown = apply(host, export, 2)
    finally:
        host.b.path.chmod(0o755)
    assert code == 1, shown
    assert f"applied {host.a.path}: 1" in shown
    assert f"not applied {host.b.path}:" in shown
    assert node(host.a, "CANON-0003")["status"] == "CANON"
    assert graph_bytes(host.b) == before
    assert "used_at" not in record(host.b)


def test_node_changed_between_show_and_write_leaves_the_whole_project(host: Host) -> None:
    """All or nothing within a project: the second node changes after it was shown."""
    export = _two(host)
    before = graph_bytes(host.a)
    story = host.a.path / node(host.a, "STORY-0001")["pointer"]["path"]
    script = (
        "import pathlib, sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1])\n"
        "import hyper_lore\n"
        "hyper_lore.LORE_GATE_V2 = True\n"
        "real = hyper_lore.open_tty\n"
        "def opened():\n"
        f"    page = pathlib.Path({str(story)!r})\n"
        "    page.write_bytes(page.read_bytes() + b'changed\\n')\n"
        "    return real()\n"
        "hyper_lore.open_tty = opened\n"
        "sys.exit(hyper_lore.main(sys.argv[2:]))\n"
    )
    path = save(host, export)
    code, shown = run_tty(
        host,
        path,
        ("2", manifest(export)[:8]),
        argv=[sys.executable, "-c", script, str(SCRIPTS_DIR), "apply-review", str(path)],
    )
    assert code == 1, shown
    assert f"not applied {host.a.path}:" in shown
    assert graph_bytes(host.a) == before
    assert not (host.a.path / "lore/canon/CANON-0003.md").exists()


def test_modify_rows_go_to_the_fake_rig(host: Host) -> None:
    """Modify rows go to the fake rig."""
    host.map_rigs(**{"alpha-rig": host.a})
    export = make_export(
        [
            (host.a, {"CANON-0003": "modify", "STORY-0001": "clarify"}),
            (host.b, {"CANON-0003": "modify"}),
        ]
    )
    code, shown = apply(host, export, 3)
    assert code == 0, shown
    for repo in (host.a, host.b):
        feedback = (repo.path / FEEDBACK / f"{BATCH_ID}.md").read_text(encoding="utf-8")
        assert "CANON-0003: modify: Because CANON-0003 is right." in feedback
        assert node(repo, "CANON-0003")["status"] == "PROPOSED"
        assert node(repo, "CANON-0003")["history"][-1]["review"]["decision"] == "modify"
        assert cli(host, repo, "validate").returncode == 0
    (call,) = host.rig_calls()
    assert call[:4] == ["queue", "create", "--destination", "orch-lead@alpha-rig"]
    assert call[call.index("--summary") + 1] == "lore review feedback: 2 nodes"
    body = call[call.index("--body") + 1]
    assert "CANON-0003: modify: Because CANON-0003 is right." in body
    assert "STORY-0001: clarify: Because STORY-0001 is right." in body


def test_no_row_without_a_modify_or_clarify(host: Host) -> None:
    """No row without a modify or clarify."""
    host.map_rigs(**{"alpha-rig": host.a})
    export = make_export([(host.a, {"CANON-0003": "approve"})])
    assert apply(host, export, 1)[0] == 0
    assert host.rig_calls() == []
    assert not (host.a.path / FEEDBACK).exists()
