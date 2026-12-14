"""Tests of remote placement: `job run --runner` and `--runner-tier` (OPR.99.0.24.5).

Every job runs as a real `job run` process (or `main` in-process) on conftest.py's isolated host,
from a synthetic repository under tmp_path. The fake `ssh` is the only transport: it execs the
runner entry here with a temp config and jobs root, or answers with framed bytes. The entry never
runs without `--config`, and a fake `pgrep` on its job PATH fails the test if called (P197). The
probe cache is seeded to say a runner is up, down or busy, a macOS one included.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import REPO_ROOT, clean_env

from .conftest import TOOL
from .test_remote_transport import Far, final
from .test_rig_dev_copy import Guard
from .test_scheduler import Sched, finish, still_waiting, wait_for

PY = sys.executable
# The --wait-s of a job whose ticket the test must see: the ticket lives only while the job
# waits, so it must outlive a pause of the test process.
TICKET_WAIT_S = "10"
LOCAL = "macos" if sys.platform == "darwin" else "linux"
V0610 = (
    "3163eb492906f78cd75eef565708747015b46498",
    "6317e1624db91441ee6d1cff9e22fa5a2b7771f6a30255fb542ef622cc9d2c47",
)
CONFIG = """\
remote:
  runners:
    runner-a: {{ssh: alias-a, os: linux, max_job_s: 600}}
    runner-b: {{ssh: alias-b, os: linux, max_job_s: 600}}
    runner-m: {{ssh: alias-m, os: macos, max_job_s: 600}}
  remote_rigs: [rig-x]
  remote_jobs: ['^pytest', '^check']
  busy_fallback_min: {busy}
"""
MAC_FIRST = """\
remote:
  runners:
    runner-m: {ssh: alias-m, os: macos, max_job_s: 600}
    runner-a: {ssh: alias-a, os: linux, max_job_s: 600}
  remote_rigs: [rig-x]
  remote_jobs: ['^pytest', '^check']
"""
MARK = """\
[tool.hacf.runners.macos_verdict]
jobs = ['^check$']            # job names
max_linux_only_skips = 0
evidence = "row synthetic-1"
"""


# --- the host, the repository, the runner ------------------------------------------------------


def git(root: Path, *args: str) -> str:
    """Git in `root` with a fixed identity and no host configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for who in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{who}_NAME": "a", f"GIT_{who}_EMAIL": "a@example.com"})
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, env=env, check=True
    )
    return done.stdout.strip()


def commit(root: Path, **files: str) -> None:
    """Write the files (`__` in a name is `/`), stage everything and commit."""
    for name, text in files.items():
        path = root / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")


class Remote:
    """The isolated host with `remote:` configured, a repository to ship and a far end."""

    def __init__(self, host, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        """A clean one-commit repository, a digest file and every runner behind the entry."""
        self.sched = Sched(host, monkeypatch)
        self.host = host
        self.tmp = tmp_path
        self.lock = self.sched.lock
        self.repo = tmp_path / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, **{"a.txt": "alpha\n", "sub__b.txt": "beta\n"})
        digests = tmp_path / "digests"
        literal = b"zz-synthetic-private"
        digests.write_text(
            f"window {hashlib.sha256(literal).hexdigest()} {len(literal)} syn-private strict\n"
        )
        monkeypatch.setenv("HACF_EXPORT_DIGESTS", str(digests))
        self.tmpdir = tmp_path / "client-tmp"
        self.tmpdir.mkdir()
        self.far = Far(tmp_path / "far", host.ssh)
        self.config()

    def config(self, text: str | None = None, busy: int = 20) -> None:
        """Write host.yml."""
        self.host.write_config(CONFIG.format(busy=busy) if text is None else text)

    def start(
        self, *flags: str, job: str = "pytest-x", command: list[str] | None = None, cwd=None
    ) -> subprocess.Popen:
        """Start `job run <flags> --job <job> --rig rig-x -- <command>` in the repository."""
        command = command or self.sched.record(job)
        argv = [PY, str(TOOL), "job", "run", *flags, "--job", job, "--rig", "rig-x", "--"]
        env = clean_env(TMPDIR=str(self.tmpdir))
        for name in [k for k in env if k.startswith("PYTEST_")]:
            env.pop(name)
        proc = subprocess.Popen(
            [*argv, *command],
            cwd=cwd or self.repo,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.sched.procs.append(proc)
        return proc

    def run(self, *flags: str, **kwargs: object) -> tuple[int, str, str]:
        """`start`, finished: `(code, stdout, stderr)`."""
        code, out, err = finish(self.start(*flags, **kwargs), timeout=60)
        return code, out.decode(errors="replace"), err.decode(errors="replace")

    # the probe cache

    @property
    def cache(self) -> Path:
        """The probe cache beside the heavy lock."""
        return self.lock.parent / "heavy-job.runners.json"

    def seed(self, **states: str) -> None:
        """Say what each runner is: `up`, `full` (up, no free slot), `down` or `blocked`."""
        runners = {}
        now = datetime.now(timezone.utc)
        for key, state in states.items():
            name = key.replace("_", "-")
            until = now + timedelta(hours=1)
            runners[name] = {
                "state": "up" if state == "full" else state,
                "free_slots": 0 if state == "full" else 1,
                "slots": 1,
                "os": "macos" if name == "runner-m" else "linux",
                "reason": None,
                "blocked_until": f"{until:%Y-%m-%dT%H:%M:%SZ}" if state == "blocked" else None,
                "at": f"{now:%Y-%m-%dT%H:%M:%SZ}",
            }
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"schema": "hacf.host/v1", "runners": runners}))
        os.replace(tmp, self.cache)

    # slots, tickets, records, log

    def slot(self, name: str = "runner-a", number: int = 1, kind: str = "lock") -> Path:
        """A runner slot's lock or record."""
        return self.lock.parent / f"heavy-job.runner.{name}.{number}.{kind}"

    @contextlib.contextmanager
    def held(self, *names: str) -> Iterator[None]:
        """Hold the host's slot lock of each runner, as another client's job would."""
        fds = []
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            for name in names:
                fds.append(os.open(self.slot(name), os.O_RDWR | os.O_CREAT, 0o600))
                fcntl.flock(fds[-1], fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            for fd in fds:
                os.close(fd)

    def tickets(self, kind: str = "queue-remote") -> dict[str, dict]:
        """Each job name → its ticket in `kind`, with the file name under `file`."""
        found = {}
        for path in sorted((self.host.state / kind).glob("*.json")):
            try:
                data = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            found[data["job"]] = {**data, "file": path}
        return found

    def waiting(self, *jobs: str) -> None:
        """Wait until each job has a remote ticket that a placement poll has judged."""
        wait_for(lambda: all(self.tickets().get(j, {}).get("blocked") for j in jobs))

    def backdate(self, job: str, minutes: float) -> str:
        """Move a remote ticket's enqueued_at into the past; the new value."""
        ticket = self.tickets()[job]
        path = ticket.pop("file")
        then = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        ticket["enqueued_at"] = then.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        tmp = path.with_name(f".{path.name}.test.tmp")
        tmp.write_text(json.dumps(ticket))
        os.replace(tmp, path)
        return ticket["enqueued_at"]

    def log(self, event: str = "acquire", job: str = "pytest-x") -> list[str]:
        """The job's lines of `event` in heavy-job.log."""
        path = self.lock.with_suffix(".log")
        lines = path.read_text().splitlines() if path.exists() else []
        return [x for x in lines if f" {event} " in x and f" job={job} " in x]

    def aliases(self) -> list[str]:
        """The alias of every ssh call."""
        return [call[-1] for call in self.host.ssh.calls]


@pytest.fixture
def remote(host, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Remote]:
    """The remote setting; leftover processes are stopped and the sweep was never reached."""
    made = Remote(host, monkeypatch, tmp_path)
    yield made
    for proc in made.sched.procs:
        if proc.poll() is None:
            proc.terminate()
        proc.communicate(timeout=60)
    assert not (made.far.tools / "pgrep.calls").exists(), "a test config reached the uid sweep"


def exit_with(code: int) -> list[str]:
    """A command that exits `code`."""
    return [PY, "-c", f"raise SystemExit({code})"]


NOISY = [
    PY,
    "-c",
    "import os, sys\n"
    "sys.stdout.buffer.write(bytes(range(256)) * 600 + os.path.basename(os.getcwd()).encode())\n"
    "sys.stderr.buffer.write(b'\\xff\\xfe not a frame\\r\\n')\n",
]


# --- end to end --------------------------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 1, 2, 75])
def test_the_exit_code_is_relayed(remote, code: int) -> None:
    """The job's code is `job run`'s, 75 included, and it ran on the runner."""
    rc, out, err = remote.run("--runner", "runner-a", command=exit_with(code))
    assert (rc, out, err) == (code, "", "")
    assert remote.aliases() == ["alias-a", "alias-a"]  # the probe, then the run
    assert len(remote.log()) == len(remote.log("release")) == 1


def test_output_is_byte_identical_to_a_local_run(remote) -> None:
    """Same bytes on both streams as with no runner flag, from the same relative cwd."""
    local = finish(remote.start(command=NOISY, cwd=remote.repo / "sub"))
    there = finish(remote.start("--runner", "runner-a", command=NOISY, cwd=remote.repo / "sub"))
    assert local[0] == there[0] == 0
    assert there[1] == local[1] and local[1].endswith(b"sub")
    assert there[2] == local[2]
    assert remote.aliases()[-1] == "alias-a"


def test_the_results_come_back(remote) -> None:
    """What the job leaves in HACF_RESULTS_DIR lands under runner-results."""
    command = ["sh", "-c", 'printf junit > "$HACF_RESULTS_DIR/junit.xml"']
    assert remote.run("--runner", "runner-a", command=command)[0] == 0
    root = Path(os.environ["XDG_STATE_HOME"]) / "hacf" / "runner-results"
    assert [p.read_text() for p in root.glob("pytest-x-*/junit.xml")] == ["junit"]


def test_what_the_runner_is_told(remote, monkeypatch: pytest.MonkeyPatch) -> None:
    """The job sees the scan's label and its name."""
    command = ["sh", "-c", 'echo "$HACF_PRESHIP_SCAN $HACF_JOB"; cat a.txt']
    assert remote.run("--runner", "runner-a", command=command)[:2] == (0, "base pytest-x\nalpha\n")


def test_a_staged_change_ships(remote) -> None:
    """The index's tree is what runs."""
    (remote.repo / "a.txt").write_text("staged\n")
    git(remote.repo, "add", "a.txt")
    assert remote.run("--runner", "runner-a", command=["cat", "a.txt"])[:2] == (0, "staged\n")


def test_the_holder_record_the_log_and_the_cleanup(remote) -> None:
    """MR 5 and MR 7: the record while it runs; afterwards no record, ticket, lock or payload."""
    seen = remote.tmp / "seen.json"
    code = (
        "import json, pathlib\n"
        f"record = pathlib.Path({str(remote.slot(kind='json'))!r}).read_text()\n"
        f"tickets = list(pathlib.Path({str(remote.host.state)!r}).glob('queue*/*.json'))\n"
        f"legacy = pathlib.Path({str(remote.lock.with_suffix('.json'))!r}).exists()\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps([json.loads(record), "
        "len(tickets), legacy]))\n"
    )
    assert remote.run("--runner", "runner-a", command=[PY, "-c", code])[0] == 0
    record, tickets, legacy = json.loads(seen.read_text())
    head = git(remote.repo, "rev-parse", "HEAD")
    tree = git(remote.repo, "rev-parse", "HEAD^{tree}")
    assert set(record) == {
        "schema", "job", "rig", "token", "pid", "runner", "slot", "sha", "tree", "started",
        "remote",
    }  # fmt: skip
    assert (record["schema"], record["job"], record["rig"]) == (
        "hacf.heavy-job/v1",
        "pytest-x",
        "rig-x",
    )
    assert (record["runner"], record["slot"], record["remote"]) == ("runner-a", 1, True)
    assert (record["sha"], record["tree"]) == (head, tree)
    assert (tickets, legacy) == (0, False)
    assert not remote.slot(kind="json").exists()
    with remote.held("runner-a"):  # the slot lock is free again
        pass
    assert list(remote.tmpdir.glob("hacf-remote-*")) == []
    tail = (
        f" runner=runner-a slot=1 os=linux sha={head[:12]} tree={tree[:12]} extra_sha=- "
        "history_sha=- repo=proj scan=base"
    )
    (acquire,), (release,) = remote.log(), remote.log("release")
    assert acquire.endswith(tail) and release.endswith(tail), (acquire, release)
    assert " rig=rig-x needs=0/0 " in acquire and "fallback=" not in acquire


def test_a_remote_job_takes_no_host_lock_and_no_memory(remote) -> None:
    """MR 5: with a local holder on the host and no memory left, the remote job still runs."""
    remote.config("heavy_lanes: 2\n" + CONFIG.format(busy=20))
    _, done = remote.sched.blocker()
    holder = remote.sched.holder()
    remote.sched.memory(1)
    before = {p.name for p in remote.lock.parent.iterdir()}  # the local job's own lock files
    assert remote.run("--runner", "runner-a", command=exit_with(0))[0] == 0
    after = remote.sched.holder()  # heavy-job.json never named the remote job
    for key in ("job", "pid", "token", "ticket", "started_at"):  # its peak_mb may have risen
        assert after[key] == holder[key], key
    assert after["job"] != "pytest-x"
    new = {p.name for p in remote.lock.parent.iterdir()} - before
    assert "heavy-job.runner.runner-a.1.lock" in new
    expected = ("heavy-job.runner.", "heavy-job.runners.", "heavy-job.log", "runner-results")
    assert not {n for n in new if not n.startswith(expected)}, new  # no host or lane lock
    done.write_text("")


# --- refusals (MR 2) ----------------------------------------------------------------------------


def refused(remote, *flags: str, **kwargs: object) -> str:
    """A refusal: exit 2, no command, no ticket, no ssh; the reason."""
    rc, out, err = remote.run(*flags, **kwargs)
    assert (rc, out) == (2, ""), err
    assert remote.tickets() == {} and remote.tickets("queue") == {}
    assert remote.host.ssh.calls == [] and remote.sched.ran() == []
    found = re.fullmatch(r"hacf-host\.py job: refused: (.*)\n", err)
    assert found, err
    return found[1]


@pytest.mark.parametrize(
    ("flags", "job", "reason"),
    [
        (("--runner", "runner-a", "--gpu"), "pytest-x", "--gpu jobs never run remotely"),
        (("--runner", "runner-z"), "pytest-x", "unknown runner runner-z"),
        (("--runner", ""), "pytest-x", "unknown runner "),
        (("--runner-tier", "bsd"), "pytest-x", "unknown runner tier bsd"),
        (("--runner", "runner-a"), "build", "job build is not on remote.remote_jobs"),
    ],
    ids=["gpu", "runner", "empty runner", "tier", "job"],
)
def test_the_allow_list_refusals(remote, flags, job: str, reason: str) -> None:
    """Slice 01's reasons, now from `job run`."""
    assert refused(remote, *flags, job=job) == reason


def test_the_refusals_before_the_tree(remote) -> None:
    """Outside a work tree, then with no `remote:` at all."""
    outside = remote.tmp / "plain"
    outside.mkdir()
    flags = ("--runner", "runner-a")
    assert refused(remote, *flags, cwd=outside) == "not inside a git work tree"
    remote.config("priority: []\n")
    assert refused(remote, *flags) == "no remote runners configured"


@pytest.mark.parametrize("flags", [("--runner", "runner-m"), ("--runner-tier", "macos")])
def test_an_unmarked_verdict_job_is_refused_for_macos(remote, flags) -> None:
    """T4: the mark refusal, ahead of the dirty tree's."""
    reason = "job check is a verdict job with no macOS mark in pyproject.toml"
    assert refused(remote, *flags, job="check") == reason
    (remote.repo / "untracked").write_text("x")
    assert refused(remote, *flags, job="check") == reason


@pytest.mark.parametrize(
    "mark",
    [
        MARK.replace("'^check$'", "'^pytest'"),
        MARK.replace("max_linux_only_skips = 0", "max_linux_only_skips = -1"),
        MARK.replace("max_linux_only_skips = 0", 'max_linux_only_skips = "0"'),
        MARK.replace("max_linux_only_skips = 0", "max_linux_only_skips = true"),
        MARK.replace('"row synthetic-1"', '""'),
        MARK.replace("'^check$'", "'('"),
        MARK.replace("jobs = ['^check$']", "jobs = '^check$'"),
        "[tool.hacf.runners.macos_verdict\n",
    ],
    ids=["other job", "negative", "string", "bool", "no evidence", "bad regex", "no list", "toml"],
)
def test_a_faulty_mark_is_no_mark(remote, mark: str) -> None:
    """Anything unreadable or out of shape marks nothing."""
    commit(remote.repo, **{"pyproject.toml": mark})
    assert "no macOS mark" in refused(remote, "--runner", "runner-m", job="check")


def test_a_mark_only_in_the_work_copy_does_not_count(remote) -> None:
    """The mark is read from the tree that ships."""
    (remote.repo / "pyproject.toml").write_text(MARK)
    assert "no macOS mark" in refused(remote, "--runner", "runner-m", job="check")


def test_a_dirty_tree_is_refused_before_the_scan(remote) -> None:
    """A marked job and a tree with a secret that is also dirty: the dirt is named."""
    commit(remote.repo, **{"pyproject.toml": MARK, "leak.txt": "zz-synthetic-private\n"})
    (remote.repo / "untracked").write_text("x")
    reason = refused(remote, "--runner", "runner-m", job="check")
    assert reason.startswith("unstaged change or untracked file (1 paths)")


def test_a_scan_hit_is_refused_by_label(remote) -> None:
    """Only the label is named."""
    commit(remote.repo, **{"leak.txt": "zz-synthetic-private\n"})
    assert refused(remote, "--runner", "runner-a") == "pre-ship scan hit: syn-private"


def test_runner_and_tier_exclude_each_other(remote) -> None:
    """The parser refuses both."""
    rc, _, err = remote.run("--runner", "runner-a", "--runner-tier", "linux")
    assert rc == 2 and "not allowed with argument" in err


def test_a_scan_that_cannot_answer_runs_locally(remote, monkeypatch: pytest.MonkeyPatch) -> None:
    """MR 3: no digest file, so the job runs here, as with no flag, and the log says why."""
    monkeypatch.delenv("HACF_EXPORT_DIGESTS")
    assert remote.run("--runner", "runner-a")[0] == 0
    assert remote.sched.ran() == ["pytest-x"] and remote.host.ssh.calls == []
    (acquire,) = remote.log()
    assert acquire.endswith(" fallback=local reason=scan-unknown") and "runner=" not in acquire
    assert "fallback=" not in remote.log("release")[0]
    assert remote.tickets() == {}


# --- placement (MR 5) ----------------------------------------------------------------------------


def test_a_tier_takes_the_first_runner_in_config_order(remote) -> None:
    """And a named one is that one."""
    assert remote.run("--runner-tier", "linux", command=exit_with(0))[0] == 0
    assert remote.run("--runner", "runner-b", command=exit_with(0))[0] == 0
    assert remote.aliases() == ["alias-a", "alias-a", "alias-b", "alias-b"]
    assert [line.split(" runner=")[1].split()[0] for line in remote.log()] == [
        "runner-a",
        "runner-b",
    ]


def test_the_second_runner_is_taken_when_the_first_is_full(remote) -> None:
    """Full by this host's lock, or by the runner's own count."""
    with remote.held("runner-a"):
        assert remote.run("--runner-tier", "linux", command=exit_with(0))[0] == 0
    remote.seed(runner_a="full", runner_b="up")
    assert remote.run("--runner-tier", "linux", command=exit_with(0))[0] == 0
    assert [" runner=runner-b " in line for line in remote.log()] == [True, True]


def test_the_second_slot(remote) -> None:
    """A runner with two slots takes the second while the first is held."""
    remote.config(CONFIG.format(busy=20).replace("os: linux,", "os: linux, slots: 2,", 1))
    remote.far.write_config(slots=2)
    with remote.held("runner-a"):
        assert remote.run("--runner", "runner-a", command=exit_with(0))[0] == 0
    assert " slot=2 " in remote.log()[0]


def test_each_runner_is_first_come_first_served(remote) -> None:
    """Of two waiting for one runner, the earlier is placed first; the remote ticket's keys."""
    remote.seed(runner_a="up")
    with remote.held("runner-a"):
        first = remote.start("--runner", "runner-a", job="pytest-1")
        remote.waiting("pytest-1")
        second = remote.start("--runner", "runner-a", job="pytest-2")
        remote.waiting("pytest-2")
        ticket = remote.tickets()["pytest-1"]
        assert ticket["remote"] is True and ticket["runner"] == "runner-a"
        assert ticket["runner_tier"] is None and ticket["pid"] == first.pid
        assert set(ticket["payload"]) == {"repo", "sha", "tree", "extra_sha", "scan"}
        assert (ticket["payload"]["repo"], ticket["payload"]["scan"]) == ("proj", "base")
        for key in ("job", "rig", "token", "needs", "lane", "tier", "enqueued_at", "blocked"):
            assert key in ticket, key
        assert remote.tickets("queue") == {}
        # the second may not pass the first even once the first has stopped polling for a while
        os.kill(first.pid, signal.SIGSTOP)
    still_waiting(second)
    assert remote.sched.ran() == []
    os.kill(first.pid, signal.SIGCONT)
    assert finish(first)[0] == 0 and finish(second)[0] == 0
    assert remote.sched.ran() == ["pytest-1", "pytest-2"]
    assert remote.tickets() == {}


def test_a_dead_ticket_holds_nobody_back(remote) -> None:
    """A ticket whose process is gone is dropped."""
    proc = subprocess.Popen(["true"])
    proc.wait()
    old = {
        "schema": "hacf.host/v1",
        "job": "gone",
        "pid": proc.pid,
        "enqueued_at": "2000-01-01T00:00:00Z",
        "candidates": ["runner-a"],
    }
    path = remote.sched.put_state("queue-remote/20000101T000000000000Z-1-dead.json", old)
    assert remote.run("--runner", "runner-a", command=exit_with(0))[0] == 0
    assert not path.exists()


def test_a_remote_ticket_changes_no_local_decision(remote, tool) -> None:
    """US-04: older and first, it is still invisible to the local queue."""
    ticket = {
        "schema": "hacf.host/v1",
        "job": "far",
        "rig": "rig-x",
        "pid": os.getpid(),
        "token": "t",
        "tier": 0,
        "needs": {"ram_mb": 10**9, "gpu": True},
        "lane": "cpu",
        "enqueued_at": "2000-01-01T00:00:00Z",
        "blocked": None,
        "remote": True,
    }
    remote.sched.put_state("queue-remote/20000101T000000000000Z-1-live.json", ticket)
    assert tool.live_tickets(remote.host.state) == []
    code, _, err = finish(remote.sched.job("here"))
    assert (code, err) == (0, "")
    assert remote.sched.status()["queue"] == []


# --- fallback (MR 6) -----------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["down", "blocked"])
def test_a_runner_down_or_blocked_falls_back_keeping_its_place(remote, state: str) -> None:
    """The ticket moves to queue/ under the same name with its first enqueue time."""
    _, done = remote.sched.blocker()
    remote.seed(runner_a="full", runner_b="full")
    proc = remote.start("--runner-tier", "linux")
    remote.waiting("pytest-x")
    before = remote.tickets()["pytest-x"]
    time.sleep(1.1)
    remote.seed(runner_a=state, runner_b=state)
    wait_for(lambda: "pytest-x" in remote.sched.tickets())
    after = remote.sched.tickets()["pytest-x"]
    assert after["enqueued_at"] == before["enqueued_at"]
    assert after["file"].name == before["file"].name and remote.tickets() == {}
    gone = {"remote", "runner", "runner_tier", "payload", "candidates"}
    assert not gone & set(after) and after["lane"] == "cpu"
    done.write_text("")
    assert finish(proc)[0] == 0
    assert remote.log()[0].endswith(f" fallback=local reason={state}")
    assert remote.sched.ran() == ["pytest-x"]


def test_unreachable_runners_fall_back_at_once(remote) -> None:
    """Every candidate down: local now."""
    remote.host.ssh.reply(stderr="ssh: no route\n", rc=255)
    rc, _, err = remote.run("--runner-tier", "any")
    assert rc == 0, err
    assert remote.log()[0].endswith(" fallback=local reason=down")
    assert remote.aliases() == ["alias-a", "alias-b", "alias-m"]


@pytest.mark.parametrize("second", ["full", "down"], ids=["all busy", "one down"])
def test_busy_past_the_limit_joins_the_back(remote, second: str) -> None:
    """After busy_fallback_min with no runner able to take it, at the move time."""
    _, done = remote.sched.blocker()
    remote.seed(runner_a="full", runner_b=second)
    proc = remote.start("--runner-tier", "linux")
    remote.waiting("pytest-x")
    old = remote.backdate("pytest-x", 19)
    still_waiting(proc)
    assert "pytest-x" in remote.tickets() and "pytest-x" not in remote.sched.tickets()
    old = remote.backdate("pytest-x", 21)
    wait_for(lambda: "pytest-x" in remote.sched.tickets())
    moved = remote.sched.tickets()["pytest-x"]["enqueued_at"]
    age = datetime.now(timezone.utc) - datetime.fromisoformat(moved.replace("Z", "+00:00"))
    assert moved > old and age < timedelta(minutes=1)
    done.write_text("")
    assert finish(proc)[0] == 0
    assert remote.log()[0].endswith(" fallback=local reason=busy")


def test_busy_fallback_0_never_falls_back(remote) -> None:
    """It waits, then 75 `runner busy`."""
    remote.config(busy=0)
    remote.seed(runner_a="full", runner_b="full")
    proc = remote.start("--runner-tier", "linux", "--wait-s", TICKET_WAIT_S)
    remote.waiting("pytest-x")
    remote.backdate("pytest-x", 600)
    code, _, err = finish(proc)
    assert code == 75 and b"runner busy; retry later (exit 75)" in err
    assert remote.sched.ran() == [] and remote.tickets() == {} and remote.log() == []


NAMED = ("--runner", "runner-a")
OTHER_OS = ("--runner", "runner-m")
NO_TIER = ("--runner-tier", "macos" if LOCAL == "linux" else "linux")


# ("--runner", "runner-m") × down is F16: it answers at once; its own test covers it
@pytest.mark.parametrize(
    "flags,state",
    [
        pytest.param(NAMED, "full", id="named-full"),
        pytest.param(NAMED, "blocked", id="named-blocked"),
        pytest.param(NAMED, "down", id="named-down"),
        pytest.param(OTHER_OS, "full", id="named other os-full"),
        pytest.param(OTHER_OS, "blocked", id="named other os-blocked"),
        pytest.param(NO_TIER, "full", id="tier without this os-full"),
        pytest.param(NO_TIER, "blocked", id="tier without this os-blocked"),
        pytest.param(NO_TIER, "down", id="tier without this os-down"),
    ],
)
def test_what_never_falls_back(remote, flags, state: str) -> None:
    """75 after --wait-s, with the reason; nothing runs here."""
    other = flags[1] if flags[0] == "--runner" else "runner-m"
    remote.seed(**{other.replace("-", "_"): state, "runner_a": state})
    proc = remote.start(*flags, "--wait-s", TICKET_WAIT_S if state == "full" else "1")
    if state == "full":
        remote.waiting("pytest-x")
        remote.backdate("pytest-x", 600)
    code, out, err = finish(proc)
    why = "busy" if state == "full" else "down"
    assert (code, out) == (75, b""), err
    assert f"runner {why}; retry later (exit 75)".encode() in err
    assert remote.sched.ran() == [] and remote.tickets() == {} and remote.tickets("queue") == {}


def test_a_named_runner_of_another_os_that_is_down_is_75_at_once(remote) -> None:
    """F16: no wait and never local."""
    remote.seed(runner_m="down")
    began = time.monotonic()
    code, _, err = remote.run("--runner", "runner-m", "--wait-s", "600")
    assert code == 75 and "runner down; retry later (exit 75)" in err
    assert time.monotonic() - began < 30 and remote.sched.ran() == []


def test_a_dev_copy_refuses_a_results_root_inside_the_work_tree(
    remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U18: exit 2 before any ticket, payload or ssh call."""
    monkeypatch.setenv("HACF_DEV_COPY", "1")
    monkeypatch.setenv("XDG_STATE_HOME", str(remote.repo / "state"))
    code, out, err = remote.run("--runner", "runner-a")
    results = remote.repo / "state" / "hacf" / "runner-results"
    line = f"dev copy: refusing the results root inside the work tree ({results})"
    assert (code, out, err.splitlines()) == (2, "", [line])
    assert remote.tickets() == {} and remote.host.ssh.calls == [] and remote.sched.ran() == []
    assert list(remote.tmpdir.iterdir()) == []


def test_a_dev_copy_still_refuses_a_live_results_root(remote, tmp_path: Path) -> None:
    """The live-dir rule and its line are unchanged, with `pwd` answering a temp home."""
    base = tmp_path / "guard"
    base.mkdir()
    guard = Guard(base)
    argv = ["job", "run", "--runner", "runner-a", "--job", "pytest-x", "--rig", "rig-x", "--"]
    env = clean_env(HACF_DEV_COPY="1", XDG_STATE_HOME=str(guard.real / ".local" / "state"))
    proc = subprocess.run(
        [PY, guard.script, guard.real, TOOL, *argv, *remote.sched.record("pytest-x")],
        cwd=remote.repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 2, (proc.stdout, proc.stderr)
    assert "dev copy: refusing the live lock (" in proc.stderr
    assert remote.tickets() == {} and remote.host.ssh.calls == [] and remote.sched.ran() == []


def test_without_a_dev_copy_a_results_root_in_the_work_tree_places(
    remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing changes without HACF_DEV_COPY=1."""
    monkeypatch.delenv("HACF_DEV_COPY", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(remote.repo / "state"))
    code, _, err = remote.run("--runner", "runner-a", command=exit_with(0))
    assert (code, err) == (0, "")
    assert remote.aliases() == ["alias-a", "alias-a"]


def test_removing_remote_falls_queued_tickets_back(remote) -> None:
    """The rollback of §5.5."""
    remote.seed(runner_a="full", runner_b="full")
    proc = remote.start("--runner-tier", "linux")
    remote.waiting("pytest-x")
    remote.config("priority: []\n")
    assert finish(proc)[0] == 0
    assert remote.log()[0].endswith(" fallback=local reason=down")


def test_a_fallback_inside_a_held_lock_leaves_no_ticket(remote) -> None:
    """A re-entrant caller runs in place; no ticket may outlive the placement."""
    remote.seed(runner_a="down", runner_b="down")
    inner = [PY, str(TOOL), "job", "run", "--runner-tier", "linux", "--job", "pytest-in"]
    inner += ["--rig", "rig-x", "--", *remote.sched.record("inner")]
    code, _, err = finish(
        remote.sched.job("outer", command=["env", "-C", str(remote.repo), *inner])
    )
    assert code == 0, err
    assert remote.sched.ran() == ["inner"]
    assert remote.tickets() == {} and remote.tickets("queue") == {}


# --- T4, the macOS mark --------------------------------------------------------------------------


def test_a_marked_verdict_job_goes_to_macos(remote) -> None:
    """Named, by tier, and as the first of `any`."""
    commit(remote.repo, **{"pyproject.toml": MARK})
    remote.config(MAC_FIRST)
    for flags in (("--runner", "runner-m"), ("--runner-tier", "macos"), ("--runner-tier", "any")):
        remote.seed(runner_m="up", runner_a="up")
        assert remote.run(*flags, job="check", command=exit_with(0))[0] == 0
    assert [" runner=runner-m slot=1 os=macos " in x for x in remote.log(job="check")] == [True] * 3


def test_any_skips_the_mac_for_an_unmarked_verdict_job(remote) -> None:
    """A job that is no verdict job still goes there."""
    remote.config(MAC_FIRST)
    remote.seed(runner_m="up", runner_a="up")
    assert remote.run("--runner-tier", "any", job="check", command=exit_with(0))[0] == 0
    assert remote.run("--runner-tier", "any", command=exit_with(0))[0] == 0
    assert " runner=runner-a " in remote.log(job="check")[0]
    assert " runner=runner-m " in remote.log()[0]


def test_an_unmarked_verdict_job_stays_off_the_mac_while_it_waits(remote) -> None:
    """The exclusion holds at every poll, and a full Linux runner sends it local."""
    remote.config(MAC_FIRST)
    remote.seed(runner_m="up", runner_a="full")
    proc = remote.start("--runner-tier", "any", job="check")
    remote.waiting("check")
    assert remote.tickets()["check"]["candidates"] == ["runner-a"]
    still_waiting(proc)
    remote.seed(runner_m="up", runner_a="down")
    assert finish(proc)[0] == 0
    assert remote.log(job="check")[0].endswith(" fallback=local reason=down")
    assert "alias-m" not in remote.aliases()


def test_any_with_only_the_mac_runs_an_unmarked_verdict_job_here(remote) -> None:
    """D11: with no other runner, HACF's check runs locally."""
    remote.config(
        MAC_FIRST.replace("    runner-a: {ssh: alias-a, os: linux, max_job_s: 600}\n", "")
    )
    remote.seed(runner_m="up")
    assert remote.run("--runner-tier", "any", job="check")[0] == 0
    assert remote.log(job="check")[0].endswith(" fallback=local reason=blocked")
    assert remote.host.ssh.calls == []


def test_the_toml_fallback_reads_the_mark(tool) -> None:
    """Python 3.10 has no tomllib: its reader gives the same table, integers included."""
    expected = {"jobs": ["^check$"], "max_linux_only_skips": 0, "evidence": "row synthetic-1"}
    name = "tool.hacf.runners.macos_verdict"
    assert tool._mini_toml_table(MARK, name, ints=True) == expected
    assert tool._toml_table(MARK, name, ints=True) == expected
    with pytest.raises(ValueError):
        tool._mini_toml_table(MARK, name)


# --- after dispatch (P200) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"rc": 255}, "ssh"),
        ({"stdout_hex": final(code=75, reason="caller gone").hex()}, "caller gone"),
        ({"stdout_hex": final(code=75, reason="runner full").hex()}, "runner full"),
        ({"stdout_hex": b"junk".hex()}, "transport"),
    ],
    ids=["ssh", "caller gone", "runner full", "transport"],
)
def test_no_fallback_after_dispatch(remote, reply: dict, reason: str) -> None:
    """P200 (b): once dispatched, the code is the answer; nothing runs here."""
    remote.seed(runner_a="up")
    remote.host.ssh.reply(**reply)
    code, _, err = remote.run("--runner-tier", "linux")
    assert code == 75 and f"runner runner-a: {reason} (exit 75)" in err
    assert remote.sched.ran() == [] and len(remote.log()) == 1
    assert "fallback=" not in remote.log()[0] and remote.tickets("queue") == {}
    assert not remote.slot(kind="json").exists()


def test_a_lock_mismatch_is_exit_1_with_its_reason(remote) -> None:
    """The tree's own fault keeps its code."""
    remote.seed(runner_a="up")
    remote.host.ssh.reply(stdout_hex=final(code=1, reason="uv.lock out of date").hex())
    code, _, err = remote.run("--runner", "runner-a")
    assert code == 1 and "uv.lock out of date (exit 1)" in err


# A link that goes silent: it takes the request, notes when its stdin ends, and says nothing more
# (or, told to, only then answers).
SILENT = """\
import sys, time
while sys.stdin.buffer.read(65536):
    pass
open(sys.argv[1], "w").write("eof\\n")
if len(sys.argv) > 2:
    sys.stdout.buffer.write(bytes.fromhex(sys.argv[2]))
    sys.stdout.flush()
time.sleep(60)
"""


@pytest.mark.parametrize(
    "late", [None, final(code=75, reason="caller gone")], ids=["silent", "answers late"]
)
def test_a_silent_link_ends_at_the_client_deadline(
    remote, tool, monkeypatch: pytest.MonkeyPatch, capsys, late: bytes | None
) -> None:
    """P200 (a): stdin is closed, `X` is awaited, ssh is killed; 75 `transport timeout`."""
    assert tool.RUNNER_DEADLINE_SLACK_S == 120
    remote.config(CONFIG.format(busy=20).replace("max_job_s: 600", "max_job_s: 60"))
    remote.seed(runner_a="up")
    script, eof = remote.tmp / "silent.py", remote.tmp / "eof"
    script.write_text(SILENT)
    extra = [] if late is None else [late.hex()]
    remote.host.ssh.reply(exec=[PY, str(script), str(eof), *extra])
    monkeypatch.setattr(tool, "RUNNER_DEADLINE_SLACK_S", -59.0)  # a deadline of 1 s
    monkeypatch.setattr(tool, "RUNNER_EOF_WAIT_S", 1.0)
    monkeypatch.setattr(tempfile, "tempdir", str(remote.tmpdir))
    monkeypatch.chdir(remote.repo)
    argv = ["job", "run", "--runner-tier", "linux", "--job", "pytest-x", "--rig", "rig-x", "--"]
    began = time.monotonic()
    assert tool.main([*argv, *remote.sched.record("pytest-x")]) == 75
    taken = time.monotonic() - began
    assert 1.0 <= taken < 30 and eof.read_text() == "eof\n"
    assert "runner runner-a: transport timeout (exit 75)" in capsys.readouterr().err
    assert remote.sched.ran() == [] and "fallback=" not in remote.log()[0]
    assert not remote.slot(kind="json").exists()
    with remote.held("runner-a"):
        pass


def test_the_deadline_is_the_runners_max_job_s_and_120(
    remote, tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What placement passes to `remote_exec`."""
    remote.seed(runner_a="up")
    seen = []

    def fake(runner, meta, payload_path, results_root, *, deadline_s=None):
        seen.append((deadline_s, meta["max_job_s"], sorted(meta)))
        return tool.RemoteResult(0, None, None, 7)

    monkeypatch.setattr(tool, "remote_exec", fake)
    monkeypatch.chdir(remote.repo)
    argv = ["job", "run", "--runner", "runner-a", "--job", "pytest-x", "--rig", "rig-x", "--"]
    assert tool.main([*argv, "true"]) == 0
    keys = "argv client_version cwd_rel history_sha job max_job_s op rig scan".split()
    assert seen == [(720, 600, keys)]
    assert " peak_mb=7 runner=runner-a " in remote.log("release")[0]


# --- signals -------------------------------------------------------------------------------------


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_a_signal_while_waiting_removes_the_ticket(remote, number: signal.Signals) -> None:
    """Exit 128 + the signal, as a local waiter."""
    remote.seed(runner_a="full")
    proc = remote.start("--runner", "runner-a")
    remote.waiting("pytest-x")
    proc.send_signal(number)
    assert finish(proc)[0] == 128 + number
    assert remote.tickets() == {} and remote.sched.ran() == []
    assert list(remote.tmpdir.glob("hacf-remote-*")) == []


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_a_signal_during_the_run_stops_the_remote_job(remote, number: signal.Signals) -> None:
    """The ssh stdin closes, the entry stops the job, the slot is released and nothing runs here."""
    pidfile = remote.tmp / "job.pid"
    code = (
        "import os, time\n"
        f"open({str(pidfile)!r} + '.tmp', 'w').write(str(os.getpid()))\n"
        f"os.replace({str(pidfile)!r} + '.tmp', {str(pidfile)!r})\n"
        "time.sleep(60)\n"
    )
    proc = remote.start("--runner-tier", "linux", command=[PY, "-c", code])
    wait_for(pidfile.exists)
    proc.send_signal(number)
    status, _, err = finish(proc)
    assert status == 75 and b"caller gone (exit 75)" in err
    pid = int(pidfile.read_text())
    wait_for(lambda: not Path(f"/proc/{pid}").exists() or "Z" in _state(pid))
    assert not remote.slot(kind="json").exists() and len(remote.log("release")) == 1


def _state(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
    except FileNotFoundError:
        return "Z"


# --- with neither flag (MR 1) --------------------------------------------------------------------

LOOK = """\
import json, pathlib, sys, time
time.sleep(0.8)  # the record has its pgid and a sample by now
lock, state, out = map(pathlib.Path, sys.argv[1:4])
seen = {}
for root in (lock.parent, state):
    for path in sorted(root.rglob("*")):
        if path.is_file():
            name = f"{root.name}/{path.relative_to(root).as_posix()}"
            seen[name] = path.read_text(errors="replace")
out.write_text(json.dumps(seen))
"""


def _normal(text: str, lanes: int = 1) -> str:
    """A state file or log line without its times, pids, tokens and ticket names.

    With two lanes a lane lease also writes `proto` 3, ends its acquire line in `kit=` (P278) and
    its release line in `exit=` (P281); only then are those hidden, so one lane compares raw.
    """
    if lanes == 2:
        text = re.sub(r'"proto": 3', '"proto": 2', text)
        text = re.sub(r" kit=\S+", "", text)
        text = re.sub(r" exit=\d+", "", text)
    text = re.sub(r"\d{8}T\d{12}Z-\d+-[0-9a-f]{8}\.json", "<ticket>", text)
    text = re.sub(r"\d{4}-\d\d-\d\dT[0-9:.]+Z", "<time>", text)
    text = re.sub(r"\b(waited|held)=[0-9.]+s", r"\1=<s>", text)
    text = re.sub(r"\bpid=\d+", "pid=<n>", text)
    text = re.sub(r'"(pid|pgid|peak_mb)": \d+', r'"\1": <n>', text)
    text = re.sub(r"\bpeak_mb=\d+", "peak_mb=<n>", text)
    return re.sub(r'"token": "[0-9a-f]+"', '"token": "<t>"', text)


@pytest.mark.parametrize("lanes", [1, 2])
@pytest.mark.parametrize("flags", [(), ("--gpu",)], ids=["cpu", "gpu"])
def test_a_local_run_is_exactly_v0610(
    remote, monkeypatch: pytest.MonkeyPatch, lanes: int, flags: tuple
) -> None:
    """With neither flag: the same state files while it runs and after, and the same log lines."""
    commit_id, sha = V0610
    have = subprocess.run(
        ["git", "cat-file", "-e", f"{commit_id}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    if have.returncode != 0:
        pytest.skip(f"the public v0.6.10 commit {commit_id[:12]} is not in this clone")
    source = subprocess.run(
        ["git", "show", f"{commit_id}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert hashlib.sha256(source).hexdigest() == sha
    old = remote.tmp / "hacf-host-0610.py"
    old.write_bytes(source)
    remote.config(f"heavy_lanes: {lanes}\n" + CONFIG.format(busy=20))
    seen = {}
    for label, tool_path in (("before", old), ("after", TOOL)):
        base = remote.tmp / label
        lock, state = base / "lockdir" / "heavy-job.lock", base / "host-state"
        for name, value in (("HACF_HEAVY_LOCK_PATH", lock), ("HACF_HOST_STATE_DIR", state)):
            assert Path(value).is_relative_to(remote.tmp)  # the old file has no other guard
            monkeypatch.setenv(name, str(value))
        look = base / "look.json"
        base.mkdir()
        command = [PY, "-c", LOOK, str(lock), str(state), str(look)]
        argv = [PY, str(tool_path), "job", "run", "--job", "j", "--rig", "rig-x", *flags, "--"]
        done = finish(remote.sched.start([*argv, *command]))
        assert done == (0, "", ""), done
        after = {
            f"{root.name}/{p.relative_to(root).as_posix()}": p.read_text(errors="replace")
            for root in (lock.parent, state)
            for p in sorted(root.rglob("*"))
            if p.is_file() and not {"swap", "peaks"} & set(p.name.split("."))  # measurements
        }
        found = json.loads(look.read_text()).items()
        during = {k: v for k, v in found if not {"swap", "peaks"} & set(k.split("."))}
        seen[label] = [
            {_normal(k, lanes): _normal(v, lanes) for k, v in files.items()}
            for files in (during, after)
        ]
    assert seen["after"] == seen["before"]
    during, after = seen["after"]
    assert any(k.startswith("host-state/queue/") for k in during)
    assert not any("runner" in k or "queue-remote" in k for k in [*during, *after])


# --- a faulty remote: section (OPR.99.0.25.21) -------------------------------------------------

FAULTY = CONFIG.format(busy=20)
BAD_ALIAS = FAULTY.replace(
    "  runners:\n", "  runners:\n    runner-z: {ssh: a@b, os: linux, max_job_s: 600}\n"
)


@pytest.mark.parametrize(
    ("config", "named"),
    [
        (BAD_ALIAS, "remote.runners.runner-z.ssh"),
        (FAULTY.replace("['^pytest', '^check']", "7"), "remote.remote_jobs"),
        (FAULTY + "  runner_jobs: []\n", "remote.runner_jobs: unknown key"),
        ("remote: [\n", "(top level): not valid YAML"),
        ("remote: 7\n", "remote: expected a mapping"),
    ],
    ids=["bad alias", "jobs not a list", "unknown key", "not yaml", "not a mapping"],
)
def test_a_faulty_remote_section_refuses_placement(remote, config: str, named: str) -> None:
    """Exit 2 naming the problem: no ticket, no payload and no ssh."""
    remote.config(config)
    rc, out, err = remote.run("--runner-tier", "linux")
    assert (rc, out) == (2, "")
    assert "host.yml has a problem in remote: host.yml: " in err and named in err
    assert len(err.splitlines()) == 1 and "more; run" not in err
    assert remote.tickets() == {} and remote.host.ssh.calls == []
    assert list(remote.tmpdir.glob("hacf-remote-*")) == []


def test_further_remote_problems_are_counted(remote) -> None:
    """The first problem is shown and the others counted."""
    remote.config(FAULTY + "  one: 1\n  two: 2\n")
    rc, _, err = remote.run("--runner", "runner-a")
    assert rc == 2 and "remote.one: unknown key (+1 more; run hacf-host.py config check)" in err
    assert "remote.two" not in err


def test_a_problem_outside_remote_does_not_refuse_placement(remote) -> None:
    """A bad `priority:` is the local scheduler's business."""
    remote.config("priority: 7\n" + FAULTY)
    assert remote.run("--runner", "runner-a", command=exit_with(0))[0] == 0
    assert remote.aliases() == ["alias-a", "alias-a"]


def test_a_local_job_ignores_a_faulty_remote_section(remote) -> None:
    """With no runner flag the job runs here, as before."""
    remote.config(BAD_ALIAS)
    rc, out, err = remote.run(command=exit_with(0))
    assert (rc, out) == (0, "") and "problem in remote" not in err
    assert remote.host.ssh.calls == []
