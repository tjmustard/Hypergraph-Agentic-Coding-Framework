"""Tests of the client side of the runner protocol and `runner check` (OPR.99.0.24.4).

The fake `ssh` of conftest.py is the only transport: it either execs the runner entry here, with a
temp config and jobs root, or answers with bytes this file frames. The entry never runs without
`--config`, and a fake `pgrep` on its path fails the test if called (P197). Nothing here reaches a
runner. Names are synthetic.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import signal
import struct
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from .conftest import TOOL

ENTRY = REPO_ROOT / "openrig/hacf/bin/hacf-runner-exec.py"
WAIT_S = 60
RUNNER = {"ssh": "runner-a-alias", "os": "linux", "slots": 1, "tiers": ["linux"], "max_job_s": 600}
SSH_ARGV = [
    "-a",
    "-x",
    "-o",
    "BatchMode=yes",
    "-o",
    "ClearAllForwardings=yes",
    "-o",
    "ConnectTimeout=10",
    "runner-a-alias",
]
CONFIG = "remote:\n  runners:\n    runner-a: {ssh: runner-a-alias, os: linux}\n"
FAKE_PGREP = """\
#!{python}
import sys
open({base!r} + "/pgrep.calls", "a").write("called\\n")
sys.exit(97)
"""


# --- the far end -------------------------------------------------------------------------------


class Far:
    """The runner at the far end: its jobs root and config, put behind the fake `ssh`."""

    def __init__(self, base: Path, ssh) -> None:
        """Lay the runner out under `base`."""
        self.base = base
        self.jobs = base / "jobs"
        self.tools = base / "tools"
        self.mem = base / "mem"
        self.block = base / "blocked.json"
        for path in (self.jobs, self.tools):
            path.mkdir(parents=True)
        pgrep = self.tools / "pgrep"
        pgrep.write_text(FAKE_PGREP.format(python=sys.executable, base=str(self.tools)))
        pgrep.chmod(0o755)
        self.mem.write_text("100000\n")
        self.config = {
            "jobs_root": str(self.jobs),
            "slots": 1,
            "py310": str(base / "py310" / "python"),
            "uv": str(self.tools / "uv"),
            "block_file": None,
            "min_free_mb": 1000,
            "mem_file": str(self.mem),
            "timing_scale": 0.02,
        }
        self.config_path = base / "config.json"
        self.write_config()
        argv = [sys.executable, "-B", str(ENTRY), "--config", str(self.config_path)]
        ssh.reply(exec=argv)

    def write_config(self, **changes: object) -> None:
        """Write the config with the changes."""
        self.config.update(changes)
        self.config_path.write_text(json.dumps(self.config))

    def set_window(self, start: timedelta, until: timedelta) -> str:
        """A block window around now; its `until` as the entry writes it."""
        now = datetime.now(timezone.utc)
        stamps = [(now + d).strftime("%Y-%m-%dT%H:%M:%SZ") for d in (start, until)]
        self.block.write_text(json.dumps({"from": stamps[0], "until": stamps[1]}))
        self.write_config(block_file=str(self.block))
        return stamps[1]


@pytest.fixture
def far(host, tmp_path: Path):
    """A runner under tmp_path behind the fake `ssh`; no test may have reached `pgrep`."""
    made = Far(tmp_path / "far", host.ssh)
    yield made
    assert not (made.tools / "pgrep.calls").exists(), "a test config reached the uid sweep"


@pytest.fixture
def results(tmp_path: Path) -> Path:
    """Where a test's results land."""
    return tmp_path / "results-root"


def payload(tmp_path: Path) -> Path:
    """A one-file payload tar."""
    path = tmp_path / "payload.tar"
    path.write_bytes(tar_bytes(("a.txt", b"alpha\n")))
    return path


def tar_bytes(*members: tuple) -> bytes:
    """A tar of `(name, data)` files, or of ready `TarInfo`s."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for member in members:
            if isinstance(member, tarfile.TarInfo):
                tar.addfile(member)
                continue
            info = tarfile.TarInfo(member[0])
            info.size = len(member[1])
            tar.addfile(info, io.BytesIO(member[1]))
    return buffer.getvalue()


def special(name: str, kind: bytes, link: str = "") -> tarfile.TarInfo:
    """A member that is not a regular file."""
    info = tarfile.TarInfo(name)
    info.type, info.linkname = kind, link
    return info


def meta(argv: list[str], **changes: object) -> dict:
    """A run's meta."""
    made = {
        "op": "run",
        "job": "pytest-x",
        "rig": "rig-x",
        "argv": argv,
        "cwd_rel": "",
        "max_job_s": 600,
        "scan": "clean",
        "client_version": "0.6.10",
        "history_sha": None,
    }
    made.update(changes)
    return made


def py(code: str) -> list[str]:
    """An argv that runs `code` in this interpreter."""
    return [sys.executable, "-c", code]


def run(tool, tmp_path: Path, results: Path, argv: list[str], **changes: object):
    """`remote_exec` of one job."""
    return tool.remote_exec(RUNNER, meta(argv, **changes), payload(tmp_path), results)


def dirs(root: Path) -> list[Path]:
    """The result dirs under `root`."""
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


# --- run, end to end ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 1, 2, 75])
def test_the_exit_code_is_relayed(tool, far, tmp_path, results, code: int) -> None:
    """The job's own exit code, 75 included, comes back with no reason."""
    done = run(tool, tmp_path, results, py(f"raise SystemExit({code})"))
    assert (done.code, done.reason) == (code, None)
    assert done.results_dir.parent == results and isinstance(done.peak_mb, int)


def test_output_is_byte_identical(tool, far, tmp_path, results, capsysbinary) -> None:
    """`O` and `E` bytes are the job's own, binary and larger than one frame included."""
    code = (
        "import sys\n"
        "sys.stdout.buffer.write(bytes(range(256)) * 9000 + b'\\x00no newline')\n"
        "sys.stderr.buffer.write(b'X\\x00\\x00\\x00\\x01 not a frame\\r\\n\\xff\\xfe')\n"
    )
    local = subprocess.run(py(code), capture_output=True, check=True)
    done = run(tool, tmp_path, results, py(code))
    out, err = capsysbinary.readouterr()
    assert (done.code, out, err) == (0, local.stdout, local.stderr)


def test_the_results_are_extracted(tool, far, tmp_path, results) -> None:
    """Dirs and files land under `<job>-<UTC>-<6 hex>`."""
    script = 'cd "$HACF_RESULTS_DIR" && mkdir -p sub/empty && printf junit > sub/junit.xml'
    done = run(tool, tmp_path, results, ["sh", "-c", script], job="check/../x y")
    assert done.code == 0
    name = done.results_dir.name
    assert tool.re.fullmatch(r"check_\.\._x_y-\d{8}T\d{6}Z-[0-9a-f]{6}", name), name
    found = sorted(p.relative_to(done.results_dir).as_posix() for p in done.results_dir.rglob("*"))
    assert found == ["sub", "sub/empty", "sub/junit.xml"]
    assert (done.results_dir / "sub/junit.xml").read_text() == "junit"


def test_the_newest_20_result_dirs_are_kept(tool, far, tmp_path, results) -> None:
    """Older dirs go; a file, a link and what it points to stay."""
    results.mkdir()
    for n in range(23):
        old = results / f"old-{n:02}"
        (old / "inner").mkdir(parents=True)
        os.utime(old, (1000 + n, 1000 + n))
    outside = tmp_path / "outside"
    outside.mkdir()
    os.utime(outside, (1, 1))
    (results / "link").symlink_to(outside)
    (results / "a-file").write_text("kept")
    done = run(tool, tmp_path, results, ["true"])
    kept = [p.name for p in dirs(results) if not p.is_symlink()]
    assert kept == sorted([done.results_dir.name, *(f"old-{n:02}" for n in range(4, 23))])
    assert outside.is_dir() and (results / "link").is_symlink() and (results / "a-file").exists()


def test_the_ssh_command_and_environment(tool, far, host, tmp_path, results, monkeypatch) -> None:
    """The argv is MR 2's list exactly; only five variables reach ssh, each only when set."""
    for name, value in (("USER", "u"), ("LOGNAME", "u"), ("LANG", "C.UTF-8")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("SSH_AUTH_SOCK", "/nonexistent-hacf/agent")
    monkeypatch.setenv("HACF_DECOY", "never")
    assert run(tool, tmp_path, results, ["true"]).code == 0
    assert host.ssh.calls == [SSH_ARGV]
    assert sorted(host.ssh.envs[0]) == ["HOME", "LANG", "LOGNAME", "PATH", "USER"]
    monkeypatch.delenv("USER")
    monkeypatch.delenv("LANG")
    assert run(tool, tmp_path, results, ["true"]).code == 0
    assert sorted(host.ssh.envs[1]) == ["HOME", "LOGNAME", "PATH"]


def test_a_refusal_of_the_runner_is_relayed(tool, far, tmp_path, results) -> None:
    """A blocked runner is 75 with its reason, and nothing is extracted."""
    until = far.set_window(timedelta(minutes=1), timedelta(hours=1))
    done = run(tool, tmp_path, results, ["true"])
    assert done == (75, f"blocked: oin window until {until}", None, None)
    assert dirs(results) == []


def test_a_large_payload_to_a_refusing_runner(tool, far, tmp_path, results) -> None:
    """The entry drains a payload it refused; the client does not hang on it."""
    far.set_window(timedelta(minutes=1), timedelta(hours=1))
    big = tmp_path / "big.tar"
    big.write_bytes(tar_bytes(("big", b"x" * (8 << 20))))
    done = tool.remote_exec(RUNNER, meta(["true"]), big, results)
    assert done.code == 75 and done.reason.startswith("blocked: ")


# --- transport faults --------------------------------------------------------------------------


def frame(channel: bytes, data: bytes) -> bytes:
    """One response frame."""
    return channel + struct.pack(">I", len(data)) + data


def final(**answer: object) -> bytes:
    """An `X` frame."""
    return frame(b"X", json.dumps(answer).encode())


def answer(results_tar: bytes = b"", **changes: object) -> bytes:
    """A successful run's frames carrying `results_tar`."""
    said = {
        "code": 0,
        "results_len": len(results_tar),
        "results_sha256": hashlib.sha256(results_tar).hexdigest(),
        "peak_mb": 3,
    }
    said.update(changes)
    chunks = frame(b"R", results_tar) if results_tar else b""
    return chunks + final(**said)


GOOD = tar_bytes(("ok.txt", b"ok"))
BIG = b"O" + struct.pack(">I", 2 << 20) + b"x" * (2 << 20)

# fault → (the stream, ssh's exit code, the reason)
FAULTS = {
    "truncated mid-frame": (answer(GOOD)[:-5], 0, "transport"),
    "truncated mid-header": (b"O\x00\x00", 0, "transport"),
    "no X": (frame(b"O", b"half"), 0, "transport"),
    "nothing at all": (b"", 0, "transport"),
    "corrupt sha256": (answer(GOOD, results_sha256="0" * 64), 0, "transport"),
    "wrong length": (answer(GOOD, results_len=len(GOOD) + 1), 0, "transport"),
    "exit 255": (b"", 255, "ssh"),
    "cut with exit 255": (answer(GOOD)[:40], 255, "ssh"),
    "2 MiB frame": (BIG + answer(GOOD), 0, "transport"),
    "unknown channel": (frame(b"Z", b"x") + answer(GOOD), 0, "transport"),
    "bytes after X": (answer(GOOD) + b"O", 0, "transport"),
    "X is no JSON": (frame(b"X", b"{"), 0, "transport"),
    "X is no object": (frame(b"X", b"[0]"), 0, "transport"),
    "no code": (final(results_len=0), 0, "transport"),
    "code out of range": (answer(GOOD, code=256), 0, "transport"),
    "success without results": (final(code=0), 0, "transport"),
    "a reason with code 0": (final(code=0, reason="odd"), 0, "transport"),
    "another protocol": (final(code=75, reason="protocol", proto=2), 0, "outdated"),
    "not a tar": (answer(b"junk" * 300), 0, "transport"),
}


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_transport_fault_is_75(tool, host, tmp_path, results, fault: str) -> None:
    """Every infrastructure failure is 75 with its reason, never the job's verdict."""
    stream, rc, reason = FAULTS[fault]
    if reason == "outdated":
        reason = f"runner entry outdated: install {tool.HACF_HOST_VERSION}"
    host.ssh.reply(stdout_hex=stream.hex(), rc=rc)
    done = run(tool, tmp_path, results, ["true"])
    assert (done.code, done.reason, done.results_dir) == (75, reason, None)
    assert dirs(results) == []


def test_a_good_canned_answer(tool, host, tmp_path, results) -> None:
    """The control of the table above: the same frames, unharmed, are taken."""
    host.ssh.reply(stdout_hex=answer(GOOD).hex())
    done = run(tool, tmp_path, results, ["true"])
    assert (done.code, done.reason, done.peak_mb) == (0, None, 3)
    assert (done.results_dir / "ok.txt").read_text() == "ok"


def test_x_stands_whatever_ssh_exits_with(tool, host, tmp_path, results) -> None:
    """A link that drops after the final frame changes nothing."""
    host.ssh.reply(stdout_hex=answer(GOOD, code=1).hex(), rc=255)
    assert run(tool, tmp_path, results, ["true"]).code == 1


def test_a_lock_mismatch_stays_exit_1(tool, host, tmp_path, results) -> None:
    """A refusal that is the tree's own fault keeps its code; it is never turned into 75."""
    host.ssh.reply(stdout_hex=final(code=1, reason="uv.lock out of date").hex())
    done = run(tool, tmp_path, results, ["true"])
    assert done == (1, "uv.lock out of date", None, None)


def test_ssh_stderr_is_passed_through(tool, host, tmp_path, results, capfd) -> None:
    """What ssh itself says reaches the caller's stderr unchanged."""
    host.ssh.reply(stderr="ssh: connect to host runner-a: timed out\n", rc=255)
    assert run(tool, tmp_path, results, ["true"]).reason == "ssh"
    assert capfd.readouterr().err == "ssh: connect to host runner-a: timed out\n"


def test_results_over_the_limit(tool, host, tmp_path, results, monkeypatch) -> None:
    """Past 256 MB the client stops reading and kills ssh."""
    assert tool.RUNNER_RESULTS_MAX == 256 << 20
    monkeypatch.setattr(tool, "RUNNER_RESULTS_MAX", 1000)
    host.ssh.reply(stdout_hex=(frame(b"R", b"x" * 600) * 2).hex(), sleep=WAIT_S)
    began = time.monotonic()
    done = run(tool, tmp_path, results, ["true"])
    assert (done.code, done.reason) == (75, "results too large")
    assert time.monotonic() - began < WAIT_S / 2


HOSTILE = {
    "symlink": [special("evil", tarfile.SYMTYPE, "/etc")],
    "dotdot": [("../escaped", b"x")],
    "inner dotdot": [("sub/../../escaped", b"x")],
    "absolute": [("/nonexistent-hacf/escaped", b"x")],
    "hard link": [("a", b"x"), special("b", tarfile.LNKTYPE, "a")],
    "fifo": [special("pipe", tarfile.FIFOTYPE)],
    "device": [special("dev", tarfile.CHRTYPE)],
    "duplicate": [("a", b"x"), ("a", b"y")],
    "file as a parent": [("a", b"x"), ("a/b", b"y")],
}


@pytest.mark.parametrize("case", list(HOSTILE))
def test_a_hostile_result_member(tool, host, tmp_path, results, case: str) -> None:
    """Nothing of such a tar is extracted: 75 `transport`."""
    host.ssh.reply(stdout_hex=answer(tar_bytes(("first", b"1"), *HOSTILE[case])).hex())
    done = run(tool, tmp_path, results, ["true"])
    assert (done.code, done.reason, done.results_dir) == (75, "transport", None)
    assert dirs(results) == []
    assert not list(tmp_path.rglob("escaped")) and not list(tmp_path.rglob("first"))


# --- signals -----------------------------------------------------------------------------------

# A client of its own, so a signal reaches it and not pytest.
CLIENT = """\
import json, sys, types
from pathlib import Path
tool = types.ModuleType("hacf_host")
tool.__file__ = sys.argv[1]
exec(compile(Path(sys.argv[1]).read_text(), sys.argv[1], "exec"), tool.__dict__)
tool.RUNNER_EOF_WAIT_S = float(sys.argv[2])
runner, meta = json.loads(sys.argv[3]), json.loads(sys.argv[4])
done = tool.remote_exec(runner, meta, Path(sys.argv[5]), Path(sys.argv[6]))
Path(sys.argv[7]).write_text(json.dumps([done.code, done.reason]))
"""


def client(tmp_path: Path, argv: list[str], eof_wait: float) -> tuple[subprocess.Popen, Path]:
    """Start a client process; and the file its result goes to."""
    out = tmp_path / "client.json"
    args = [str(TOOL), str(eof_wait), json.dumps(RUNNER), json.dumps(meta(argv))]
    args += [str(payload(tmp_path)), str(tmp_path / "results-root"), str(out)]
    return subprocess.Popen([sys.executable, "-B", "-c", CLIENT, *args]), out


def until(check, what: str) -> None:
    """Wait for `check()`."""
    deadline = time.monotonic() + WAIT_S
    while not check():
        assert time.monotonic() < deadline, what
        time.sleep(0.02)


def alive(pid: int) -> bool:
    """Whether the process still runs (a zombie does not)."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] != "Z"
    except FileNotFoundError:
        if Path("/proc").is_dir():
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM], ids=["INT", "TERM"])
def test_a_signal_stops_the_remote_job(far, tmp_path, number: signal.Signals) -> None:
    """The client closes ssh's stdin, the entry stops its job, and the result is 75."""
    pidfile = tmp_path / "job.pid"
    code = (
        "import os, time\n"
        f"open({str(pidfile)!r} + '.tmp', 'w').write(str(os.getpid()))\n"
        f"os.replace({str(pidfile)!r} + '.tmp', {str(pidfile)!r})\n"
        f"time.sleep({WAIT_S})\n"
    )
    proc, out = client(tmp_path, py(code), 15)
    try:
        until(pidfile.exists, "the job never started")
        pid = int(pidfile.read_text())
        assert alive(pid)
        proc.send_signal(number)
        assert proc.wait(timeout=WAIT_S) == 0
    finally:
        proc.kill()
        proc.wait()
    assert json.loads(out.read_text()) == [75, "caller gone"]
    until(lambda: not alive(pid), "the job outlived the client's signal")
    assert not list(far.jobs.glob("job.*"))


def test_a_signal_with_no_answer_is_interrupted(host, tmp_path) -> None:
    """An ssh that gives no `X` after its stdin closed is killed after the wait."""
    host.ssh.reply(sleep=WAIT_S)
    proc, out = client(tmp_path, ["true"], 0.5)
    try:
        until(lambda: host.ssh.envs, "ssh never started")
        began = time.monotonic()
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=WAIT_S) == 0
        assert time.monotonic() - began < WAIT_S / 2
    finally:
        proc.kill()
        proc.wait()
    assert json.loads(out.read_text()) == [75, "interrupted"]


def test_the_handlers_are_restored(tool, host, tmp_path, results) -> None:
    """`remote_exec` leaves the caller's signal handlers as they were."""
    before = [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)]
    assert run(tool, tmp_path, results, ["true"]).code == 75
    assert [signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)] == before


def test_the_results_root(tool, tmp_path) -> None:
    """XDG_STATE_HOME when absolute, else ~/.local/state."""
    env = {"HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "s")}
    assert tool.runner_results_root(env) == tmp_path / "s/hacf/runner-results"
    env["XDG_STATE_HOME"] = "relative"
    assert tool.runner_results_root(env) == tmp_path / ".local/state/hacf/runner-results"


# --- the probe and its cache -------------------------------------------------------------------


def cache_path() -> Path:
    """The probe cache, beside the heavy lock."""
    return Path(os.environ["HACF_HEAVY_LOCK_PATH"]).parent / "heavy-job.runners.json"


def cached() -> dict:
    """The cache's runners."""
    return json.loads(cache_path().read_text())["runners"]


def age(name: str, seconds: float) -> None:
    """Make a cache entry `seconds` old."""
    data = json.loads(cache_path().read_text())
    then = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    data["runners"][name]["at"] = then.strftime("%Y-%m-%dT%H:%M:%SZ")
    cache_path().write_text(json.dumps(data))


def test_a_probe_is_cached_for_60_s(tool, far, host) -> None:
    """A young entry is returned with no second call; an older one is probed again."""
    first = tool.probe("runner-a", RUNNER)
    assert {k: first[k] for k in ("state", "reason", "free_slots", "slots", "os")} == {
        "state": "up",
        "reason": None,
        "free_slots": 1,
        "slots": 1,
        "os": "linux",
    }
    assert (first["mem_avail_mb"], first["min_free_mb"], first["proto"]) == (100000, 1000, 1)
    assert first["entry_version"] and first["blocked_until"] is None and first["at"]
    assert cached() == {"runner-a": first}
    assert json.loads(cache_path().read_text())["schema"] == tool.STATE_SCHEMA
    assert tool.probe("runner-a", RUNNER) == first and len(host.ssh.calls) == 1
    assert host.ssh.calls == [SSH_ARGV]
    age("runner-a", 61)
    assert tool.probe("runner-a", RUNNER)["state"] == "up" and len(host.ssh.calls) == 2
    tool.probe("runner-a", RUNNER, max_age_s=0)
    assert len(host.ssh.calls) == 3
    tool.probe("runner-b", RUNNER)
    assert sorted(cached()) == ["runner-a", "runner-b"]


def test_an_entry_from_the_future_is_not_young(tool, far, host) -> None:
    """A clock that stepped back does not freeze the cache."""
    tool.probe("runner-a", RUNNER)
    age("runner-a", -3600)
    tool.probe("runner-a", RUNNER)
    assert len(host.ssh.calls) == 2


def test_blocked_until_is_honoured_without_ssh(tool, far, host) -> None:
    """A blocked runner is not called again before its window ends, whatever the age asked."""
    ends = far.set_window(timedelta(minutes=1), timedelta(hours=1))
    first = tool.probe("runner-a", RUNNER)
    assert (first["state"], first["reason"], first["blocked_until"]) == (
        "blocked",
        "oin window",
        ends,
    )
    age("runner-a", 7200)
    assert tool.probe("runner-a", RUNNER, max_age_s=0)["state"] == "blocked"
    assert len(host.ssh.calls) == 1
    data = json.loads(cache_path().read_text())
    data["runners"]["runner-a"]["blocked_until"] = "2000-01-01T00:00:00Z"
    cache_path().write_text(json.dumps(data))
    tool.probe("runner-a", RUNNER, max_age_s=0)
    assert len(host.ssh.calls) == 2


def test_another_os_is_down(tool, far) -> None:
    """The entry's os must be the config's."""
    found = tool.probe("runner-a", {**RUNNER, "os": "macos"})
    assert (found["state"], found["reason"]) == ("down", "os mismatch")
    assert cached()["runner-a"]["state"] == "down"


@pytest.mark.parametrize(
    ("stream", "rc", "reason"),
    [
        (b"", 255, "ssh"),
        (b"junk!junk!", 0, "transport"),
        (final(code=75, reason="runner config: unreadable"), 0, "runner config: unreadable"),
        (final(code=75, reason="two\nlines"), 0, "two lines"),
        (final(code=75, reason="protocol"), 0, "outdated"),
        (final(code=0), 0, "transport"),
        (final(code=0, state="sideways"), 0, "transport"),
        (frame(b"O", b"x") + final(code=0, state="up", os="linux"), 0, "transport"),
    ],
    ids=["ssh", "garbage", "refusal", "two lines", "protocol", "no state", "state", "output"],
)
def test_a_probe_failure_is_down(tool, host, stream: bytes, rc: int, reason: str) -> None:
    """A runner that gives no usable answer is `down` with the reason, and cached so."""
    if reason == "outdated":
        reason = f"runner entry outdated: install {tool.HACF_HOST_VERSION}"
    host.ssh.reply(stdout_hex=stream.hex(), rc=rc)
    found = tool.probe("runner-a", RUNNER)
    assert (found["state"], found["reason"]) == ("down", reason)
    assert cached()["runner-a"] == found


def test_a_probe_that_hangs_is_down(tool, host, monkeypatch) -> None:
    """A probe has a time limit."""
    monkeypatch.setattr(tool, "RUNNER_PROBE_TIMEOUT_S", 0.5)
    host.ssh.reply(sleep=WAIT_S)
    began = time.monotonic()
    found = tool.probe("runner-a", RUNNER)
    assert (found["state"], found["reason"]) == ("down", "transport")
    assert time.monotonic() - began < WAIT_S / 2


def test_an_unreadable_cache_is_replaced(tool, far) -> None:
    """The cache is a cache: garbage in it costs one probe."""
    cache_path().parent.mkdir(parents=True, exist_ok=True)
    cache_path().write_text("{")
    assert tool.probe("runner-a", RUNNER)["state"] == "up"
    assert cached()["runner-a"]["state"] == "up"


# --- runner check ------------------------------------------------------------------------------


def check(tool, *argv: str) -> int:
    """`runner check ...` in-process."""
    return tool.main(["runner", "check", *argv])


def test_runner_check_up(tool, far, host, capsys) -> None:
    """Exit 0, one line, and no cache write."""
    host.write_config(CONFIG)
    assert check(tool, "runner-a") == 0
    line = capsys.readouterr().out
    version = tool.HACF_HOST_VERSION
    assert line == (
        f"runner runner-a: up, entry {version}, proto 1, os linux, slots 1/1, "
        "memory 100000 MB (floor 1000)\n"
    )
    assert check(tool, "runner-a", "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert (said["state"], said["slots"], said["proto"]) == ("up", 1, 1)
    assert not cache_path().exists() and len(host.ssh.calls) == 2


def test_runner_check_ignores_a_young_entry(tool, far, host, capsys) -> None:
    """`max_age_s=0`: it asks again, and leaves the entry as it was."""
    host.write_config(CONFIG)
    tool.probe("runner-a", RUNNER)
    before = cache_path().read_bytes()
    far.mem.write_text("1\n")
    assert check(tool, "runner-a") == 1
    assert capsys.readouterr().out.startswith("runner runner-a: blocked (memory), entry ")
    assert cache_path().read_bytes() == before and len(host.ssh.calls) == 2


def test_runner_check_honours_blocked_until(tool, far, host, capsys) -> None:
    """A cached window is answered without ssh, with every field of the line."""
    host.write_config(CONFIG)
    far.set_window(timedelta(minutes=1), timedelta(hours=1))
    tool.probe("runner-a", RUNNER)
    assert check(tool, "runner-a") == 1
    line = capsys.readouterr().out
    assert line.startswith("runner runner-a: blocked (oin window), entry ")
    assert "proto 1" in line and "(floor 1000)" in line
    assert len(host.ssh.calls) == 1


def test_runner_check_down(tool, host, capsys) -> None:
    """Exit 1, both forms, with what is unknown shown as `-`."""
    host.write_config(CONFIG)
    assert check(tool, "runner-a") == 1
    assert capsys.readouterr().out == (
        "runner runner-a: down (ssh), entry -, proto -, os -, slots -/-, memory - MB (floor -)\n"
    )
    assert check(tool, "runner-a", "--json") == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "ssh"
    assert not cache_path().exists()


@pytest.mark.parametrize(
    ("config", "name", "why"),
    [
        (CONFIG, "runner-z", "unknown runner runner-z"),
        ("", "runner-a", "no remote runners configured"),
        ("remote: {}\n", "runner-a", "no remote runners configured"),
        (
            "remote:\n  runners:\n    runner-a: {ssh: a@b, os: linux}\n",
            "runner-a",
            "remote.runners.runner-a.ssh: not a plain ssh alias",
        ),
    ],
    ids=["unknown", "no remote", "empty remote", "faulty runner"],
)
def test_runner_check_refusals(tool, host, capsys, config: str, name: str, why: str) -> None:
    """Exit 2, the reason on stderr, and no call."""
    host.write_config(config)
    assert check(tool, name) == 2
    done = capsys.readouterr()
    assert why in done.err and done.out == ""
    assert host.ssh.calls == []


def test_the_command_line_has_runner_check(host) -> None:
    """The verb is on the script's own command line."""
    host.write_config(CONFIG)
    done = subprocess.run(
        [sys.executable, "-B", str(TOOL), "runner", "check", "runner-a"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1 and done.stdout.startswith("runner runner-a: down (ssh)")
    assert host.ssh.calls == [SSH_ARGV]


# --- runner check --refresh (OPR.99.0.25.21) ---------------------------------------------------

SUFFIX = "; cached until {}, --refresh asks the runner\n"


def blocked_then_lifted(tool, far, host) -> str:
    """A cached window whose block the runner has since lifted; the cached `until`."""
    host.write_config(CONFIG)
    ends = far.set_window(timedelta(minutes=-1), timedelta(hours=1))
    assert tool.probe("runner-a", RUNNER)["state"] == "blocked"
    far.set_window(timedelta(hours=-2), timedelta(hours=-1))
    return ends


def test_a_lifted_block_still_reads_cached(tool, far, host, capsys) -> None:
    """Without --refresh: no ssh, no write, and the line says how to ask."""
    ends = blocked_then_lifted(tool, far, host)
    before = cache_path().read_bytes()
    assert check(tool, "runner-a") == 1
    line = capsys.readouterr().out
    assert line.startswith("runner runner-a: blocked (oin window), entry ")
    assert line.endswith(SUFFIX.format(ends))
    assert len(host.ssh.calls) == 1 and cache_path().read_bytes() == before


def test_refresh_asks_and_stores_the_answer(tool, far, host, capsys) -> None:
    """One call, `up` stored for that runner alone, and placement's probe reads it."""
    blocked_then_lifted(tool, far, host)
    tool.probe("runner-b", RUNNER)
    other = cached()["runner-b"]
    assert check(tool, "runner-a", "--refresh") == 0
    line = capsys.readouterr().out
    assert line.startswith("runner runner-a: up, entry ") and "cached" not in line
    assert len(host.ssh.calls) == 3
    assert cached()["runner-a"]["state"] == "up" and cached()["runner-b"] == other
    assert tool.probe("runner-a", RUNNER)["state"] == "up" and len(host.ssh.calls) == 3


def test_refresh_ignores_a_young_entry(tool, far, host, capsys) -> None:
    """A young `up` entry is asked again and replaced."""
    host.write_config(CONFIG)
    tool.probe("runner-a", RUNNER)
    far.mem.write_text("1\n")
    assert check(tool, "runner-a", "--refresh") == 1
    assert cached()["runner-a"]["state"] == "blocked" and len(host.ssh.calls) == 2


def test_refresh_stores_a_new_block(tool, far, host, capsys) -> None:
    """Still blocked: exit 1 and the new `blocked_until` stored."""
    blocked_then_lifted(tool, far, host)
    ends = far.set_window(timedelta(minutes=-1), timedelta(hours=3))
    assert check(tool, "runner-a", "--refresh") == 1
    assert capsys.readouterr().out.startswith("runner runner-a: blocked (oin window), entry ")
    assert cached()["runner-a"]["blocked_until"] == ends and len(host.ssh.calls) == 2


def test_refresh_stores_a_down_runner(tool, far, host, capsys) -> None:
    """A runner that does not answer is stored `down`."""
    blocked_then_lifted(tool, far, host)
    host.ssh.reply(rc=255)
    assert check(tool, "runner-a", "--refresh") == 1
    assert capsys.readouterr().out.startswith("runner runner-a: down (ssh), ")
    assert cached()["runner-a"]["state"] == "down"


def test_json_says_whether_the_answer_was_cached(tool, far, host, capsys) -> None:
    """`cached` is true only for an answer from a block window."""
    blocked_then_lifted(tool, far, host)
    for argv, expected in ((["--json"], True), (["--json", "--refresh"], False)):
        check(tool, "runner-a", *argv)
        assert json.loads(capsys.readouterr().out)["cached"] is expected
    check(tool, "runner-a", "--json")
    assert json.loads(capsys.readouterr().out)["cached"] is False
    assert "cached" not in cached()["runner-a"]
