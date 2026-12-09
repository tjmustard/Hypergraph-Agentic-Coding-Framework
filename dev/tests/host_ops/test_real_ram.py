"""Tests of co-holders judged by measured RAM (OPR.99.0.26.2).

With `heavy_lanes: 2` a job that joins other holders is refused beside a holder that peaked over
its budget, below the 6,144 MB floor after the others' committed RAM (V64), after an over-budget
release of its rig in the last 7 days, and on a swap reading that is unknown. The log keeps what
the operator needs to retune `undeclared_ram_mb`, and `job report` reads it. Every test runs on
conftest.py's isolated host with synthetic logs, records and a fake clock; nothing is the real host.
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from . import test_swap_status as swapping
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
here = must_fix.here
leases = lanes.leases
finish = scheduler.finish
new_waiter, take = must_fix.new_waiter, lanes.take
held_lane, holder_record = lanes.held_lane, lanes.holder_record
TWO, BOTH = lanes.TWO, lanes.BOTH
GUARDED = swapping.GUARDED
TIME = "%Y-%m-%dT%H:%M:%SZ"


def ago(**delta: float) -> datetime:
    """A moment `delta` before now (whole seconds)."""
    return datetime.now(timezone.utc).replace(microsecond=0) - timedelta(**delta)


def release_line(when: datetime, *, rig: str, needs: str, peak: int, job: str = "job-big") -> str:
    """A release line of heavy-job.log as `_log` writes it, over budget by its peak."""
    return (
        f"{when.strftime(TIME)} release pid=1 job={job} held=5.0s rig={rig} needs={needs} "
        f"peak_mb={peak}"
    )


def write_log(sched, *lines: str, torn: str = "") -> Path:
    """The temp heavy-job.log: `lines`, each whole, then `torn` with no newline."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    path = sched.lock.with_suffix(".log")
    path.write_text("".join(f"{line}\n" for line in lines) + torn)
    return path


def filler(when: datetime, size: int) -> list[str]:
    """Whole acquire lines dated `when`, about `size` bytes in all."""
    line = f"{when.strftime(TIME)} acquire pid=1 job=filler waited=0.0s rig=- needs=0/0"
    return [line] * (size // (len(line) + 1) + 1)


def joiner(
    here, sched, config: str, rig: str = "rig-x", mem: int = 64000, holder: int = 500, **extra
):
    """A GPU job of `rig` beside a CPU holder of `holder` MB: (lease or None, the reason)."""
    sched.host.write_config(config)
    with held_lane(sched, "cpu", holder_record(holder, **extra)):
        lease, reason = take(here, sched, new_waiter(here, "B", ram=1000, gpu=True, rig=rig), mem)
        if lease is not None:
            lease.release()
        return lease, reason


# --------------------------------------------------------------- item 1: a holder over its budget


@pytest.mark.parametrize(
    ("ram", "peak", "budget", "admitted"),
    [
        (1000, 1000, 1000, True), (1000, 1001, 1000, False),
        (0, 3072, 3072, True), (0, 3073, 3072, False),
    ],
    ids=["declared-at", "declared-over", "undeclared-at", "undeclared-over"],
)  # fmt: skip
def test_a_holder_over_its_budget_closes_the_lanes(here, sched, ram, peak, budget, admitted):
    """Its budget is its declaration, else the admitter's `undeclared_ram_mb`; peak > budget."""
    sched.host.write_config(TWO + "undeclared_ram_mb: 3072\n")
    with held_lane(sched, "cpu", holder_record(ram, peak_mb=peak)):
        lease, reason = take(here, sched, new_waiter(here, "B", ram=500, gpu=True), 64000)
        if admitted:
            assert lease is not None, reason
            lease.release()
            return
        assert lease is None
        assert reason == f"holder H.json peaked {peak} MB over its {budget} MB budget"
        assert sched.tickets()["B"]["blocked"] == {"kind": "ram", "reason": reason}
        assert not lanes.locked(lanes.lane_lock(sched, "gpu"))


@pytest.mark.parametrize(("setting", "admitted"), [(3072, False), (6144, True)])
def test_an_undeclared_budget_is_the_admitters_own(here, sched, setting, admitted) -> None:
    """The same 5,000 MB peak closes the lanes at 3,072 and not at 6,144 (F8)."""
    config = TWO + f"undeclared_ram_mb: {setting}\n"
    lease, reason = joiner(here, sched, config, holder=0, peak_mb=5000)
    assert (lease is not None) is admitted, reason
    if admitted:
        assert reason == ""
    else:
        assert reason.startswith("holder H.json peaked 5000 MB over its 3072 MB budget")


def test_the_holder_record_gains_no_key(here, sched, leases) -> None:
    """An undeclared over-budget holder's record has the keys v0.6.12 writes, before and after."""
    sched.host.write_config(BOTH + "undeclared_ram_mb: 3072\n")
    first = lanes.admit(here, sched, leases, "job-a")
    here._update_record(first, pgid=1, peak_mb=9000)
    keys = {
        "schema", "pid", "token", "job", "cwd", "started_at", "needs", "ticket", "proto", "lane",
        "pgid", "peak_mb",
    }  # fmt: skip
    path = lanes.record_file(sched, "cpu")
    assert set(lanes.read_json(path)) == keys
    assert "peaked 9000 MB" in lanes.refused(here, sched, "job-b", ram=100)
    assert set(lanes.read_json(path)) == keys


def test_every_holder_is_judged_for_a_third_job(here, sched, leases) -> None:
    """With three holders possible a third job is refused beside either that peaked."""
    sched.host.write_config(BOTH)
    first = lanes.admit(here, sched, leases, "job-a", ram=500)
    second = lanes.admit(here, sched, leases, "job-b", ram=500)
    for lease, lane in ((second, "cpu2"), (first, "cpu")):
        path = lanes.record_file(sched, lane)
        record = lanes.read_json(path)
        path.write_text(json.dumps({**record, "peak_mb": 501}))
        reason = lanes.refused(here, sched, "job-c", ram=100, gpu=True)
        assert reason == f"holder {lease.ticket.name} peaked 501 MB over its 500 MB budget"
        path.write_text(json.dumps(record))
    lease = lanes.admit(here, sched, leases, "job-c", ram=100, gpu=True)
    assert lease.lane == "gpu"


def test_a_lone_job_is_never_held_by_these_rules(here, sched, leases) -> None:
    """History, a floor-free read and a stale swap sample never hold a job beside no one."""
    write_log(sched, release_line(ago(days=1), rig="rig-x", needs="1000/0", peak=5000))
    sched.host.write_config(GUARDED)
    lease = lanes.admit(here, sched, leases, "job-a", ram=1000, gpu=True, rig="rig-x")
    assert lease.concurrent is None


# --------------------------------------------------------------- item 2: the V64 floor (R361)


@pytest.mark.parametrize(("mem", "admitted"), [(6644, True), (6643, False)])
def test_the_default_floor_holds_after_the_other_holders(here, sched, mem, admitted) -> None:
    """6,144 MB must remain after a 500 MB holder: 6,644 admits a 1,000 MB job, 6,643 not (V64)."""
    lease, reason = joiner(here, sched, TWO, mem=mem)
    if admitted:
        assert lease is not None, reason
    else:
        assert lease is None
        assert reason == f"MemAvailable {mem} MB - committed 500 MB < 6144 MB"


GRID = list(itertools.product([4000, 6143, 6144, 6644, 9000, 20000], [0, 1000], [0, 500, 4096]))


def test_what_the_co_holder_rules_admit_the_lone_rule_would(here, sched) -> None:
    """T-2: every admitted join has `_HostFit.unfit` None at the same reading (V64 included)."""
    sched.host.write_config(TWO)
    seen = set()
    for mem, ram, holder in GRID:
        with held_lane(sched, "cpu", holder_record(holder)):
            waiter = new_waiter(here, "B", ram=ram, gpu=True)
            lease, reason = take(here, sched, waiter, mem)
            seen.add(lease is not None)
            if lease is not None:
                lease.release()
                config = here.load_config()[0]
                fit = here._HostFit(config, mem, waiter.root, sched.lock, gpu_busy=None)
                assert fit.unfit(waiter) is None, (mem, ram, holder)
    assert seen == {True, False}


# --------------------------------------------------------------- item 3: swap (R363)


@pytest.fixture
def swap(here, sched, monkeypatch):
    """The guard on, with a fake clock and a first reading (no rate yet)."""
    sched.host.write_config(GUARDED)
    return swapping.Swap(here, sched, monkeypatch)


def test_a_joiner_refuses_a_swap_sample_that_is_unknown_or_diluted(here, sched, swap) -> None:
    """A null rate and a window over two sample windows both read as unknown; a calm one admits."""
    for step, wanted in ((swap.read, "unknown"), (lambda: swap.window(0, seconds=180), "unknown")):
        step()
        with held_lane(sched, "cpu", holder_record(1000)):
            waiter = new_waiter(here, "B", ram=1000, gpu=True)
            lease, reason = take(here, sched, waiter, 32000)
            assert lease is None and wanted in reason, reason
            assert reason == "swap rate unknown, retry"
            assert sched.tickets()["B"]["blocked"] == {"kind": "swap", "reason": reason}
            waiter.remove()  # as a job that gave up: the next check is not queued behind it
    swap.window(0)
    assert swapping.second(here, sched, "C") == ""


def test_without_a_limit_the_sample_is_not_read(here, sched) -> None:
    """No `swapin_max_kbps`: nothing changes (an absent sample admits)."""
    lease, reason = joiner(here, sched, TWO)
    assert lease is not None, reason


def test_a_holder_samples_swap_once_per_window(here, sched, leases, swap, monkeypatch) -> None:
    """The holding loop's tick rewrites the sample at most once per SWAP_WINDOW_S."""
    held = lanes.admit(here, sched, leases, "job-a", ram=500)
    calls = []
    original = here._sample_swap
    monkeypatch.setattr(here, "_sample_swap", lambda *a: calls.append(a) or original(*a))
    last = here._swap_tick(held, -math.inf, 0.0)
    assert (last, len(calls)) == (0.0, 1)
    assert here._swap_tick(held, last, here.SWAP_WINDOW_S - 1) == last and len(calls) == 1
    assert here._swap_tick(held, last, float(here.SWAP_WINDOW_S)) == here.SWAP_WINDOW_S
    assert len(calls) == 2


def test_a_failing_swap_tick_never_reaches_the_job(here, sched, leases, monkeypatch) -> None:
    """A read that fails is swallowed."""
    sched.host.write_config(TWO)
    held = lanes.admit(here, sched, leases, "job-a", ram=500)
    monkeypatch.setattr(here, "_sample_swap", lambda *a: (_ for _ in ()).throw(OSError("x")))
    assert here._swap_tick(held, -math.inf, 0.0) == 0.0


# --------------------------------------------------------------- item 4: the 7-day rule (R364)


def reason_for(here, sched, *lines: str, config: str = TWO, torn: str = "", **kw) -> str:
    """The refusal of a `rig-x` joiner beside one holder given this log, "" when admitted."""
    write_log(sched, *lines, torn=torn)
    lease, reason = joiner(here, sched, config, **kw)
    return "" if lease is not None else reason


def over(when: datetime, rig: str = "rig-x", needs: str = "7936/0", peak: int = 15091) -> str:
    """An over-budget release line of `rig`."""
    return release_line(when, rig=rig, needs=needs, peak=peak)


def test_an_over_budget_release_of_the_rig_keeps_it_alone_for_seven_days(here, sched) -> None:
    """Two days ago refuses, with the budget, the time and when it ends; eight days does not."""
    when = ago(days=2)
    until = (when + timedelta(days=7)).strftime(TIME)
    assert reason_for(here, sched, over(when)) == (
        f"rig rig-x ran job-big over budget (15091 > 7936 MB) at {when.strftime(TIME)}; "
        f"it runs alone until {until}"
    )
    assert reason_for(here, sched, over(ago(days=8))) == ""


@pytest.mark.parametrize(
    ("setting", "peak", "refused"),
    [(6144, 7000, True), (3072, 7000, True), (3072, 5000, True), (6144, 5000, False)],
)
def test_an_undeclared_release_is_judged_by_the_admitters_setting(
    here, sched, setting, peak, refused
) -> None:
    """`needs=0/0` has the admitter's `undeclared_ram_mb` for its budget."""
    line = over(ago(days=1), needs="0/0", peak=peak)
    reason = reason_for(here, sched, line, config=TWO + f"undeclared_ram_mb: {setting}\n")
    assert bool(reason) is refused, reason
    if refused:
        assert f"({peak} > {setting} MB)" in reason


def test_another_rig_a_lone_job_a_torn_line_and_no_log_are_admitted(here, sched) -> None:
    """Only the joiner's own rig counts; the rule only refuses joining; a torn line is ignored."""
    assert reason_for(here, sched, over(ago(days=1), rig="rig-y")) == ""
    torn = over(ago(days=1)).rsplit(" ", 1)[0] + " peak_mb=15091"  # no newline
    assert reason_for(here, sched, torn=torn) == ""
    sched.lock.with_suffix(".log").unlink()
    lease, reason = joiner(here, sched, TWO)
    assert lease is not None, reason
    write_log(sched, over(ago(days=1)))
    sched.host.write_config(TWO)
    lone = take(here, sched, new_waiter(here, "L", ram=1000, rig="rig-x"), 64000)[0]
    assert lone is not None
    lone.release()


def test_a_rigless_job_matches_the_dash_rig(here, sched) -> None:
    """A rig-less joiner is `-`."""
    reason = reason_for(here, sched, over(ago(days=1), rig="-"), rig=None)
    assert "rig - ran job-big over budget" in reason


@pytest.mark.parametrize(("days", "unknown"), [(1, True), (8, False)])
def test_a_log_longer_than_the_read_starting_inside_the_window_is_unknown(
    here, sched, days, unknown
) -> None:
    """Over 8 MiB: a first whole line younger than 7 days may hide older releases."""
    lines = filler(ago(days=days), (8 << 20) + 4096)
    reason = reason_for(here, sched, *lines)
    assert (reason == "over-budget history unknown") is unknown, reason


# --------------------------------------------------------------- the peaks pin (T-7), R367


def test_no_rule_reads_the_peaks_store(here, sched, monkeypatch) -> None:
    """A v1 holder's peaks.json still feeds the views; none of this slice's rules opens it."""

    def forbidden(*args, **kw):
        raise AssertionError("read_peaks")

    write_log(sched, over(ago(days=1)))
    monkeypatch.setattr(here, "read_peaks", forbidden)
    sched.host.write_config(GUARDED)
    with held_lane(sched, "cpu", holder_record(500)):
        waiter = new_waiter(here, "B", ram=1000, gpu=True, rig="rig-x")
        config = here.load_config()[0]
        refusal = here._co_refusal(sched.lock, "gpu", waiter, 64000, config, [("H.json", 500)])
        assert refusal is not None
    assert here.read_peaks is forbidden


def test_an_acquire_line_lists_every_other_holder(here, sched, leases) -> None:
    """Two others: both tickets, in lane order; one other: slice 01's line byte for byte."""
    sched.host.write_config(BOTH)
    first = lanes.admit(here, sched, leases, "job-a", ram=500)
    second = lanes.admit(here, sched, leases, "job-b", ram=700)
    third = lanes.admit(here, sched, leases, "job-c", ram=300, gpu=True)
    kit = here.HACF_HOST_VERSION
    one, two = lanes.log_lines(sched, "acquire")[1:]
    assert one.endswith(f" concurrent={first.ticket.name} need=1200 available=64000 kit={kit}")
    both = f"{first.ticket.name},{second.ticket.name}"
    assert two.endswith(f" concurrent={both} need={300 + 500 + 700} available=64000 kit={kit}")
    assert third.lane == "gpu"


def test_the_acquire_line_is_written_before_the_record(here, sched, leases, monkeypatch) -> None:
    """P279: a reader that sees a lane record finds its kit= line already, so no false alarm."""
    sched.host.write_config(BOTH)
    original = here._write_record
    seen = []

    def checked(lock, record):
        original(lock, record)
        seen.append(here._kit(record, here._log_tail(lock)))
        here._raise_alarms(lock)

    monkeypatch.setattr(here, "_write_record", checked)
    lanes.admit(here, sched, leases, "job-a", ram=500)
    lanes.admit(here, sched, leases, "job-b", ram=500)
    assert seen == ["new", "new"]
    assert not [line for line in lanes.log_lines(sched, "alarm") if " mixed-kit " in line]


# --------------------------------------------------------------- item 6: the retune data (R379)


def test_a_new_swap_sample_beside_two_holders_leaves_a_line(here, sched, leases, swap) -> None:
    """One `swap` line per new sample with two lane holders; none with one, none on a rejudge."""
    sched.host.write_config(BOTH + f"swapin_max_kbps: {swapping.LIMIT}\n")
    first = lanes.admit(here, sched, leases, "job-a", ram=500)

    def advance() -> None:
        swap.now += timedelta(seconds=60)
        swap.pages += 6000  # 400 kB/s over 60 s
        swap._write()

    advance()
    here._swap_tick(first, -math.inf, 0.0)
    assert lanes.log_lines(sched, "swap") == []  # one holder
    second = lanes.admit(here, sched, leases, "job-b", ram=500)
    advance()
    here._swap_tick(second, -math.inf, 0.0)
    (line,) = lanes.log_lines(sched, "swap")
    assert line.split(" ", 1)[1] == "swap kbps=400.0 window_s=60.0 holders=2"
    here._swap_tick(first, -math.inf, 0.0)  # inside the window: a rejudge, not a sample
    assert len(lanes.log_lines(sched, "swap")) == 1


def test_a_killed_lane_job_releases_with_its_exit_code(sched) -> None:
    """exit=137 on a lane job's release line; a one-lane job's line has none (T-1)."""
    kill = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
    for config, expected in ((TWO, " exit=137"), ("", None)):
        sched.host.write_config(config)
        run = [PY, str(TOOL), "job", "run", "--job", "k", "--", PY, "-c", kill]
        assert finish(sched.start(run))[0] == 137
        release = lanes.log_lines(sched, "release")[-1]
        assert release.endswith(expected) if expected else " exit=" not in release


def report_log(sched) -> None:
    """A synthetic log: counts for the last 24 h, plus older lines that must be left out."""
    plain = "acquire pid=1 job=j waited=0.0s rig=rig-z needs=0/0"
    lines = [
        f"{ago(hours=30).strftime(TIME)} {plain} concurrent=A.json need=1 available=1",
        f"{ago(hours=5).strftime(TIME)} {plain}",
        f"{ago(hours=4).strftime(TIME)} {plain} concurrent=A.json need=1 available=1",
        f"{ago(hours=3).strftime(TIME)} {plain} concurrent=A.json,B.json need=1 available=1",
        f"{ago(hours=2).strftime(TIME)} acquire pid=1 job=j waited=2000.0s rig=rig-z needs=0/0",
        release_line(ago(hours=26), rig="rig-z", needs="0/0", peak=9000),
        release_line(ago(hours=5), rig="rig-z", needs="0/0", peak=2000),
        release_line(ago(hours=4), rig="rig-z", needs="0/0", peak=4000),
        release_line(ago(hours=3), rig="rig-z", needs="0/0", peak=7000) + " exit=137",
        release_line(ago(hours=2), rig="rig-y", needs="1000/0", peak=1500) + " over-budget",
        f"{ago(hours=30).strftime(TIME)} swap kbps=5000.0 window_s=60.0 holders=2",
        f"{ago(hours=4).strftime(TIME)} swap kbps=100.0 window_s=60.0 holders=2",
        f"{ago(hours=3).strftime(TIME)} swap kbps=300.0 window_s=60.0 holders=2",
        f"{ago(hours=2).strftime(TIME)} swap kbps=900.0 window_s=60.0 holders=3",
        f"{ago(hours=1).strftime(TIME)} alarm pid=1 job=j lane=gpu mixed-kit beside=B.json",
    ]
    write_log(sched, *lines)


def report(sched, *flags: str) -> tuple[int, str, str]:
    """`hacf-host.py job report`, as a process of the isolated host."""
    return finish(sched.start([PY, str(TOOL), "job", "report", *flags]))


@pytest.mark.parametrize(
    ("setting", "over_bands", "rigs"),
    [
        (3072, [3, 2, 1, 1], {"rig-y": 1, "rig-z": 2}),
        (6144, [2, 1, 0, 0], {"rig-y": 1, "rig-z": 1}),
    ],
)
def test_job_report_over_a_synthetic_log(sched, setting, over_bands, rigs) -> None:
    """The counts, percentiles and bands of the last 24 h, in JSON and markdown."""
    sched.host.write_config(TWO + f"undeclared_ram_mb: {setting}\nswapin_max_kbps: 500\n")
    report_log(sched)
    code, out, err = report(sched, "--json")
    assert code == 0, err
    data = json.loads(out)
    assert data["hours"] == 24 and data["partial"] is None
    assert data["acquires"] == 4
    assert data["co_holder_acquires"] == {"one_other": 1, "two_others": 1}
    assert data["waited_over_30_minutes"] == 1
    peaks = data["undeclared_peaks_mb"]
    assert (peaks["count"], peaks["median"], peaks["p95"], peaks["max"]) == (3, 4000, 7000, 7000)
    assert list(peaks["over"].values()) == over_bands
    assert data["over_budget_rigs"] == rigs
    assert data["swap_kbps"] == {
        "count": 3, "median": 300.0, "p95": 900.0, "max": 900.0, "limit": 500, "over_limit": 1,
    }  # fmt: skip
    assert (data["exit_137"], data["mixed_kit_alarms"]) == (1, 1)
    code, text, err = report(sched)
    assert code == 0, err
    assert "SIGKILL is what the OOM killer sends; the kernel log says which were OOM kills" in text
    assert "acquires: 4" in text and "releases with exit=137: 1" in text
    code, wide, _ = report(sched, "--hours", "48", "--json")
    assert json.loads(wide)["acquires"] == 5


def test_job_report_writes_nothing_and_takes_no_lock(here, sched) -> None:
    """The state dir is unchanged, and it succeeds while the admission mutex is held."""
    sched.host.write_config(TWO)
    report_log(sched)
    root = sched.lock.parent

    def listing():
        return sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in root.rglob("*"))

    with held_lane(sched, "cpu", holder_record(500)):
        mutex = here._try_lock(here.admit_lock_path(sched.lock), lanes.fcntl.LOCK_EX)
        try:
            before = listing()
            assert report(sched, "--json")[0] == 0
            assert listing() == before
        finally:
            here.os.close(mutex)


def test_job_report_partial_and_missing_log(sched) -> None:
    """A log over 8 MiB read from inside the window says so; no log gives zeros."""
    sched.host.write_config(TWO)
    write_log(sched, *filler(ago(hours=2), (8 << 20) + 4096))
    data = json.loads(report(sched, "--json")[1])
    assert data["partial"] is not None
    assert "partial: the log read starts at " in report(sched)[1]
    sched.lock.with_suffix(".log").unlink()
    data = json.loads(report(sched, "--json")[1])
    assert data["acquires"] == 0 and data["partial"] is None and data["exit_137"] == 0


def test_job_report_takes_hours_from_one_to_168(sched) -> None:
    """Out of range is a usage error."""
    sched.host.write_config(TWO)
    assert report(sched, "--hours", "0")[0] != 0
    assert report(sched, "--hours", "169")[0] != 0
    assert report(sched, "--hours", "168")[0] == 0


def test_the_usage_text_names_the_rules(here) -> None:
    """R368: the docstring states the lanes' measured-RAM rules and `job report`."""
    assert "job report [--hours N] [--json]" in here.__doc__
    assert "measured RAM" in here.__doc__ and "last 7 days" in here.__doc__


def test_the_swap_guard_applies_to_a_third_job(here, sched, leases, swap) -> None:
    """SPEC 02 item 8 (P282): beside two holders a blocked or unknown swap reading refuses."""
    sched.host.write_config(BOTH + f"swapin_max_kbps: {swapping.LIMIT}\n")
    swap.window(0)  # a calm reading, so the first two may join
    first = lanes.admit(here, sched, leases, "job-a", ram=500)
    second = lanes.admit(here, sched, leases, "job-b", ram=500)
    assert (first.lane, second.lane) == ("cpu", "cpu2")
    swap.window(4000)  # above the limit
    reason = lanes.refused(here, sched, "job-c", ram=100, gpu=True)
    assert (
        reason.startswith("swap-in 4000.0 kB/s") and f"swapin_max_kbps {swapping.LIMIT}" in reason
    )
    swap.window(0, seconds=180)  # a diluted reading, still blocked: unknown rate refuses too
    assert "swap" in lanes.refused(here, sched, "job-c", ram=100, gpu=True)
    swap.window(0)
    swap.window(0)  # two calm windows in a row
    third = lanes.admit(here, sched, leases, "job-c", ram=100, gpu=True)
    assert third.lane == "gpu"
