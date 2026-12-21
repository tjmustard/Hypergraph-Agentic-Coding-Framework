"""openrig/hacf/bin/context-guard.sh restarts at most one idle non-lead seat over the cap.

Mission v063-measure-context OPR.99.0.7.4 (RedTeam F13); per-role caps, the stale-sample rule and
spec/active attribution from v064-context OPR.99.0.8.1. No real `rig`: a fake `rig` first on a
temp PATH serves canned JSON per verb from files the test writes and appends each argv to
calls.log. HOME is a temp dir, and the project roots are throwaway git repos under tmp_path.
Every run passes `--caps` with a test caps file (beside a copy of the shipped roles.yml) whose
caps stand in for the old HACF_CTX_MAX default of 150000.
"""

from __future__ import annotations

import fcntl
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
GUARD = Path(
    os.environ.get("HACF_GUARD_UNDER_TEST")
    or REPO_ROOT / "openrig" / "hacf" / "bin" / "context-guard.sh"
)
README = REPO_ROOT / "openrig" / "hacf" / "README.md"
ROLES = REPO_ROOT / "openrig" / "hacf" / "roles.yml"
RIG = "hacf"
LEAD = "orch-lead@hacf"
SEAT = "build-execute@hacf"
OTHER = "build-audit@hacf"
HOST_LINE = (
    '"<hacf checkout>/openrig/hacf/bin/context-guard.sh" --rig <rig> '
    '--project-root "<project root>" --caps "<hacf checkout>/openrig/hacf/caps.yml" '
    "--arm-checkpoints --apply || true"
)
HOST_EXAMPLE = (
    '"<hacf checkout>/openrig/hacf/bin/context-guard.sh" --rig hacf '
    '--project-root "<hacf checkout>" --caps "<hacf checkout>/openrig/hacf/caps.yml" '
    "--arm-checkpoints --apply || true"
)
HOST_COMMENT = (
    "# HACF context guard: one line per HACF rig on this host, one tick per digest run "
    "(OPS-A, v0.6.5)"
)
# the test caps: every role at the old 150000 default, so the v0.6.3 cases keep their numbers
TEST_CAP = 150000


def caps_doc(**caps: int) -> dict:
    """A valid caps document; keyword args override a role's cap_tokens (red_team for red-team)."""
    seats = {}
    for role in yaml.safe_load(ROLES.read_text())["roles"]:
        behaviour = {"lead": "planned_handover", "execute": "checkpoint_message"}.get(
            role, "restart_at_durable_point"
        )
        scope = "slice" if role in ("execute", "audit") else "mission"
        cap = caps.get(role.replace("-", "_"), TEST_CAP)
        seats[role] = {"cap_tokens": cap, "behaviour": behaviour, "reset_scope": scope}
    return {"schema": "hacf.caps/v1", "seats": seats, "reevaluate": []}


def write_caps(where: Path, doc: dict) -> Path:
    """Write doc as caps.yml beside a copy of the shipped roles.yml; return its path."""
    where.mkdir(parents=True, exist_ok=True)
    (where / "roles.yml").write_text(ROLES.read_text())
    path = where / "caps.yml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    return path


FAKE_RIG = r"""#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_RIG_DIR"]
argv = sys.argv[1:]
with open(os.path.join(d, "calls.log"), "a") as f:
    f.write(json.dumps(argv) + "\n")

def serve(name, default):
    code_file = os.path.join(d, name + ".exit")
    code = int(open(code_file).read()) if os.path.exists(code_file) else 0
    path = os.path.join(d, name + ".json")
    sys.stdout.write(open(path).read() if os.path.exists(path) else default)
    sys.exit(code)

if argv[:1] == ["ps"]:
    counter = os.path.join(d, "ps.count")
    n = int(open(counter).read()) + 1 if os.path.exists(counter) else 1
    open(counter, "w").write(str(n))
    serve("ps%d" % n if os.path.exists(os.path.join(d, "ps%d.json" % n)) else "ps", "[]")
if argv[:2] == ["queue", "list"]:
    dest = argv[argv.index("--destination") + 1]
    own = os.path.exists(os.path.join(d, "queue-%s.json" % dest))
    serve("queue-" + dest if own else "queue", "[]")
if argv[:2] == ["queue", "create"]:
    if "--body-file" in argv:
        with open(argv[argv.index("--body-file") + 1]) as src:
            with open(os.path.join(d, "bodies.log"), "a") as f:
                f.write(src.read())
    serve("queue-create", "{}")
if argv[:2] == ["seat", "launch"]:
    if "--plan" in argv:
        serve("plan", '{"launchable": true}')
    serve("launch", "{}")
if argv[:1] == ["send"]:
    serve("send", "")
if argv[:2] == ["watchdog", "list"]:
    serve("watchdog-list", "[]")
if argv[:2] == ["watchdog", "register"]:
    serve("watchdog-register", '{"jobId": "wd-new"}')
if argv[:2] == ["watchdog", "stop"]:
    serve("watchdog-stop", "{}")
sys.exit(97)
"""


def node(
    logical: str,
    session: str,
    tokens: int = 200000,
    *,
    state: str = "idle",
    stale: bool = False,
    fresh: bool = True,
    profile: str | None = None,
    **extra,
) -> dict:
    """One `rig ps --nodes --full --json` entry; a candidate unless told otherwise.

    The profile defaults to the member part of the logical id (build.execute -> execute).
    """
    n = {
        "logicalId": logical,
        "profile": profile if profile is not None else logical.split(".", 1)[1],
        "canonicalSessionName": session,
        "runtime": "claude-code",
        "lifecycleState": "running",
        "agentActivity": {"state": state, "stale": stale},
        "contextUsage": {"totalInputTokens": tokens, "fresh": fresh, "availability": "known"},
        "pendingWorkCount": 0,
        "inProgressWorkCount": 0,
        "blockedWorkCount": 0,
    }
    n.update(extra)
    return n


def lead(tokens: int = 50000) -> dict:
    """The orch.lead entry."""
    return node("orch.lead", LEAD, tokens)


def seat(tokens: int = 200000, **kw) -> dict:
    """The build-execute entry."""
    return node("build.execute", SEAT, tokens, **kw)


def _git(cwd: Path, *args: str) -> None:
    env = {
        "HOME": str(cwd),
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_NOSYSTEM": "1",
        "LC_ALL": "C",
    }
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        env=env,
    )


def make_repo(path: Path) -> Path:
    """A committed git repo whose .gitignore hides spec/active/*."""
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    (path / "README").write_text("x\n")
    (path / ".gitignore").write_text("spec/active/*\n")
    (path / "spec" / "active").mkdir(parents=True)
    _git(path, "add", "README", ".gitignore")
    _git(path, "commit", "-q", "-m", "init")
    return path


class World:
    """A temp HOME, a fake rig and one clean project root."""

    def __init__(self, tmp_path: Path) -> None:
        """Write the fake rig and a default tick: the lead plus one candidate."""
        self.tmp = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.fake = tmp_path / "fake"
        self.fake.mkdir()
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        rig = bin_dir / "rig"
        rig.write_text(FAKE_RIG)
        rig.chmod(0o755)
        self.root = make_repo(tmp_path / "project")
        self.roots = [self.root]
        self.caps = write_caps(tmp_path / "caps", caps_doc())
        self.env = {
            "HOME": str(self.home),
            "PATH": os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"]),
            "FAKE_RIG_DIR": str(self.fake),
            "LC_ALL": "C",
        }
        self.ps([lead(), seat()])

    def ps(self, nodes, n: int | None = None) -> None:
        """Serve this node list for every ps call, or only the n-th."""
        name = "ps.json" if n is None else "ps%d.json" % n
        (self.fake / name).write_text(json.dumps(nodes))

    def put(self, name: str, text: str) -> None:
        """Write one canned answer or exit code for the fake."""
        (self.fake / name).write_text(text)

    def run(self, *extra: str, apply: bool = False, env: dict | None = None, caps: bool = True):
        """Run the guard on the world's roots with the world's caps file."""
        args = ["bash", str(GUARD), "--rig", RIG]
        for root in self.roots:
            args += ["--project-root", str(root)]
        if caps:
            args += ["--caps", str(self.caps)]
        if apply:
            args.append("--apply")
        args += list(extra)
        e = dict(self.env, **(env or {}))
        return subprocess.run(args, env=e, capture_output=True, text=True, timeout=120)

    @property
    def calls(self) -> list[list[str]]:
        """Each argv the fake rig received, in order."""
        log = self.fake / "calls.log"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]

    @property
    def log_lines(self) -> list[str]:
        """The guard's default log."""
        log = self.home / ".hacf" / RIG / "context-guard.log"
        return log.read_text().splitlines() if log.exists() else []

    def launches(self) -> list[list[str]]:
        """Real launches, not plans."""
        return [c for c in self.calls if c[:2] == ["seat", "launch"] and "--plan" not in c]

    def sends(self) -> list[list[str]]:
        """The notes sent."""
        return [c for c in self.calls if c[:1] == ["send"]]

    def line_for(self, session: str) -> str:
        """The one log line for a seat."""
        hits = [ln for ln in self.log_lines if f" seat={session} " in ln]
        assert len(hits) == 1, self.log_lines
        return hits[0]


@pytest.fixture
def world(tmp_path: Path) -> World:
    """A fresh world per test."""
    return World(tmp_path)


# OPR.99.0.35.12: the guard stops a watchdog job only to re-arm a role that sets
# rearm_after_compaction (one call site, rearm_checkpoint). These are the only tests that expect
# a stop; every other test, and every update call anywhere, still fails the fixture below.
REARM_STOP_TESTS = frozenset(
    {
        "test_rearm_fired_below_half_replaces_the_job",
        "test_rearm_failed_stop_registers_nothing",
        "test_rearm_failed_register_after_stop",
    }
)


@pytest.fixture(autouse=True)
def never_stops_a_watchdog(tmp_path: Path, request: pytest.FixtureRequest):
    """No test calls `rig watchdog update`; only a re-arm test calls `rig watchdog stop`."""
    yield
    log = tmp_path / "fake" / "calls.log"
    if log.exists():
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        assert not [c for c in calls if c[:2] == ["watchdog", "update"]]
        if request.node.name not in REARM_STOP_TESTS:
            assert not [c for c in calls if c[:2] == ["watchdog", "stop"]]


def assert_no_restart(w: World, result, reason: str, session: str | None = SEAT) -> None:
    """No launch, no note, exit 0 and the named reason logged."""
    assert result.returncode == 0, result.stderr
    assert w.launches() == []
    assert w.sends() == []
    assert not any("action=restart" in ln or "action=would-restart" in ln for ln in w.log_lines)
    lines = w.log_lines if session is None else [w.line_for(session)]
    assert any(f"reason={reason}" in ln for ln in lines), w.log_lines


# --- the restart and the dry run -----------------------------------------------------------


def test_restart_under_apply(world: World) -> None:
    """Idle, over the cap, no rows, clean roots and --apply: one restart and one note."""
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    launches = world.launches()
    assert len(launches) == 1
    launch = launches[0]
    assert launch[:3] == ["seat", "launch", SEAT]
    assert "--fresh" in launch and "--stop" in launch and "--json" in launch
    reason = launch[launch.index("--reason") + 1]
    assert reason == "context-guard: 200000 input tokens > 150000, idle at a durable point"
    sends = world.sends()
    assert len(sends) == 1 and sends[0][1] == LEAD
    assert f"restarted {SEAT} (200000 > 150000)" in sends[0][2]
    line = world.line_for(SEAT)
    assert "mode=apply" in line and "tokens=200000" in line and "action=restart" in line
    assert line in result.stdout
    # the plan ran right before the launch, after the re-read
    verbs = [" ".join(c[:2]) for c in world.calls]
    plan_at = next(i for i, c in enumerate(world.calls) if "--plan" in c)
    assert verbs[plan_at - 1] == "queue list" and verbs.count("ps --nodes") == 2
    assert world.calls.index(launch) == plan_at + 1


def test_dry_run_is_the_default(world: World) -> None:
    """Without --apply only read verbs run and the line says would-restart."""
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert world.launches() == []
    assert world.sends() == []
    assert any("--plan" in c for c in world.calls)
    assert {c[0] for c in world.calls} <= {"ps", "queue", "seat"}
    line = world.line_for(SEAT)
    assert "mode=dry-run" in line and "action=would-restart" in line


def test_lead_line_and_log_format(world: World) -> None:
    """Each line follows the documented format; the log dir is 0700."""
    world.run()
    line = world.line_for(LEAD)
    parts = line.split(" ", 7)
    assert parts[0].endswith("Z") and "T" in parts[0]
    assert parts[1:7] == [
        "rig=hacf",
        "mode=dry-run",
        f"seat={LEAD}",
        "tokens=50000",
        f"max={TEST_CAP}",
        "action=skip",
    ]
    assert parts[7] == "reason=orch.lead is exempt"
    log_dir = world.home / ".hacf" / RIG
    assert stat.S_IMODE(log_dir.stat().st_mode) == 0o700


def test_custom_cap_and_log(world: World) -> None:
    """The role cap in --caps (was HACF_CTX_MAX, OPR.99.0.8.1 MR 10) and --log are honoured."""
    world.caps = write_caps(world.tmp / "caps250", caps_doc(execute=250000))
    log = world.tmp / "logs" / "guard.log"
    result = world.run("--log", str(log), apply=True)
    assert result.returncode == 0
    assert world.launches() == []
    assert "under the cap (200000 <= 250000)" in log.read_text()
    assert "max=250000" in log.read_text()


# --- refusals: each leaves every seat alone ------------------------------------------------


@pytest.mark.parametrize(
    ("nodes", "reason"),
    [
        ([lead(), seat(state="running")], "busy (agentActivity.state=running)"),
        ([lead(), seat(state="unknown")], "unknown: agentActivity.state=unknown"),
        ([lead(), seat(stale=True)], "unknown: agentActivity is stale"),
        # OPR.99.0.8.1 MR 5: a sample that is not fresh now needs its transcript; none -> unknown
        # OPR.99.0.19.4 MR 2: ... and with no resumeToken it is unattributable first
        ([lead(), seat(fresh=False)], "unknown: no resumeToken (cannot attribute the sample)"),
        (
            [lead(), seat(fresh=False, resumeToken="s")],
            "unknown: sample session differs from the seat's (resumeToken)",
        ),
        ([lead(), seat(tokens=150000)], "under the cap (150000 <= 150000)"),
        ([lead(), seat(pendingWorkCount=1)], "holds queue rows (pendingWorkCount=1)"),
        ([lead(), seat(blockedWorkCount=1)], "holds queue rows (blockedWorkCount=1)"),
        ([lead(), seat(lifecycleState="stopped")], "not running (lifecycleState=stopped)"),
        # OPR.99.0.19.4 MR 3: no known sample and nothing to search by is no attributable sample
        ([lead(), seat(contextUsage={"fresh": True})], "unknown (no attributable sample)"),
    ],
    ids=[
        "running",
        "unknown",
        "stale",
        "not-fresh",
        "not-fresh-token-differs",
        "at-cap",
        "pending",
        "blocked",
        "stopped",
        "no-availability",
    ],
)
def test_seat_not_a_candidate(world: World, nodes, reason: str) -> None:
    """A busy, unknown, stale, unfresh, capped or row-holding seat is left alone."""
    world.ps(nodes)
    assert_no_restart(world, world.run(apply=True), reason)


def test_lead_is_never_restarted(world: World) -> None:
    """orch.lead is exempt however large its context."""
    world.ps([lead(tokens=400000)])
    result = world.run(apply=True)
    assert_no_restart(world, result, "orch.lead is exempt", LEAD)
    assert "tokens=400000" in world.line_for(LEAD)


def test_queue_row_in_progress(world: World) -> None:
    """An active row in rig queue list blocks the seat even when the counts are 0."""
    rows = [{"qitemId": "q-1", "state": "in-progress", "destinationSession": SEAT}]
    world.put(f"queue-{SEAT}.json", json.dumps(rows))
    assert_no_restart(world, world.run(apply=True), "holds queue rows (q-1)")
    q = next(c for c in world.calls if c[:2] == ["queue", "list"])
    assert q[2:] == [
        "-A",
        "--destination",
        SEAT,
        "--state",
        "pending,in-progress,blocked",
        "--json",
    ]


def test_queue_call_fails(world: World) -> None:
    """A failing queue list means busy."""
    world.put("queue.exit", "1")
    assert_no_restart(world, world.run(apply=True), "unknown: queue list unreadable")


@pytest.mark.parametrize(("text", "code"), [("[]", "1"), ("not json", "0"), ('{"a": 1}', "0")])
def test_ps_unreadable(world: World, text: str, code: str) -> None:
    """A failing or malformed ps stops the tick before any other call."""
    world.put("ps.json", text)
    world.put("ps.exit", code)
    result = world.run(apply=True)
    assert_no_restart(world, result, "unknown: ps unreadable", None)
    assert [c[0] for c in world.calls] == ["ps"]
    assert "seat=- tokens=- max=- action=skip" in world.log_lines[0]


def test_no_lead_entry(world: World) -> None:
    """No orch.lead in ps means no restart this tick."""
    world.ps([seat()])
    assert_no_restart(world, world.run(apply=True), "no orch.lead", None)
    assert [c[0] for c in world.calls] == ["ps"]


def test_modified_tracked_file(world: World) -> None:
    """A modified tracked file blocks every seat."""
    (world.root / "README").write_text("changed\n")
    assert_no_restart(world, world.run(apply=True), NOT_ATTRIBUTED % ("README", world.root))


def test_untracked_file(world: World) -> None:
    """An untracked file blocks every seat."""
    (world.root / "new.txt").write_text("x\n")
    assert_no_restart(world, world.run(apply=True), NOT_ATTRIBUTED % ("new.txt", world.root))


SPEC_SEAT = "spec-resolve@hacf"


def spec_seat(tokens: int = 200000, **kw) -> dict:
    """The spec-resolve entry."""
    return node("spec.resolve", SPEC_SEAT, tokens, **kw)


def test_ignored_file_in_spec_active(world: World) -> None:
    """An ignored file deep under spec/active/ blocks a spec seat (R8: spec seats only)."""
    (world.root / "spec" / "active" / "deep").mkdir()
    (world.root / "spec" / "active" / "deep" / "Draft_PRD.md").write_text("x\n")
    world.ps([lead(), spec_seat()])
    assert_no_restart(
        world,
        world.run(apply=True),
        f"spec/active work in {world.root} (spec seats only)",
        SPEC_SEAT,
    )


def test_ignored_file_in_spec_active_spares_build_seats(world: World) -> None:
    """The same spec/active/ file does not block a build seat (R8)."""
    (world.root / "spec" / "active" / "deep").mkdir()
    (world.root / "spec" / "active" / "deep" / "Draft_PRD.md").write_text("x\n")
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert len(world.launches()) == 1 and world.launches()[0][2] == SEAT


def _second_worktree(world: World) -> Path:
    wt = world.tmp / "wt2"
    _git(world.root, "worktree", "add", "-q", "-b", "side", str(wt))
    return wt


@pytest.mark.parametrize("where", ["tracked", "untracked"])
def test_dirty_second_worktree(world: World, where: str) -> None:
    """A dirty second worktree of a root blocks every seat."""
    wt = _second_worktree(world)
    if where == "tracked":
        (wt / "README").write_text("changed\n")
    else:
        (wt / "new.txt").write_text("x\n")
    world.ps([lead(), seat(), spec_seat(tokens=190000)])
    result = world.run(apply=True)
    held = NOT_ATTRIBUTED % ("README" if where == "tracked" else "new.txt", wt)
    assert_no_restart(world, result, held)
    assert f"reason={held}" in world.line_for(SPEC_SEAT)


def test_spec_active_in_second_worktree(world: World) -> None:
    """spec/active/ work in a second worktree blocks the spec seats only (R8)."""
    wt = _second_worktree(world)
    (wt / "spec" / "active").mkdir(parents=True, exist_ok=True)
    (wt / "spec" / "active" / "SuperPRD.md").write_text("x\n")
    world.ps([lead(), seat(), spec_seat(tokens=300000)])
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert len(world.launches()) == 1 and world.launches()[0][2] == SEAT
    assert f"reason=spec/active work in {wt} (spec seats only)" in world.line_for(SPEC_SEAT)


def test_clean_second_worktree_and_prunable_one(world: World) -> None:
    """A clean worktree passes and a prunable one is skipped."""
    _second_worktree(world)
    gone = world.tmp / "wt3"
    _git(world.root, "worktree", "add", "-q", "-b", "gone", str(gone))
    for p in sorted(gone.rglob("*"), reverse=True):
        p.unlink() if p.is_file() or p.is_symlink() else p.rmdir()
    gone.rmdir()  # git now marks it prunable, so the guard skips it
    result = world.run(apply=True)
    assert result.returncode == 0, result.stdout
    assert len(world.launches()) == 1


def test_second_root_not_a_repo(world: World) -> None:
    """A --project-root that is not a git repo means unknown."""
    plain = world.tmp / "plain"
    plain.mkdir()
    world.roots.append(plain)
    assert_no_restart(world, world.run(apply=True), f"unknown: {plain}")


# --- one per tick, the re-read and the plan --------------------------------------------------


def test_two_candidates_only_the_largest(world: World) -> None:
    """Only the seat with the most tokens is restarted."""
    world.ps([lead(), seat(tokens=200000), node("build.audit", OTHER, 300000)])
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    launches = world.launches()
    assert len(launches) == 1 and launches[0][2] == OTHER
    assert "action=restart" in world.line_for(OTHER)
    assert "action=skip reason=one restart per tick" in world.line_for(SEAT)


def test_reread_shows_running(world: World) -> None:
    """A seat that turns busy on the re-read is left alone."""
    world.ps([lead(), seat(state="running")], n=2)
    result = world.run(apply=True)
    assert_no_restart(world, result, "changed on re-read (busy")
    assert not any("--plan" in c for c in world.calls)


def test_reread_without_the_seat(world: World) -> None:
    """A seat missing from the re-read is left alone."""
    world.ps([lead()], n=2)
    assert_no_restart(world, world.run(apply=True), "changed on re-read")


@pytest.mark.parametrize("plan", ['{"launchable": false}', "{}", "not json"])
def test_plan_not_launchable(world: World, plan: str) -> None:
    """A plan without launchable: true means no launch."""
    world.put("plan.json", plan)
    assert_no_restart(world, world.run(apply=True), "not launchable")
    p = next(c for c in world.calls if "--plan" in c)
    assert p == ["seat", "launch", SEAT, "--fresh", "--stop", "--plan", "--json"]


@pytest.mark.parametrize("apply", [True, False], ids=["apply", "dry-run"])
def test_plan_always_carries_stop(world: World, apply: bool) -> None:
    """Ruling P17: the preview mirrors the real launch, so no plan argv lacks --stop."""
    world.run(apply=apply)
    plans = [c for c in world.calls if "--plan" in c]
    assert len(plans) == 1
    assert all("--stop" in c and "--fresh" in c for c in plans)


def test_launch_fails(world: World) -> None:
    """A failed launch exits 1 and sends no note."""
    world.put("launch.exit", "1")
    result = world.run(apply=True)
    assert result.returncode == 1
    assert len(world.launches()) == 1
    assert world.sends() == []
    assert "action=failed reason=launch exited 1" in world.line_for(SEAT)


def test_note_fails(world: World) -> None:
    """A failed note after a restart exits 1."""
    world.put("send.exit", "1")
    result = world.run(apply=True)
    assert result.returncode == 1
    assert any("action=restart" in ln for ln in world.log_lines)
    assert any(f"action=failed reason=note to {LEAD} exited 1" in ln for ln in world.log_lines)


def test_held_lock(world: World) -> None:
    """A held lock skips the tick without calling rig."""
    lock = world.home / ".hacf" / RIG / "context-guard.lock"
    lock.parent.mkdir(parents=True)
    with open(lock, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = world.run(apply=True)
    assert result.returncode == 0
    assert world.calls == []
    assert "reason=another guard run" in result.stdout


# --- usage, README, the shipped file ---------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (["--project-root", ".", "--caps", "CAPS"], {}),
        (["--rig", RIG, "--caps", "CAPS"], {}),
        (["--rig", RIG, "--project-root", "."], {}),
        (["--rig", RIG, "--project-root", ".", "--apply"], {"HACF_CTX_MAX": "250000"}),
    ],
    ids=["no-rig", "no-root", "no-caps", "apply-no-caps"],
)
def test_usage_exit_2(world: World, args: list[str], env: dict) -> None:
    """Usage errors, a missing --caps above all, exit 2 before any rig call.

    The v0.6.3 max-abc and max-zero cases left with HACF_CTX_MAX (OPR.99.0.8.1 MR 3): the
    variable is no longer read, and test_hacf_ctx_max_is_ignored covers it being set.
    """
    args = [str(world.caps) if a == "CAPS" else a for a in args]
    result = subprocess.run(
        ["bash", str(GUARD), *args],
        env=dict(world.env, **env),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2
    assert "usage: context-guard.sh --rig" in result.stderr
    assert world.calls == []


def test_readme_documents_the_host_line() -> None:
    """The README carries the per-rig host line template once, then the hacf worked example."""
    text = README.read_text()
    assert text.count(HOST_LINE) == 1
    line = next(ln for ln in text.splitlines() if 'context-guard.sh" --rig' in ln)
    assert line.strip() == HOST_LINE
    assert line.count("--apply") == 1 and line.count("--rig <rig>") == 1
    assert text.count(HOST_EXAMPLE) == 1
    assert line.count("--caps") == 1
    assert HOST_COMMENT in text
    files = text.split("## Files", 1)[1]
    assert "bin/context-guard.sh" in files and "caps.yml" in files


def test_guard_is_executable() -> None:
    """The shipped script has the owner execute bit."""
    assert GUARD.stat().st_mode & stat.S_IXUSR


# --- v0.6.4: per-role caps, the stale-sample rule, root attribution (OPR.99.0.8.1) ---------

SAMPLED_AT = "2026-11-24T03:00:00.250Z"
SAMPLED_EPOCH = 1795489200.25  # SAMPLED_AT as epoch seconds
FAILED_HEADER = "# Failed Workflows\n\nThe workflows that failed, newest first.\n"


def stale_node(
    w: World,
    logical: str,
    session: str,
    tokens: int,
    *,
    offset: float = -10.0,
    sid: str = "11111111-2222-3333-4444-555555555555",
    name: str | None = None,
    create: bool = True,
    sampled_at: str | None = SAMPLED_AT,
    token: str | None = "same",
    **kw,
) -> dict:
    """An idle seat whose sample is not fresh; its transcript's mtime is sampledAt + offset.

    The seat's resumeToken equals the sample's session id (token="same"); pass a string to
    differ, or None for no resumeToken (OPR.99.0.19.4).
    """
    tdir = w.tmp / "transcripts" / session
    tdir.mkdir(parents=True, exist_ok=True)
    path = tdir / (name or sid + ".jsonl")
    if create:
        path.write_text('{"type": "user"}\n')
        os.utime(path, (SAMPLED_EPOCH + offset, SAMPLED_EPOCH + offset))
    usage = {
        "availability": "known",
        "fresh": False,
        "totalInputTokens": tokens,
        "transcriptPath": str(path),
        "sessionId": sid,
    }
    if sampled_at is not None:
        usage["sampledAt"] = sampled_at
    if token == "same":
        token = sid
    if token is not None:
        kw["resumeToken"] = token
    return node(logical, session, tokens, fresh=False, contextUsage=usage, **kw)


def real_layout(w: World) -> Path:
    """Replace the world's root with one laid out like HACF's main checkout."""
    root = w.tmp / "hacf-main"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "README").write_text("x\n")
    (root / ".gitignore").write_text("/spec/\n")
    _git(root, "add", "README", ".gitignore")
    _git(root, "commit", "-q", "-m", "init")
    (root / "spec" / "active").mkdir(parents=True)
    (root / "spec" / "active" / "FAILED_WORKFLOWS.md").write_text(FAILED_HEADER)
    w.root = root
    w.roots = [root]
    return root


def audit_stale(w: World, tokens: int = 300000, **kw) -> dict:
    """build-audit, idle, stale sample, transcript 10 s older than the sample."""
    return stale_node(w, "build.audit", OTHER, tokens, **kw)


def test_epoch_constant() -> None:
    """SAMPLED_EPOCH is SAMPLED_AT."""
    from datetime import datetime

    when = datetime.fromisoformat(SAMPLED_AT.replace("Z", "+00:00"))
    assert when.timestamp() == SAMPLED_EPOCH


def test_real_layout_stale_unchanged_would_restart(world: World) -> None:
    """Gitignored /spec/ + FAILED_WORKFLOWS.md, idle over-cap audit, stale-but-unchanged sample."""
    real_layout(world)
    world.caps = write_caps(world.tmp / "caps-real", caps_doc(audit=250000))
    world.ps([lead(), audit_stale(world)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    line = world.line_for(OTHER)
    assert "action=would-restart" in line and "max=250000" in line
    assert f"stale sample, transcript unchanged since {SAMPLED_AT}" in line
    assert world.launches() == []


def test_failed_workflows_exempt_only_at_top_level(world: World) -> None:
    """A FAILED_WORKFLOWS.md deeper in spec/active/ is spec work like any other file."""
    root = real_layout(world)
    (root / "spec" / "active" / "old").mkdir()
    (root / "spec" / "active" / "old" / "FAILED_WORKFLOWS.md").write_text(FAILED_HEADER)
    world.ps([lead(), spec_seat()])
    reason = f"spec/active work in {root} (spec seats only)"
    assert_no_restart(world, world.run(apply=True), reason, SPEC_SEAT)


def test_real_layout_draft_blocks_spec_seats_only(world: World) -> None:
    """A Phase-1 draft in spec/active/: build-audit would restart, spec-resolve skips."""
    root = real_layout(world)
    (root / "spec" / "active" / "Draft_PRD.md").write_text("# Draft\n")
    resolve = stale_node(world, "spec.resolve", SPEC_SEAT, 310000, profile="resolve")
    world.ps([lead(), audit_stale(world), resolve])
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert "action=would-restart" in world.line_for(OTHER)
    line = world.line_for(SPEC_SEAT)
    assert f"action=skip reason=spec/active work in {root} (spec seats only)" in line


def test_real_layout_untracked_blocks_everyone(world: World) -> None:
    """An untracked, non-ignored notes.txt blocks every candidate."""
    root = real_layout(world)
    (root / "notes.txt").write_text("x\n")
    resolve = stale_node(world, "spec.resolve", SPEC_SEAT, 310000, profile="resolve")
    world.ps([lead(), audit_stale(world), resolve])
    result = world.run(apply=True)
    assert_no_restart(world, result, NOT_ATTRIBUTED % ("notes.txt", root), OTHER)
    assert f"reason={NOT_ATTRIBUTED % ('notes.txt', root)}" in world.line_for(SPEC_SEAT)


def test_reread_applies_attribution(world: World) -> None:
    """A draft that appears before the re-read blocks a spec seat chosen on the first read."""
    root = real_layout(world)
    world.ps([lead(), stale_node(world, "spec.resolve", SPEC_SEAT, 310000)])
    # the fake rig writes the draft on its second ps answer: serve ps2 only after it exists
    draft = root / "spec" / "active" / "Draft_PRD.md"
    hook = world.tmp / "bin" / "rig"
    hook.write_text(
        FAKE_RIG.replace(
            'if argv[:1] == ["ps"]:\n',
            'if argv[:1] == ["ps"]:\n'
            "    if os.path.exists(os.path.join(d, 'ps.count')):\n"
            f"        open({str(draft)!r}, 'w').write('x')\n",
            1,
        )
    )
    result = world.run(apply=True)
    assert_no_restart(world, result, "changed on re-read (spec/active work in", SPEC_SEAT)


def test_transcript_grew(world: World) -> None:
    """A transcript written 10 s after the sample blocks the seat."""
    world.ps([lead(), audit_stale(world, offset=10.0)])
    assert_no_restart(world, world.run(apply=True), "transcript grew since sample", OTHER)


def test_transcript_within_slack(world: World) -> None:
    """An mtime 1.5 s after sampledAt is inside the 2 s tolerance."""
    world.ps([lead(), audit_stale(world, offset=1.5)])
    world.run()
    assert "action=would-restart" in world.line_for(OTHER)


@pytest.mark.parametrize(
    "kw",
    [
        {"name": "other-session.jsonl"},
        {"create": False},
        {"sampled_at": None},
        {"sampled_at": "2026-11-24 03:00:00"},
    ],
    ids=["basename", "missing-file", "no-sampledAt", "bad-sampledAt"],
)
def test_transcript_unknown(world: World, kw: dict) -> None:
    """An unidentifiable transcript or sample time blocks the seat."""
    world.ps([lead(), audit_stale(world, **kw)])
    assert_no_restart(world, world.run(apply=True), "transcript unknown", OTHER)


def test_stale_sample_needs_idle_and_known(world: World) -> None:
    """The stale rule does not lift the idle, activity-stale or availability rules."""
    busy = audit_stale(world, state="running")
    world.ps([lead(), busy])
    assert_no_restart(world, world.run(apply=True), "busy (agentActivity.state=running)", OTHER)


@pytest.mark.parametrize(
    ("logical", "session", "tokens", "restarts"),
    [
        ("build.execute", SEAT, 300000, False),
        ("build.execute", SEAT, 300001, True),
        ("desk.scribe", "desk-scribe@hacf", 150000, False),
        ("desk.scribe", "desk-scribe@hacf", 150001, True),
    ],
    ids=["execute-at", "execute-over", "scribe-at", "scribe-over"],
)
def test_role_caps(world: World, logical: str, session: str, tokens: int, restarts: bool) -> None:
    """Each seat is held to its own role's cap from --caps (synthetic caps, OPR.99.0.10.1)."""
    world.caps = write_caps(world.tmp / "rolecaps", caps_doc(execute=300000, scribe=150000))
    world.ps([lead(), node(logical, session, tokens)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    line = world.line_for(session)
    cap = tokens if not restarts else tokens - 1
    assert f"max={cap}" in line
    if restarts:
        assert "action=would-restart" in line
        assert f"{tokens} input tokens > {cap}" in line
    else:
        assert f"action=skip reason=under the cap ({tokens} <= {cap})" in line


def test_planned_handover_profile(world: World) -> None:
    """A lead-profile seat that is not orch.lead is never restarted."""
    world.ps([lead(), node("orch.second", "orch-second@hacf", 900000, profile="lead")])
    result = world.run(apply=True)
    assert_no_restart(world, result, "planned handover seat (never restarted)", "orch-second@hacf")


@pytest.mark.parametrize("profile", ["janitor", ""])
def test_unknown_profile(world: World, profile: str) -> None:
    """A profile with no cap is left alone."""
    world.ps([lead(), seat(profile=profile)])
    assert_no_restart(world, world.run(apply=True), "unknown: no cap for profile", SEAT)


def test_no_profile(world: World) -> None:
    """A node without a profile is left alone."""
    n = seat()
    del n["profile"]
    world.ps([lead(), n])
    assert_no_restart(world, world.run(apply=True), "unknown: no cap for profile None", SEAT)


def test_caps_missing_a_role(world: World) -> None:
    """A caps file missing scribe exits 2 with one stderr line, before any rig call."""
    doc = caps_doc()
    del doc["seats"]["scribe"]
    world.caps = write_caps(world.tmp / "caps-noscribe", doc)
    result = world.run(apply=True)
    assert result.returncode == 2
    err = result.stderr.strip().splitlines()
    assert len(err) == 1 and "scribe" in err[0]
    assert world.calls == []


def test_hacf_ctx_max_is_ignored(world: World) -> None:
    """HACF_CTX_MAX set: one note line per tick, the caps still decide, the run continues."""
    world.caps = write_caps(world.tmp / "caps250", caps_doc(execute=250000))
    result = world.run(env={"HACF_CTX_MAX": "abc"})
    assert result.returncode == 0, result.stderr
    notes = [
        ln for ln in world.log_lines if "note=HACF_CTX_MAX ignored; caps come from --caps" in ln
    ]
    assert len(notes) == 1
    assert "under the cap (200000 <= 250000)" in world.line_for(SEAT)


def test_shipped_guard_needs_caps() -> None:
    """The shipped script names --caps in its usage and never reads HACF_CTX_MAX for a cap."""
    text = GUARD.read_text()
    assert "--caps <file>" in text
    assert 'environ.get("HACF_CTX_MAX"' not in text


# --- v0.6.4: checkpoint watchdogs (OPR.99.0.8.2) ----------------------------------------------

SHIPPED_CAPS = REPO_ROOT / "openrig" / "hacf" / "caps.yml"
EXEC_MSG = (
    "context-guard checkpoint: your context passed 300000 tokens (openrig/hacf/caps.yml). "
    "Finish the step you are on. Do not commit and do not stash. Write a checkpoint note: "
    "python3 .agents/scripts/hyper_lore.py note --mission <your mission dir> with the tasks done, "
    "the next task, the files touched and <base>. Tell orch-lead in one line that you are ready "
    "for a fresh launch, then end your turn. If you already wrote the note for this slice, "
    "ignore this."
)
LEAD_MSG = (
    "context-guard handover: your context passed 350000 tokens (openrig/hacf/caps.yml). "
    "First check whether you compacted recently (your context fell since the last warning): "
    "if so, keep your state block current and hand over only if the person or the lead asks. "
    "At your next durable point, plan your handover (openrig-core "
    "retiring-and-inheriting-a-seat). The guard never restarts you."
)


def registers(w: World) -> list[list[str]]:
    """The watchdog register calls."""
    return [c for c in w.calls if c[:2] == ["watchdog", "register"]]


def arg(argv: list[str], flag: str) -> str:
    """The value after a flag."""
    return argv[argv.index(flag) + 1]


def job(session: str, job_id: str, state: str = "active", policy: str = "context-usage-threshold"):
    """One compact `rig watchdog list --json` entry."""
    return {
        "jobId": job_id,
        "policy": policy,
        "targetSession": session,
        "intervalSeconds": 300,
        "state": state,
        "bindingState": "bound",
    }


@pytest.fixture
def armw(world: World) -> World:
    """The world with the shipped caps and a full team: lead, execute (under its cap), the rest."""
    world.caps = SHIPPED_CAPS
    world.ps(
        [
            lead(),
            seat(tokens=100000),
            node("build.audit", OTHER, 100000),
            node("desk.scribe", "desk-scribe@hacf", 100000),
            node("spec.architect", "spec-architect@hacf", 100000),
            node("spec.red-team", "spec-red-team@hacf", 100000),
            node("spec.resolve", "spec-resolve@hacf", 100000),
        ]
    )
    return world


def test_arm_registers_one_per_checkpoint_seat(armw: World) -> None:
    """No jobs + --apply: exactly two registers, thresholds and messages from caps.yml."""
    # synthetic caps (OPR.99.0.10.1): the shipped values are pinned by test_caps.py alone
    armw.caps = write_caps(armw.tmp / "armcaps", caps_doc(execute=300000, lead=350000))
    result = armw.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    regs = registers(armw)
    assert len(regs) == 2
    by_target = {arg(r, "--target-session"): r for r in regs}
    assert set(by_target) == {SEAT, LEAD}
    for target, cap, msg in ((SEAT, "300000", EXEC_MSG), (LEAD, "350000", LEAD_MSG)):
        r = by_target[target]
        assert arg(r, "--policy") == "context-usage-threshold"
        assert arg(r, "--threshold-tokens") == cap
        assert arg(r, "--interval-seconds") == "300"
        assert arg(r, "--registered-by") == LEAD
        assert arg(r, "--message") == msg
        assert r[-1] == "--json"
    arms = [ln for ln in armw.log_lines if "action=arm " in ln]
    assert len(arms) == 2
    assert any(f"seat={SEAT} " in ln and "reason=registered at 300000" in ln for ln in arms)
    assert any(f"seat={LEAD} " in ln and "reason=registered at 350000" in ln for ln in arms)
    # arming comes before the restart logic, and nothing is launched from it
    first_reg = next(i for i, c in enumerate(armw.calls) if c[:2] == ["watchdog", "register"])
    assert not any(c[:2] == ["queue", "list"] for c in armw.calls[:first_reg])
    assert armw.launches() == [] and armw.sends() == []


def test_arm_dry_run_would_arm(armw: World) -> None:
    """Without --apply: no register, two would-arm lines."""
    result = armw.run("--arm-checkpoints")
    assert result.returncode == 0, result.stderr
    assert registers(armw) == []
    lines = [ln for ln in armw.log_lines if "action=would-arm" in ln]
    assert len(lines) == 2
    assert {ln.split(" seat=", 1)[1].split(" ", 1)[0] for ln in lines} == {SEAT, LEAD}


def test_arm_is_idempotent(armw: World) -> None:
    """One active job per seat: no register, two checkpoint-armed lines."""
    armw.put("watchdog-list.json", json.dumps([job(SEAT, "wd-1"), job(LEAD, "wd-2")]))
    result = armw.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert registers(armw) == []
    assert any(
        f"seat={SEAT} " in ln and "reason=checkpoint armed wd-1" in ln for ln in armw.log_lines
    )
    assert any(
        f"seat={LEAD} " in ln and "reason=checkpoint armed wd-2" in ln for ln in armw.log_lines
    )


def test_arm_reports_duplicates(armw: World) -> None:
    """Two active jobs for execute: reported, none added for it; the lead still gets its one."""
    armw.put("watchdog-list.json", json.dumps([job(SEAT, "wd-1"), job(SEAT, "wd-3")]))
    result = armw.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    regs = registers(armw)
    assert [arg(r, "--target-session") for r in regs] == [LEAD]
    assert any(
        f"seat={SEAT} " in ln and "reason=duplicate checkpoint jobs wd-1,wd-3" in ln
        for ln in armw.log_lines
    )


@pytest.mark.parametrize(
    "jobs",
    [
        [job(SEAT, "wd-old", state="stopped"), job(LEAD, "wd-2")],
        [job(SEAT, "wd-p", policy="periodic-reminder"), job(LEAD, "wd-2")],
        [job("other@hacf", "wd-o"), job(LEAD, "wd-2")],
    ],
    ids=["stopped", "other-policy", "other-target"],
)
def test_arm_ignores_non_matching_jobs(armw: World, jobs: list) -> None:
    """A stopped job, another policy or another target does not count: execute registers."""
    armw.put("watchdog-list.json", json.dumps(jobs))
    result = armw.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert [arg(r, "--target-session") for r in registers(armw)] == [SEAT]


@pytest.mark.parametrize(("text", "code"), [("[]", "1"), ("not json", "0"), ('{"a": 1}', "0")])
def test_arm_list_unreadable(world: World, text: str, code: str) -> None:
    """An unreadable list arms nothing, logs unknown, and the restart logic still runs."""
    world.put("watchdog-list.json", text)
    world.put("watchdog-list.exit", code)
    # the default world: execute at 200000 over the 150000 test cap
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert registers(world) == []
    assert any(
        "seat=- tokens=- max=- action=skip reason=unknown: watchdog list unreadable" in ln
        for ln in world.log_lines
    )
    assert len(world.launches()) == 1


def test_arm_register_fails(armw: World) -> None:
    """A failed register logs failed and the run exits 1."""
    armw.put("watchdog-register.exit", "1")
    result = armw.run("--arm-checkpoints", apply=True)
    assert result.returncode == 1
    failed = [
        ln for ln in armw.log_lines if "action=failed reason=watchdog register exited 1" in ln
    ]
    assert len(failed) == 2


def test_arm_register_fails_restart_still_runs(world: World) -> None:
    """A failed register does not stop the tick's restart; the exit is still 1."""
    world.put("watchdog-register.exit", "1")
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 1
    assert len(world.launches()) == 1


def test_arm_only_checkpoint_seats(armw: World) -> None:
    """audit, scribe and the spec seats never get a register."""
    armw.run("--arm-checkpoints", apply=True)
    targets = {arg(r, "--target-session") for r in registers(armw)}
    assert targets == {SEAT, LEAD}


def test_arm_skips_a_stopped_seat(armw: World) -> None:
    """A checkpoint seat that is not running gets no register."""
    armw.ps([lead(), seat(tokens=100000, lifecycleState="stopped")])
    armw.run("--arm-checkpoints", apply=True)
    assert [arg(r, "--target-session") for r in registers(armw)] == [LEAD]


def test_no_flag_no_watchdog_call(armw: World) -> None:
    """Without --arm-checkpoints the guard makes no watchdog call at all."""
    armw.run(apply=True)
    assert not [c for c in armw.calls if c[:1] == ["watchdog"]]


GUIDANCE = REPO_ROOT / "openrig" / "hacf" / "agents" / "hacf" / "guidance"


def section(path: Path, heading: str) -> list[str]:
    """The lines of one `## ` section, heading excluded, up to the next `## `."""
    lines = path.read_text().splitlines()
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = lines[start:end]
    while body and not body[-1].strip():
        body.pop()
    return body


def test_execute_guidance_checkpoint_section() -> None:
    """execute.md: no commit or stash, the NOTES note, the one line to the lead; <= 15 lines."""
    body = section(GUIDANCE / "execute.md", "## Context checkpoint")
    assert 0 < len(body) <= 15
    text = " ".join(body)
    assert "context-guard checkpoint" in text
    assert "Do not commit, stash or `git add`" in text
    assert "`Start..<commit>`" in text
    assert "hyper_lore.py note --mission" in text
    assert "ready for a fresh launch" in text and "orch-lead" in text


def test_lead_guidance_prompts_section() -> None:
    """lead.md: wait for idle, relaunch the builder fresh, the row stays; own handover; <= 15."""
    body = section(GUIDANCE / "lead.md", "## Checkpoint and handover prompts")
    assert 0 < len(body) <= 15
    text = " ".join(body)
    assert (
        'rig seat launch build-execute@<rig> --fresh --stop --reason "context checkpoint"' in text
    )
    assert "idle" in text and "in-progress" in text and "NOTES.md" in text
    assert "retiring-and-inheriting-a-seat" in text and "never restarts you" in text


def test_guard_names_watchdog_stop_only_in_rearm() -> None:
    """The shipped guard never updates a watchdog and stops one at one call site: the re-arm."""
    code = GUARD.read_text()
    assert '"watchdog", "update"' not in code
    assert code.count('"watchdog", "stop"') == 1
    start = code.index("    def rearm_checkpoint(")
    end = code.index("\n    def ", start + 1)
    assert '"watchdog", "stop"' in code[start:end]


# --- OPR.99.0.10.8: the guard per rig (R40) ----------------------------------------------------

DEMO = "demo-hacf"  # a stand-in rig name


def test_readme_host_line_is_per_rig() -> None:
    """MR 1: one line per HACF rig, named as rig whoami reports it; arming is per rig."""
    flat = " ".join(README.read_text().split())
    assert "one line per HACF rig on the host" in flat
    assert "as `rig whoami --json` reports it" in flat
    assert "`--arm-checkpoints` registers **per rig**" in flat
    assert "arms jobs for that rig's seats only" in flat
    assert "the operator's step, under the standing policy" in flat


def test_guard_runs_per_rig_beside_hacf(world: World) -> None:
    """--rig demo-hacf beside hacf: its own state dir, only its seats armed, hacf untouched."""
    hacf_state = world.home / ".hacf" / RIG
    hacf_state.mkdir(parents=True)
    (hacf_state / "context-guard.log").write_text("hacf line\n")
    before = {p.name: p.read_bytes() for p in hacf_state.iterdir()}
    demo_lead, demo_seat = f"orch-lead@{DEMO}", f"build-execute@{DEMO}"
    world.ps([node("orch.lead", demo_lead, 50000), node("build.execute", demo_seat, 100000)])
    # hacf's own checkpoint jobs are active; they must neither count for nor block demo-hacf
    world.put("watchdog-list.json", json.dumps([job(SEAT, "wd-h1"), job(LEAD, "wd-h2")]))
    caps = write_caps(world.tmp / "democaps", caps_doc(execute=300000, lead=350000))
    args = ["bash", str(GUARD), "--rig", DEMO, "--project-root", str(world.root)]
    args += ["--caps", str(caps), "--arm-checkpoints", "--apply"]
    result = subprocess.run(args, env=world.env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    demo_state = world.home / ".hacf" / DEMO
    assert (demo_state / "context-guard.log").is_file()
    assert any(
        f"rig={DEMO} " in ln for ln in (demo_state / "context-guard.log").read_text().splitlines()
    )
    ps_calls = [c for c in world.calls if c[:1] == ["ps"]]
    assert ps_calls and all(arg(c, "--rig") == DEMO for c in ps_calls)
    regs = registers(world)
    assert {arg(r, "--target-session") for r in regs} == {demo_seat, demo_lead}
    assert all(arg(r, "--registered-by") == demo_lead for r in regs)
    assert {p.name: p.read_bytes() for p in hacf_state.iterdir()} == before


# --- seat config: caps through seat-config.py (v0.6.6, OPR.99.0.11.6) ------------------------

SEAT_CONFIG = REPO_ROOT / "openrig" / "hacf" / "seat-config.yml"
INVALID_OVERRIDES = "seats:\n  execute:\n    modle: claude-opus-5-5\n"


def with_seat_config(w: World, overrides: str | None = None) -> None:
    """Put the shipped seat-config.yml (and an overrides.yml) beside the world's caps file."""
    (w.caps.parent / "seat-config.yml").write_text(SEAT_CONFIG.read_text())
    if overrides is not None:
        (w.caps.parent / "overrides.yml").write_text(overrides)


def alert_creates(w: World) -> list[list[str]]:
    """The `rig queue create` calls the fake received."""
    return [c for c in w.calls if c[:2] == ["queue", "create"]]


def markers(w: World) -> list[Path]:
    """The alert markers under the world's HOME."""
    where = w.home / ".hacf" / RIG / "guard-alerts"
    return sorted(where.iterdir()) if where.exists() else []


def test_f_a_cap_override_is_the_cap_the_guard_acts_on(world: World) -> None:
    """(f) With seat-config.yml, an overrides.yml cap decides: 200000 is over 150000, not 300000."""
    with_seat_config(world, "seats:\n  execute:\n    cap_tokens: 300000\n")
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert world.launches() == [] and world.sends() == []
    line = world.line_for(SEAT)
    assert "max=300000" in line and "action=skip" in line
    assert any(
        "note=caps_source=resolved non-default: execute.cap_tokens=override" in ln
        for ln in world.log_lines
    ), world.log_lines
    # the same seat without the override restarts at the default cap
    (world.tmp / "plain").mkdir()
    plain = World(world.tmp / "plain")
    with_seat_config(plain)
    assert plain.run(apply=True).returncode == 0
    assert len(plain.launches()) == 1
    assert any(ln.endswith("note=caps_source=resolved") for ln in plain.log_lines), plain.log_lines


def test_h_without_seat_config_the_caps_file_is_read_as_before(world: World) -> None:
    """(h) No seat-config.yml: no caps_source note (lead ruling P39), as before."""
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert not any("caps_source" in ln for ln in world.log_lines)
    assert len(world.launches()) == 1


def test_g_an_invalid_overrides_runs_on_defaults_and_alerts_once(world: World) -> None:
    """R70 (TJ P8 = A): defaults, a refusal line, two rows and one marker; a second run is quiet."""
    with_seat_config(world, INVALID_OVERRIDES)
    first = world.run(apply=True)
    assert first.returncode == 0, first.stderr
    assert len(world.launches()) == 1  # it ran on HACF's defaults (150000) and acted on them
    assert any(
        "note=caps_source=defaults (seat config refused: overrides.yml: seats.execute.modle" in ln
        for ln in world.log_lines
    ), world.log_lines
    creates = alert_creates(world)
    assert [c[c.index("--destination") + 1] for c in creates] == [
        f"orch-lead@{RIG}",
        "operator-agent@kernel",
    ]
    for call in creates:
        summary = call[call.index("--summary") + 1]
        assert summary == (
            "context-guard: overrides.yml invalid (overrides.yml: seats.execute.modle);"
            " running on HACF defaults"
        )
    assert len(markers(world)) == 1
    world.put("ps.json", json.dumps([lead(), seat()]))
    second = world.run(apply=True)
    assert second.returncode == 0
    assert len(alert_creates(world)) == 2 and len(markers(world)) == 1


def test_g_a_failed_alert_makes_no_marker_and_retries(world: World) -> None:
    """A failing `rig queue create` is no alert: no marker, and the next tick tries again."""
    with_seat_config(world, INVALID_OVERRIDES)
    world.put("queue-create.exit", "1")
    assert world.run(apply=True).returncode == 0
    assert len(alert_creates(world)) == 2 and markers(world) == []
    (world.fake / "queue-create.exit").unlink()
    assert world.run(apply=True).returncode == 0
    assert len(alert_creates(world)) == 4 and len(markers(world)) == 1


def test_g_dry_run_alerts_nobody(world: World) -> None:
    """Without --apply the guard prints the would-alert line and writes nothing."""
    with_seat_config(world, INVALID_OVERRIDES)
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert alert_creates(world) == [] and markers(world) == []
    assert any(
        "note=would alert: context-guard: overrides.yml invalid" in ln for ln in world.log_lines
    )


def test_g_a_different_refusal_alerts_again(world: World) -> None:
    """The marker is the sha256 of the full refusal text: a new error is a new alert."""
    with_seat_config(world, INVALID_OVERRIDES)
    world.run(apply=True)
    (world.caps.parent / "overrides.yml").write_text("seats:\n  execute:\n    effort: loud\n")
    world.put("ps.json", json.dumps([lead(), seat()]))
    world.run(apply=True)
    assert len(alert_creates(world)) == 4 and len(markers(world)) == 2


# --- v0.6.9: attribution by resumeToken, sidecar fallback, unknown alert (OPR.99.0.19.4) ---

import datetime as _dt  # noqa: E402


def usage_dir(w: World) -> Path:
    """The synthetic OpenRig context-usage directory, handed to the guard by env."""
    d = w.tmp / "context-usage"
    d.mkdir(exist_ok=True)
    w.env["HACF_CONTEXT_USAGE_DIR"] = str(d)
    return d


def sidecar(
    w: World,
    filename: str,
    sid: str,
    tokens: int,
    *,
    offset: float = -10.0,
    sampled_at: str = SAMPLED_AT,
) -> Path:
    """One sidecar sample (the keys OpenRig's collector writes) with its transcript beside it."""
    tpath = w.tmp / "sidecar-transcripts" / (sid + ".jsonl")
    tpath.parent.mkdir(exist_ok=True)
    tpath.write_text('{"type": "user"}\n')
    os.utime(tpath, (SAMPLED_EPOCH + offset, SAMPLED_EPOCH + offset))
    path = usage_dir(w) / filename
    path.write_text(
        json.dumps(
            {
                "session_id": sid,
                "session_name": "someone-else@hacf",
                "sampled_at": sampled_at,
                "transcript_path": str(tpath),
                "context_window": {"total_input_tokens": tokens},
            }
        )
    )
    return path


def lost_sample_node(w: World, token: str | None, tokens: int = 300000, **kw) -> dict:
    """An idle audit seat whose own contextUsage is not known (availability != known)."""
    n = node(
        "build.audit",
        OTHER,
        tokens,
        contextUsage={"availability": "unknown", "fresh": False},
        lastActivityAt="2026-11-24T03:00:01.000Z",
        **kw,
    )
    if token is not None:
        n["resumeToken"] = token
    return n


def test_attribution_matching_stale_sample_is_capped_as_today(world: World) -> None:
    """MR 5 case 1: resumeToken equals the sample's session id and the transcript is unchanged."""
    world.ps([lead(), audit_stale(world)])
    world.caps = write_caps(world.tmp / "caps-a", caps_doc(audit=250000))
    world.run()
    line = world.line_for(OTHER)
    assert "action=would-restart" in line
    assert f"stale sample, transcript unchanged since {SAMPLED_AT}" in line


def test_attribution_mismatched_sample_is_unknown_and_never_capped(world: World) -> None:
    """MR 5 case 2: a sample of another session is unknown, even over the cap, even with --apply."""
    world.ps([lead(), audit_stale(world, token="99999999-0000-0000-0000-000000000000")])
    result = world.run(apply=True)
    assert_no_restart(
        world, result, "unknown: sample session differs from the seat's (resumeToken)", OTHER
    )


def test_attribution_no_resume_token_is_unknown(world: World) -> None:
    """MR 5 case 3: no resumeToken, no attribution."""
    world.ps([lead(), audit_stale(world, token=None)])
    result = world.run(apply=True)
    assert_no_restart(world, result, "unknown: no resumeToken (cannot attribute the sample)", OTHER)


def test_attribution_empty_sample_session_differs(world: World) -> None:
    """A sample with no session id cannot equal the token."""
    world.ps([lead(), audit_stale(world, sid="", token="abc")])
    assert_no_restart(world, world.run(apply=True), "unknown: sample session differs", OTHER)


def test_fresh_samples_are_unaffected(world: World) -> None:
    """MR 5 case 8: a fresh sample needs no resumeToken and restarts as before."""
    world.ps([lead(), seat(300000)])
    world.run()
    assert "action=would-restart" in world.line_for(SEAT)


def test_fallback_finds_a_sample_by_id_and_ignores_a_shared_file(world: World) -> None:
    """MR 5 case 4: match by session id; a shared folder-named sidecar of another id is ignored."""
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    sidecar(world, "shared-folder.json", "bbbbbbbb-1111-2222-3333-444444444444", 900000)
    sidecar(world, "audit-sample.json", sid, 300000)
    world.caps = write_caps(world.tmp / "caps-f", caps_doc(audit=250000))
    world.ps([lead(), lost_sample_node(world, sid)])
    world.run()
    line = world.line_for(OTHER)
    assert "action=would-restart" in line and "tokens=300000" in line
    assert "fallback sample audit-sample.json" in line


def test_fallback_without_a_match_is_unknown(world: World) -> None:
    """MR 5 case 5: only a file of another id, or no directory: unknown, never capped."""
    sidecar(world, "shared-folder.json", "bbbbbbbb-1111-2222-3333-444444444444", 900000)
    world.ps([lead(), lost_sample_node(world, "aaaaaaaa-1111-2222-3333-444444444444")])
    result = world.run(apply=True)
    assert_no_restart(world, result, "unknown (no attributable sample)", OTHER)


def test_fallback_needs_an_unchanged_transcript(world: World) -> None:
    """A matching sample whose transcript grew since it was taken is not used."""
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    sidecar(world, "x.json", sid, 300000, offset=30.0)
    world.ps([lead(), lost_sample_node(world, sid)])
    assert_no_restart(world, world.run(apply=True), "unknown (no attributable sample)", OTHER)


def test_fallback_needs_a_sample_not_older_than_the_last_activity(world: World) -> None:
    """A sample taken more than the slack before lastActivityAt is not current."""
    sid = "aaaaaaaa-1111-2222-3333-444444444444"
    sidecar(world, "x.json", sid, 300000, sampled_at="2026-11-24T02:00:00.000Z", offset=-10.0)
    world.ps([lead(), lost_sample_node(world, sid)])
    assert_no_restart(world, world.run(apply=True), "unknown (no attributable sample)", OTHER)


def unknown_node(w: World) -> dict:
    """An idle audit seat that cannot be attributed (no resumeToken)."""
    return audit_stale(w, token=None)


def write_unknown_since(w: World, minutes_ago: float, seat: str = OTHER) -> Path:
    """Seed the guard's state: this seat was first seen unknown minutes_ago."""
    when = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=minutes_ago)
    path = w.home / ".hacf" / RIG / "unknown-since.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({seat: {"since": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "reason": "x"}})
    )
    return path


def today_marker(w: World) -> Path:
    """The marker of today's unknown alert for the world's rig."""
    day = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
    return w.home / ".hacf" / RIG / "guard-alerts" / f"unknown-{RIG}-{day}"


def test_unknown_alert_not_before_the_threshold(world: World) -> None:
    """MR 5 case 6a: 59 minutes unknown is quiet; the first sight is recorded."""
    world.ps([lead(), unknown_node(world)])
    world.run(apply=True)
    state = json.loads((world.home / ".hacf" / RIG / "unknown-since.json").read_text())
    assert list(state) == [OTHER]
    write_unknown_since(world, 59)
    world.run(apply=True)
    assert alert_creates(world) == [] and not today_marker(world).exists()


def test_unknown_alert_fires_once_per_rig_per_day(world: World) -> None:
    """MR 5 case 6b: past the threshold, two rows and one marker; a second run is quiet."""
    world.ps([lead(), unknown_node(world)])
    write_unknown_since(world, 61)
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    creates = alert_creates(world)
    assert [c[c.index("--destination") + 1] for c in creates] == [
        f"orch-lead@{RIG}",
        "operator-agent@kernel",
    ]
    assert today_marker(world).exists()
    body_note = " ".join(creates[0])
    assert "300000" not in body_note
    world.run(apply=True)
    assert len(alert_creates(world)) == 2


def test_unknown_alert_body_names_seats_and_reasons_only(world: World) -> None:
    """The body (a temp file the fake never reads) is checked through the guard's own log note."""
    world.ps([lead(), unknown_node(world)])
    write_unknown_since(world, 61)
    world.run(apply=True)
    joined = "\n".join(world.log_lines)
    assert "note=alert raised for unknown" in joined
    assert "300000" not in joined.split("note=alert raised")[1]


def test_unknown_alert_dry_run_says_would_alert(world: World) -> None:
    """--dry-run logs `would alert unknown <rig>` and writes no marker and no row."""
    world.ps([lead(), unknown_node(world)])
    write_unknown_since(world, 61)
    world.run()
    assert any(f"would alert unknown {RIG}" in ln for ln in world.log_lines), world.log_lines
    assert alert_creates(world) == [] and not today_marker(world).exists()


def test_unknown_alert_threshold_is_configurable(world: World) -> None:
    """unknown_alert_minutes in the caps file moves the threshold."""
    doc = caps_doc()
    doc["unknown_alert_minutes"] = 5
    world.caps = write_caps(world.tmp / "caps-u", doc)
    world.ps([lead(), unknown_node(world)])
    write_unknown_since(world, 6)
    world.run(apply=True)
    assert len(alert_creates(world)) == 2


def test_unknown_state_survives_and_clears_a_known_seat(world: World) -> None:
    """MR 5 case 7: first-seen time persists across runs; a seat that becomes known is dropped."""
    world.ps([lead(), unknown_node(world)])
    world.run()
    path = world.home / ".hacf" / RIG / "unknown-since.json"
    first = json.loads(path.read_text())[OTHER]["since"]
    world.run()
    assert json.loads(path.read_text())[OTHER]["since"] == first
    world.ps([lead(), audit_stale(world)])
    world.run()
    assert json.loads(path.read_text()) == {}


def test_unknown_alert_failed_row_keeps_no_marker(world: World) -> None:
    """A failing `rig queue create` writes no marker; the next tick tries again."""
    world.ps([lead(), unknown_node(world)])
    write_unknown_since(world, 61)
    world.put("queue-create.exit", "1")
    world.run(apply=True)
    assert not today_marker(world).exists()
    (world.fake / "queue-create.exit").unlink()
    world.run(apply=True)
    assert today_marker(world).exists()


# --- v0.6.10: no context sample since launch (OPR.99.0.23.3) -------------------------------

NO_SAMPLE = "unknown: no context sample since launch"
LAUNCH_AFTER_SAMPLE = "2026-11-24T03:01:00.250Z"  # SAMPLED_AT + 60 s
LAUNCH_1S_AFTER_SAMPLE = "2026-11-24T03:00:01.250Z"  # SAMPLED_AT + 1 s
LAUNCH_SID = "cccccccc-1111-2222-3333-444444444444"


def unsampled_seat(w: World, state: str = "running", **kw) -> dict:
    """A launched build-execute seat (busy unless told) whose contextUsage is not known."""
    usage_dir(w)
    fields = {
        "startupCompletedAt": LAUNCH_AFTER_SAMPLE,
        "contextUsage": {"availability": "unknown", "fresh": False},
        "resumeToken": LAUNCH_SID,
    }
    fields.update(kw)
    return seat(state=state, **fields)


def known_usage(sampled_at: str = SAMPLED_AT) -> dict:
    """A known, fresh contextUsage sampled at sampled_at, under the cap."""
    return {"availability": "known", "fresh": True, "totalInputTokens": 1, "sampledAt": sampled_at}


def unknown_since(w: World) -> dict:
    """The guard's unknown record."""
    return json.loads((w.home / ".hacf" / RIG / "unknown-since.json").read_text())


def test_no_sample_since_launch_is_unknown_even_when_busy(world: World) -> None:
    """MR 5: a busy seat with no sample since its launch is recorded as unknown."""
    world.ps([lead(), unsampled_seat(world)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    state = unknown_since(world)
    assert list(state) == [SEAT], state
    assert state[SEAT]["reason"] == NO_SAMPLE
    assert "reason=busy (agentActivity.state=running)" in world.line_for(SEAT)


def test_no_sample_since_survives_busy_and_idle_ticks(world: World) -> None:
    """MR 5: the first-seen time holds across a busy tick and an idle tick."""
    path = write_unknown_since(world, 30, seat=SEAT)
    first = json.loads(path.read_text())[SEAT]["since"]
    world.ps([lead(), unsampled_seat(world)])
    world.run()
    assert unknown_since(world)[SEAT] == {"since": first, "reason": NO_SAMPLE}
    world.ps([lead(), unsampled_seat(world, state="idle")])
    world.run()
    assert unknown_since(world)[SEAT] == {"since": first, "reason": NO_SAMPLE}
    assert "reason=unknown (no attributable sample)" in world.log_lines[-1]


def test_no_sample_alert_names_the_cause_and_the_doc(world: World) -> None:
    """MR 5: past the threshold the alert body names the cause and OpenRig's doc."""
    world.ps([lead(), unsampled_seat(world)])
    write_unknown_since(world, 61, seat=SEAT)
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert len(alert_creates(world)) == 2 and today_marker(world).exists()
    assert any("note=alert raised for unknown" in ln for ln in world.log_lines), world.log_lines
    body = (world.fake / "bodies.log").read_text()
    assert "claude-status-line.md" in body
    assert "no context sample since launch" in body
    assert '("Feed both commands the same input")' in body
    assert body.index("No context sample since launch:") < body.index("Check each seat's")


@pytest.mark.parametrize("how", ["known-usage", "sidecar"])
def test_a_sample_since_launch_is_not_flagged(world: World, how: str) -> None:
    """MR 5: a known sample, or a sidecar of the resumeToken, taken at launch or later counts."""
    if how == "known-usage":
        n = unsampled_seat(world, startupCompletedAt=SAMPLED_AT, contextUsage=known_usage())
    else:
        n = unsampled_seat(world, startupCompletedAt=SAMPLED_AT)
        sidecar(world, "x.json", LAUNCH_SID, 1000)
    world.ps([lead(), n])
    world.run()
    assert unknown_since(world) == {}


def test_a_sample_older_than_launch_is_flagged(world: World) -> None:
    """MR 5: a sample 1 s before the launch belongs to the earlier occupant."""
    n = unsampled_seat(world, startupCompletedAt=LAUNCH_1S_AFTER_SAMPLE, contextUsage=known_usage())
    world.ps([lead(), n])
    world.run()
    assert unknown_since(world)[SEAT]["reason"] == NO_SAMPLE


@pytest.mark.parametrize(
    ("usage", "flagged"),
    [(known_usage(), False), ({"availability": "unknown", "fresh": False}, True)],
    ids=["known", "unknown"],
)
def test_no_launch_time_means_any_sample_counts(world: World, usage: dict, flagged: bool) -> None:
    """MR 5: without startupCompletedAt there is no time condition."""
    usage_dir(world)
    world.ps([lead(), seat(state="running", contextUsage=usage, resumeToken=LAUNCH_SID)])
    world.run()
    assert list(unknown_since(world)) == ([SEAT] if flagged else [])


def test_non_claude_and_stopped_seats_are_not_checked(world: World) -> None:
    """MR 5: only running claude-code seats are checked."""
    stopped = node(
        "build.audit",
        OTHER,
        startupCompletedAt=LAUNCH_AFTER_SAMPLE,
        contextUsage={"availability": "unknown", "fresh": False},
        lifecycleState="stopped",
    )
    world.ps([lead(), unsampled_seat(world, runtime="codex"), stopped])
    world.run()
    assert unknown_since(world) == {}


@pytest.mark.parametrize(
    ("launch", "flagged"),
    [(None, False), (LAUNCH_1S_AFTER_SAMPLE, True)],
    ids=["no-launch-time", "flagged"],
)
def test_no_sample_check_never_changes_a_restart(
    world: World, launch: str | None, flagged: bool
) -> None:
    """MR 5: an over-cap idle candidate restarts with the same calls, flagged or not."""
    usage_dir(world)
    usage = dict(known_usage(), totalInputTokens=200000)
    extra = {} if launch is None else {"startupCompletedAt": launch}
    world.ps([lead(), seat(contextUsage=usage, **extra)])
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert [c[:2] for c in world.calls] == [
        ["ps", "--nodes"],
        ["queue", "list"],
        ["ps", "--nodes"],
        ["queue", "list"],
        ["seat", "launch"],
        ["seat", "launch"],
        ["send", LEAD],
    ]
    assert "action=restart" in world.line_for(SEAT)
    assert list(unknown_since(world)) == ([SEAT] if flagged else [])


# --- v0.6.12: OpenRig's shared-folder attribution and the alert's wording (OPR.99.0.25.4) ---

FOLDER_SID = "dddddddd-0000-0000-0000-000000000000"
FOLDER_SAMPLED_AT = "2026-11-24T03:02:00.000Z"  # after LAUNCH_AFTER_SAMPLE
LAUNCH_AFTER_FOLDER_SAMPLE = "2026-11-24T03:03:00.000Z"
SHARED_PARAGRAPH = (
    "No context sample since launch: these seats' samples land in OpenRig's per-folder file "
    "state/context-usage/project.json, which carries one seat's session id, so the other seats "
    "in that folder look unsampled. This is OpenRig's shared-folder attribution (OpenRig issue "
    "#4459), not a missing collector; the status line works.\n\n"
)
TODAYS_CAUSE = "OpenRig's context collector is not in these seats' status line"


def unknown_alert_body(w: World, *nodes: dict) -> str:
    """Run an applying tick over nodes whose first seat is past the threshold; the alert's body."""
    w.ps([lead(), *nodes])
    result = w.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert len(alert_creates(w)) == 2 and today_marker(w).exists(), w.log_lines
    assert not any("unknown tracking failed" in ln for ln in w.log_lines), w.log_lines
    return (w.fake / "bodies.log").read_text()


def folder_sample(w: World, sampled_at: str = FOLDER_SAMPLED_AT) -> Path:
    """The per-folder sidecar of the world's project root, carrying another seat's session id."""
    return sidecar(w, "project.json", FOLDER_SID, 1000, sampled_at=sampled_at)


def test_shared_folder_cause_named(world: World) -> None:
    """MR 2: a folder sample after the launch names the shared-folder cause, and only it."""
    n = unsampled_seat(world)
    folder_sample(world)
    write_unknown_since(world, 61, seat=SEAT)
    body = unknown_alert_body(world, n)
    assert "shared-folder attribution" in body and "#4459" in body
    assert "state/context-usage/project.json" in body
    assert SHARED_PARAGRAPH in body
    assert TODAYS_CAUSE not in body
    assert FOLDER_SID not in body and "someone-else" not in body and "https://" not in body


def test_shared_folder_file_older_than_launch_keeps_todays_cause(world: World) -> None:
    """MR 2: a folder sample from before the launch is not shared-folder."""
    n = unsampled_seat(world)
    folder_sample(world, SAMPLED_AT)
    write_unknown_since(world, 61, seat=SEAT)
    body = unknown_alert_body(world, n)
    assert "claude-status-line.md" in body and TODAYS_CAUSE in body
    assert "#4459" not in body


def test_shared_folder_no_launch_time_keeps_todays_cause(world: World) -> None:
    """MR 2: without a launch time the folder sample proves nothing."""
    usage_dir(world)
    folder_sample(world)
    usage = {"availability": "unknown", "fresh": False}
    write_unknown_since(world, 61, seat=SEAT)
    body = unknown_alert_body(
        world, seat(state="running", contextUsage=usage, resumeToken=LAUNCH_SID)
    )
    assert TODAYS_CAUSE in body and "#4459" not in body


@pytest.mark.parametrize("content", ["not json", "[1]", "[" * 200000], ids=["text", "list", "deep"])
def test_shared_folder_unreadable_file_keeps_todays_cause(world: World, content: str) -> None:
    """MR 2: an unreadable or non-object folder file keeps today's cause and raises nothing."""
    # no resumeToken: the no-sample check then reads no sidecar, so only the cause choice does
    n = unsampled_seat(world, resumeToken=None)
    (usage_dir(world) / "project.json").write_text(content)
    write_unknown_since(world, 61, seat=SEAT)
    body = unknown_alert_body(world, n)
    assert TODAYS_CAUSE in body and "#4459" not in body


def test_mixed_causes_name_their_seats(world: World) -> None:
    """MR 2: with both causes, each paragraph starts with the seats it covers."""
    shared = unsampled_seat(world)
    missing = node(
        "build.audit",
        OTHER,
        state="running",
        startupCompletedAt=LAUNCH_AFTER_FOLDER_SAMPLE,
        contextUsage={"availability": "unknown", "fresh": False},
        resumeToken=LAUNCH_SID,
    )
    folder_sample(world)
    path = write_unknown_since(world, 61, seat=SEAT)
    state = json.loads(path.read_text())
    state[OTHER] = dict(state[SEAT])
    path.write_text(json.dumps(state))
    body = unknown_alert_body(world, shared, missing)
    assert f"seats: {SEAT}\n" + SHARED_PARAGRAPH in body
    assert f"seats: {OTHER}\nNo context sample since launch: {TODAYS_CAUSE}" in body


def test_alert_wording_is_true(world: World) -> None:
    """MR 3: the alert says what the guard does with the listed seats."""
    write_unknown_since(world, 61)
    body = unknown_alert_body(world, unknown_node(world))
    assert "The context guard cannot attribute a current context sample to these seats:" in body
    assert (
        "The guard never restarts a seat it cannot attribute a sample to. A seat listed only for "
        "having no sample since its launch can still be restarted on an earlier sample that passes "
        "the stale-sample rule."
    ) in body
    assert "so it does not cap them" not in body


def test_no_sample_check_failure_is_noted_and_changes_nothing(world: World) -> None:
    """MR 5: a raising no-sample check is noted; the over-cap seat is decided as without it."""
    directory = usage_dir(world)
    usage = dict(known_usage(), totalInputTokens=200000)
    n = seat(contextUsage=usage, startupCompletedAt=LAUNCH_AFTER_SAMPLE, resumeToken=LAUNCH_SID)
    world.ps([lead(), n])
    assert world.run().returncode == 0
    without = world.line_for(SEAT).split(" ", 1)[1]
    assert "action=would-restart" in without
    before = len(world.log_lines)
    (directory / "deep.json").write_text("[" * 200000)  # json raises RecursionError
    result = world.run()
    assert result.returncode == 0, result.stderr
    new = world.log_lines[before:]
    assert sum("note=no-sample check failed (RecursionError" in ln for ln in new) == 1, new
    assert [ln.split(" ", 1)[1] for ln in new if f"seat={SEAT} " in ln] == [without]
    assert SEAT not in unknown_since(world)


# --- v0.6.12: the per-seat dirty-tree guard's ownership contract, tests first (OPR.99.0.25.5) ---

LIVE_STATES = "pending,in-progress,blocked"
NOT_ATTRIBUTED = "uncommitted work not attributed to another seat's slice: %s in %s"


def slice_spec(
    w: World,
    mission: str,
    dirname: str,
    slice_id: str,
    touches: list[str],
    *,
    status: str = "active",
    root: Path | None = None,
    commit: bool = True,
) -> Path:
    """Write one slice SPEC.md with its frontmatter into a root and commit it."""
    root = root or w.root
    rel = f"missions/{mission}/slices/{dirname}/SPEC.md"
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    front = {
        "id": slice_id,
        "slice": dirname,
        "mission": mission,
        "status": status,
        "hacf_touches": touches,
    }
    path.write_text(f"---\n{yaml.safe_dump(front, sort_keys=False)}---\nA slice.\n")
    if commit:
        _git(root, "add", "--", rel)
        _git(root, "commit", "-q", "-m", slice_id)
    return path


def row(
    qitem: str,
    dest: str,
    *,
    source: str | None = LEAD,
    tags: list[str] | None = None,
    state: str = "in-progress",
    handed_off_from: str | None = None,
) -> dict:
    """One queue row."""
    return {
        "qitemId": qitem,
        "state": state,
        "destinationSession": dest,
        "sourceSession": source,
        "tags": tags,
        "handedOffFrom": handed_off_from,
    }


def on_slice(slice_id: str = "S.1", mission: str = "m1") -> list[str]:
    """The tags of a row on one slice."""
    return [f"mission:{mission}", f"slice:{slice_id}"]


def serve_rows(w: World, session: str, rows: list[dict]) -> None:
    """Serve these rows for one destination."""
    w.put(f"queue-{session}.json", json.dumps(rows))


def dirty(w: World, relpath: str, text: str = "x\n", root: Path | None = None) -> None:
    """Write an untracked or modified file."""
    path = (root or w.root) / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def ownership_reads(w: World) -> list[list[str]]:
    """The queue reads of the ownership rules: the calls that carry --limit."""
    return [c for c in w.calls if "--limit" in c]


def audit_seat(tokens: int = 200000) -> dict:
    """The build-audit entry; under the cap it is a seat but never a candidate."""
    return node("build.audit", OTHER, tokens)


def reason_of(w: World, session: str) -> str:
    """The reason on a seat's one log line."""
    return w.line_for(session).split(" reason=", 1)[1]


def assert_skips(w: World, reason: str, session: str = SPEC_SEAT) -> None:
    """Under --apply nothing is launched and the seat's reason is exactly this one."""
    assert_no_restart(w, w.run(apply=True), reason, session)
    assert reason_of(w, session) == reason


def assert_would_restart(w: World, ending: str, session: str = SPEC_SEAT) -> None:
    """The dry run would restart the seat and its reason ends as given."""
    result = w.run()
    assert result.returncode == 0, result.stderr
    assert "action=would-restart" in w.line_for(session), w.log_lines
    assert reason_of(w, session).endswith(ending), w.log_lines


def builder_on_s1(w: World, *, qitem: str = "q-b", touches: tuple[str, ...] = ("src/**",)) -> None:
    """The reported shape: build-execute holds S.1, src/a.py is dirty, resolve is the candidate."""
    slice_spec(w, "m1", "01-a", "S.1", list(touches))
    serve_rows(w, SEAT, [row(qitem, SEAT, tags=on_slice())])
    dirty(w, "src/a.py")
    w.ps([lead(), seat(), spec_seat()])


def test_tj1_builder_dirty_resolve_restarts(world: World) -> None:
    """Rule 1: the builder's slice explains the dirt, so idle rowless resolve restarts."""
    builder_on_s1(world)
    assert_would_restart(world, f", tree dirty: 1 paths attributed to {SEAT} (q-b, slice S.1)")


def test_tj2_resolve_holding_a_row_is_skipped(world: World) -> None:
    """Rule 2a: a seat holding a row is skipped, as today."""
    builder_on_s1(world)
    serve_rows(world, SPEC_SEAT, [row("q-x", SPEC_SEAT, tags=on_slice())])
    assert_skips(world, "holds queue rows (q-x)")


def test_tj2_resolve_rowless_dirt_outside_every_slice(world: World) -> None:
    """Rule 2b: one path no live slice explains blocks the seat and is named."""
    builder_on_s1(world)
    dirty(world, "other/x.txt")
    assert_skips(world, NOT_ATTRIBUTED % ("other/x.txt", world.root))


def test_r4_source_of_a_row_to_the_lead(world: World) -> None:
    """Rule 2c: resolve's handed-off edits stay its own while the row lives."""
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, LEAD, [row("q-r", LEAD, source=SPEC_SEAT, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), spec_seat()])
    assert_skips(
        world, f"last handoff source of q-r (slice S.1, held by {LEAD}); its scope is dirty"
    )


def test_r4_builder_after_handoff_to_audit(world: World) -> None:
    """F1 a: the builder that handed to the audit is not restarted over its own edits."""
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, OTHER, [row("q-a", OTHER, source=SEAT, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), seat(), audit_seat(1000)])
    assert_skips(
        world, f"last handoff source of q-a (slice S.1, held by {OTHER}); its scope is dirty", SEAT
    )


def test_r4_builder_after_audit_fail_handback(world: World) -> None:
    """F1 c: the audit that handed a FAIL back is not restarted while the slice is dirty."""
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, SEAT, [row("q-f", SEAT, source=OTHER, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), seat(), audit_seat()])
    assert_skips(
        world, f"last handoff source of q-f (slice S.1, held by {SEAT}); its scope is dirty", OTHER
    )


def test_ownership_queue_read_failed(world: World) -> None:
    """Rule 3: one seat's failed queue read leaves ownership unknown."""
    builder_on_s1(world)
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)])
    serve_rows(world, OTHER, [])
    world.put(f"queue-{OTHER}.exit", "1")
    assert_skips(world, f"ownership unknown (queue read failed: {OTHER})")


def test_ownership_queue_read_truncated(world: World) -> None:
    """Rule 3: a read that fills its limit of 200 is truncated."""
    builder_on_s1(world)
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)])
    serve_rows(world, OTHER, [row(f"q-{n}", OTHER) for n in range(200)])
    assert_skips(world, f"ownership unknown (queue read truncated: {OTHER})")


def test_ownership_git_status_unreadable(world: World) -> None:
    """Rule 3: the -z status failing, after today's status read worked, is unknown."""
    builder_on_s1(world)
    wrapper = world.tmp / "bin" / "git"
    wrapper.write_text(
        '#!/usr/bin/env bash\ncase " $* " in *" status "*" -z "*) exit 128 ;; esac\n'
        'exec /usr/bin/git "$@"\n'
    )
    wrapper.chmod(0o755)
    assert_skips(world, f"ownership unknown (git status unreadable: {world.root})")


def test_ownership_row_with_no_source(world: World) -> None:
    """Rule 3: a handed-off row that names no source blocks every candidate."""
    builder_on_s1(world)
    world.ps([lead(), seat(), spec_seat(), audit_seat(190000)])
    serve_rows(world, LEAD, [row("q-n", LEAD, source=None, handed_off_from="q-old")])
    assert_skips(world, "ownership unknown (q-n: no source)")
    assert reason_of(world, OTHER) == "ownership unknown (q-n: no source)"


def test_ownership_source_row_without_a_readable_slice(world: World) -> None:
    """Rule 3: unknown means blocked for the source of a row with no readable slice."""
    builder_on_s1(world)
    serve_rows(world, LEAD, [row("q-u", LEAD, source=SPEC_SEAT, tags=None)])
    assert_skips(world, "ownership unknown (source of q-u; slice unreadable)")


def test_clean_tree_with_a_broken_slice_row_restarts_as_today(world: World) -> None:
    """F4, R0: ownership is never evaluated on a clean tree."""
    serve_rows(world, SEAT, [row("q-b", SEAT, source=SPEC_SEAT, tags=on_slice("NOPE"))])
    world.ps([lead(), seat(), spec_seat()])
    assert_would_restart(world, "idle at a durable point")
    assert ownership_reads(world) == []


def test_ownership_reads_are_per_destination_and_limited(world: World) -> None:
    """F3, L1: one read per seat in ps, with its destination, the live states and a limit."""
    dirty(world, "other/x.txt")
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    reads = ownership_reads(world)
    assert sorted(arg(c, "--destination") for c in reads) == sorted(
        [LEAD, SEAT, SPEC_SEAT, OTHER]
    ), world.calls
    for c in reads:
        assert c[:2] == ["queue", "list"] and "--json" in c, c
        assert arg(c, "--state") == LIVE_STATES and arg(c, "--limit") == "200", c


def test_dirt_spanning_two_slices_is_not_attributed(world: World) -> None:
    """F5: paths that fit only two slices together belong to neither commit."""
    builder_on_s1(world)
    slice_spec(world, "m1", "02-b", "S.2", ["lib/**"])
    serve_rows(world, OTHER, [row("q-2", OTHER, tags=on_slice("S.2"))])
    dirty(world, "lib/b.py")
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)])
    assert_skips(world, f"uncommitted work spans slices S.1, S.2 in {world.root}")


def test_done_slice_attributes_nothing(world: World) -> None:
    """F6: a done slice explains no dirt, and its row's source is unknown."""
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"], status="done")
    serve_rows(world, SEAT, [row("q-d", SEAT, source=SPEC_SEAT, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), seat(), spec_seat(), audit_seat()])
    assert_skips(world, "ownership unknown (source of q-d; slice unreadable)")
    assert reason_of(world, OTHER) == NOT_ATTRIBUTED % ("src/a.py", world.root)


def test_row_to_a_session_not_in_ps_is_not_read(world: World) -> None:
    """F6: a row held outside this tick's ps attributes nothing and is never read."""
    ghost = "build-ghost@hacf"
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, ghost, [row("q-g", ghost, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), spec_seat()])
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", world.root))
    assert not [c for c in world.calls if ghost in c]


def test_slice_found_in_one_root_does_not_attribute_in_the_other(world: World) -> None:
    """F7: a scope attributes only in the root its SPEC was found in."""
    builder_on_s1(world)
    (world.root / "src" / "a.py").unlink()
    second = make_repo(world.tmp / "second")
    world.roots.append(second)
    dirty(world, "src/a.py", root=second)
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", second))


def test_slice_found_in_two_roots_attributes_nothing(world: World) -> None:
    """F7: a slice id found in two roots is ambiguous."""
    builder_on_s1(world)
    second = make_repo(world.tmp / "second")
    world.roots.append(second)
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"], root=second)
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", world.root))


def test_no_ownership_reason_starts_with_unknown_colon(world: World) -> None:
    """F8: ownership reasons use their own prefixes, never C-04's `unknown:`."""
    builder_on_s1(world)
    serve_rows(world, LEAD, [row("q-u", LEAD, source=SPEC_SEAT, tags=None)])
    world.ps([lead(), seat(), spec_seat(), audit_seat()])
    dirty(world, "other/x.txt")
    result = world.run()
    assert result.returncode == 0, result.stderr
    prefixes = (
        "ownership unknown (",
        "uncommitted work not attributed",
        "uncommitted work spans slices",
        "last handoff source of",
    )
    for session in (SPEC_SEAT, OTHER):
        assert reason_of(world, session).startswith(prefixes), world.log_lines
    assert reason_of(world, SPEC_SEAT).startswith("ownership unknown (")


def test_unknown_since_ignores_ownership_unknown(world: World) -> None:
    """F8: an ownership unknown is not a usage unknown and starts no alert clock."""
    builder_on_s1(world)
    serve_rows(world, LEAD, [row("q-u", LEAD, source=SPEC_SEAT, tags=None)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert "action=skip" in world.line_for(SPEC_SEAT)
    assert SPEC_SEAT not in unknown_since(world)


def test_reasons_carry_no_exception_text(world: World) -> None:
    """F11: a SPEC that is not YAML attributes nothing and prints no exception."""
    builder_on_s1(world)
    spec = world.root / "missions" / "m1" / "slices" / "01-a" / "SPEC.md"
    spec.write_text("---\nid: S.1\nhacf_touches: [unclosed\n---\n")
    _git(world.root, "commit", "-q", "-a", "-m", "broken")
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", world.root))
    assert not [ln for ln in world.log_lines if "Error" in ln or "Traceback" in ln]


def test_paths_and_seats_are_capped(world: World) -> None:
    """F11: at most 3 paths and 2 seats are named, then (+N more)."""
    builder_on_s1(world)
    holders = (SEAT, OTHER, LEAD)
    for n, holder in enumerate(holders):
        serve_rows(world, holder, [row(f"q-{n}", holder, tags=on_slice())])
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)])
    result = world.run()
    assert result.returncode == 0, result.stderr
    assert "action=would-restart" in world.line_for(SPEC_SEAT), world.log_lines
    tail = reason_of(world, SPEC_SEAT).split("tree dirty: ", 1)[1]
    assert tail.startswith("1 paths attributed to ") and "(+1 more)" in tail, tail
    assert "slice S.1" in tail and sum(h in tail for h in holders) == 2, tail
    (world.root / "src" / "a.py").unlink()
    for name in "edcba":
        dirty(world, f"other/{name}")
    result = world.run()
    assert result.returncode == 0, result.stderr
    last = [ln for ln in world.log_lines if f" seat={SPEC_SEAT} " in ln][-1]
    listed = "other/a, other/b, other/c (+2 more)"
    assert last.split(" reason=", 1)[1] == NOT_ATTRIBUTED % (listed, world.root)


def test_tags_null_means_no_slice(world: World) -> None:
    """F15: a row with null tags attributes nothing."""
    builder_on_s1(world)
    serve_rows(world, SEAT, [row("q-b", SEAT, tags=None)])
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", world.root))


def test_rename_with_one_side_outside_the_scope(world: World) -> None:
    """R3: both sides of a rename must fit the scope."""
    dirty(world, "other/a.py", "moved\n")
    _git(world.root, "add", "--", "other/a.py")
    _git(world.root, "commit", "-q", "-m", "outside")
    builder_on_s1(world)
    (world.root / "src" / "a.py").unlink()
    _git(world.root, "mv", "other/a.py", "src/a.py")
    assert_skips(world, NOT_ATTRIBUTED % ("other/a.py", world.root))


def test_dirty_secondary_worktree_is_never_attributed(world: World) -> None:
    """R6: dirt outside the root's main worktree is unattributable."""
    builder_on_s1(world)
    (world.root / "src" / "a.py").unlink()
    wt = _second_worktree(world)
    dirty(world, "src/a.py", root=wt)
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", wt))


def test_human_row_is_ignored(world: World) -> None:
    """A row to a person is never read and attributes nothing."""
    person = "person@external"
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, person, [row("q-h", person, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), spec_seat()])
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert world.launches() == [] and "action=skip" in world.line_for(SPEC_SEAT)
    assert not [c for c in world.calls if person in c]


def test_leads_tagged_row_attributes(world: World) -> None:
    """R11: the lead is never a candidate, but its slice row explains dirt."""
    slice_spec(world, "m1", "01-a", "S.1", ["src/**"])
    serve_rows(world, LEAD, [row("q-l", LEAD, tags=on_slice())])
    dirty(world, "src/a.py")
    world.ps([lead(), spec_seat()])
    assert_would_restart(world, f", tree dirty: 1 paths attributed to {LEAD} (q-l, slice S.1)")


def test_reread_recomputes_ownership(world: World) -> None:
    """R9: a holder that appears on the re-read, with a row resolve sourced, stops the restart."""
    builder_on_s1(world)
    serve_rows(world, OTHER, [row("q-new", OTHER, source=SPEC_SEAT, tags=on_slice())])
    world.ps([lead(), seat(), spec_seat(), audit_seat(1000)], n=2)
    held = f"last handoff source of q-new (slice S.1, held by {OTHER}); its scope is dirty"
    assert_skips(world, f"changed on re-read ({held})")


def test_mission_tag_mismatch_attributes_nothing(world: World) -> None:
    """R2: the row's mission tag must name the SPEC's mission directory."""
    builder_on_s1(world)
    serve_rows(world, SEAT, [row("q-b", SEAT, tags=on_slice(mission="m2"))])
    assert_skips(world, NOT_ATTRIBUTED % ("src/a.py", world.root))


def test_guard_runs_when_invoked_directly(world: World) -> None:
    """D18, F10: rig-digest.sh runs the file itself, so it needs its exec bit and shebang."""
    args = [str(GUARD), "--rig", RIG, "--project-root", str(world.root), "--caps", str(world.caps)]
    result = subprocess.run(args, env=world.env, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert "action=would-restart" in world.line_for(SEAT)


def test_no_slice_rows_same_actions_as_today(world: World) -> None:
    """M4: with no slice tag anywhere, every seat's action is what it is without ownership."""
    dirty(world, "src/a.py")
    serve_rows(world, LEAD, [row("q-l", LEAD, source=SEAT)])
    serve_rows(world, OTHER, [row("q-o", OTHER, source=SPEC_SEAT)])
    world.ps([lead(), seat(), spec_seat(), audit_seat()])
    result = world.run(apply=True)
    assert result.returncode == 0, result.stderr
    assert world.launches() == []
    for session in (LEAD, SEAT, SPEC_SEAT, OTHER):
        assert " action=skip " in world.line_for(session), world.log_lines


# --- OPR.99.0.35.12: the lead's warning re-arms after a compaction (B94, P432) ------------------

FIRED_AT = "2026-12-20T10:00:00Z"
LEAD_REARM_CAP = 300000


def rearm_caps(world: World, *, flag: bool | None = True) -> None:
    """Synthetic caps: lead 300000 with rearm_after_compaction set (or absent when flag is None)."""
    doc = caps_doc(execute=330000, lead=LEAD_REARM_CAP)
    if flag is not None:
        doc["seats"]["lead"]["rearm_after_compaction"] = flag
    world.caps = write_caps(world.tmp / "rearmcaps", doc)


def lead_world(world: World, tokens: int, *, fired: bool = True) -> None:
    """A lead at this many tokens with one active checkpoint job (fired or not); execute armed."""
    world.ps([lead(tokens), seat(tokens=100000)])
    lead_job = job(LEAD, "wd-lead")
    if fired:
        lead_job["lastFireAt"] = FIRED_AT
    world.put("watchdog-list.json", json.dumps([lead_job, job(SEAT, "wd-exec")]))


def stops(w: World) -> list[list[str]]:
    """The watchdog stop calls."""
    return [c for c in w.calls if c[:2] == ["watchdog", "stop"]]


def arm_path_lead_register(world: World) -> list[str]:
    """The lead's register argv from the arm path (no jobs, same caps, 300000), in its own world."""
    sub = world.tmp / "armpath"
    sub.mkdir()
    arm = World(sub)
    arm.caps = world.caps
    arm.ps([lead(100000), seat(tokens=100000)])
    result = arm.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    regs = [r for r in registers(arm) if arg(r, "--target-session") == LEAD]
    assert len(regs) == 1
    return regs[0]


def test_rearm_fired_below_half_replaces_the_job(world: World) -> None:
    """T2: fired job, tokens under half the cap, --apply: one stop, one register at the cap."""
    rearm_caps(world)
    lead_world(world, 100000)
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert [c[2] for c in stops(world)] == ["wd-lead"]
    regs = registers(world)
    assert len(regs) == 1
    assert arg(regs[0], "--target-session") == LEAD
    assert arg(regs[0], "--threshold-tokens") == "300000"
    assert arg(regs[0], "--interval-seconds") == "300"
    assert arg(regs[0], "--registered-by") == LEAD
    assert arg(regs[0], "--message").startswith(
        "context-guard handover: your context passed 300000"
    )
    assert regs[0] == arm_path_lead_register(world)
    order = [c[1] for c in world.calls if c[0] == "watchdog" and c[1] in ("stop", "register")]
    assert order == ["stop", "register"]
    line = next(ln for ln in world.log_lines if "action=rearm " in ln)
    assert f"seat={LEAD} tokens=100000 max=300000" in line
    assert f"reason=fired at {FIRED_AT}; tokens 100000 below 150000" in line


@pytest.mark.parametrize(
    ("tokens", "fired", "why"),
    [(150000, True, "half"), (200000, True, "above half"), (100000, False, "not fired")],
)
def test_rearm_candidate_skipped(world: World, tokens: int, fired: bool, why: str) -> None:
    """T2: at or above half the cap, or not fired: skip, no stop, no register."""
    rearm_caps(world)
    lead_world(world, tokens, fired=fired)
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert stops(world) == [] and registers(world) == []
    assert any(
        f"seat={LEAD} " in ln and "action=skip reason=checkpoint armed wd-lead" in ln
        for ln in world.log_lines
    ), why


def test_rearm_without_apply_only_says_so(world: World) -> None:
    """T2: no --apply: would-rearm, and nothing stops or registers."""
    rearm_caps(world)
    lead_world(world, 100000)
    result = world.run("--arm-checkpoints")
    assert result.returncode == 0, result.stderr
    assert stops(world) == [] and registers(world) == []
    assert any(
        f"seat={LEAD} " in ln and "action=would-rearm reason=fired at" in ln
        for ln in world.log_lines
    )


def test_rearm_failed_stop_registers_nothing(world: World) -> None:
    """T2: a failing stop logs failed, exits 1 and registers nothing."""
    rearm_caps(world)
    lead_world(world, 100000)
    world.put("watchdog-stop.exit", "1")
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 1
    assert registers(world) == []
    assert any(
        f"seat={LEAD} " in ln and "action=failed reason=watchdog stop exited 1" in ln
        for ln in world.log_lines
    )
    assert not [ln for ln in world.log_lines if "action=rearm " in ln]


def test_rearm_failed_register_after_stop(world: World) -> None:
    """A stop that worked and a register that fails: failed, exit 1, no rearm line."""
    rearm_caps(world)
    lead_world(world, 100000)
    world.put("watchdog-register.exit", "1")
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 1
    assert any("action=failed reason=watchdog register exited 1" in ln for ln in world.log_lines)
    assert not [ln for ln in world.log_lines if "action=rearm " in ln]


@pytest.mark.parametrize("flag", [None, False])
def test_no_rearm_without_the_key(world: World, flag: bool | None) -> None:
    """A role without the key (or set false): a fired job under half the cap is today's skip."""
    rearm_caps(world, flag=flag)
    lead_world(world, 100000)
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert stops(world) == [] and registers(world) == []
    assert not [ln for ln in world.log_lines if "rearm" in ln]


def test_rearm_other_roles_unchanged(world: World) -> None:
    """The flag is per role: execute (no key), fired and under half its cap, is not re-armed."""
    rearm_caps(world)
    world.ps([lead(250000), seat(tokens=50000)])
    fired = job(SEAT, "wd-exec")
    fired["lastFireAt"] = FIRED_AT
    world.put("watchdog-list.json", json.dumps([job(LEAD, "wd-lead"), fired]))
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert stops(world) == [] and registers(world) == []


@pytest.mark.parametrize("bad", ["yes", "true", "false", 1, 0])
def test_non_bool_rearm_key_is_a_caps_error(world: World, bad: object) -> None:
    """The caps reader refuses a rearm_after_compaction that is not a YAML bool (exit 2)."""
    doc = caps_doc(lead=LEAD_REARM_CAP)
    doc["seats"]["lead"]["rearm_after_compaction"] = bad
    world.caps = write_caps(world.tmp / "badcaps", doc)
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 2
    assert "rearm_after_compaction must be true or false" in result.stderr
    assert world.calls == []


def test_us1_no_key_tick_equals_start(world: World) -> None:
    """T3 (US1): with no key anywhere, the log lines and rig calls are Start's (goldens)."""
    world.caps = write_caps(world.tmp / "nokey", caps_doc(execute=300000, lead=350000))
    world.ps([lead(100000), seat(tokens=100000)])
    fired = job(LEAD, "wd-2")
    fired["lastFireAt"] = FIRED_AT
    world.put("watchdog-list.json", json.dumps([fired]))
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    assert [ln.split(" ", 1)[1] for ln in world.log_lines] == GOLDEN_LINES
    assert world.calls == GOLDEN_CALLS


GOLDEN_LINES = [
    "rig=hacf mode=apply seat=orch-lead@hacf tokens=100000 max=350000 action=skip "
    "reason=checkpoint armed wd-2",
    "rig=hacf mode=apply seat=build-execute@hacf tokens=100000 max=300000 action=arm "
    "reason=registered at 300000",
    "rig=hacf mode=apply seat=orch-lead@hacf tokens=100000 max=350000 action=skip "
    "reason=orch.lead is exempt",
    "rig=hacf mode=apply seat=build-execute@hacf tokens=100000 max=300000 action=skip "
    "reason=under the cap (100000 <= 300000)",
]
GOLDEN_CALLS = [
    ["ps", "--nodes", "--rig", "hacf", "--full", "--json"],
    ["watchdog", "list", "--json"],
    [
        "watchdog",
        "register",
        "--policy",
        "context-usage-threshold",
        "--target-session",
        "build-execute@hacf",
        "--threshold-tokens",
        "300000",
        "--interval-seconds",
        "300",
        "--registered-by",
        "orch-lead@hacf",
        "--message",
        EXEC_MSG,
        "--json",
    ],
]


def test_handover_message_and_lead_guidance_hold_the_compaction_check(world: World) -> None:
    """T5: MR 5's sentence is in the planned-handover message, MR 6's in lead.md."""
    check = (
        "First check whether you compacted recently (your context fell since the last warning): "
        "if so, keep your state block current and hand over only if the person or the lead asks."
    )
    rearm_caps(world)
    world.ps([lead(100000), seat(tokens=100000)])
    result = world.run("--arm-checkpoints", apply=True)
    assert result.returncode == 0, result.stderr
    by_target = {arg(r, "--target-session"): arg(r, "--message") for r in registers(world)}
    assert check in by_target[LEAD]
    assert by_target[SEAT] == EXEC_MSG.replace("passed 300000", "passed 330000")
    guidance = " ".join(
        (REPO_ROOT / "openrig/hacf/agents/hacf/guidance/lead.md").read_text().split()
    )
    assert check in guidance
    assert (
        "An idle compaction (from about 200K by default) can still come before the 300K warning; "
        "keep your state block current." in guidance
    )


def test_readme_says_where_the_guard_stops_a_watchdog() -> None:
    """P446: the README says the guard stops a job only to re-arm, and never updates one."""
    flat = " ".join(README.read_text().split())
    assert (
        "The guard never calls `rig watchdog update`, and calls `rig watchdog stop` only to re-arm"
        in flat
    )
    assert "The guard never calls `rig watchdog stop` or `update`" not in flat
