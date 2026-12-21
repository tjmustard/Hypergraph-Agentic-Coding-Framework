"""Tests of the two lanes and atomic admission (OPR.99.0.22.4).

Lane locks and an admission mutex beside the legacy lock, the headroom rule for a second job, and
`heavy_lanes` (absent or 1 decides as before). Every test runs on conftest.py's isolated host: temp
state and lock, a fake `nvidia-smi`, a fake `rig`, a fake meminfo and the P129 guard. Only these
tests' own temp host.yml ever sets `heavy_lanes: 2`. The reference schedulers are read from git by
commit and checked by sha256.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import types
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
here = must_fix.here
finish, wait_for = scheduler.finish, scheduler.wait_for
new_waiter, put_ticket = must_fix.new_waiter, must_fix.put_ticket

TWO = "heavy_lanes: 2\n"
# The v0.6.9 release as exported (the `v0.6.9` tag's commit): public, with the same `hacf-host.py`
# bytes as its private source `e294e5d`.
V069 = (
    "80c0c7aa0cf2a392b4c4598d965022e8b0a170a4",
    "9cc2b11cdc5c11bcb78637819af68b7ce91cbdb15aee03bba47d130b4b16df92",
)
# What S2's base (`5729cac`, a private commit) decided on this input, recorded on 2026-12-05 by
# OPR.0.6.10.2; a commit's decision cannot change, so it is pinned, not recomputed.
UNFIT_EXPECTED = {"past an old unfit head": ("admitted", "")}


def beside(sched, name: str) -> Path:
    """A file beside the temp legacy lock."""
    return sched.lock.parent / name


def lane_lock(sched, lane: str) -> Path:
    """`heavy-job.<lane>.lock`."""
    return beside(sched, f"heavy-job.{lane}.lock")


def record_file(sched, lane: str) -> Path:
    """The holder record of a lane: the CPU lane writes the legacy one."""
    return beside(sched, "heavy-job.json" if lane == "cpu" else f"heavy-job.{lane}.json")


def read_json(path: Path) -> dict:
    """A JSON file's object."""
    return json.loads(path.read_text())


def locked(path: Path, mode: int = fcntl.LOCK_EX) -> bool:
    """Whether `mode` cannot be taken on `path` now; False when there is no such file."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def take(tool, sched, waiter, mem) -> tuple[object, str]:
    """One `_take`; `mem` is a figure or a reader."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    read = mem if callable(mem) else lambda: mem
    return tool._take(waiter, sched.lock, read, lambda: 0.0, "lock ")


def log_lines(sched, event: str) -> list[str]:
    """The log's lines of one event."""
    log = sched.lock.with_suffix(".log")
    lines = log.read_text().splitlines() if log.exists() else []
    return [line for line in lines if line.split()[1] == event]


@contextlib.contextmanager
def held_lane(sched, lane: str, record: dict | None) -> Iterator[None]:
    """Another job holds `lane`: its lane lock EX, the legacy lock SH and `record`, if given."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    fds = []
    try:
        for path, mode in ((lane_lock(sched, lane), fcntl.LOCK_EX), (sched.lock, fcntl.LOCK_SH)):
            fds.append(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
            fcntl.flock(fds[-1], mode | fcntl.LOCK_NB)
        if record is not None:
            record_file(sched, lane).write_text(json.dumps(record))
        yield
    finally:
        for fd in fds:
            os.close(fd)
        record_file(sched, lane).unlink(missing_ok=True)


def holder_record(ram: int = 0, *, lane: str = "cpu", pid: int | None = None, **extra) -> dict:
    """A lane holder's record, by default of a live process (this one)."""
    return {
        "schema": "hacf.heavy-job/v1", "pid": pid or os.getpid(), "token": "h" * 32, "job": "H",
        "cwd": "/", "started_at": "2026-12-04T00:00:00Z", "ticket": "H.json", "proto": 2,
        "lane": lane, "needs": {"ram_mb": ram, "gpu": lane == "gpu"}, **extra,
    }  # fmt: skip


def dead_pid() -> int:
    """The pid of a process that has exited and been reaped."""
    child = subprocess.Popen(["true"])
    child.wait()
    return child.pid


# -------------------------------------------------------------------------------- MR 1: config


def test_the_lane_keys_default_to_off(tool, host) -> None:
    """Absent: one lane, 2,048 MB headroom, 6,144 MB undeclared and no swap limit."""
    config, problems = tool.load_config(host.config)
    assert problems == []
    assert config["heavy_lanes"] == 1
    assert config["concurrent_headroom_mb"] == 2048
    assert config["undeclared_ram_mb"] == 6144
    assert config["swapin_max_kbps"] is None


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("heavy_lanes: 0", "heavy_lanes: expected an integer from 1 to 2"),
        ("heavy_lanes: 3", "heavy_lanes: expected an integer from 1 to 2"),
        ("heavy_lanes: true", "heavy_lanes: expected an integer from 1 to 2"),
        ("concurrent_headroom_mb: -1", "concurrent_headroom_mb: expected an integer of 0 or more"),
        ("undeclared_ram_mb: lots", "undeclared_ram_mb: expected an integer of 0 or more"),
        ("swapin_max_kbps: 0", "swapin_max_kbps: expected a positive integer"),
        ("swapin_max_kbps:", "swapin_max_kbps: expected a positive integer"),
    ],
)
def test_a_bad_lane_key_is_a_problem_and_keeps_the_default(tool, host, text, line) -> None:
    """An unknown value is reported; the lanes stay off."""
    host.write_config(text + "\n")
    config, problems = tool.load_config(host.config)
    assert problems == [f"host.yml: {line}"]
    assert config["heavy_lanes"] == 1


def test_good_lane_keys_are_taken(tool, host) -> None:
    """0 is a valid headroom and undeclared figure."""
    host.write_config(
        "heavy_lanes: 2\nconcurrent_headroom_mb: 0\nundeclared_ram_mb: 0\nswapin_max_kbps: 5\n"
    )
    config, problems = tool.load_config(host.config)
    assert problems == []
    keys = ("heavy_lanes", "concurrent_headroom_mb", "undeclared_ram_mb", "swapin_max_kbps")
    assert [config[k] for k in keys] == [2, 0, 0, 5]


# ------------------------------------------------------------------------- MR 3: the F1 barrier


def test_f1_no_second_admitter_evaluates_inside_the_window(here, sched) -> None:
    """F1: A is on the CPU lane inside the mutex while B, for the GPU lane, polls.

    Both declare 4,096 MB on 9,000 available: each passes the lone rule (6,144) and the pair fails
    the concurrent rule (9000 - 4096 - 4096 = 808 < 2048). This test fails on the draft's design,
    which has no mutex: B, reading no holder record yet, is admitted under the lone floor.
    """
    sched.host.write_config(TWO)
    admit = beside(sched, "heavy-job.admit.lock")
    inside, go = threading.Event(), threading.Event()
    result: list = []
    reads: list[int] = []

    def a_mem() -> int:
        reads.append(1)
        if len(reads) == 2:  # the reading the take is decided on
            inside.set()
            go.wait(20)
        return 9000

    a = new_waiter(here, "A", ram=4096)
    thread = threading.Thread(target=lambda: result.append(take(here, sched, a, a_mem)))
    thread.start()
    leases = []
    try:
        assert inside.wait(10), f"A never reached its second memory reading: {result}"
        b = new_waiter(here, "B", ram=4096, gpu=True, minutes=1)  # B is the head: only the mutex
        lease, reason = take(here, sched, b, 9000)
        leases.append(lease)
        print("B while A is inside:", reason)
        assert (lease, reason) == (None, "admitting, retry")
        assert locked(admit)  # A holds the mutex at its barrier
        go.set()
        thread.join(20)
        leases.append(result[0][0])
        assert result[0][0] is not None, result
        lease, reason = take(here, sched, b, 9000)
        leases.append(lease)
        print("B after A's record landed:", reason)
        assert lease is None
        assert reason == (
            "MemAvailable 9000 MB - need 4096 MB - committed 4096 MB < headroom 2048 MB"
        )
    finally:
        go.set()
        thread.join(20)
        for lease in leases + [r[0] for r in result]:
            if lease is not None:
                lease.release()


# ------------------------------------------------------------------- MR 3: the concurrent rule


@pytest.mark.parametrize(("mem", "admitted"), [(4096 + 3000 + 2048, True), (9143, False)])
def test_the_concurrent_rule_at_the_boundary(
    here, sched, monkeypatch, mem: int, admitted: bool
) -> None:
    """Exactly 2,048 MB left admits; 2,047 refuses. The acquire line names the other ticket."""
    monkeypatch.setenv("HACF_HOST_MIN_MB", "1")  # the headroom alone: the floor has its own test
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(4096)):
        mine = new_waiter(here, "B", ram=3000, gpu=True)
        lease, reason = take(here, sched, mine, mem)
        if not admitted:
            assert lease is None
            assert "< headroom 2048 MB" in reason and "committed 4096 MB" in reason
            assert sched.tickets()["B"]["blocked"] == {"kind": "ram", "reason": reason}
            assert not locked(lane_lock(sched, "gpu"))
            assert not locked(beside(sched, "heavy-job.admit.lock"))
            return
        assert lease is not None, reason
        try:
            (line,) = log_lines(sched, "acquire")
            print("second-lane acquire line:", line)
            kit = here.HACF_HOST_VERSION
            assert line.endswith(f" concurrent=H.json need={3000 + 4096} available={mem} kit={kit}")
            record = read_json(record_file(sched, "gpu"))
            assert (record["lane"], record["proto"], record["job"]) == ("gpu", 3, "B")
            assert read_json(record_file(sched, "cpu"))["job"] == "H"  # not overwritten
        finally:
            lease.release()
        assert not record_file(sched, "gpu").exists()


def test_a_concurrent_job_is_held_to_the_lone_floor(here, sched) -> None:
    """R361, V64: the 6,144 MB floor holds after the others' RAM; 5,000 MB refuses a 1,000 MB job.

    It once admitted here on the headroom rule alone (OPR.99.0.22.4); that left the host below the
    floor a lone job needs.
    """
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(500)):
        lease, reason = take(here, sched, new_waiter(here, "B", ram=1000, gpu=True), 5000)
        assert lease is None
        assert reason == "MemAvailable 5000 MB - committed 500 MB < 6144 MB"


def test_a_cpu_job_reads_the_gpu_lanes_record(here, sched, monkeypatch) -> None:
    """The other way round: the CPU newcomer counts the GPU holder from heavy-job.gpu.json."""
    monkeypatch.setenv("HACF_HOST_MIN_MB", "1")  # the headroom alone: the floor has its own test
    sched.host.write_config(TWO)
    with held_lane(sched, "gpu", holder_record(4096, lane="gpu")):
        mine = new_waiter(here, "B", ram=1000, minutes=1)
        lease, reason = take(here, sched, mine, 1000 + 4096 + 2047)
        assert lease is None and "committed 4096 MB" in reason, reason
        lease, reason = take(here, sched, mine, 1000 + 4096 + 2048)
        assert lease is not None, reason
        try:
            assert read_json(record_file(sched, "cpu"))["lane"] == "cpu"
        finally:
            lease.release()


def test_the_rule_is_judged_again_under_the_mutex(here, sched) -> None:
    """Memory that falls between the first reading and the mutex refuses, holding nothing."""
    sched.host.write_config(TWO)
    figures = iter([20000, 7000])
    with held_lane(sched, "cpu", holder_record(4096)):
        mine = new_waiter(here, "B", ram=3000, gpu=True)
        lease, reason = take(here, sched, mine, lambda: next(figures))
        assert lease is None and "MemAvailable 7000 MB - need 3000 MB" in reason, reason
        for name in ("heavy-job.gpu.lock", "heavy-job.admit.lock"):
            assert not locked(beside(sched, name))
        assert not record_file(sched, "gpu").exists()


def test_a_busy_lane_of_its_own_is_waited_for(here, sched) -> None:
    """One holder per lane: a second CPU job waits, and a CPU job never takes the GPU lane."""
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(0, minutes=0)):
        lease, reason = take(here, sched, new_waiter(here, "B"), 64000)
        assert lease is None and reason.startswith("lock held by H (pid "), reason
        assert not locked(lane_lock(sched, "gpu"))
        assert not locked(beside(sched, "heavy-job.admit.lock"))


def test_unknown_memory_never_admits_a_second_job(here, sched) -> None:
    """With no MemAvailable figure the headroom cannot be shown."""
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(100)):
        lease, reason = take(here, sched, new_waiter(here, "B", ram=100, gpu=True), lambda: None)
        assert lease is None and reason.startswith("MemAvailable unknown"), reason


# ----------------------------------------------------------------- MR 4, MR 5: what is committed


def committed_by(here, sched, record: dict | None, *, ram: int = 1000) -> int:
    """The `committed` the concurrent rule counts for a CPU holder with `record`."""
    with held_lane(sched, "cpu", record):
        mine = new_waiter(here, "B", ram=ram, gpu=True)
        lease, reason = take(here, sched, mine, 0)
        assert lease is None
        return int(reason.split(" committed ")[1].split()[0])


@pytest.mark.parametrize(
    ("record", "rss", "committed"),
    [
        pytest.param(holder_record(4096), 3000, 4096, id="no-pgid"),
        pytest.param({**holder_record(4096), "proto": 1}, 3000, 4096, id="v1-shaped"),
        pytest.param(holder_record(4096, pgid=111), 3000, 1096, id="measured"),
        pytest.param(holder_record(4096, pgid=111), 5000, 0, id="over-declared"),
        pytest.param(holder_record(4096, pgid=111), None, 4096, id="empty-group"),
        pytest.param(holder_record(100, pgid=111, peak_mb=90), 50, 58, id="peak-x1.2"),
        pytest.param(holder_record(100, pgid=111, peak_mb=101), 0, 122, id="rounds-up"),
        pytest.param(holder_record(0), 3000, 6144, id="undeclared"),
        pytest.param(holder_record(0, pgid=111, peak_mb=100), 100, 6044, id="undeclared-measured"),
        pytest.param(None, 3000, 6144, id="no-record"),
    ],
)
def test_committed(here, sched, monkeypatch, record, rss, committed) -> None:
    """The other holder's unused declared RAM; the whole amount when it cannot be measured."""
    sched.host.write_config(TWO)
    monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: rss)
    assert committed_by(here, sched, record) == committed


def test_a_dead_pid_with_the_lock_held_counts_the_full_amount(here, sched, monkeypatch) -> None:
    """F9: the lock says busy though the record's process is gone."""
    sched.host.write_config(TWO)
    monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: 3000)
    record = holder_record(4096, pid=dead_pid(), pgid=111, peak_mb=5000)
    assert committed_by(here, sched, record) == 4096


def test_a_stale_record_with_a_free_lane_lock_is_not_a_holder(here, sched) -> None:
    """The lane lock, not the record, says a lane is busy: the job is judged as a lone one."""
    sched.host.write_config(TWO)
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    lane_lock(sched, "cpu").touch()
    record_file(sched, "cpu").write_text(json.dumps(holder_record(60000)))
    lease, reason = take(here, sched, new_waiter(here, "B", gpu=True), 6144)
    assert lease is not None, reason
    lease.release()


def test_another_admitters_probe_does_not_make_a_free_lane_busy(here, sched) -> None:
    """A shared probe in flight (as `_co_holders` takes) leaves the lane free for this reader."""
    sched.host.write_config(TWO)
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lane_lock(sched, "cpu"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        assert here._co_holders(sched.lock, "gpu", here.load_config()[0]) == []
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert here._co_holders(sched.lock, "gpu", here.load_config()[0]) == [("-", 6144)]
    finally:
        os.close(fd)


def test_an_undeclared_second_job_counts_the_undeclared_figure(here, sched) -> None:
    """R281: ram_mb 0 is 6,144 MB beside another job, and today's floor alone."""
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(1000)):
        mine = new_waiter(here, "B", gpu=True)
        lease, reason = take(here, sched, mine, 6144 + 1000 + 2047)
        assert lease is None and "need 6144 MB" in reason, reason
        lease, reason = take(here, sched, mine, 6144 + 1000 + 2048)
        assert lease is not None, reason
        lease.release()
    lease, reason = take(here, sched, new_waiter(here, "C"), 6144)
    assert lease is not None, reason
    lease.release()


def test_over_budget_is_flagged_in_the_record_and_the_log(here, sched, monkeypatch) -> None:
    """R279: when the peak exceeds the declaration, not before (peak x 1.2 alone is no flag)."""
    sched.host.write_config(TWO)
    lease, reason = take(here, sched, new_waiter(here, "B", ram=100), 64000)
    assert lease is not None, reason
    try:
        monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: 90)
        here._sample_peak(lease, 111)
        assert "over_budget" not in read_json(record_file(sched, "cpu"))
        monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: 101)
        here._sample_peak(lease, 111)
        record = read_json(record_file(sched, "cpu"))
        assert (record["peak_mb"], record["over_budget"]) == (101, True)
    finally:
        lease.release()
    (line,) = log_lines(sched, "release")
    assert line.endswith(" peak_mb=101 over-budget"), line


def test_the_gpu_lanes_measurement_goes_to_its_own_record(here, sched, monkeypatch) -> None:
    """The GPU holder's peak is written to heavy-job.gpu.json, and no legacy record appears."""
    sched.host.write_config(TWO)
    lease, reason = take(here, sched, new_waiter(here, "B", gpu=True), 64000)
    assert lease is not None, reason
    try:
        monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: 70)
        here._sample_peak(lease, 111)
        assert read_json(record_file(sched, "gpu"))["peak_mb"] == 70
        assert not record_file(sched, "cpu").exists()
    finally:
        lease.release()
    assert not record_file(sched, "gpu").exists()


# ------------------------------------------------------------------------ MR 2: lanes and locks


@pytest.mark.parametrize(("first", "second"), [("", TWO), (TWO, "")], ids=["1-to-2", "2-to-1"])
@pytest.mark.parametrize("gpu", [False, True], ids=["cpu", "gpu"])
def test_flipping_the_switch_under_a_holder_is_safe(here, sched, first, second, gpu) -> None:
    """R275: an EX taker waits for every SH, and an SH taker waits for an EX holder."""
    sched.host.write_config(first)
    holder, reason = take(here, sched, new_waiter(here, "A", gpu=gpu, minutes=2), 64000)
    assert holder is not None, reason
    sched.host.write_config(second)
    for other_gpu in (False, True):
        mine = new_waiter(here, f"B{other_gpu}", gpu=other_gpu, minutes=3)
        lease, reason = take(here, sched, mine, 64000)
        assert lease is None and reason.startswith(("lock held", "the lock is held")), reason
        mine.remove()
        assert not locked(beside(sched, "heavy-job.admit.lock"))
    if not first:
        for lane in ("cpu", "gpu"):
            assert not locked(lane_lock(sched, lane))  # dropped when the legacy lock refused
    holder.release()
    lease, reason = take(here, sched, new_waiter(here, "C"), 64000)
    assert lease is not None, reason
    lease.release()


def test_lanes_2_holds_the_lane_ex_and_the_legacy_lock_shared(here, sched) -> None:
    """MR 2: and the release frees both."""
    sched.host.write_config(TWO)
    lease, reason = take(here, sched, new_waiter(here, "A", gpu=True), 64000)
    assert lease is not None, reason
    try:
        assert locked(lane_lock(sched, "gpu"))
        assert locked(sched.lock) and not locked(sched.lock, fcntl.LOCK_SH)
        assert not locked(beside(sched, "heavy-job.admit.lock"))
    finally:
        lease.release()
    assert not locked(sched.lock) and not locked(lane_lock(sched, "gpu"))


@pytest.mark.parametrize("flags", [(), ("--gpu",)], ids=["cpu", "gpu"])
def test_the_child_holds_the_lane_and_legacy_fds_and_not_the_mutex(sched, flags) -> None:
    """MR 2: what the command inherits."""
    sched.host.write_config(TWO)
    seen = sched.host.base / "fds.json"
    code = (
        "import json, os, pathlib\n"
        "found = []\n"
        "for fd in os.listdir('/proc/self/fd'):\n"
        "    try:\n"
        "        found.append(os.path.basename(os.readlink('/proc/self/fd/' + fd)))\n"
        "    except OSError:\n"
        "        pass\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(found))\n"
    )
    done = finish(sched.job("j", *flags, command=[PY, "-c", code]))
    assert done[0] == 0, done[2]
    held = {name for name in json.loads(seen.read_text()) if name.startswith("heavy-job")}
    lane = "gpu" if flags else "cpu"
    assert held == {"heavy-job.lock", f"heavy-job.{lane}.lock"}


def test_a_cpu_job_and_a_gpu_job_hold_together(sched) -> None:
    """The whole path: two real jobs, one per lane, and each nested job runs on its own token."""
    sched.host.write_config(TWO)
    sched.memory(32000)
    first, done = sched.blocker("first", "--ram-mb", "1000")
    inner = [PY, str(TOOL), "job", "run", "--job", "inner", "--wait-s", "0", "--", "true"]
    flags = ("--gpu", "--ram-mb", "1000", "--wait-s", "0")
    second = finish(sched.job("second", *flags, command=inner))
    assert second[0] == 0, second[2]
    assert first.poll() is None
    acquired = log_lines(sched, "acquire")
    assert [line.split()[3] for line in acquired] == ["job=first", "job=second"]  # no `inner`
    assert " concurrent=" in acquired[1] and " concurrent=" not in acquired[0]
    done.touch()
    assert finish(first)[0] == 0


@pytest.mark.parametrize("lane", ["cpu", "gpu"])
def test_a_token_of_either_record_is_valid(tool, sched, lane: str) -> None:
    """R285: with a live ancestor, as before; another token is not."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    record_file(sched, lane).write_text(json.dumps(holder_record(lane=lane)))
    env = {**os.environ, "HACF_HEAVY_LOCK_HELD": "h" * 32}
    env.pop("HACF_HEAVY_LOCK_HOLDER_PID", None)
    assert tool.token_valid(env)
    assert not tool.token_valid({**env, "HACF_HEAVY_LOCK_HELD": "x" * 32})
    record_file(sched, lane).write_text(json.dumps(holder_record(lane=lane, pid=dead_pid())))
    assert not tool.token_valid(env)


# ------------------------------------------------------------------------- one lane: as before


# The public export build of each private release source holds the same hacf-host.py bytes;
# the export gate's clone has only the export history (test_remote_older_clients probes alike).
EXPORT_TWIN = {
    "07fe11184bb7fb97bd2c795897fd9bc65afcf839": "28b0c2bb7569d3d56034eac1268f7b4dd72032aa",
    "69fed42dde69ca4f19fb55965a00578003a72e73": "f4b2ca0d22234fb8fda85f0e437804c1eca53226",
}


def reference_source(commit: str, sha: str | None) -> bytes:
    """A reference scheduler's bytes from git, checked by sha256."""
    here = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    if here.returncode != 0 and commit in EXPORT_TWIN:
        commit = EXPORT_TWIN[commit]
    source = subprocess.run(
        ["git", "show", f"{commit}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert sha is None or hashlib.sha256(source).hexdigest() == sha
    return source


def reference(sched, commit: str, sha: str | None) -> types.ModuleType:
    """A reference scheduler, compiled in-process from git."""
    source = reference_source(commit, sha)
    module = types.ModuleType(f"hacf_host_{commit[:7]}")
    module.__file__ = str(TOOL)
    exec(compile(source.decode(), f"{commit[:7]}/hacf-host.py", "exec"), module.__dict__)
    module.GPU_SAMPLE_GAP_S = 0
    return module


# name: (the tickets ahead or beside, this job, MemAvailable, who holds the legacy lock)
TABLE = {
    "alone, plenty": ([], {}, 16000, None),
    "alone, at the floor": ([], {}, 6144, None),
    "alone, under the floor": ([], {}, 6143, None),
    "alone, at ram + reserve": ([], {"ram": 6000}, 8048, None),
    "alone, under ram + reserve": ([], {"ram": 6000}, 8047, None),
    "alone, memory unknown": ([], {"ram": 6000}, None, None),
    "gpu, idle card": ([], {"gpu": True}, 16000, None),
    "held, plenty": ([], {}, 64000, "ex"),
    "held, a gpu job arrives": ([], {"gpu": True}, 64000, "ex"),
    "held, short": ([], {"ram": 9000}, 8000, "ex"),
    "behind an older fitting head": ([{"job": "H", "minutes": 2}], {}, 16000, None),
    "behind a reserved fitting head": ([{"job": "H", "minutes": 30}], {}, 16000, None),
    "a younger ticket does not hold": ([{"job": "L", "minutes": -1}], {}, 16000, None),
    "backfill past a young short head": (
        [{"job": "H", "ram": 14000, "minutes": 1, "blocked": {"kind": "ram"}}], {}, 12000, None),
    "behind a gpu job past a young short head": (
        [{"job": "H", "ram": 14000, "minutes": 2, "blocked": {"kind": "ram"}},
         {"job": "G", "gpu": True, "minutes": 1}], {}, 12000, None),
}  # fmt: skip
# S0 (OPR.99.0.22.1) changed v0.6.9 here: an unfit head is not reserved. Compared with the base's
# recorded decision.
UNFIT_TABLE = {
    "past an old unfit head": (
        [{"job": "H", "ram": 14000, "minutes": 30, "blocked": {"kind": "ram"}}], {}, 12000, None),
}  # fmt: skip


def decide(module, sched, monkeypatch, root: Path, case: tuple) -> tuple[str, str]:
    """One `_take` of `module` on a fresh state dir and lock: what it decided."""
    tickets, mine, mem, held = case
    lock = root / "heavy-job.lock"
    root.mkdir(parents=True)
    monkeypatch.setenv("HACF_HOST_STATE_DIR", str(root / "state"))
    monkeypatch.setenv("HACF_HEAVY_LOCK_PATH", str(lock))
    queue = root / "state" / "queue"
    queue.mkdir(parents=True)
    for ticket in tickets:
        (queue / f"{ticket['job']}.json").write_text(
            json.dumps({
                "schema": "hacf.host/v1", "job": ticket["job"], "rig": None, "pid": os.getpid(),
                "tier": 0, "token": "t" * 16,
                "needs": {"ram_mb": ticket.get("ram", 0), "gpu": ticket.get("gpu", False)},
                "enqueued_at": must_fix.stamp(ticket["minutes"]),
                "blocked": ticket.get("blocked"),
            })
        )  # fmt: skip
    fd = None
    if held:
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        waiter = new_waiter(module, "B", **mine)
        lease, reason = module._take(waiter, lock, lambda: mem, lambda: 0.0, "lock ")
        if lease is None:
            return "waits", reason
        record = json.loads(lock.with_suffix(".json").read_text())
        assert "lane" not in record
        assert locked(lock, fcntl.LOCK_SH)  # held EX
        beside_lock = sorted(p.name for p in root.glob("heavy-job.*lock"))
        assert beside_lock == ["heavy-job.lock"]  # no lane lock and no mutex
        lease.release()
        return "admitted", ""
    finally:
        if fd is not None:
            os.close(fd)


def test_the_lanes_1_table_decides_as_v069(here, sched, monkeypatch) -> None:
    """`heavy_lanes` absent and 1 decide as the v0.6.9 file does, on the same inputs.

    TABLE holds the inputs S0 did not change; UNFIT_TABLE holds S0's, compared with the base's
    recorded decision.
    """
    sched.host.write_config("heavy_lanes: 1\n")
    config, problems = here.load_config()
    assert problems == [] and config["heavy_lanes"] == 1
    assert UNFIT_EXPECTED.keys() == UNFIT_TABLE.keys()
    old = reference(sched, *V069)
    base_dir = sched.host.base / "table"
    seen = set()
    for number, (name, case) in enumerate({**TABLE, **UNFIT_TABLE}.items()):
        sched.host.write_config("")
        if name in UNFIT_TABLE:
            expected = UNFIT_EXPECTED[name]
        else:
            expected = decide(old, sched, monkeypatch, base_dir / f"{number}-ref", case)
        absent = decide(here, sched, monkeypatch, base_dir / f"{number}-absent", case)
        sched.host.write_config("heavy_lanes: 1\n")
        one = decide(here, sched, monkeypatch, base_dir / f"{number}-one", case)
        print(f"{name}: {expected}")
        assert absent == expected, name
        assert one == expected, name
        seen.add(expected[0])
    assert seen == {"admitted", "waits"}


# ----------------------------------------------------------------- the off switch: as v0.6.12

# The v0.6.12 release source, by commit and by the sha256 of its `hacf-host.py`.
V0612 = (
    "69fed42dde69ca4f19fb55965a00578003a72e73",
    "c9f6e912e94b5727a6813faef7730c3b3ba32d22535b95edc04c49a0ea3651f7",
)
# `cpu_lanes` is read only with two lanes. v0.6.12 does not know the key.
ONE_LANE_CONFIGS = ("", "heavy_lanes: 1\n", "heavy_lanes: 1\ncpu_lanes: 2\n")


def test_the_lanes_1_table_decides_as_v0612(here, sched, monkeypatch) -> None:
    """With `heavy_lanes` absent or 1 every table case decides as the v0.6.12 file does."""
    old = reference(sched, *V0612)
    base_dir = sched.host.base / "table-0612"
    seen = set()
    for number, (name, case) in enumerate({**TABLE, **UNFIT_TABLE}.items()):
        sched.host.write_config("")
        expected = decide(old, sched, monkeypatch, base_dir / f"{number}-ref", case)
        for which, config in enumerate(ONE_LANE_CONFIGS):
            sched.host.write_config(config)
            got = decide(here, sched, monkeypatch, base_dir / f"{number}-{which}", case)
            assert got == expected, (name, config)
        seen.add(expected[0])
    assert seen == {"admitted", "waits"}


# Keys whose values differ between any two runs: times, processes, tokens and live measurements.
VARYING = {
    "pid", "token", "ticket", "since", "started_at", "ticket_pids", "cooperating_pids",
    "enqueued_at", "pgid", "peak_mb", "holder_rss_mb", "holder_peak_mb",
    "non_cooperating", "foreign_heavy",  # scans of every process on the host
}  # fmt: skip


def masked(value: object) -> object:
    """`value` with every varying key's value replaced; the keys themselves stay."""
    if isinstance(value, dict):
        return {k: "*" if k in VARYING else masked(v) for k, v in value.items()}
    return [masked(v) for v in value] if isinstance(value, list) else value


PEAK_KEYS = {"peak_mb", "holder_peak_mb"}


def without_peak(value: object) -> object:
    """`value` with the peak-memory keys removed: the sampler may or may not have run (B32)."""
    if isinstance(value, dict):
        return {k: without_peak(v) for k, v in value.items() if k not in PEAK_KEYS}
    return [without_peak(v) for v in value] if isinstance(value, list) else value


def normal_log(log: str) -> str:
    """The log with times, pids and durations masked, and the ` peak_mb=` word dropped (B32).

    A release line carries ` peak_mb=` only when the memory sampler ran before the job ended, so
    its presence differs between two runs of the same job (P303). The rest of the line is kept.
    """
    log = re.sub(r"^\S+ ", "T ", log, flags=re.M)
    log = re.sub(r"\b(pid|waited|held|peak_mb)=\S+", r"\1=*", log)
    return re.sub(r" peak_mb=\*", "", log)


def one_lone_job(script: Path, sched, monkeypatch, root: Path) -> dict:
    """What one admitted lone job of `script` writes and shows, on its own state and lock."""
    root.mkdir(parents=True)
    lock = root / "heavy-job.lock"
    monkeypatch.setenv("HACF_HOST_STATE_DIR", str(root / "state"))
    monkeypatch.setenv("HACF_HEAVY_LOCK_PATH", str(lock))
    record, status = root / "record.json", root / "status.json"
    code = (
        "import pathlib, shutil, subprocess, sys\n"
        f"shutil.copy({str(lock.with_suffix('.json'))!r}, {str(record)!r})\n"
        f"out = subprocess.run([sys.executable, {str(script)!r}, 'job', 'status', '--json'],\n"
        "    capture_output=True, text=True, check=True).stdout\n"
        f"pathlib.Path({str(status)!r}).write_text(out)\n"
    )
    argv = [PY, str(script), "job", "run", "--job", "job-a", "--ram-mb", "1000", "--"]
    done, _, err = finish(sched.start([*argv, PY, "-c", code]))
    assert done == 0, err
    log = normal_log(lock.with_suffix(".log").read_text())
    checked = finish(sched.start([PY, str(script), "config", "check"]))
    return {
        "record": without_peak(masked(json.loads(record.read_text()))),
        "log": log,
        "status": without_peak(masked(json.loads(status.read_text()))),
        "check": checked,
    }


def test_the_lone_job_comparison_ignores_whether_peak_mb_is_present() -> None:
    """B32: two runs of one job compare equal whether or not the sampler wrote a peak."""
    with_peak = "2026-12-09T00:00:00Z release pid=41 held=3.1s peak_mb=812\n"
    without = "2026-12-09T00:00:01Z release pid=97 held=2.9s\n"
    assert normal_log(with_peak) == normal_log(without) == "T release pid=* held=*\n"

    def before(log: str) -> str:  # the masking this test file had before B32
        log = re.sub(r"^\S+ ", "T ", log, flags=re.M)
        return re.sub(r"\b(pid|waited|held|peak_mb)=\S+", r"\1=*", log)

    assert before(with_peak) != before(without)  # the flake: the old masking kept the word
    record = {"job": "job-a", "peak_mb": "*", "nested": [{"holder_peak_mb": 5, "ram_mb": 1000}]}
    assert without_peak(record) == without_peak({"job": "job-a", "nested": [{"ram_mb": 1000}]})


def test_the_lone_job_comparison_still_sees_every_other_difference() -> None:
    """B32: only the peak word is normalised; another field, word or value still differs."""
    base = "2026-12-09T00:00:00Z release pid=41 held=3.1s peak_mb=812\n"
    assert normal_log(base) != normal_log(base.replace("release", "acquire"))
    assert normal_log(base) != normal_log(base.replace(" held=3.1s", ""))
    assert without_peak({"ram_mb": 1000}) != without_peak({"ram_mb": 2000})


@pytest.mark.parametrize("config", ONE_LANE_CONFIGS, ids=["absent", "one", "cpu-lanes-ignored"])
def test_a_lone_job_reads_byte_for_byte_as_v0612(here, sched, monkeypatch, config) -> None:
    """The record, the log lines, `job status --json` and `config check` equal v0.6.12's.

    The expected values come from the v0.6.12 file run on the same inputs. It does not know
    `cpu_lanes`, so under that config it runs without the key and `config check` is not compared.
    """
    source = reference_source(*V0612)
    old = sched.host.base / "hacf-host-0612.py"
    old.write_bytes(source)
    sched.host.write_config(config.replace("cpu_lanes: 2\n", ""))
    expected = one_lone_job(old, sched, monkeypatch, sched.host.base / "lone-ref")
    sched.host.write_config(config)
    got = one_lone_job(TOOL, sched, monkeypatch, sched.host.base / "lone-new")
    if "cpu_lanes" in config:
        assert got["check"][0] == 0, got["check"]
        del got["check"], expected["check"]
    got_text, expected_text = (
        json.dumps(d, sort_keys=True).replace("lone-new", "lone-ref") for d in (got, expected)
    )
    assert got_text == expected_text


# --------------------------------------------------------------- the second CPU lane (`cpu2`)

BOTH = TWO + "cpu_lanes: 2\n"


# any version: kit= is checked for presence only, never compared
def log_acquire(sched, pid: int, kit: str = " kit=0.6.12") -> None:
    """A synthetic acquire line of `pid` in the temp log; `kit` "" is an older kit's."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    with sched.lock.with_suffix(".log").open("a") as log:
        log.write(
            f"2026-12-04T00:00:00Z acquire pid={pid} job=job-a waited=0.0s rig=- needs=0/0{kit}\n"
        )


@pytest.fixture
def leases() -> Iterator[list]:
    """Leases a test takes in-process, released at teardown."""
    taken: list = []
    yield taken
    for lease in reversed(taken):
        lease.release()


def admit(tool, sched, leases: list, job: str, mem: int = 64000, **needs):
    """A waiter of `tool` that must be admitted now; its lease."""
    lease, reason = take(tool, sched, new_waiter(tool, job, **needs), mem)
    assert lease is not None, reason
    leases.append(lease)
    return lease


def refused(tool, sched, job: str, mem: int = 64000, **needs) -> str:
    """A waiter of `tool` that must wait; why. Its ticket is removed again."""
    waiter = new_waiter(tool, job, **needs)
    lease, reason = take(tool, sched, waiter, mem)
    waiter.remove()
    assert lease is None
    return reason


def cpu2_alone(tool, sched, leases: list):
    """A live `cpu2` holder with the `cpu` lane free again."""
    sched.host.write_config(BOTH)
    first = admit(tool, sched, leases, "job-a", ram=500)
    second = admit(tool, sched, leases, "job-b", ram=700)
    assert (first.lane, second.lane) == ("cpu", "cpu2")
    first.release()
    return second


def child_env(lease) -> dict:
    """The environment of a job nested in `lease`."""
    env = {**os.environ, **lease.env()}
    env.pop("HACF_HEAVY_LOCK_HOLDER_PID", None)
    return env


@pytest.mark.parametrize(
    ("config", "wanted"),
    [("", 1), ("cpu_lanes: 2\n", 1), (TWO, 1), (BOTH, 2)],
    ids=["absent", "one-lane", "two-lanes", "on"],
)
def test_cpu_lanes_takes_effect_only_with_two_lanes(tool, host, config, wanted) -> None:
    """The key defaults to 1 and counts as 2 only beside `heavy_lanes: 2`."""
    host.write_config(config)
    loaded, problems = tool.load_config(host.config)
    assert problems == []
    assert tool._cpu_lanes(loaded) == wanted


@pytest.mark.parametrize("value", ["0", "3", "true"])
def test_a_bad_cpu_lanes_is_a_problem(tool, host, value) -> None:
    """1 or 2 only."""
    host.write_config(f"cpu_lanes: {value}\n")
    config, problems = tool.load_config(host.config)
    assert config["cpu_lanes"] == 1
    assert any("cpu_lanes" in line for line in problems)


def test_a_cpu_job_takes_cpu_then_cpu2(here, sched, leases) -> None:
    """The second CPU job holds `cpu2`, with its own record, and logs its co-holder."""
    sched.host.write_config(BOTH)
    first = admit(here, sched, leases, "job-a", ram=500)
    second = admit(here, sched, leases, "job-b", ram=700)
    assert (first.lane, second.lane) == ("cpu", "cpu2")
    assert read_json(record_file(sched, "cpu"))["job"] == "job-a"
    record = read_json(beside(sched, "heavy-job.cpu2.json"))
    assert (record["job"], record["lane"], record["proto"]) == ("job-b", "cpu2", 3)
    assert log_lines(sched, "acquire")[-1].endswith(
        f" concurrent={first.ticket.name} need=1200 available=64000 kit={here.HACF_HOST_VERSION}"
    )
    view = here.lane_view(here.load_config()[0], sched.lock, 64000)
    assert view["lanes"]["cpu2"]["job"] == "job-b"
    assert here.token_valid(child_env(second))
    second.release()
    assert not beside(sched, "heavy-job.cpu2.json").exists()
    assert not locked(lane_lock(sched, "cpu2")) and not locked(lane_lock(sched, "gpu"))


def test_with_one_cpu_lane_the_second_cpu_job_waits(here, sched, leases) -> None:
    """`cpu_lanes` 1: as with two lanes before."""
    sched.host.write_config(TWO)
    admit(here, sched, leases, "job-a")
    assert "held by job-a " in refused(here, sched, "job-b")
    assert not lane_lock(sched, "cpu2").exists()


def test_the_cpu_order_leaves_the_gpu_head_alone(here, sched, leases) -> None:
    """The two CPU lanes share one order; a GPU ticket is not behind a CPU one."""
    sched.host.write_config(BOTH)
    admit(here, sched, leases, "job-a")
    put_ticket(sched, "job-b", minutes=2, lane="cpu")
    assert "queued behind job-b " in refused(here, sched, "job-c")
    assert admit(here, sched, leases, "job-g", gpu=True).lane == "gpu"


def test_cpu2_leaves_the_gpu_lane_free(here, sched, leases) -> None:
    """Three holders: `cpu2` takes no GPU lock, and the GPU job is judged against both others."""
    sched.host.write_config(BOTH)
    first = admit(here, sched, leases, "job-a", ram=500)
    second = admit(here, sched, leases, "job-b", ram=700)
    assert not locked(lane_lock(sched, "gpu"))
    third = admit(here, sched, leases, "job-g", ram=100, gpu=True)
    assert third.lane == "gpu"
    both = f"{first.ticket.name},{second.ticket.name}"
    assert log_lines(sched, "acquire")[-1].count(f" concurrent={both} need=1300 ")


def test_cpu2_is_offered_while_the_gpu_lane_is_busy(here, sched, leases) -> None:
    """A GPU holder does not shut `cpu2`."""
    sched.host.write_config(BOTH)
    admit(here, sched, leases, "job-a")
    admit(here, sched, leases, "job-g", gpu=True)
    assert admit(here, sched, leases, "job-b").lane == "cpu2"


@pytest.mark.parametrize("switch", [TWO + "cpu_lanes: 1\n", "heavy_lanes: 1\ncpu_lanes: 2\n"])
def test_a_live_cpu2_holder_is_read_whatever_the_switch(here, sched, leases, switch) -> None:
    """After either off switch the holder is still read, and no new job takes `cpu2`."""
    second = cpu2_alone(here, sched, leases)
    sched.host.write_config(switch)
    assert here.token_valid(child_env(second))
    assert [r["job"] for r in here._holders(sched.lock)] == ["job-b"]
    assert here._holding(sched.lock)["job"] == "job-b"
    assert here.holder_line(sched.lock).startswith("held by job-b ")
    config = here.load_config()[0]
    assert here._co_holders(sched.lock, "gpu", config) == [(second.ticket.name, 700)]
    view = here.lane_view(config, sched.lock, 64000)
    assert view["lanes"]["cpu2"]["job"] == "job-b"
    assert view["lanes"]["gpu"] is None
    if switch.startswith("heavy_lanes: 1"):
        refused(here, sched, "job-c")  # the legacy EX waits for the shared holder
        second.release()
        assert admit(here, sched, leases, "job-c").lane is None
    else:
        beside_it = admit(here, sched, leases, "job-c")
        assert beside_it.lane == "cpu"
        assert "held by job-c " in refused(here, sched, "job-d")
        assert admit(here, sched, leases, "job-g", gpu=True).lane == "gpu"


def test_two_other_holders_are_summed(here, sched) -> None:
    """The headroom rule takes every other holder's committed RAM."""
    sched.host.write_config(BOTH)
    with held_lane(sched, "cpu", holder_record(500, ticket="a.json", proto=3)):
        with held_lane(sched, "gpu", holder_record(700, lane="gpu", ticket="g.json", proto=3)):
            config = here.load_config()[0]
            found = here._co_holders(sched.lock, "cpu2", config)
            assert found == [("a.json", 500), ("g.json", 700)]


def test_one_other_holder_gives_the_same_reason_as_before(here, sched) -> None:
    """The exact reason string for `cpu2` beside one holder."""
    sched.host.write_config(BOTH)
    log_acquire(sched, os.getpid())
    with held_lane(sched, "cpu", holder_record(500, proto=3)):
        assert refused(here, sched, "job-b", 3000, ram=1000) == (
            "MemAvailable 3000 MB - need 1000 MB - committed 500 MB < headroom 2048 MB"
        )


@pytest.mark.parametrize(
    ("record", "named"),
    [(holder_record(500), "H.json"), (None, "-")],
    ids=["proto-2", "no-record"],
)
def test_cpu2_refuses_beside_an_older_kit(here, sched, record, named) -> None:
    """A `cpu` holder below protocol 3, or with no record, has unknown RAM."""
    sched.host.write_config(BOTH)
    with held_lane(sched, "cpu", record):
        assert refused(here, sched, "job-b") == (
            f"holder {named} runs an older kit: its RAM is unknown"
        )
