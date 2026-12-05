"""Tests of the scheduler's measurement (OPR.99.0.22.3): nothing here changes an admission.

The record's `pgid`, each job's peak RSS, a v1 holder measured from outside and the shared swap-in
sample. Every test runs on conftest.py's isolated host: temp state and lock, a fake `nvidia-smi`,
a fake `rig`, a fake meminfo and the P129 guard. The v1 holder is the v0.6.8 file, read from git by
its commit and checked by its sha256, run under the same temp state.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from . import test_lanes as lanes
from . import test_mixed_versions as mixed
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
finish, wait_for = scheduler.finish, scheduler.wait_for

V1_COMMIT = "64bdb0fa9092d6696c32dea165b6ce105dab07ae"  # the v0.6.8 release
V1_SHA256 = "47bb3bf0b5cc0c042c5683b84b7fa902e7a43f44fe07d803d52b5f1764b196c0"
ALLOCATED_MB = 64
PEAK_KEYS = ["first_seen", "job", "last_seen", "peak_mb", "rig", "token_tail"]
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def peaks_file(sched) -> Path:
    """The v1 peaks file beside the temp lock."""
    return sched.lock.parent / "heavy-job.peaks.json"


def swap_file(sched) -> Path:
    """The swap sample beside the temp lock."""
    return sched.lock.parent / "heavy-job.swap.json"


def entries(sched) -> list[dict]:
    """The peaks file's entries, [] before it exists."""
    path = peaks_file(sched)
    return json.loads(path.read_text())["entries"] if path.exists() else []


def release_line(sched, job: str) -> str:
    """The one release line of `job` in the log."""
    log = sched.lock.with_suffix(".log").read_text().splitlines()
    (line,) = [ln for ln in log if ln.split()[1] == "release" and f" job={job} " in ln]
    return line


def peak_of(line: str) -> int:
    """The `peak_mb=` value of a log line."""
    return int(next(w for w in line.split() if w.startswith("peak_mb=")).removeprefix("peak_mb="))


def status_text(sched) -> list[str]:
    """`job status` as lines."""
    code, out, err = finish(sched.start([PY, str(TOOL), "job", "status"]))
    assert code == 0, err
    return out.splitlines()


def allocator(sched, report: Path, done: Path) -> list[str]:
    """A command that allocates ALLOCATED_MB, reports its own RSS around it and waits for `done`."""
    code = (
        "import json, os, pathlib, time\n"
        "def rss():\n"
        "    for line in open('/proc/self/status'):\n"
        "        if line.startswith('VmRSS:'):\n"
        "            return int(line.split()[1]) / 1024\n"
        "before = rss()\n"
        f"block = b'x' * ({ALLOCATED_MB} * 1024 * 1024)\n"
        f"report = pathlib.Path({str(report)!r})\n"
        "tmp = report.with_suffix('.tmp')\n"
        "tmp.write_text(json.dumps({'before': before, 'after': rss(), 'pgrp': os.getpgrp(),\n"
        "                           'pid': os.getpid()}))\n"
        "os.replace(tmp, report)\n"
        f"done = pathlib.Path({str(done)!r})\n"
        "end = time.monotonic() + 60\n"
        "while not done.exists() and time.monotonic() < end: time.sleep(0.02)\n"
    )
    return [PY, "-c", code]


@pytest.fixture
def work(sched) -> tuple[Path, Path]:
    """The allocator's report and release files."""
    return sched.host.base / "report.json", sched.host.base / "done"


# ------------------------------------------------------------------------- MR 1: pgid, proto


def test_the_record_gains_pgid_after_popen(sched, tool, work) -> None:
    """MR 1: no `pgid` before the command starts; then the command's own group, never ours."""
    report, done = work
    before: dict = {}
    after: dict = {}

    def take():
        lease = tool.acquire("j")
        before.update(sched.holder())
        return lease

    seen = sched.host.base / "record-after.json"
    code = (
        "import json, os, pathlib, time\n"
        f"record = pathlib.Path({str(sched.lock.with_suffix('.json'))!r})\n"
        "end = time.monotonic() + 20\n"
        "while 'pgid' not in json.loads(record.read_text()) and time.monotonic() < end:\n"
        "    time.sleep(0.02)\n"
        "data = json.loads(record.read_text())\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps([data, os.getpgrp(), os.getpid()]))\n"
    )
    assert tool.run_job([PY, "-c", code], take) == 0
    after, pgrp, pid = json.loads(seen.read_text())
    print("record before Popen:", {k: v for k, v in before.items() if k != "token"})
    print("record after Popen:", {k: v for k, v in after.items() if k != "token"})
    assert "pgid" not in before and before["proto"] == 2
    assert after["pgid"] == pgrp == pid and pgrp != os.getpgrp()
    assert after["token"] == before["token"] and after["pid"] == os.getpid()


# ---------------------------------------------------------------------------- MR 2: peak RSS


def test_the_peak_is_logged_and_recorded(sched, work) -> None:
    """MR 2: a child allocating 64 MB; the peak's rise over its baseline is within 20 %."""
    report, done = work
    job = sched.job("big", command=allocator(sched, report, done))
    wait_for(lambda: report.exists())
    own = json.loads(report.read_text())
    wait_for(lambda: sched.holder().get("peak_mb", 0) >= own["after"] * 0.9)
    done.touch()
    assert finish(job)[0] == 0
    line = release_line(sched, "big")
    print("release line:", line)
    assert abs((peak_of(line) - own["before"]) - ALLOCATED_MB) <= ALLOCATED_MB * 0.2, (line, own)


def test_the_peak_is_sampled_at_most_once_a_second(
    sched, tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MR 2: the 0.2 s wake samples the group at most once a second, and keeps the highest."""
    figures = iter([30, 50, 40])
    seen: list[int] = []

    def sample(pgid: int) -> int:
        seen.append(pgid)
        return next(figures, 10)

    monkeypatch.setattr(tool, "_group_rss_mb", sample, raising=False)
    assert tool.run_job(["sleep", "2.5"], lambda: tool.acquire("slow")) == 0
    assert 2 <= len(seen) <= 3, seen
    assert peak_of(release_line(sched, "slow")) == 50


def test_status_shows_the_holders_rss_and_peak(sched, work) -> None:
    """MR 5: from the `pgid`, in text and as optional JSON keys; absent with no holder."""
    report, done = work
    job = sched.job("big", command=allocator(sched, report, done))
    wait_for(lambda: report.exists())
    wait_for(lambda: sched.holder().get("peak_mb", 0) >= ALLOCATED_MB)
    data = sched.status()
    assert data["holder_rss_mb"] >= ALLOCATED_MB
    assert data["holder_peak_mb"] >= data["holder_rss_mb"]
    text = status_text(sched)
    assert any(ln.startswith("  rss ") and " MB, peak " in ln for ln in text), text
    assert "v1_peaks" not in data and not peaks_file(sched).exists()
    done.touch()
    assert finish(job)[0] == 0
    idle = sched.status()
    assert "holder_rss_mb" not in idle and "holder_peak_mb" not in idle


def test_a_v2_holder_without_pgid_is_not_measured_as_v1(sched, tool) -> None:
    """`proto: 2` marks the gap before `pgid` and an in-process holder; neither is a v1 holder."""
    child = None
    with tool.acquire("inproc"):
        try:
            child = subprocess.Popen(["sleep", "30"], start_new_session=True)
            data = tool.job_status()
        finally:
            if child is not None:
                child.kill()
                child.wait()
    assert not peaks_file(sched).exists()
    assert "holder_rss_mb" not in data


# --------------------------------------------------------------------- MR 3: a v1 holder


@pytest.fixture
def v1_tool(sched) -> Path:
    """The pinned v0.6.8 scheduler, from git."""
    source = subprocess.run(
        ["git", "show", f"{V1_COMMIT}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert hashlib.sha256(source).hexdigest() == V1_SHA256
    path = sched.host.base / "v1" / "hacf-host.py"
    path.parent.mkdir()
    path.write_bytes(source)
    return path


def v1_job(sched, v1_tool: Path, command: list[str]) -> subprocess.Popen:
    """`job run --job old` by the v0.6.8 file."""
    return sched.start([PY, str(v1_tool), "job", "run", "--job", "old", "--", *command])


@pytest.mark.parametrize("seen_by", ["status", "waiter"])
def test_a_v1_holder_is_measured_from_outside(sched, v1_tool, work, seen_by: str) -> None:
    """MR 3: `job status`, or a waiting v2 job, keeps its peak; its record is never written."""
    report, done = work
    old = v1_job(sched, v1_tool, allocator(sched, report, done))
    wait_for(lambda: report.exists())
    record = sched.lock.with_suffix(".json")
    wait_for(lambda: sched.holder().get("job") == "old")
    written = record.read_bytes()
    assert "pgid" not in sched.holder() and "proto" not in sched.holder()
    waiter = None
    if seen_by == "waiter":
        waiter = sched.job("new")
        wait_for(lambda: any(e["peak_mb"] >= ALLOCATED_MB for e in entries(sched)))
    else:
        data = sched.status()
        assert data["holder_rss_mb"] >= ALLOCATED_MB
        assert data["holder_peak_mb"] >= data["holder_rss_mb"]
        assert data["v1_peaks"] == entries(sched)
    (entry,) = entries(sched)
    print("peaks entry:", entry)
    assert sorted(entry) == PEAK_KEYS
    assert (entry["job"], entry["rig"]) == ("old", None)
    token = sched.holder()["token"]
    assert token.endswith(entry["token_tail"]) and len(entry["token_tail"]) < len(token)
    assert entry["peak_mb"] >= ALLOCATED_MB
    assert record.read_bytes() == written
    text = status_text(sched)
    at = text.index("v1 holder peaks:")
    assert text[at + 1].startswith("  old (no rig): peak "), text
    done.touch()
    assert finish(old)[0] == 0
    if waiter is not None:
        assert finish(waiter)[0] == 0
    assert entries(sched)[0]["peak_mb"] >= ALLOCATED_MB


def test_the_peaks_file_keeps_the_highest_and_at_most_fifty(sched, tool, v1_tool, work) -> None:
    """MR 3: one entry per holder token, its peak never lowered; the oldest are dropped."""
    report, done = work
    old_entries = [
        {"job": f"j{i}", "rig": None, "token_tail": f"{i:08d}", "peak_mb": i,
         "first_seen": "2026-12-01T00:00:00Z", "last_seen": "2026-12-01T00:00:00Z"}
        for i in range(50)
    ]  # fmt: skip
    peaks_file(sched).parent.mkdir(parents=True, exist_ok=True)
    peaks_file(sched).write_text(json.dumps({"entries": old_entries}))
    old = v1_job(sched, v1_tool, allocator(sched, report, done))
    wait_for(lambda: report.exists())
    sched.status()
    found = entries(sched)
    assert len(found) == 50
    assert [e["job"] for e in found[:2]] == ["j1", "j2"] and found[-1]["job"] == "old"
    assert len(sched.status()["v1_peaks"]) == 5
    found[-1]["peak_mb"] = 100000
    peaks_file(sched).write_text(json.dumps({"entries": found}))
    data = sched.status()
    assert entries(sched)[-1]["peak_mb"] == data["holder_peak_mb"] == 100000
    assert len(entries(sched)) == 50
    done.touch()
    assert finish(old)[0] == 0


# ------------------------------------------------------------------- MR 4: the swap sample


@pytest.fixture
def vmstat(sched, tool, monkeypatch: pytest.MonkeyPatch):
    """A fake vmstat and a fixed clock: `vmstat(pages)` writes the counter."""
    path = sched.host.base / "vmstat"
    monkeypatch.setenv("HACF_HOST_VMSTAT", str(path))
    monkeypatch.setattr(tool, "utcnow", lambda: NOW)

    def write(pages: int) -> None:
        path.write_text(f"nr_free_pages 1\npswpin {pages}\npswpout 9\n")

    return write


def put_sample(sched, pages: int, age_s: float, **extra: object) -> bytes:
    """A swap sample `age_s` old; the bytes written."""
    at = (NOW - timedelta(seconds=age_s)).timestamp()
    swap_file(sched).parent.mkdir(parents=True, exist_ok=True)
    swap_file(sched).write_text(json.dumps({"pswpin": pages, "at": at, **extra}))
    return swap_file(sched).read_bytes()


def test_the_swap_rate_is_pages_times_4_kib_over_the_window(sched, tool, vmstat) -> None:
    """MR 4: 2,560 pages in 60 s is 170.67 kB/s, in the file, in text and as `swapin_kbps`."""
    put_sample(sched, 1000, 60)
    vmstat(3560)
    data = tool.job_status()
    assert data["swapin_kbps"] == 170.67
    line = "swap-in: 170.67 kB/s (60 s)"
    print("swap line:", line)
    assert line in tool._job_status_lines(data)
    sample = json.loads(swap_file(sched).read_text())
    assert (sample["pswpin"], sample["at"]) == (3560, NOW.timestamp())


def test_a_young_sample_is_not_rewritten(sched, tool, vmstat) -> None:
    """MR 4: younger than 60 s: the file stays, and its rate is the one shown."""
    written = put_sample(sched, 1000, 59, kbps=12.5)
    vmstat(999999)
    assert tool.job_status()["swapin_kbps"] == 12.5
    assert swap_file(sched).read_bytes() == written


@pytest.mark.parametrize("case", ["first", "counter-reset", "corrupt"])
def test_an_unknown_swap_rate_is_not_shown(sched, tool, vmstat, case: str) -> None:
    """No earlier reading, a counter that went back, or an unreadable file: no figure."""
    if case == "counter-reset":
        put_sample(sched, 5000, 60, kbps=3.0)
    if case == "corrupt":
        swap_file(sched).parent.mkdir(parents=True, exist_ok=True)
        swap_file(sched).write_text("{not json")
    vmstat(100)
    data = tool.job_status()
    assert "swapin_kbps" not in data
    assert not any(ln.startswith("swap-in:") for ln in tool._job_status_lines(data))
    assert json.loads(swap_file(sched).read_text())["pswpin"] == 100


def test_a_polling_job_writes_the_sample(sched, tool, vmstat) -> None:
    """MR 4: any poller rewrites it."""
    vmstat(42)
    waiter = must_fix.new_waiter(tool, "W")
    with must_fix.lock_held(sched):
        must_fix.poll(tool, sched, waiter, 16000)
    assert json.loads(swap_file(sched).read_text())["pswpin"] == 42


# ----------------------------------------------------------------- measurement decides nothing


def test_unwritable_measurement_files_never_hold_a_job(sched) -> None:
    """A directory where each file goes: the job is admitted and runs as before."""
    for path in (swap_file(sched), peaks_file(sched)):
        path.mkdir(parents=True)
    code, _, err = finish(sched.job("ok", "--wait-s", "0"))
    assert code == 0, err
    assert sched.ran() == ["ok"]
    assert sched.status()["holder"] is None


def test_job_status_writes_no_measurement_under_a_newer_state(sched) -> None:
    """A newer HACF owns the host: nothing is written."""
    sched.put_state("status.json", {"schema": "hacf.host/v2"})
    sched.status()
    assert not swap_file(sched).exists() and not peaks_file(sched).exists()


# ----------------------------------------------- OPR.99.0.22.9: the job's whole process tree


@pytest.fixture
def v069_tool(sched, tmp_path: Path) -> Path:
    """The pinned v0.6.9 scheduler, from git: the older kit whose holders Metis's jobs are."""
    commit, sha = lanes.V069
    source = subprocess.run(
        ["git", "show", f"{commit}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert hashlib.sha256(source).hexdigest() == sha
    # An older file has no dev-copy refusal: only these seams keep it off the live lock.
    for name in mixed.SEAMS:
        assert Path(os.environ[name]).is_relative_to(tmp_path), name
    path = tmp_path / "hacf-host-v0.6.9.py"
    path.write_bytes(source)
    return path


def setsid(command: list[str]) -> list[str]:
    """`command` as Metis wraps it: `setsid` forks into a new session and waits for it."""
    return ["setsid", "-w", *command]


def group_alive(pgid: int) -> bool:
    """Whether process group `pgid` has a member."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    return True


def resident_mb(pid: int | str) -> int:
    """A live process's VmRSS in MB."""
    status = Path(f"/proc/{pid}/status").read_text()
    (line,) = [ln for ln in status.splitlines() if ln.startswith("VmRSS:")]
    return int(line.split()[1]) // 1024


def sleeper(report: Path, *, ignore_term: bool = False) -> str:
    """Source that closes its output, reports its pid and group, then sleeps (at most 60 s)."""
    return (
        "import json, os, pathlib, signal, time\n"
        + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignore_term else "")
        + "null = os.open(os.devnull, os.O_WRONLY)\n"
        "os.dup2(null, 1)\n"
        "os.dup2(null, 2)\n"
        f"report = pathlib.Path({str(report)!r})\n"
        "tmp = report.with_suffix('.tmp')\n"
        "tmp.write_text(json.dumps({'pid': os.getpid(), 'pgrp': os.getpgrp()}))\n"
        "os.replace(tmp, report)\n"
        "time.sleep(60)\n"
    )


def test_a_v1_holder_under_setsid_is_measured_in_full(sched, v069_tool, work) -> None:
    """MR 2: the work left the child's group and session; the peaks entry still holds it."""
    report, done = work
    old = v1_job(sched, v069_tool, setsid(allocator(sched, report, done)))
    try:
        wait_for(lambda: report.exists())
        own = json.loads(report.read_text())
        wait_for(lambda: sched.holder().get("job") == "old")
        data = sched.status()
        (entry,) = entries(sched)
        print("peaks entry:", entry, "allocator group:", own["pgrp"])
        assert entry["peak_mb"] >= 48
        assert data["holder_rss_mb"] >= 48
        assert own["pgrp"] == own["pid"]  # `setsid` really forked it into its own session
    finally:
        done.touch()
    assert finish(old)[0] == 0


def test_a_v1_holders_own_process_is_not_counted(sched, v069_tool) -> None:
    """MR 2: the record pid is the older scheduler; the figure is its `sleep` child's alone."""
    pid_file = sched.host.base / "sleep.pid"
    old = v1_job(sched, v069_tool, ["sh", "-c", f"echo $$ > '{pid_file}'; exec sleep 30"])

    def sleeping() -> bool:
        if not (pid_file.exists() and pid_file.read_text().strip()):
            return False
        comm = Path(f"/proc/{pid_file.read_text().strip()}/comm")
        return comm.read_text().strip() == "sleep"

    try:
        wait_for(sleeping)
        wait_for(lambda: sched.holder().get("job") == "old")
        sched.status()
        (entry,) = entries(sched)
        sleep_mb, scheduler_mb = resident_mb(pid_file.read_text().strip()), resident_mb(old.pid)
        print("peaks entry:", entry, "sleep MB:", sleep_mb, "scheduler MB:", scheduler_mb)
        assert entry["peak_mb"] <= sleep_mb + 1
        assert entry["peak_mb"] < scheduler_mb
    finally:
        old.send_signal(signal.SIGTERM)
    finish(old)


def test_a_v2_job_under_setsid_logs_its_peak_and_over_budget(sched, work) -> None:
    """MR 3: `peak_mb=` and `over-budget` for work outside the child's group."""
    report, done = work
    job = sched.job("tree", "--ram-mb", "16", command=setsid(allocator(sched, report, done)))
    try:
        wait_for(lambda: report.exists())
        own = json.loads(report.read_text())
        group = sched.holder()["pgid"]
        time.sleep(1.5)  # past one PEAK_SAMPLE_S with the block resident
    finally:
        done.touch()
    assert finish(job)[0] == 0
    line = release_line(sched, "tree")
    print("release line:", line, "child group:", group, "allocator group:", own["pgrp"])
    assert own["pgrp"] != group
    assert peak_of(line) >= 48
    assert line.endswith(" over-budget"), line


def test_committed_counts_the_tree_under_setsid(sched, tool, work) -> None:
    """MR 3: with two lanes the committed figure is peak x 1.2 less what the tree holds now."""
    report, done = work
    sched.host.write_config(lanes.TWO)
    job = sched.job("tree", "--ram-mb", "16", command=setsid(allocator(sched, report, done)))
    try:
        wait_for(lambda: report.exists())
        wait_for(lambda: sched.holder().get("peak_mb", 0) >= ALLOCATED_MB)
        time.sleep(1.5)  # the last sample sees the settled tree
        record = sched.holder()
        config, problems = tool.load_config()
        assert problems == []
        committed = tool._committed_mb(record, config)
        peak = record["peak_mb"]
        expected = (peak * 6 + 4) // 5 - peak
        print("peak:", peak, "committed:", committed, "expected about:", expected)
        assert abs(committed - expected) <= 2
    finally:
        done.touch()
    assert finish(job)[0] == 0


@pytest.mark.parametrize("case", ["dies-on-term", "ignores-term"])
def test_a_stop_reaches_the_group_that_left(sched, tool, case: str) -> None:
    """MR 4: SIGTERM to the scheduler ends the `setsid`'d work too, by SIGKILL if it must."""
    report = sched.host.base / "sleeper.json"
    code = sleeper(report, ignore_term=case == "ignores-term")
    job = sched.job("stop", command=setsid([PY, "-c", code]))
    own: dict = {}
    try:
        wait_for(lambda: report.exists())
        own = json.loads(report.read_text())
        wait_for(lambda: "pgid" in sched.holder())
        assert own["pgrp"] != sched.holder()["pgid"]
        started = time.monotonic()
        job.send_signal(signal.SIGTERM)
        assert finish(job)[0] == 128 + signal.SIGTERM
        took = time.monotonic() - started
        wait_for(lambda: not group_alive(own["pgrp"]), timeout=5)
        print(case, "stopped in", round(took, 2), "s")
        if case == "ignores-term":
            assert took >= tool.KILL_GRACE_S - 0.5  # TERM first, the grace, then SIGKILL
        else:
            assert took < tool.KILL_GRACE_S  # nothing left alive: no grace to sit out
    finally:
        if own and group_alive(own["pgrp"]):
            os.killpg(own["pgrp"], signal.SIGKILL)


def test_a_v1_holders_setsid_child_is_cooperating(
    sched, tool, v069_tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pin: under the state that holds the record, work that left the group is HACF's own."""
    report = sched.host.base / "pytest.json"
    done = sched.host.base / "pytest.done"
    script = sched.host.base / "bin" / "pytest"  # a pytest-named process, never a real run
    script.parent.mkdir()
    script.write_text(
        "import json, os, pathlib, time\n"
        f"report = pathlib.Path({str(report)!r})\n"
        "tmp = report.with_suffix('.tmp')\n"
        "tmp.write_text(json.dumps({'pid': os.getpid(), 'pgrp': os.getpgrp()}))\n"
        "os.replace(tmp, report)\n"
        f"done = pathlib.Path({str(done)!r})\n"
        "end = time.monotonic() + 60\n"
        "while not done.exists() and time.monotonic() < end: time.sleep(0.02)\n"
    )
    old = v1_job(sched, v069_tool, setsid([PY, str(script)]))
    try:
        wait_for(lambda: report.exists())
        pid = json.loads(report.read_text())["pid"]
        wait_for(lambda: sched.holder().get("job") == "old")
        line = f"{pid} {PY} {script}"
        assert tool.is_heavy_process(line)
        root, lock = tool.state_dir(), tool.heavy_lock_path()
        assert lock == sched.lock
        assert pid in tool.cooperating_pids(root, lock)
        assert tool.non_cooperating([line]) == []
        # a synthetic process list: this test reads no other process's command line
        monkeypatch.setattr(tool, "_ps_args", lambda: {pid: f"{PY} {script}"})
        assert tool.foreign_heavy(["pytest"], root, lock) == []
    finally:
        done.touch()
    assert finish(old)[0] == 0
