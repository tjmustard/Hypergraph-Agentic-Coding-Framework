#!/usr/bin/env python3
"""hacf-runner-exec.py: the entry that runs one HACF job on a remote runner.

A person installs this file on a runner as /usr/local/libexec/hacf-runner/entry behind a
forced-command ssh key; no tool installs it. It reads one framed request on stdin, enforces the
runner's slot lock, block window and memory floor, runs the job in a wiped workdir as a
one-commit repository with an allow-listed environment, relays its output and results in frames,
and stops it when the caller goes away, a block opens, memory falls under the floor or max_job_s
passes.

Request: the line `HACF-RUNNER 1`, one line of JSON (the meta), and for `op: run` the payload's
length on a line and then that many bytes of tar. The caller keeps stdin open; closing it means
stop.

Response: frames of one channel byte, a 4-byte big-endian length and the bytes. `O` the job's
stdout, `E` its stderr, `R` the results tar, `X` the final JSON, after which nothing follows.

Config: DEFAULT_CONFIG, or `--config <path>` (tests only; the forced command passes nothing).
Standard library only; Python 3.9 or later; Linux and macOS.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import select
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

ENTRY_VERSION = "0.6.11"  # the release bumps it with HACF_VERSION
PROTO = 1
DEFAULT_CONFIG = "/usr/local/libexec/hacf-runner/config.json"

FRAME_MAX = 1 << 20
META_MAX = 1 << 20
PAYLOAD_MAX = 3 << 30
UNPACKED_MAX = 2 << 30
OUTBOX_HIGH = 4 << 20  # past this much unsent output, the job's pipes are left to fill
SYNC_TAIL = 1 << 20
# Watcher intervals and the stop's grace; the test-only `timing_scale` shortens them.
BLOCK_EVERY_S = 30.0
MEM_EVERY_S = 10.0
STOP_GRACE_S = 10.0
DRAIN_S = 5.0  # an ended job's pipes held open and silent by an escaped process
STALL_S = 60.0  # a caller taking no byte, or sending none of a refused payload
DRAIN_MAX = 16 << 20  # more than an ended group's pipes can still hold: an escaped writer
STALE_S = 24 * 3600
HEADROOM_MB = 2048
EXIT_BUSY = 75

RESERVED = ".hacf-runner"
BUNDLE_MEMBER = f"{RESERVED}/history.bundle"
HISTORY_REFSPECS = ("refs/tags/*:refs/tags/*", "refs/hacf-history/*:refs/hacf-history/*")
LOCK_MISMATCH = re.compile(rb"(?i)needs to be updated")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
SYSTEM_PATH = "/usr/bin:/bin"

_SIGNALLED: list[int] = []  # SIGHUP, SIGTERM or SIGINT received: the caller is gone


class Refusal(Exception):
    """An answer that ends the request: `X {code, reason}`."""

    def __init__(self, reason: str, code: int = EXIT_BUSY) -> None:
        """Keep the final frame's `reason` and `code`."""
        super().__init__(reason)
        self.reason = reason
        self.code = code


class Config(NamedTuple):
    """The runner's installed config."""

    jobs_root: str  # its real path
    slots: int
    py310: str
    uv: str
    block_file: str | None
    block_lead_min: int
    min_free_mb: int
    mem_file: str | None  # test-only
    timing_scale: float  # test-only
    installed: bool  # read from DEFAULT_CONFIG

    @property
    def path(self) -> str:
        """The PATH of the job and of every tool the entry runs for it."""
        return f"{os.path.dirname(self.uv)}:{os.path.dirname(self.py310)}:{SYSTEM_PATH}"


def runner_os() -> str:
    """`macos` or `linux`."""
    return "macos" if sys.platform == "darwin" else "linux"


def load_config(path: str) -> Config:
    """The config at `path`.

    Raises:
        Refusal: It cannot be read, or a key is missing or of the wrong kind.
    """

    def bad(what: str) -> Refusal:
        return Refusal(f"runner config: {what}")

    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        raise bad("unreadable") from None
    if not isinstance(data, dict):
        raise bad("not an object")

    def absolute(key: str, value: object) -> str:
        if not isinstance(value, str) or not os.path.isabs(value) or "\0" in value:
            raise bad(key)
        return value

    def integer(key: str, value: object, low: int, high: float = math.inf) -> int:
        if type(value) is not int or not low <= value <= high:
            raise bad(key)
        return value

    for key in ("jobs_root", "slots", "py310", "uv", "block_file", "min_free_mb"):
        if key not in data:
            raise bad(key)
    jobs_root = absolute("jobs_root", data["jobs_root"])
    if not os.path.isdir(jobs_root):
        raise bad("jobs_root")
    block, mem = data["block_file"], data.get("mem_file")
    scale = data.get("timing_scale", 1)
    if type(scale) not in (int, float) or not 0 < scale < math.inf:
        raise bad("timing_scale")
    return Config(
        jobs_root=os.path.realpath(jobs_root),
        slots=integer("slots", data["slots"], 1, 4),
        py310=absolute("py310", data["py310"]),
        uv=absolute("uv", data["uv"]),
        block_file=None if block is None else absolute("block_file", block),
        block_lead_min=integer("block_lead_min", data.get("block_lead_min", 15), 0, 10**6),
        min_free_mb=integer("min_free_mb", data["min_free_mb"], 0),
        mem_file=None if mem is None else absolute("mem_file", mem),
        timing_scale=float(scale),
        installed=path == DEFAULT_CONFIG,
    )


# --- the wire ----------------------------------------------------------------------------------


class Wire:
    """stdin's request bytes and stdout's frames; neither ever blocks the watchers for good."""

    def __init__(self) -> None:
        """Take fds 0 and 1."""
        self.inbox = bytearray()
        self.outbox = bytearray()
        self.eof = False  # stdin has ended
        self.dead = False  # stdout takes no more
        self.wrote = time.monotonic()
        os.set_blocking(1, False)

    def read_some(self) -> bytes:
        """The next bytes of stdin; b"" at its end or once a signal arrived."""
        while not self.eof and not _SIGNALLED:
            if not select.select([0], [], [], 0.2)[0]:
                continue
            try:
                chunk = os.read(0, 1 << 16)
            except BlockingIOError:
                continue
            except OSError:
                chunk = b""
            self.eof = not chunk
            return chunk
        return b""

    def line(self) -> bytes:
        """The next request line, without its newline.

        Raises:
            Refusal: stdin ends first, or the line is too long.
        """
        while b"\n" not in self.inbox:
            chunk = self.read_some()
            if not chunk or len(self.inbox) > META_MAX:
                raise Refusal("bad request")
            self.inbox += chunk
        end = self.inbox.index(b"\n")
        line = bytes(self.inbox[:end])
        del self.inbox[: end + 1]
        return line

    def chunks(self, length: int):
        """Yield the next `length` bytes of stdin.

        Raises:
            Refusal: stdin ends first.
        """
        while length:
            if not self.inbox:
                chunk = self.read_some()
                if not chunk:
                    raise Refusal("bad request")
                self.inbox += chunk
            part = bytes(self.inbox[:length])
            del self.inbox[: len(part)]
            length -= len(part)
            yield part

    def frame(self, channel: bytes, data: bytes) -> None:
        """Queue one frame (or several, past FRAME_MAX) and send what stdout takes now."""
        if not self.outbox:
            self.wrote = time.monotonic()  # the stall clock starts when bytes first wait
        for at in range(0, len(data), FRAME_MAX):
            part = data[at : at + FRAME_MAX]
            self.outbox += channel + struct.pack(">I", len(part)) + part
        self.pump()

    def pump(self) -> None:
        """Write the queued bytes stdout accepts without blocking."""
        while self.outbox and not self.dead:
            try:
                sent = os.write(1, self.outbox[: 1 << 16])
            except BlockingIOError:
                return
            except OSError:
                self.dead = True
                break
            del self.outbox[:sent]
            self.wrote = time.monotonic()
        if self.dead:
            self.outbox.clear()

    def flush(self, high: int = 0) -> None:
        """Send until at most `high` bytes wait; a caller taking nothing for STALL_S is gone."""
        while len(self.outbox) > high and not self.dead:
            if not select.select([], [1], [], STALL_S)[1]:
                self.dead = True
            self.pump()

    def gone(self) -> bool:
        """Whether the caller is gone: stdin ended or a signal arrived. Reads what waits."""
        while not self.eof and not _SIGNALLED and select.select([0], [], [], 0)[0]:
            self.read_some()
        return self.eof or self.dead or bool(_SIGNALLED)

    def final(self, answer: dict) -> None:
        """Send the `X` frame and close stdout: nothing follows it."""
        self.frame(b"X", json.dumps(answer, separators=(",", ":")).encode())
        self.flush()
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.close(null)

    def discard(self, length: int) -> None:
        """Take the rest of an unread payload, so its sender can finish writing."""
        length -= len(self.inbox)
        while length > 0 and not self.eof and not _SIGNALLED:
            if not select.select([0], [], [], STALL_S)[0]:
                return
            length -= len(self.read_some())


# --- the request -------------------------------------------------------------------------------


def read_meta(wire: Wire) -> dict:
    """The meta of the request's first two lines.

    Raises:
        Refusal: The protocol is another one, or the request is malformed.
    """
    head = wire.line()
    match = re.fullmatch(rb"HACF-RUNNER (\d{1,9})", head)
    if not match:
        raise Refusal("bad request")
    if int(match.group(1)) != PROTO:
        raise Refusal("protocol")
    try:
        meta = json.loads(wire.line().decode("utf-8"))
    except (ValueError, RecursionError):
        raise Refusal("bad request") from None
    if not isinstance(meta, dict) or meta.get("op") not in ("probe", "run"):
        raise Refusal("bad request")
    if meta["op"] == "run" and not valid_run(meta):
        raise Refusal("bad request")
    return meta


def valid_run(meta: dict) -> bool:
    """Whether a run's meta holds what the entry uses, in the right kinds."""

    def text(value: object) -> bool:
        if not isinstance(value, str) or "\0" in value:
            return False
        try:
            os.fsencode(value)
        except UnicodeError:
            return False
        return True

    argv, cwd, most = meta.get("argv"), meta.get("cwd_rel"), meta.get("max_job_s")
    history = meta.get("history_sha")
    return (
        text(meta.get("job"))
        and bool(meta["job"])
        and isinstance(argv, list)
        and bool(argv)
        and all(map(text, argv))
        and bool(argv[0])
        and text(cwd)
        and not cwd.startswith("/")
        and ".." not in cwd.split("/")
        and type(most) in (int, float)
        and 0 < most <= 10**7
        and text(meta.get("scan"))
        and (history is None or (isinstance(history, str) and bool(SHA256_RE.match(history))))
    )


# --- the block window and memory ---------------------------------------------------------------


def stamp(when: datetime) -> str:
    """`when` as ISO-8601 UTC."""
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def block_window(path: str) -> tuple[datetime, datetime] | None:
    """The block file's `(from, until)`; None when it cannot be read as a UTC window."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        window = []
        for key in ("from", "until"):
            when = datetime.fromisoformat(re.sub(r"Z$", "+00:00", data[key]))
            if when.utcoffset() != timedelta(0):
                return None
            window.append(when)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    start, until = window
    return (start, until) if start <= until else None


def block_state(config: Config, ahead_s: float = 0) -> tuple[str, str | None]:
    """`(state, until)` of the block file now.

    `state` is "" (free), "unreadable", "window" (inside from - lead .. until) or "ahead" (a job
    of `ahead_s` seconds would reach from - lead).
    """
    if config.block_file is None:
        return "", None
    window = block_window(config.block_file)
    if window is None:
        return "unreadable", None
    now = datetime.now(timezone.utc)
    try:
        opens = window[0] - timedelta(minutes=config.block_lead_min)
        until = window[1]
        if now < until:
            if now >= opens:
                return "window", stamp(until)
            if now + timedelta(seconds=ahead_s) > opens:
                return "ahead", stamp(until)
    except OverflowError:
        return "unreadable", None
    return "", None


def meminfo_mb(text: str) -> int:
    """MemAvailable of /proc/meminfo, in MB; 0 when absent."""
    match = re.search(r"^MemAvailable:\s+(\d+) kB", text, re.M)
    return int(match.group(1)) // 1024 if match else 0


def vm_stat_mb(text: str) -> int:
    """Free, inactive and purgeable memory of macOS's `vm_stat`, in MB; 0 when absent."""
    size = re.search(r"page size of (\d+) bytes", text)
    pages = [
        re.search(rf"^Pages {name}:\s+(\d+)\.", text, re.M)
        for name in ("free", "inactive", "purgeable")
    ]
    if not size or not all(pages):
        return 0
    return sum(int(p.group(1)) for p in pages) * int(size.group(1)) >> 20


def mem_available_mb(config: Config) -> int:
    """The memory available now, in MB; 0 (below every floor) when it cannot be read."""
    try:
        if config.mem_file:
            with open(config.mem_file, encoding="ascii") as handle:
                return int(handle.read())
        if runner_os() == "macos":
            done = subprocess.run(
                ["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=30, check=True
            )
            return vm_stat_mb(done.stdout)
        with open("/proc/meminfo", encoding="ascii") as handle:
            return meminfo_mb(handle.read())
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def group_rss_mb(pgid: int) -> int:
    """The summed RSS of the process group, in MB (rounded up); 0 when `ps` fails."""
    try:
        done = subprocess.run(
            ["ps", "-A", "-o", "pgid=,rss="],
            capture_output=True,
            text=True,
            timeout=30,
            env={"PATH": SYSTEM_PATH, "LANG": "C"},
            check=True,
        )
        rows = (line.split() for line in done.stdout.splitlines())
        total = sum(int(r[1]) for r in rows if len(r) == 2 and r[0] == str(pgid))
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0
    return -(-total // 1024)


def read_peaks(config: Config) -> dict:
    """Each job name's last peak, from peaks.json; {} when unreadable."""
    try:
        with open(os.path.join(config.jobs_root, "peaks.json"), encoding="utf-8") as handle:
            peaks = json.load(handle)
    except (OSError, ValueError, RecursionError):
        return {}
    return peaks if isinstance(peaks, dict) else {}


def write_peak(config: Config, job: str, peak_mb: int) -> None:
    """Record the job's peak, atomically; a failure only loses the figure."""
    peaks = read_peaks(config)
    peaks[job] = peak_mb
    with contextlib.suppress(OSError):
        fd, tmp = tempfile.mkstemp(prefix="peaks.", dir=config.jobs_root)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(peaks, handle)
        os.replace(tmp, os.path.join(config.jobs_root, "peaks.json"))


def keep_stopped_peak(config: Config, job: str, peak_mb: int) -> None:
    """After a stop, raise the job's recorded peak to what was sampled, never lower it (P198).

    A job stopped for memory then asks for at least that headroom at its next admission.
    """
    stored = read_peaks(config).get(job)
    if peak_mb:
        write_peak(config, job, max(stored if type(stored) is int else 0, peak_mb))


def headroom_mb(config: Config, job: str) -> int:
    """What a job needs above the floor: its last recorded peak, else HEADROOM_MB."""
    peak = read_peaks(config).get(job)
    return peak if type(peak) is int and peak > 0 else HEADROOM_MB


# --- slots -------------------------------------------------------------------------------------


def try_slot(jobs_root: str, number: int, create: bool = True) -> int | None:
    """The fd holding slot `number`'s flock, or None when another holds it.

    With `create` false a missing lock file is a free slot nothing is written for (fd -1).
    """
    path = os.path.join(jobs_root, f"slot.{number}.lock")
    try:
        fd = os.open(path, os.O_RDWR | (os.O_CREAT if create else 0), 0o600)
    except FileNotFoundError:
        if create:
            raise
        return -1
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        os.close(fd)
        if error.errno in (errno.EAGAIN, errno.EACCES):
            return None
        raise
    return fd


def release(fd: int | None) -> None:
    """Drop a slot held by `try_slot`."""
    if fd is not None and fd >= 0:
        os.close(fd)


def probe(config: Config) -> dict:
    """The runner's state; read-only."""
    free = 0
    for number in range(1, config.slots + 1):
        fd = try_slot(config.jobs_root, number, create=False)
        free += fd is not None
        release(fd)
    available = mem_available_mb(config)
    blocked, until = block_state(config)
    state, reason = "up", None
    if blocked == "window":
        state, reason = "blocked", "oin window"
    elif blocked == "unreadable":
        state, reason = "blocked", "block file unreadable"
    elif available < config.min_free_mb + HEADROOM_MB:
        state, reason = "blocked", "memory"
    elif not free:
        reason = "full"
    return {
        "code": 0,
        "proto": PROTO,
        "entry_version": ENTRY_VERSION,
        "os": runner_os(),
        "slots": config.slots,
        "free_slots": free,
        "mem_avail_mb": available,
        "min_free_mb": config.min_free_mb,
        "state": state,
        "reason": reason,
        "blocked_until": until if blocked == "window" else None,
    }


def admit(config: Config, meta: dict) -> None:
    """Refuse a job the block window or memory does not allow now.

    Raises:
        Refusal: `blocked: ...`.
    """
    blocked, until = block_state(config, meta["max_job_s"])
    if blocked == "unreadable":
        raise Refusal("blocked: block file unreadable")
    if blocked == "window":
        raise Refusal(f"blocked: oin window until {until}")
    if blocked == "ahead":
        raise Refusal("blocked: oin window starts within max_job_s")
    if mem_available_mb(config) < config.min_free_mb + headroom_mb(config, meta["job"]):
        raise Refusal("blocked: memory")


# --- the workdir -------------------------------------------------------------------------------


def remove_workdir(jobs_root: str, path: str) -> None:
    """Remove `path`, only if it really is a `job.*` dir directly under `jobs_root`."""
    real = os.path.realpath(path)
    if (
        os.path.islink(path)
        or os.path.dirname(real) != os.path.realpath(jobs_root)
        or not os.path.basename(real).startswith("job.")
        or not os.path.isdir(real)
    ):
        return

    def open_up(target: str) -> None:
        with contextlib.suppress(OSError):
            mode = os.lstat(target).st_mode
            if stat.S_ISDIR(mode):
                os.chmod(target, stat.S_IMODE(mode) | stat.S_IRWXU)

    def retry(func, target: str, _info: object) -> None:
        """Add u+rwx to what refused and try once more."""
        open_up(os.path.dirname(target))
        open_up(target)
        with contextlib.suppress(OSError):
            if func in (os.unlink, os.remove, os.rmdir):
                func(target)
            else:  # the dir could not be listed or opened: now it can
                shutil.rmtree(target, onerror=retry_below)

    def retry_below(func, target: str, info: object) -> None:
        open_up(os.path.dirname(target))
        open_up(target)
        with contextlib.suppress(OSError):
            if func in (os.unlink, os.remove, os.rmdir):
                func(target)
            elif os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target, ignore_errors=True)

    shutil.rmtree(real, onerror=retry)


def sweep_stale(jobs_root: str) -> None:
    """Remove the `job.*` dirs older than STALE_S, left by an entry that died."""
    limit = time.time() - STALE_S
    for name in os.listdir(jobs_root):
        if not name.startswith("job."):
            continue
        path = os.path.join(jobs_root, name)
        with contextlib.suppress(OSError):
            if os.lstat(path).st_mtime < limit:
                remove_workdir(jobs_root, path)


def make_workdir(config: Config) -> str:
    """A new private `job.*` dir under jobs_root."""
    work = tempfile.mkdtemp(prefix="job.", dir=config.jobs_root)
    if os.path.dirname(os.path.realpath(work)) != config.jobs_root:
        raise Refusal("runner config: jobs_root")
    return work


# --- the payload -------------------------------------------------------------------------------


def unpack(tar_path: str, repo: str, bundle: str, history_sha: str | None) -> None:
    """Unpack the payload into `repo`, member by member; the history bundle goes to `bundle`.

    Raises:
        Refusal: `bad payload: <kind>`.
    """

    def bad(kind: str) -> Refusal:
        return Refusal(f"bad payload: {kind}")

    total, links, seen_bundle = 0, [], False
    try:
        with tarfile.open(tar_path, "r:") as tar:
            for info in tar:
                if info.name.startswith("/"):
                    raise bad("absolute name")
                parts = [p for p in info.name.split("/") if p not in ("", ".")]
                if ".." in parts:
                    raise bad("dotdot")
                # The one-commit `git commit` would read, or run, a planted `.git` (P198).
                if any(part.casefold() == ".git" for part in parts):
                    raise bad("reserved path")
                if info.islnk():
                    raise bad("hard link")
                if info.ischr() or info.isblk():
                    raise bad("device")
                if info.isfifo():
                    raise bad("fifo")
                if not (info.isdir() or info.isreg() or info.issym()):
                    raise bad("member type")
                if info.isreg():
                    total += info.size
                    if info.size < 0 or total > UNPACKED_MAX:
                        raise bad("too large")
                if not parts:
                    if info.isdir():
                        continue
                    raise bad("member type")
                if parts[0].casefold() == RESERVED:
                    name = "/".join(parts)
                    if history_sha is not None and name == RESERVED and info.isdir():
                        continue
                    if history_sha is None or name != BUNDLE_MEMBER or not info.isreg():
                        raise bad("reserved path")
                    if seen_bundle:
                        raise bad("duplicate member")
                    seen_bundle = True
                    if write_member(tar, info, bundle) != history_sha:
                        raise bad("history sha")
                    continue
                parent = repo
                for part in parts[:-1]:
                    parent = os.path.join(parent, part)
                    if os.path.islink(parent):
                        raise bad("symlink parent")
                    if not os.path.lexists(parent):
                        make_dir(parent)
                    elif not os.path.isdir(parent):
                        raise bad("parent not a dir")
                target = os.path.join(parent, parts[-1])
                if info.isdir():
                    if not os.path.lexists(target):
                        make_dir(target)
                    elif os.path.islink(target) or not os.path.isdir(target):
                        raise bad("duplicate member")
                    continue
                if os.path.lexists(target):
                    raise bad("duplicate member")
                if info.issym():
                    link = info.linkname
                    lands = os.path.normpath(os.path.join(parent, link))
                    if not link or os.path.isabs(link) or not inside(repo, lands):
                        raise bad("link escapes")
                    os.symlink(link, target)
                    links.append(target)
                else:
                    write_member(tar, info, target)
    except (tarfile.TarError, EOFError, ValueError, OSError):
        raise bad("unreadable") from None
    # A link through other links can land elsewhere than its text says: follow each one.
    real = os.path.realpath(repo)
    if not all(inside(real, os.path.realpath(link)) for link in links):
        raise bad("link escapes")
    if history_sha is not None and not seen_bundle:
        raise bad("history sha")


def inside(root: str, path: str) -> bool:
    """Whether `path` is `root` or under it."""
    return path == root or path.startswith(root + os.sep)


def make_dir(path: str) -> None:
    """One dir of the tree, mode 0755 whatever the umask."""
    os.mkdir(path)
    os.chmod(path, 0o755)


def write_member(tar: tarfile.TarFile, info: tarfile.TarInfo, path: str) -> str:
    """Write a regular member to the new file `path`; the sha256 of its bytes."""
    digest = hashlib.sha256()
    mode = 0o755 if info.mode & 0o111 else 0o644
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as out:
        os.fchmod(out.fileno(), mode)
        source, left = tar.extractfile(info), info.size
        while left:
            chunk = source.read(min(left, 1 << 20))
            if not chunk:
                raise tarfile.ReadError("short member")
            out.write(chunk)
            digest.update(chunk)
            left -= len(chunk)
    return digest.hexdigest()


def make_repo(config: Config, work: str) -> None:
    """Commit the unpacked tree as the one commit of `payload`, then fetch the history bundle.

    Raises:
        Refusal: `git` or `git history`.
    """
    env = {
        "PATH": config.path,
        "HOME": os.path.join(work, "home"),
        "XDG_CONFIG_HOME": os.path.join(work, "xdg-config"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "LANG": "C.UTF-8",
    }

    def git(reason: str, *argv: str) -> None:
        try:
            done = subprocess.run(
                ["git", *argv],
                cwd=os.path.join(work, "repo"),
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=False,
            )
        except OSError:
            raise Refusal(reason) from None
        if done.returncode:
            raise Refusal(reason)

    git("git", "init", "-q", "-b", "payload")
    git("git", "add", "-A")
    identity = ["-c", "user.name=hacf-runner", "-c", "user.email=runner@invalid"]
    git("git", *identity, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "payload")
    bundle = os.path.join(work, "history.bundle")
    if os.path.exists(bundle):
        git("git history", "bundle", "verify", "-q", bundle)
        git("git history", "fetch", "-q", "--no-write-fetch-head", bundle, *HISTORY_REFSPECS)


# --- the job -----------------------------------------------------------------------------------


def job_env(config: Config, work: str, meta: dict) -> dict[str, str]:
    """The job's whole environment: nothing of the entry's own is inherited."""

    def under(*parts: str) -> str:
        return os.path.join(work, *parts)

    return {
        "PATH": config.path,
        "HOME": under("home"),
        "TMPDIR": under("tmp"),
        "XDG_STATE_HOME": under("xdg-state"),
        "XDG_CONFIG_HOME": under("xdg-config"),
        "XDG_CACHE_HOME": under("xdg-cache"),
        "HACF_HOST_STATE_DIR": under("host-state"),
        "HACF_HEAVY_LOCK_PATH": under("lock", "heavy-job.lock"),
        "HACF_DEV_COPY": "1",
        "HACF_RESULTS_DIR": under("results"),
        "HACF_PY310": config.py310,
        "UV_CACHE_DIR": os.path.join(config.jobs_root, "uv-cache"),
        "UV_PYTHON_INSTALL_DIR": os.path.join(config.jobs_root, "uv-python"),
        "HACF_MEM_RESERVE_MB": str(config.min_free_mb),
        "HACF_RUNNER_OS": runner_os(),
        "HACF_PRESHIP_SCAN": meta["scan"],
        "HACF_JOB": meta["job"],
        "LANG": "C.UTF-8",
    }


class Watch:
    """What stops a job: the block window, the memory floor and max_job_s."""

    def __init__(self, config: Config, max_job_s: float) -> None:
        """Start the clocks; the block file is read again at once."""
        now = time.monotonic()
        self.config = config
        self.deadline = now + max_job_s
        self.next_block = now
        self.next_mem = now + MEM_EVERY_S * config.timing_scale
        self.low = 0
        self.peak_mb = 0

    def barred(self) -> str | None:
        """The reason no process may start now, if any."""
        blocked, _ = block_state(self.config)
        if blocked == "window":
            return "blocked: oin window"
        if blocked == "unreadable":
            return "blocked: block file unreadable"
        if time.monotonic() >= self.deadline:
            return "max_job_s"
        return None

    def check(self, pgid: int, record: bool) -> str | None:
        """The reason to stop now, if any; with `record`, a memory sample also takes the peak."""
        now, config = time.monotonic(), self.config
        if now >= self.next_block:
            self.next_block = now + BLOCK_EVERY_S * config.timing_scale
            reason = self.barred()
            if reason:
                return reason
        if now >= self.next_mem:
            self.next_mem = now + MEM_EVERY_S * config.timing_scale
            self.low = self.low + 1 if mem_available_mb(config) < config.min_free_mb else 0
            if record:
                self.peak_mb = max(self.peak_mb, group_rss_mb(pgid))
            if self.low >= 2:
                return "memory floor"
        if now >= self.deadline:
            return "max_job_s"
        return None


def group_alive(pgid: int) -> bool:
    """Whether the process group still has a member."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # macOS: only zombies left
        return True
    return True


def signal_group(pgid: int, number: int) -> None:
    """Signal the job's process group, if it is still there."""
    if pgid > 1 and pgid != os.getpgrp():
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, number)


def entry_pids() -> set[int] | None:
    """The pids of the runner entries running now and of their parents; None when `ps` fails.

    An entry is a process whose command line ends with the installed entry's path, or this
    file's: a probe, or an entry not yet holding a slot, shows nothing else (P198). Its parent
    carries its connection.
    """
    installed = os.path.join(os.path.dirname(DEFAULT_CONFIG), "entry")
    paths = {installed, os.path.abspath(__file__)}
    try:
        done = subprocess.run(
            ["ps", "-A", "-ww", "-o", "pid=,ppid=,args="],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            env={"PATH": SYSTEM_PATH, "LANG": "C"},
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    found: set[int] = set()
    for line in done.stdout.splitlines():
        words = line.split(None, 2)
        if len(words) != 3 or not (words[0].isdigit() and words[1].isdigit()):
            continue
        command = words[2].rstrip()
        if any(command == p or command.endswith(f" {p}") for p in paths):
            found.update((int(words[0]), int(words[1])))
    return found


def kill_other_processes(path: str) -> None:
    """SIGKILL every process of this user but the entries and their parents; never for root."""
    uid = os.getuid()
    pgrep = shutil.which("pgrep", path=path)
    if uid == 0 or pgrep is None:
        return
    done = subprocess.run(
        [pgrep, "-U", str(uid)], capture_output=True, text=True, timeout=30, check=False
    )
    others = entry_pids()
    if others is None:  # which are entries is unknown: none is killed
        return
    spared = {os.getpid(), os.getppid()} | others
    for word in done.stdout.split():
        if word.isdigit() and int(word) > 1 and int(word) not in spared:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(int(word), signal.SIGKILL)


def sweep_if_alone(config: Config, own: int) -> None:
    """After a stop, kill what escaped the job's group, if this job is the only one running.

    Only under the installed config: that runs as the runner's own user, which has no other
    process to keep. Under `--config` the user is a person's, and nothing is swept.
    """
    if not config.installed:
        return
    held = []
    try:
        for number in range(1, config.slots + 1):
            if number == own:
                continue
            fd = try_slot(config.jobs_root, number)
            if fd is None:
                return
            held.append(fd)
        kill_other_processes(config.path)
    finally:
        for fd in held:
            release(fd)


class Ended(NamedTuple):
    """How a supervised process ended."""

    code: int  # its exit code, or 128 + signal
    reason: str | None  # why it was stopped
    tail: bytes  # the end of its output, when not relayed


def supervise(
    wire: Wire, watch: Watch, argv: list[str], cwd: str, env: dict[str, str], relay: bool
) -> Ended:
    """Run `argv` in its own process group under the watchers; nothing of it is left running.

    With `relay`, stdout and stderr go out as `O` and `E` frames; without, their tail is kept.
    A command that cannot be started ends as a shell reports it: 127 not found, 126 not runnable.
    """
    barred = "caller gone" if wire.gone() else watch.barred()
    if barred:
        return Ended(0, barred, b"")
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if relay else subprocess.STDOUT,
            start_new_session=True,
        )
    except OSError as error:
        code = 127 if isinstance(error, FileNotFoundError) else 126
        message = os.fsencode(f"runner: {argv[0]}: {error.strerror}\n")
        if relay:
            wire.frame(b"E", message)
        return Ended(code, None, message)
    pgid = proc.pid
    streams = {proc.stdout.fileno(): b"O"}
    if relay:
        streams[proc.stderr.fileno()] = b"E"
    grace = STOP_GRACE_S * watch.config.timing_scale
    tail = bytearray()
    reason = termed = killed = ended = None
    after = 0  # bytes read since the group ended
    read_at = time.monotonic()
    try:
        while True:
            code, now = proc.poll(), time.monotonic()
            if reason is None:
                if wire.eof or wire.dead or _SIGNALLED:
                    reason = "caller gone" if code is None else None
                elif code is None:
                    reason = watch.check(pgid, relay)
            alive = code is None or group_alive(pgid)
            # The stop: of a stopped job, or of what an ended one left running.
            if termed is None and alive and (reason is not None or code is not None):
                signal_group(pgid, signal.SIGTERM)
                termed = now
            elif termed is not None and killed is None and alive and now - termed >= grace:
                signal_group(pgid, signal.SIGKILL)
                killed = now
            if not alive:
                ended = ended or now
                if wire.outbox and now - wire.wrote > STALL_S:
                    wire.dead, reason = True, reason or "caller gone"
                    break
                silent = now - max(read_at, ended) > DRAIN_S
                if not streams or silent or after > DRAIN_MAX:
                    break
            elif killed is not None and code is not None and now - killed >= grace:
                break  # what is left cannot be killed
            reading = list(streams) if len(wire.outbox) < OUTBOX_HIGH else []
            if not reading:
                read_at = now
            listen = [] if wire.eof else [0]
            writing = [1] if wire.outbox and not wire.dead else []
            ready, writable, _ = select.select(reading + listen, writing, [], 0.05)
            if writable:
                wire.pump()
            for fd in ready:
                if fd == 0:
                    wire.read_some()  # nothing more is expected: only its end matters
                    continue
                chunk = os.read(fd, 1 << 16)
                read_at = time.monotonic()
                after += len(chunk) if ended else 0
                if not chunk:
                    del streams[fd]
                elif relay:
                    wire.frame(streams[fd], chunk)
                else:
                    tail += chunk
                    del tail[:-SYNC_TAIL]
    finally:
        if proc.poll() is None or group_alive(pgid):
            signal_group(pgid, signal.SIGKILL)
        proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=grace)
    code = proc.returncode if proc.returncode is not None else -signal.SIGKILL
    return Ended(code if code >= 0 else 128 - code, reason, bytes(tail))


def pack_results(results: str, path: str) -> None:
    """Pack the dirs and regular files of `results` into the tar at `path`; the rest is skipped."""

    def stop(error: OSError) -> None:
        raise error

    with tarfile.open(path, "w", format=tarfile.PAX_FORMAT) as tar:
        if os.path.islink(results) or not os.path.isdir(results):
            return
        for top, dirs, files in os.walk(results, onerror=stop):
            dirs.sort()
            for name in sorted(dirs + files):
                full = os.path.join(top, name)
                found = os.lstat(full)
                info = tarfile.TarInfo(os.path.relpath(full, results))
                info.mtime = int(found.st_mtime)
                if stat.S_ISDIR(found.st_mode):
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    tar.addfile(info)
                elif stat.S_ISREG(found.st_mode):
                    fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    with os.fdopen(fd, "rb") as handle:
                        info.size, info.mode = os.fstat(fd).st_size, 0o644
                        tar.addfile(info, handle)


def send_results(wire: Wire, work: str) -> tuple[int, str]:
    """Send the results tar as `R` frames; its length and sha256."""
    path = os.path.join(work, "results.tar")
    try:
        pack_results(os.path.join(work, "results"), path)
        digest, length = hashlib.sha256(), 0
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(FRAME_MAX), b""):
                digest.update(chunk)
                length += len(chunk)
                wire.frame(b"R", chunk)
                wire.flush(OUTBOX_HIGH)
    except (OSError, tarfile.TarError, ValueError):
        raise Refusal("results") from None
    return length, digest.hexdigest()


def run_in(config: Config, wire: Wire, meta: dict, length: int, work: str) -> dict:
    """Steps 6 to 9 of a run, and its results: the final frame's content.

    Raises:
        Refusal: Any infrastructure refusal or stop.
    """
    names = ("repo", "home", "tmp", "xdg-state", "xdg-config", "xdg-cache", "results", "lock")
    for name in (*names, "host-state"):
        os.mkdir(os.path.join(work, name), 0o700)
    repo, payload = os.path.join(work, "repo"), os.path.join(work, "payload.tar")
    with open(payload, "wb") as handle:
        for chunk in wire.chunks(length):
            handle.write(chunk)
    wire.inbox.clear()
    unpack(payload, repo, os.path.join(work, "history.bundle"), meta["history_sha"])
    os.unlink(payload)
    make_repo(config, work)
    env = job_env(config, work, meta)
    watch = Watch(config, meta["max_job_s"])
    if os.path.exists(os.path.join(repo, "uv.lock")):
        sync = supervise(wire, watch, [config.uv, "sync", "--locked"], repo, env, relay=False)
        if sync.reason:
            raise Refusal(sync.reason)
        if sync.code:
            if LOCK_MISMATCH.search(sync.tail):
                raise Refusal("uv.lock out of date", code=1)
            raise Refusal("uv sync")
    cwd = os.path.realpath(os.path.join(repo, meta["cwd_rel"]))
    if not inside(os.path.realpath(repo), cwd) or not os.path.isdir(cwd):
        raise Refusal("bad request")
    job = supervise(wire, watch, meta["argv"], cwd, env, relay=True)
    if job.reason:
        keep_stopped_peak(config, meta["job"], watch.peak_mb)
        raise Refusal(job.reason)
    if watch.peak_mb:  # a job too short to be sampled keeps its earlier figure
        write_peak(config, meta["job"], watch.peak_mb)
    results_len, results_sha = send_results(wire, work)
    return {
        "code": job.code,
        "results_len": results_len,
        "results_sha256": results_sha,
        "peak_mb": watch.peak_mb,
        "entry_version": ENTRY_VERSION,
        "proto": PROTO,
    }


def run(config: Config, wire: Wire, meta: dict, length: int) -> tuple[dict, int]:
    """One `run` request: `(the final frame's content, the payload bytes left unread)`."""
    slot = work = number = None
    unread = length
    try:
        sweep_stale(config.jobs_root)
        for number in range(1, config.slots + 1):
            slot = try_slot(config.jobs_root, number)
            if slot is not None:
                break
        else:
            raise Refusal("runner full")
        admit(config, meta)
        work = make_workdir(config)
        unread = 0
        try:
            answer = run_in(config, wire, meta, length, work)
        except Refusal as refusal:
            answer = {"code": refusal.code, "reason": refusal.reason}
            if refusal.reason in STOP_REASONS or refusal.reason.startswith("blocked: "):
                sweep_if_alone(config, number)
    except Refusal as refusal:
        answer = {"code": refusal.code, "reason": refusal.reason}
    finally:
        if work is not None:
            remove_workdir(config.jobs_root, work)
        release(slot)
    return answer, unread


# The refusals of a stopped job, besides `blocked: ...`.
STOP_REASONS = ("caller gone", "memory floor", "max_job_s")


def serve(argv: list[str], wire: Wire) -> None:
    """Answer one request on `wire`."""
    length = 0
    try:
        if argv and (len(argv) != 2 or argv[0] != "--config"):
            raise Refusal("bad request")
        meta = read_meta(wire)
        if meta["op"] == "run":
            digits = wire.line()
            if not re.fullmatch(rb"\d{1,10}", digits) or int(digits) > PAYLOAD_MAX:
                raise Refusal("bad request")
            length = int(digits)
        config = load_config(argv[1] if argv else DEFAULT_CONFIG)
        if meta["op"] == "probe":
            answer = probe(config)
        else:
            answer, length = run(config, wire, meta, length)
    except Refusal as refusal:
        answer = {"code": refusal.code, "reason": refusal.reason}
        if refusal.reason == "protocol":
            answer.update(proto=PROTO, entry_version=ENTRY_VERSION)
    except Exception as error:  # an unforeseen failure is infrastructure, never a verdict
        answer = {"code": EXIT_BUSY, "reason": f"runner error: {type(error).__name__}"}
        length = 0
    wire.final(answer)
    wire.discard(length)


def main(argv: list[str] | None = None) -> int:
    """Serve one request; the caller reads the outcome from the `X` frame."""
    os.umask(0o022)
    for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda received, _frame: _SIGNALLED.append(received))
    serve(sys.argv[1:] if argv is None else argv, Wire())
    return 0


if __name__ == "__main__":
    sys.exit(main())
