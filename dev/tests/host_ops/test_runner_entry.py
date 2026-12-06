"""Tests of the runner entry, hacf-runner-exec.py (OPR.99.0.24.3).

The entry runs as a local subprocess whose stdin and stdout this file frames, against a temp jobs
root and a test config. `uv` is a fake and so is `pgrep`: the entry's stop can kill every process
of its user, so no test may reach the real one. Nothing here reaches a runner.
"""

from __future__ import annotations

import ast
import contextlib
import fcntl
import hashlib
import io
import json
import os
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tarfile
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import REPO_ROOT

ENTRY = REPO_ROOT / "openrig/hacf/bin/hacf-runner-exec.py"
WAIT_S = 60
ENV_KEYS = {
    "PATH",
    "HOME",
    "TMPDIR",
    "XDG_STATE_HOME",
    "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME",
    "HACF_HOST_STATE_DIR",
    "HACF_HEAVY_LOCK_PATH",
    "HACF_DEV_COPY",
    "HACF_RESULTS_DIR",
    "HACF_PY310",
    "UV_CACHE_DIR",
    "UV_PYTHON_INSTALL_DIR",
    "HACF_MEM_RESERVE_MB",
    "HACF_RUNNER_OS",
    "HACF_PRESHIP_SCAN",
    "HACF_JOB",
    "LANG",
}
# The fake `uv`: it logs its argv and environment and does what uv.json says.
FAKE_UV = """\
#!{python}
import json, os, sys, time
base = {base!r}
with open(base + "/calls.jsonl", "a") as log:
    log.write(json.dumps([sys.argv[1:], os.getcwd(), dict(os.environ)]) + "\\n")
reply = json.load(open(base + "/uv.json"))
sys.stdout.write(reply.get("stdout", ""))
sys.stdout.flush()
sys.stderr.write(reply.get("stderr", ""))
time.sleep(reply.get("sleep", 0))
sys.exit(reply.get("rc", 0))
"""
# The fake `pgrep`: it only records that it ran.
FAKE_PGREP = """\
#!{python}
with open({base!r} + "/pgrep.calls", "a") as log:
    log.write("called\\n")
"""


def member(
    name: str,
    data: bytes = b"",
    kind: bytes = tarfile.REGTYPE,
    mode: int = 0o644,
    link: str = "",
    size: int | None = None,
) -> tuple[tarfile.TarInfo, bytes]:
    """One tar member."""
    info = tarfile.TarInfo(name)
    info.type, info.mode, info.linkname = kind, mode, link
    info.size = len(data) if size is None else size
    return info, data


def tar_of(*members: tuple[tarfile.TarInfo, bytes]) -> bytes:
    """A tar holding the members, in order; a member declaring more than it holds ends it."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for info, data in members:
            if info.size != len(data):
                tar.fileobj.write(info.tobuf(tarfile.GNU_FORMAT))
                return buffer.getvalue()
            tar.addfile(info, io.BytesIO(data) if info.isreg() else None)
    return buffer.getvalue()


PLAIN = tar_of(member("a.txt", b"alpha\n"))


def py(code: str) -> list[str]:
    """An argv that runs `code` in this interpreter."""
    return [sys.executable, "-c", code]


def stamp(**delta: float) -> str:
    """The UTC time `delta` from now, as a block file writes it."""
    when = datetime.now(timezone.utc) + timedelta(**delta)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def frames(data: bytes) -> list[tuple[str, bytes]]:
    """The response's frames; a short or oversized one fails the test."""
    found, at = [], 0
    while at < len(data):
        channel, length = data[at : at + 1], struct.unpack(">I", data[at + 1 : at + 5])[0]
        assert length <= 1 << 20 and at + 5 + length <= len(data)
        found.append((channel.decode(), data[at + 5 : at + 5 + length]))
        at += 5 + length
    return found


class Reply:
    """One response, split into its channels."""

    def __init__(self, data: bytes) -> None:
        """Parse the frames; the last and only `X` is the final one."""
        parts = frames(data)
        assert parts and parts[-1][0] == "X", parts
        assert [c for c, _ in parts].count("X") == 1
        assert {c for c, _ in parts} <= set("OERX")
        self.x = json.loads(parts[-1][1])
        self.out, self.err, self.results = (
            b"".join(d for c, d in parts if c == channel) for channel in "OER"
        )

    @property
    def refusal(self) -> tuple[int, str]:
        """`(code, reason)`."""
        return self.x["code"], self.x.get("reason")


class Entry:
    """One runner: its jobs root, config, fake `uv` and fake `pgrep`."""

    def __init__(self, base: Path) -> None:
        """Lay the runner out under `base`."""
        self.base = base
        self.jobs = base / "jobs"
        self.tools = base / "tools"
        self.mem = base / "mem"
        self.block = base / "blocked.json"
        for path in (self.jobs, self.tools):
            path.mkdir(parents=True)
        for name, text in (("uv", FAKE_UV), ("pgrep", FAKE_PGREP)):
            path = self.tools / name
            path.write_text(text.format(python=sys.executable, base=str(self.tools)))
            path.chmod(0o755)
        self.uv()
        self.set_mem(100000)
        self.config_path = base / "config.json"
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
        self.write_config()
        self.procs: list[subprocess.Popen] = []

    def uv(self, **reply: object) -> None:
        """What the fake `uv` answers."""
        (self.tools / "uv.json").write_text(json.dumps(reply))

    def uv_calls(self) -> list:
        """`[argv, cwd, env]` of every fake `uv` call."""
        log = self.tools / "calls.jsonl"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []

    def set_mem(self, mb: int) -> None:
        """What the memory reader reads (atomically)."""
        tmp = self.base / "mem.tmp"
        tmp.write_text(f"{mb}\n")
        os.replace(tmp, self.mem)

    def set_block(self, text: str | None = None, **window: str) -> None:
        """Write the block file and name it in the config."""
        tmp = self.base / "block.tmp"
        tmp.write_text(text if text is not None else json.dumps(window))
        os.replace(tmp, self.block)
        self.write_config(block_file=str(self.block))

    def write_config(self, **changes: object) -> None:
        """Write the config with the changes."""
        self.config.update(changes)
        self.config_path.write_text(json.dumps(self.config))

    def start(self, request: bytes) -> subprocess.Popen:
        """Start the entry and send it the request; its stdin stays open."""
        log = open(self.base / f"entry-{len(self.procs)}.stderr", "wb")
        with log:
            proc = subprocess.Popen(
                [sys.executable, "-B", str(ENTRY), "--config", str(self.config_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
            )
        self.procs.append(proc)
        with contextlib.suppress(BrokenPipeError):
            proc.stdin.write(request)
            proc.stdin.flush()
        return proc

    def finish(self, proc: subprocess.Popen) -> Reply:
        """Read the response to its end, then close the request stream."""
        data, deadline = bytearray(), time.monotonic() + WAIT_S
        while True:
            left = deadline - time.monotonic()
            assert left > 0, "the entry did not answer"
            if select.select([proc.stdout], [], [], left)[0]:
                chunk = os.read(proc.stdout.fileno(), 1 << 16)
                if not chunk:
                    break
                data += chunk
        with contextlib.suppress(OSError):
            proc.stdin.close()
        assert proc.wait(timeout=WAIT_S) == 0, self.stderr(proc)
        assert self.stderr(proc) == ""
        return Reply(bytes(data))

    def stderr(self, proc: subprocess.Popen) -> str:
        """What the entry itself wrote to stderr."""
        return (self.base / f"entry-{self.procs.index(proc)}.stderr").read_text()

    def meta(self, **changes: object) -> dict:
        """A run's meta."""
        meta = {
            "op": "run",
            "job": "pytest-x",
            "rig": "rig-x",
            "argv": ["true"],
            "cwd_rel": "",
            "max_job_s": 600,
            "scan": "clean",
            "client_version": "0.6.10",
            "history_sha": None,
        }
        meta.update(changes)
        return meta

    def request(self, payload: bytes | None = PLAIN, **changes: object) -> bytes:
        """A whole `run` request."""
        line = json.dumps(self.meta(**changes), separators=(",", ":")).encode()
        return b"HACF-RUNNER 1\n" + line + b"\n" + b"%d\n" % len(payload) + payload

    def run(self, argv: list[str] | None = None, payload: bytes = PLAIN, **meta: object) -> Reply:
        """Run one job to its end; the workdir must be gone."""
        if argv is not None:
            meta["argv"] = argv
        reply = self.finish(self.start(self.request(payload, **meta)))
        assert self.workdirs() == []
        return reply

    def probe(self) -> dict:
        """The probe's final frame."""
        line = json.dumps({"op": "probe"}).encode()
        reply = self.finish(self.start(b"HACF-RUNNER 1\n" + line + b"\n"))
        assert (reply.out, reply.err, reply.results) == (b"", b"", b"")
        return reply.x

    def workdirs(self) -> list[str]:
        """The workdirs left in the jobs root."""
        return sorted(p.name for p in self.jobs.glob("job.*"))

    def started(self, extra: str = "") -> tuple[list[str], Path]:
        """An argv that writes its pid to a file, runs `extra`, then sleeps; and the file."""
        pidfile = self.base / "job.pid"
        code = (
            "import os, signal, subprocess, sys, time\n"
            f"{extra}\n"
            f"open({str(pidfile)!r} + '.tmp', 'w').write(str(os.getpid()))\n"
            f"os.replace({str(pidfile)!r} + '.tmp', {str(pidfile)!r})\n"
            f"time.sleep({WAIT_S})\n"
        )
        return py(code), pidfile


def wait_for(path: Path) -> str:
    """The text of `path` once it exists."""
    deadline = time.monotonic() + WAIT_S
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} never appeared"
        time.sleep(0.02)
    return path.read_text()


def gone(pid: int) -> bool:
    """Whether the process has ended (a zombie has), waiting a little for it."""
    for _ in range(200):
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
        except FileNotFoundError:
            if Path("/proc").is_dir():
                return True
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
        else:
            if state == "Z":
                return True
        time.sleep(0.02)
    return False


@pytest.fixture
def entry(tmp_path: Path):
    """A runner under tmp_path; no test may have reached `pgrep`."""
    made = Entry(tmp_path / "runner")
    yield made
    for proc in made.procs:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert not (made.tools / "pgrep.calls").exists(), "a test config reached the uid sweep"


@pytest.fixture
def module() -> types.ModuleType:
    """The entry, compiled in-process so no bytecode lands beside the shipped file."""
    made = types.ModuleType("hacf_runner_exec")
    made.__file__ = str(ENTRY)
    exec(compile(ENTRY.read_text(encoding="utf-8"), str(ENTRY), "exec"), made.__dict__)
    return made


# --- the file ----------------------------------------------------------------------------------


def test_the_file_is_a_python39_stdlib_script():
    """Mode 0755, a python3 shebang, 3.9 syntax, standard library imports, the kit's version."""
    source = ENTRY.read_text(encoding="utf-8")
    # The committed mode, and x for all here: the worktree's other bits follow the umask (P199).
    staged = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-s", str(ENTRY.relative_to(REPO_ROOT))],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert staged.startswith("100755 "), staged
    assert ENTRY.stat().st_mode & 0o111 == 0o111
    assert source.startswith("#!/usr/bin/env python3\n")
    tree = ast.parse(source, feature_version=(3, 9))
    names = set()
    for node in ast.walk(tree):
        assert type(node).__name__ != "Match"
        if isinstance(node, ast.Import):
            names |= {a.name.partition(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module.partition(".")[0])
    assert names <= set(sys.stdlib_module_names)
    installer = (REPO_ROOT / "HACF-install.sh").read_text()
    version = re.findall(r'^HACF_VERSION="([^"]+)"', installer, re.M)
    assert re.findall(r'^ENTRY_VERSION = "([^"]+)"', source, re.M) == version
    assert re.findall(r"^PROTO = (\d+)", source, re.M) == ["1"]


# --- probe -------------------------------------------------------------------------------------


def test_probe_up(entry: Entry):
    """An idle runner answers up with its slots and memory, and writes nothing."""
    before = sorted(entry.jobs.iterdir())
    x = entry.probe()
    assert x == {
        "code": 0,
        "proto": 1,
        "entry_version": x["entry_version"],
        "os": "macos" if sys.platform == "darwin" else "linux",
        "slots": 1,
        "free_slots": 1,
        "mem_avail_mb": 100000,
        "min_free_mb": 1000,
        "state": "up",
        "reason": None,
        "blocked_until": None,
    }
    assert sorted(entry.jobs.iterdir()) == before


def test_probe_blocked_by_the_window_and_its_lead(entry: Entry):
    """Inside from - lead .. until the probe says blocked, with until."""
    until = stamp(hours=2)
    entry.set_block(**{"from": stamp(minutes=10), "until": until})
    x = entry.probe()
    assert (x["state"], x["reason"], x["blocked_until"]) == ("blocked", "oin window", until)
    entry.set_block(**{"from": stamp(minutes=20), "until": until})
    assert entry.probe()["state"] == "up"
    entry.set_block(**{"from": stamp(hours=-3), "until": stamp(hours=-2)})
    assert entry.probe()["state"] == "up"


UNREADABLE = [
    "not json",
    "[]",
    "{}",
    '{"from": "2030-01-01T00:00:00Z"}',
    '{"from": "2030-01-01T00:00:00", "until": "2030-01-02T00:00:00"}',
    '{"from": "2030-01-01T00:00:00+02:00", "until": "2030-01-02T00:00:00+02:00"}',
    '{"from": 1, "until": 2}',
    '{"from": "2030-01-02T00:00:00Z", "until": "2030-01-01T00:00:00Z"}',
]


@pytest.mark.parametrize("text", [*UNREADABLE, None], ids=[*map(str, range(len(UNREADABLE))), "no"])
def test_an_unreadable_block_file_blocks(entry: Entry, text: str | None):
    """Probe and run both refuse a block file that is missing or cannot be read as a window."""
    entry.set_block(text or "{}")
    if text is None:
        entry.block.unlink()
    x = entry.probe()
    assert (x["state"], x["reason"]) == ("blocked", "block file unreadable")
    assert entry.run().refusal == (75, "blocked: block file unreadable")


def test_probe_memory(entry: Entry):
    """Below the floor plus the start headroom the runner is blocked for memory."""
    entry.set_mem(1000 + 2047)
    x = entry.probe()
    assert (x["state"], x["reason"], x["mem_avail_mb"]) == ("blocked", "memory", 3047)
    entry.set_mem(1000 + 2048)
    assert entry.probe()["state"] == "up"


def test_probe_full(entry: Entry):
    """With every slot held the runner stays up with no free slot."""
    with open(entry.jobs / "slot.1.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        x = entry.probe()
        assert (x["state"], x["reason"], x["free_slots"]) == ("up", "full", 0)
        entry.write_config(slots=2)
        x = entry.probe()
        assert (x["state"], x["reason"], x["free_slots"], x["slots"]) == ("up", None, 1, 2)


# --- the protocol and the config ----------------------------------------------------------------


def test_another_protocol_is_refused(entry: Entry):
    """`HACF-RUNNER 2` answers reason protocol with the entry's own."""
    reply = entry.finish(entry.start(b"HACF-RUNNER 2\n"))
    assert reply.x == {
        "code": 75,
        "reason": "protocol",
        "proto": 1,
        "entry_version": reply.x["entry_version"],
    }


def bad_requests(entry: Entry) -> list[bytes]:
    """Requests that are not this protocol's."""
    head = b"HACF-RUNNER 1\n"

    def meta(**changes: object) -> bytes:
        return head + json.dumps(entry.meta(**changes)).encode() + b"\n" + b"1\nx"

    return [
        b"GET / HTTP/1.1\n",
        head + b"not json\n",
        head + b"[]\n",
        head + b'{"op":"other"}\n',
        meta(argv=[]),
        meta(argv="true"),
        meta(job=""),
        meta(job="a\0b"),
        meta(scan=None),
        meta(cwd_rel="/etc"),
        meta(cwd_rel="a/../.."),
        meta(max_job_s=0),
        meta(max_job_s="600"),
        meta(history_sha=5),
        head + json.dumps(entry.meta()).encode() + b"\n-1\n",
        head + json.dumps(entry.meta()).encode() + b"\nlots\n",
    ]


def test_a_malformed_request_is_refused(entry: Entry):
    """Each malformed request answers bad request and runs nothing."""
    for request in bad_requests(entry):
        assert entry.finish(entry.start(request)).refusal == (75, "bad request"), request
    assert entry.workdirs() == []


def test_a_payload_cut_short_is_a_bad_request(entry: Entry):
    """Stdin ending before the declared length refuses, and the workdir goes."""
    proc = entry.start(entry.request()[:-10])
    proc.stdin.close()
    assert entry.finish(proc).refusal == (75, "bad request")
    assert entry.workdirs() == []


def test_a_missing_cwd_is_a_bad_request(entry: Entry):
    """A cwd_rel the payload does not hold refuses."""
    assert entry.run(cwd_rel="nowhere").refusal == (75, "bad request")


@pytest.mark.parametrize(
    "change",
    [
        {"jobs_root": "relative"},
        {"jobs_root": "/nonexistent/jobs"},
        {"slots": 0},
        {"slots": 5},
        {"slots": True},
        {"py310": "python"},
        {"uv": None},
        {"block_file": "blocked"},
        {"block_lead_min": -1},
        {"min_free_mb": "4096"},
        {"mem_file": "mem"},
        {"timing_scale": 0},
        "no-block-key",
        "not-json",
        "absent",
    ],
    ids=str,
)
def test_an_invalid_config_is_refused(entry: Entry, change: object):
    """A missing or invalid config answers `runner config: <what>`."""
    if change == "no-block-key":
        del entry.config["block_file"]
        entry.write_config()
    elif change == "not-json":
        entry.config_path.write_text("{")
    elif change == "absent":
        entry.config_path.unlink()
    else:
        entry.write_config(**change)
    code, reason = entry.finish(entry.start(entry.request())).refusal
    assert code == 75 and reason.startswith("runner config: "), reason


# --- run: exit codes, relay, results ------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 1, 2])
def test_the_exit_code_is_the_jobs(entry: Entry, code: int):
    """The job's exit code is the final frame's code."""
    reply = entry.run(py(f"raise SystemExit({code})"))
    assert (reply.x["code"], "reason" in reply.x) == (code, False)
    assert reply.x["proto"] == 1 and reply.x["entry_version"]
    assert set(reply.x) == {
        "code",
        "results_len",
        "results_sha256",
        "peak_mb",
        "entry_version",
        "proto",
    }


@pytest.mark.parametrize("number", [signal.SIGKILL, signal.SIGTERM], ids=["KILL", "TERM"])
def test_a_signalled_job_is_128_plus_the_signal(entry: Entry, number: signal.Signals):
    """A job ended by a signal answers 128 + the signal."""
    reply = entry.run(py(f"import os; os.kill(os.getpid(), {int(number)})"))
    assert reply.x["code"] == 128 + number


@pytest.mark.parametrize(("argv", "code"), [(["no-such-command"], 127), (["./a.txt"], 126)])
def test_a_command_that_cannot_start(entry: Entry, argv: list[str], code: int):
    """As a shell: 127 when it is not found, 126 when it cannot be run."""
    reply = entry.run(argv)
    assert reply.x["code"] == code and argv[0].encode() in reply.err


def test_output_is_relayed_byte_for_byte(entry: Entry):
    """Every byte value, more than one frame's worth, on both channels."""
    code = (
        "import sys\n"
        "block = bytes(range(256)) * 4096\n"
        "for _ in range(5):\n"
        "    sys.stdout.buffer.write(block)\n"
        "    sys.stderr.buffer.write(block[::-1])\n"
    )
    reply = entry.run(py(code))
    block = bytes(range(256)) * 4096
    assert reply.out == block * 5
    assert reply.err == block[::-1] * 5


def test_output_after_a_long_silence_is_kept(entry: Entry):
    """What a job prints just before it ends, after saying nothing for a while, is relayed."""
    reply = entry.run(["sh", "-c", "sleep 6; echo last"])
    assert (reply.x["code"], reply.out) == (0, b"last\n")


def test_nothing_starts_in_a_window_that_opened_during_the_upload(entry: Entry):
    """The block file is read again before the job starts."""
    entry.set_block(**{"from": stamp(hours=-3), "until": stamp(hours=-2)})
    marker = entry.base / "ran"
    request = entry.request(argv=["touch", str(marker)])
    proc = entry.start(request[:-100])
    deadline = time.monotonic() + WAIT_S
    while not entry.workdirs():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    entry.set_block(**{"from": stamp(), "until": stamp(hours=1)})
    proc.stdin.write(request[-100:])
    proc.stdin.flush()
    assert entry.finish(proc).refusal == (75, "blocked: oin window")
    assert not marker.exists() and entry.workdirs() == []


def test_the_job_runs_in_cwd_rel_of_a_one_commit_repo_with_no_stdin(entry: Entry):
    """The tree is one commit on `payload`, the cwd is cwd_rel and stdin is empty."""
    payload = tar_of(
        member("sub", kind=tarfile.DIRTYPE),
        member("sub/run.sh", b"#!/bin/sh\necho ran\n", mode=0o755),
        member("sub/plain.txt", b"p\n", mode=0o600),
    )
    script = (
        "./run.sh && git rev-list --count HEAD && git rev-parse --abbrev-ref HEAD && "
        "git status --porcelain && git log -1 --format='%an <%ae> %s' && "
        'stat -c %a run.sh plain.txt && wc -c && basename "$PWD"'
    )
    reply = entry.run(["sh", "-c", script], payload=payload, cwd_rel="sub")
    assert reply.x["code"] == 0, reply.err
    assert reply.out.decode().split("\n") == [
        "ran",
        "1",
        "payload",
        "hacf-runner <runner@invalid> payload",
        "755",
        "644",
        "0",
        "sub",
        "",
    ]


def test_results_return_with_their_length_and_digest(entry: Entry):
    """Dirs and regular files come back; links and fifos are skipped, hard links are copies."""
    code = (
        "import os\n"
        "os.chdir(os.environ['HACF_RESULTS_DIR'])\n"
        "os.makedirs('d/empty')\n"
        "open('d/junit.xml', 'wb').write(bytes(range(256)) * 10000)\n"
        "os.link('d/junit.xml', 'hard.xml')\n"
        "os.symlink('/etc/hostname', 'link')\n"
        "os.symlink('d', 'dirlink')\n"
        "os.mkfifo('fifo')\n"
    )
    reply = entry.run(py(code))
    assert reply.x["code"] == 0, reply.err
    assert reply.x["results_len"] == len(reply.results)
    assert reply.x["results_sha256"] == hashlib.sha256(reply.results).hexdigest()
    with tarfile.open(fileobj=io.BytesIO(reply.results)) as tar:
        found = {m.name: m for m in tar.getmembers()}
        assert sorted(found) == ["d", "d/empty", "d/junit.xml", "hard.xml"]
        assert found["d"].isdir() and found["d/empty"].isdir()
        assert found["d/junit.xml"].isreg() and found["hard.xml"].isreg()
        assert tar.extractfile(found["hard.xml"]).read() == bytes(range(256)) * 10000


def test_no_results_is_an_empty_tar(entry: Entry):
    """A job that writes none, or replaces the dir with a link, returns an empty tar."""
    for argv in (["true"], ["sh", "-c", 'rmdir "$HACF_RESULTS_DIR"; ln -s / "$HACF_RESULTS_DIR"']):
        reply = entry.run(argv)
        with tarfile.open(fileobj=io.BytesIO(reply.results)) as tar:
            assert tar.getmembers() == []
        assert reply.x["results_len"] == len(reply.results)


def test_the_environment_is_exactly_the_list(entry: Entry, monkeypatch: pytest.MonkeyPatch):
    """The job sees MR 5's keys and no other, whatever the entry inherited."""
    monkeypatch.setenv("SECRET_TOKEN", "x")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent")
    reply = entry.run(["env", "-0"], job="pytest-env", scan="clean:hacf")
    env = dict(item.split("=", 1) for item in reply.out.decode().split("\0") if item)
    assert set(env) == ENV_KEYS
    work = Path(env["HOME"]).parent
    assert work.parent == entry.jobs and work.name.startswith("job.")
    assert env == {
        "PATH": f"{entry.tools}:{Path(entry.config['py310']).parent}:/usr/bin:/bin",
        "HOME": str(work / "home"),
        "TMPDIR": str(work / "tmp"),
        "XDG_STATE_HOME": str(work / "xdg-state"),
        "XDG_CONFIG_HOME": str(work / "xdg-config"),
        "XDG_CACHE_HOME": str(work / "xdg-cache"),
        "HACF_HOST_STATE_DIR": str(work / "host-state"),
        "HACF_HEAVY_LOCK_PATH": str(work / "lock" / "heavy-job.lock"),
        "HACF_DEV_COPY": "1",
        "HACF_RESULTS_DIR": str(work / "results"),
        "HACF_PY310": entry.config["py310"],
        "UV_CACHE_DIR": str(entry.jobs / "uv-cache"),
        "UV_PYTHON_INSTALL_DIR": str(entry.jobs / "uv-python"),
        "HACF_MEM_RESERVE_MB": "1000",
        "HACF_RUNNER_OS": "macos" if sys.platform == "darwin" else "linux",
        "HACF_PRESHIP_SCAN": "clean:hacf",
        "HACF_JOB": "pytest-env",
        "LANG": "C.UTF-8",
    }


# --- uv sync ------------------------------------------------------------------------------------

LOCKED = tar_of(member("uv.lock", b"version = 1\n"))


def test_uv_sync_runs_locked_with_the_job_environment(entry: Entry):
    """With a uv.lock the sync runs in the repo first; its output is not relayed."""
    entry.uv(stdout="Resolved 3 packages\n")
    reply = entry.run(["echo", "job"], payload=LOCKED)
    assert (reply.x["code"], reply.out) == (0, b"job\n")
    [(argv, cwd, env)] = entry.uv_calls()
    assert argv == ["sync", "--locked"]
    assert Path(cwd).name == "repo" and set(env) - {"LC_CTYPE"} == ENV_KEYS


def test_no_uv_lock_no_sync(entry: Entry):
    """Without a uv.lock, uv is not run."""
    assert entry.run().x["code"] == 0
    assert entry.uv_calls() == []


def test_a_lock_mismatch_is_exit_1(entry: Entry):
    """A uv.lock that needs an update is a failure of the tree, as locally; the job never runs."""
    entry.uv(rc=2, stderr="error: The lockfile at `uv.lock` Needs To Be Updated.\n")
    reply = entry.run(["echo", "job"], payload=LOCKED)
    assert reply.x == {"code": 1, "reason": "uv.lock out of date"}
    assert reply.out == b""


def test_another_sync_failure_is_75(entry: Entry):
    """Any other sync failure is infrastructure."""
    entry.uv(rc=2, stderr="error: Request failed: network unreachable\n")
    assert entry.run(["echo", "job"], payload=LOCKED).refusal == (75, "uv sync")


def test_a_sync_is_stopped_like_the_job(entry: Entry):
    """max_job_s covers the sync too."""
    entry.uv(sleep=WAIT_S)
    assert entry.run(payload=LOCKED, max_job_s=0.5).refusal == (75, "max_job_s")


# --- unpack -------------------------------------------------------------------------------------

DIR, SYM, LNK = tarfile.DIRTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE
REFUSED = {
    "absolute name": [member("/abs.txt", b"x")],
    "dotdot": [member("a/../../out.txt", b"x")],
    "hard link": [member("a", b"x"), member("b", kind=LNK, link="a")],
    "device": [member("dev", kind=tarfile.CHRTYPE)],
    "block-device": [member("dev", kind=tarfile.BLKTYPE)],
    "fifo": [member("pipe", kind=tarfile.FIFOTYPE)],
    "symlink parent": [
        member("d", kind=DIR),
        member("l", kind=SYM, link="d"),
        member("l/x", b"x"),
    ],
    "link escapes": [member("l", kind=SYM, link="../outside")],
    "absolute-link": [member("l", kind=SYM, link="/etc/passwd")],
    "chained-link": [
        member("here", kind=SYM, link="."),
        member("up", kind=SYM, link="here/.."),
    ],
    "too large": [member("big", size=3 << 30)],
    "through-a-link": [member("l", kind=SYM, link="a"), member("l", b"x")],
    "twice": [member("a", b"x"), member("a", b"y")],
    "file-as-parent": [member("a", b"x"), member("a/b", b"y")],
    "reserved path": [member(".hacf-runner/other", b"x")],
    "reserved-case": [member(".HACF-Runner/history.bundle", b"x")],
    "reserved-undeclared": [member(".hacf-runner/history.bundle", b"x")],
}
KINDS = {
    "block-device": "device",
    "absolute-link": "link escapes",
    "chained-link": "link escapes",
    "through-a-link": "duplicate member",
    "twice": "duplicate member",
    "file-as-parent": "parent not a dir",
    "reserved-case": "reserved path",
    "reserved-undeclared": "reserved path",
}


@pytest.mark.parametrize("case", REFUSED)
def test_unpack_refuses(entry: Entry, case: str):
    """Each refused member kind answers `bad payload: <kind>` and nothing runs or stays."""
    marker = entry.base / "ran"
    reply = entry.run(["touch", str(marker)], payload=tar_of(*REFUSED[case]))
    assert reply.refusal == (75, f"bad payload: {KINDS.get(case, case)}")
    assert not marker.exists() and not (entry.jobs / "out.txt").exists()


def test_a_payload_that_is_no_tar_is_refused(entry: Entry):
    """Bytes that are not a tar are a bad payload."""
    assert entry.run(payload=b"junk" * 600).refusal == (75, "bad payload: unreadable")


def test_a_member_without_parent_members_unpacks(entry: Entry):
    """The ledger arrives with no dir members; its dirs are made. Inside links are allowed."""
    payload = tar_of(
        member("a.txt", b"a\n"),
        member("spec/compiled/architecture.yml", b"nodes: []\n"),
        member("docs/up", kind=SYM, link="../a.txt"),
    )
    reply = entry.run(
        ["sh", "-c", "cat spec/compiled/architecture.yml docs/up; stat -c %a spec"],
        payload=payload,
    )
    assert (reply.x["code"], reply.out) == (0, b"nodes: []\na\n755\n")


# --- history ------------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    """Run git in `root` with a fixed identity and no host configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=a", "-c", "user.email=a@invalid", *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return done.stdout.strip()


def history_repo(root: Path) -> Path:
    """Two tagged commits, a ref under refs/hacf-history and a branch."""
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    for number in ("1", "2"):
        (root / "n.txt").write_text(number)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", number)
        git(root, "tag", f"v0.0.{number}")
    git(root, "update-ref", "refs/hacf-history/one", "v0.0.1")
    return root


def with_bundle(bundle: bytes) -> bytes:
    """A payload as slice 02 packs it: the reserved dir member, then the bundle."""
    return tar_of(
        member("a.txt", b"a\n"),
        member(".hacf-runner", kind=DIR, mode=0o755),
        member(".hacf-runner/history.bundle", bundle),
    )


def test_the_history_bundle_is_fetched(entry: Entry, tmp_path: Path):
    """Tags and hacf-history refs resolve in the job; no other ref; the bundle is not in repo."""
    source = history_repo(tmp_path / "source")
    bundle = tmp_path / "h.bundle"
    git(source, "bundle", "create", "-q", str(bundle), "--all")
    data = bundle.read_bytes()
    script = (
        "git rev-list --count v0.0.1..v0.0.2; git for-each-ref --format='%(refname)'; "
        "ls -a; git status --porcelain"
    )
    reply = entry.run(
        ["sh", "-c", script],
        payload=with_bundle(data),
        history_sha=hashlib.sha256(data).hexdigest(),
    )
    assert reply.x["code"] == 0, reply.err
    assert reply.out.decode().split() == [
        "1",
        "refs/hacf-history/one",
        "refs/heads/payload",
        "refs/tags/v0.0.1",
        "refs/tags/v0.0.2",
        ".",
        "..",
        ".git",
        "a.txt",
    ]


def test_a_wrong_history_sha(entry: Entry):
    """A bundle whose digest is not the meta's refuses; so does a missing bundle."""
    wrong = "0" * 64
    reply = entry.run(payload=with_bundle(b"bundle"), history_sha=wrong)
    assert reply.refusal == (75, "bad payload: history sha")
    assert entry.run(history_sha=wrong).refusal == (75, "bad payload: history sha")


def test_a_bundle_that_is_no_bundle(entry: Entry):
    """A bundle git cannot verify is `git history`."""
    reply = entry.run(
        payload=with_bundle(b"not a bundle"),
        history_sha=hashlib.sha256(b"not a bundle").hexdigest(),
    )
    assert reply.refusal == (75, "git history")


def test_slice_02s_own_payload_runs(entry: Entry, tool: types.ModuleType, tmp_path: Path):
    """The payload hacf-host.py builds, with ledger and history, unpacks and runs."""
    source = history_repo(tmp_path / "source")
    (source / "pyproject.toml").write_text(
        '[tool.hacf.runners.history]\nrefs = ["refs/tags/v*"]\n'
        'published = "refs/remotes/origin/public/main"\n'
    )
    (source / ".gitignore").write_text("spec/compiled/\n")
    (source / "dev").mkdir()  # a release export profile: the payload takes the ledger extra
    (source / "dev/release_export.yml").write_text('releases:\n  - version: "0.0.1"\nexclude: []\n')
    git(source, "add", "-A")
    git(source, "commit", "-q", "-m", "declare")
    git(source, "update-ref", "refs/remotes/origin/public/main", "HEAD")
    (source / "spec/compiled").mkdir(parents=True)
    (source / "spec/compiled/architecture.yml").write_text("nodes: []\n")
    work = tmp_path / "work"
    work.mkdir()
    payload = tool.build_payload(source, work)
    assert payload.history_sha
    reply = entry.run(
        ["sh", "-c", "cat n.txt; git rev-list --count v0.0.1..v0.0.2; ls spec/compiled"],
        payload=payload.path.read_bytes(),
        history_sha=payload.history_sha,
    )
    assert (reply.x["code"], reply.out) == (0, b"21\narchitecture.yml\n"), reply.err


# --- slots, block and memory at admission -------------------------------------------------------


def test_a_second_job_finds_the_runner_full(entry: Entry):
    """With `slots: 1`, a job started while one runs is refused."""
    argv, pidfile = entry.started()
    first = entry.start(entry.request(argv=argv))
    wait_for(pidfile)
    second = entry.finish(entry.start(entry.request()))
    assert second.refusal == (75, "runner full")
    first.stdin.close()
    assert entry.finish(first).refusal == (75, "caller gone")
    assert entry.run().x["code"] == 0


def test_a_refusal_takes_the_rest_of_a_large_request(entry: Entry):
    """The caller can finish writing a payload that was refused before it was read."""
    entry.set_block("not json")
    request = entry.request(tar_of(member("big", b"x" * (4 << 20))))
    proc = entry.start(b"")
    view = memoryview(request)
    while view:
        view = view[os.write(proc.stdin.fileno(), view[: 1 << 16]) :]
    assert entry.finish(proc).refusal == (75, "blocked: block file unreadable")


def test_a_job_is_refused_inside_the_window(entry: Entry):
    """Inside from - lead .. until nothing starts."""
    until = stamp(hours=2)
    entry.set_block(**{"from": stamp(minutes=10), "until": until})
    assert entry.run().refusal == (75, f"blocked: oin window until {until}")


def test_a_job_that_could_reach_the_window_is_refused(entry: Entry):
    """A job whose now + max_job_s passes from - lead is refused; a shorter one runs."""
    entry.set_block(**{"from": stamp(minutes=30), "until": stamp(hours=2)})
    reply = entry.run(max_job_s=1000)
    assert reply.refusal == (75, "blocked: oin window starts within max_job_s")
    assert entry.run(max_job_s=600).x["code"] == 0
    entry.write_config(block_lead_min=0)
    assert entry.run(max_job_s=1000).x["code"] == 0


def test_memory_admission_uses_the_jobs_last_peak(entry: Entry):
    """Available must reach the floor plus this job's last peak, else 2048."""
    entry.set_mem(1000 + 2047)
    assert entry.run().refusal == (75, "blocked: memory")
    entry.write_config(timing_scale=1)  # so no short job is sampled over the figure
    (entry.jobs / "peaks.json").write_text(json.dumps({"pytest-x": 500, "check": 5000}))
    assert entry.run().x["code"] == 0
    entry.set_mem(1499)
    assert entry.run().refusal == (75, "blocked: memory")
    entry.set_mem(100)
    entry.write_config(mem_file=str(entry.base / "absent"))
    assert entry.run().refusal == (75, "blocked: memory")


def test_the_jobs_peak_is_recorded(entry: Entry):
    """A job long enough to be sampled leaves its peak in peaks.json and the final frame."""
    (entry.jobs / "peaks.json").write_text(json.dumps({"other": 7}))
    reply = entry.run(py("import time; held = b'x' * (40 << 20); time.sleep(1)"))
    assert reply.x["peak_mb"] >= 40
    peaks = json.loads((entry.jobs / "peaks.json").read_text())
    assert peaks == {"other": 7, "pytest-x": reply.x["peak_mb"]}


# --- the stop -----------------------------------------------------------------------------------


def stopped(entry: Entry, act, argv_extra: str = "", **meta: object) -> Reply:
    """Start a long job, `act` once it runs, and read the answer; the job must be gone."""
    argv, pidfile = entry.started(argv_extra)
    proc = entry.start(entry.request(argv=argv, **meta))
    pid = int(wait_for(pidfile))
    act(proc)
    reply = entry.finish(proc)
    assert gone(pid)
    assert entry.workdirs() == []
    assert reply.results == b"" and "results_len" not in reply.x
    return reply


def test_the_window_reached_mid_run_stops_the_job(entry: Entry):
    """A window that opens while the job runs stops it."""
    entry.set_block(**{"from": stamp(hours=-3), "until": stamp(hours=-2)})

    def open_window(_):
        entry.set_block(**{"from": stamp(), "until": stamp(hours=1)})

    assert stopped(entry, open_window).refusal == (75, "blocked: oin window")


def test_a_block_file_turned_unreadable_stops_the_job(entry: Entry):
    """An unreadable block file blocks a running job too."""
    entry.set_block(**{"from": stamp(hours=-3), "until": stamp(hours=-2)})
    reply = stopped(entry, lambda _: entry.set_block("{"))
    assert reply.refusal == (75, "blocked: block file unreadable")


def test_a_closed_stdin_stops_the_job(entry: Entry):
    """The caller going away stops the job."""
    assert stopped(entry, lambda p: p.stdin.close()).refusal == (75, "caller gone")


def test_a_signalled_entry_stops_the_job(entry: Entry):
    """SIGHUP to the entry stops the job and wipes the workdir."""
    reply = stopped(entry, lambda p: p.send_signal(signal.SIGHUP))
    assert reply.refusal == (75, "caller gone")


def test_a_job_that_ignores_sigterm_is_killed(entry: Entry):
    """After the grace the group is SIGKILLed, children included."""
    child = entry.base / "child.pid"
    extra = (
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"c = subprocess.Popen(['sleep', '{WAIT_S}'])\n"
        f"open({str(child)!r}, 'w').write(str(c.pid))"
    )
    reply = stopped(entry, lambda p: p.stdin.close(), argv_extra=extra)
    assert reply.refusal == (75, "caller gone")
    assert gone(int(child.read_text()))


def test_memory_under_the_floor_stops_the_job(entry: Entry):
    """Two samples in a row under the floor stop the job."""
    assert stopped(entry, lambda _: entry.set_mem(999)).refusal == (75, "memory floor")


def test_max_job_s_stops_the_job(entry: Entry):
    """A job running past max_job_s is stopped."""
    assert stopped(entry, lambda _: None, max_job_s=1).refusal == (75, "max_job_s")


def test_what_a_finished_job_leaves_running_is_killed(entry: Entry):
    """A background child of an ended job is stopped before the slot is freed."""
    child = entry.base / "child.pid"
    code = (
        "import subprocess\n"
        f"c = subprocess.Popen(['sleep', '{WAIT_S}'])\n"
        f"open({str(child)!r}, 'w').write(str(c.pid))"
    )
    reply = entry.run(py(code))
    assert reply.x["code"] == 0
    assert gone(int(child.read_text()))


def test_the_uid_sweep_spares_the_entry_and_its_parent(
    module: types.ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Every other pid pgrep lists is SIGKILLed (fake pgrep, fake kill)."""
    mine = [os.getpid(), os.getppid()]
    listed = "\n".join(map(str, [1, *mine, 400001, 400002])) + "\n"
    calls, killed = [], []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, listed, "")

    monkeypatch.setattr(module, "subprocess", types.SimpleNamespace(run=fake_run))
    monkeypatch.setattr(module.shutil, "which", lambda name, path=None: "/fake/pgrep")
    monkeypatch.setattr(module.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(module, "entry_pids", lambda: set())  # no other entry: P198's own tests
    module.kill_other_processes("/fake")
    assert calls == [["/fake/pgrep", "-U", str(os.getuid())]]
    assert killed == [(400001, signal.SIGKILL), (400002, signal.SIGKILL)]
    killed.clear()
    monkeypatch.setattr(module.os, "getuid", lambda: 0)
    module.kill_other_processes("/fake")
    assert killed == []


def test_the_uid_sweep_needs_the_installed_config_and_a_lone_job(
    module: types.ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Only the installed config sweeps, and only while every other slot lock can be taken."""
    swept = []
    monkeypatch.setattr(module, "kill_other_processes", lambda path: swept.append(path))
    base = {"jobs_root": str(tmp_path), "slots": 2, "path": "/fake"}
    tried = types.SimpleNamespace(**base, installed=False)
    module.sweep_if_alone(tried, 1)
    assert swept == []
    installed = types.SimpleNamespace(**base, installed=True)
    with open(tmp_path / "slot.2.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        module.sweep_if_alone(installed, 1)
        assert swept == []
    module.sweep_if_alone(installed, 1)
    assert swept == ["/fake"]
    assert module.DEFAULT_CONFIG == "/usr/local/libexec/hacf-runner/config.json"


# --- memory readers -----------------------------------------------------------------------------

VM_STAT = """\
Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               64000.
Pages active:                            300000.
Pages inactive:                          128000.
Pages speculative:                          900.
Pages purgeable:                          64000.
"""


def test_the_memory_readers(module: types.ModuleType):
    """`vm_stat`: free + inactive + purgeable pages; /proc/meminfo: MemAvailable."""
    assert module.vm_stat_mb(VM_STAT) == 4000
    assert module.meminfo_mb("MemTotal: 9 kB\nMemAvailable:    2048000 kB\n") == 2000
    assert module.vm_stat_mb("nonsense") == 0
    assert module.meminfo_mb("nonsense") == 0


# --- the workdir --------------------------------------------------------------------------------


def test_the_workdir_goes_even_with_read_only_dirs(entry: Entry):
    """Dirs the job left read-only or closed are still removed."""
    script = (
        'cd "$HOME" && mkdir -p ro/in closed/in && touch ro/in/f closed/in/f && '
        "chmod 500 ro/in ro && chmod 000 closed"
    )
    assert entry.run(["sh", "-c", script]).x["code"] == 0


def test_stale_workdirs_are_swept(entry: Entry):
    """A job.* dir older than 24 h goes at the next start; a newer one and others stay."""
    old, new, other = (entry.jobs / n for n in ("job.old", "job.new", "uv-cache"))
    for path in (old, new, other):
        (path / "inner").mkdir(parents=True, exist_ok=True)
    link = entry.jobs / "job.link"
    outside = entry.base / "outside"
    outside.mkdir()
    link.symlink_to(outside)
    past = time.time() - 25 * 3600
    for path in (old, other, outside):
        os.utime(path, (past, past))
    reply = entry.finish(entry.start(entry.request()))
    assert reply.x["code"] == 0
    assert not old.exists() and new.exists() and other.exists() and outside.exists()
    shutil.rmtree(new)
    link.unlink()


# --- P198: three additive fixes -----------------------------------------------------------------


@pytest.mark.parametrize(
    "name", [".git", ".git/hooks/pre-commit", "sub/.GIT/config", "a/b/.Git", "./.git/config"]
)
def test_a_git_dir_member_is_refused(entry: Entry, name: str):
    """P198 (a): a planted `.git` would be read, or run, by the entry's own `git commit`."""
    reply = entry.run(payload=tar_of(member(name, b"#!/bin/sh\n", mode=0o755)))
    assert reply.refusal == (75, "bad payload: reserved path")


def test_names_that_only_resemble_git_unpack(entry: Entry):
    """P198 (a): only a whole path component is `.git`."""
    names = (".gitignore", ".github/x", "x.git/a", "git/a", ".git2")
    reply = entry.run(["true"], payload=tar_of(*(member(n, b"x") for n in names)))
    assert reply.x["code"] == 0, reply.x


INSTALLED = "/usr/local/libexec/hacf-runner/entry"


def faked_sweep(module: types.ModuleType, monkeypatch: pytest.MonkeyPatch, ps_rc: int) -> list:
    """Run the sweep over a fake pgrep, ps and kill; the pids it killed."""
    rows = [
        (400001, 1, "sleep 100"),
        (400002, 400003, f"python3 {INSTALLED}"),
        (400003, 1, "sshd-session: hacf-runner@notty"),
        (400004, 400005, f"sh -c {INSTALLED}"),
        (400005, 1, "sshd-session: hacf-runner@notty"),
        (400006, 1, f"/Library/Python.app/Contents/MacOS/Python {ENTRY}"),
        (400007, 1, f"grep {INSTALLED} notes.txt"),
        (400008, 1, f"python3 {INSTALLED}-old"),
    ]
    listed = "".join(f"{pid}\n" for pid, _, _ in rows)
    table = "".join(f"{pid:>7} {parent:>7} {args}\n" for pid, parent, args in rows)
    killed = []

    def fake_run(argv, **kwargs):
        if argv[0] == "ps":
            return subprocess.CompletedProcess(argv, ps_rc, table, "")
        return subprocess.CompletedProcess(argv, 0, listed, "")

    fake = types.SimpleNamespace(run=fake_run, SubprocessError=subprocess.SubprocessError)
    monkeypatch.setattr(module, "subprocess", fake)
    monkeypatch.setattr(module.shutil, "which", lambda name, path=None: "/fake/pgrep")
    monkeypatch.setattr(module.os, "kill", lambda pid, sig: killed.append(pid))
    module.kill_other_processes("/fake")
    return killed


def test_the_uid_sweep_spares_other_entries(
    module: types.ModuleType, monkeypatch: pytest.MonkeyPatch
):
    """P198 (b): a probe or a waiting entry, installed or this file, and its parent are kept."""
    assert faked_sweep(module, monkeypatch, 0) == [400001, 400007, 400008]


def test_the_uid_sweep_kills_nothing_without_a_process_list(
    module: types.ModuleType, monkeypatch: pytest.MonkeyPatch
):
    """P198 (b): when `ps` cannot say which are entries, none is killed."""
    assert faked_sweep(module, monkeypatch, 1) == []


def test_another_entry_is_found_by_the_real_ps(module: types.ModuleType):
    """P198 (b): a process whose command line ends with this entry file, and its parent."""
    sleeper = [sys.executable, "-c", "import time; time.sleep(60)", str(ENTRY)]
    proc = subprocess.Popen(sleeper)  # not the entry itself: only its command line matters
    try:
        found = module.entry_pids()
        assert {proc.pid, os.getpid()} <= found
    finally:
        proc.kill()
        proc.wait()


PEAK_STOPS = ["caller gone", "memory floor", "blocked: oin window", "max_job_s"]


@pytest.mark.parametrize("reason", PEAK_STOPS)
@pytest.mark.parametrize("stored", [1, 100000], ids=["lower", "higher"])
def test_a_stopped_jobs_peak_is_kept(entry: Entry, reason: str, stored: int):
    """P198 (c): after a sample, peaks.json[job] = max(stored, sampled)."""
    (entry.jobs / "peaks.json").write_text(json.dumps({"pytest-x": stored, "other": 7}))
    entry.set_mem(200000)
    entry.set_block(**{"from": stamp(hours=-3), "until": stamp(hours=-2)})

    def act(proc: subprocess.Popen) -> None:
        time.sleep(1.0)  # several samples: one each 0.2 s
        if reason == "caller gone":
            proc.stdin.close()
        elif reason == "memory floor":
            entry.set_mem(1)
        elif reason == "blocked: oin window":
            entry.set_block(**{"from": stamp(), "until": stamp(hours=1)})

    limit = 3 if reason == "max_job_s" else 600
    extra = "held = b'x' * (40 << 20)"
    reply = stopped(entry, act, argv_extra=extra, max_job_s=limit)
    assert reply.refusal == (75, reason)
    peaks = json.loads((entry.jobs / "peaks.json").read_text())
    assert peaks["other"] == 7
    if stored == 1:
        assert 40 <= peaks["pytest-x"] < 100000
    else:
        assert peaks["pytest-x"] == stored


def test_a_job_stopped_before_any_sample_records_no_peak(entry: Entry):
    """P198 (c): with no sample there is nothing to record."""
    entry.write_config(timing_scale=1)  # the first sample is 10 s away
    assert stopped(entry, lambda p: p.stdin.close()).refusal == (75, "caller gone")
    assert not (entry.jobs / "peaks.json").exists()
