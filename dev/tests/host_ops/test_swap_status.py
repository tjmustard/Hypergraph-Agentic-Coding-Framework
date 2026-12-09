"""Tests of the swap-in guard and the two-lane status (OPR.99.0.22.7).

With `heavy_lanes: 2` and `swapin_max_kbps` set, no second job starts while the host swaps; `job
status` and `status` show both lanes, the concurrent budget and the guard. Every test runs on
conftest.py's isolated host: temp state and lock, a fake `nvidia-smi`, a fake `rig`, a fake meminfo
and vmstat and the P129 guard. Only these tests' own temp host.yml ever sets `heavy_lanes: 2`.
"""

from __future__ import annotations

import inspect
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from . import test_lane_order as order
from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
here = must_fix.here
finish = scheduler.finish
new_waiter, put_ticket = must_fix.new_waiter, must_fix.put_ticket
held_lane, holder_record, take = lanes.held_lane, lanes.holder_record, lanes.take
v2, waits_behind = order.v2, order.waits_behind

LIMIT = 1000  # kB/s
GUARDED = lanes.TWO + f"swapin_max_kbps: {LIMIT}\n"
START = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def measure(tool, sched) -> None:
    """One poller's measurement.

    The base's `_measure` takes no config: passed only where it is taken, so a red run there shows
    what the base decides rather than a TypeError.
    """
    extra = ()
    if "config" in inspect.signature(tool._measure).parameters:
        extra = (tool.load_config()[0],)
    tool._measure(sched.lock, *extra)


class Swap:
    """A fake clock and `pswpin` counter: `window(kbps)` ends one window at that rate."""

    def __init__(self, tool, sched, monkeypatch: pytest.MonkeyPatch) -> None:
        """Write the first reading, with no earlier one to compare with."""
        self.tool, self.sched = tool, sched
        self.now, self.pages = START, 1_000_000
        self.path = sched.host.base / "vmstat"
        self.sample = sched.lock.parent / "heavy-job.swap.json"
        monkeypatch.setenv("HACF_HOST_VMSTAT", str(self.path))
        monkeypatch.setattr(tool, "utcnow", lambda: self.now)
        sched.lock.parent.mkdir(parents=True, exist_ok=True)
        self._write()
        measure(tool, sched)

    def _write(self) -> None:
        self.path.write_text(f"pswpin {self.pages}\n")

    def window(self, kbps: float, seconds: int = 60) -> dict:
        """`seconds` pass at `kbps`, then a poller samples; the sample file."""
        self.now += timedelta(seconds=seconds)
        self.pages += int(kbps * seconds / 4)
        self._write()
        measure(self.tool, self.sched)
        return self.read()

    def read(self) -> dict:
        """The sample file."""
        return json.loads(self.sample.read_text())


@pytest.fixture
def swap(here, sched, monkeypatch: pytest.MonkeyPatch) -> Swap:
    """The guard on, in this test's own temp host.yml."""
    sched.host.write_config(GUARDED)
    return Swap(here, sched, monkeypatch)


def second(here, sched, job: str = "B") -> str:
    """One admission check of a GPU job beside a CPU holder: "" when it is admitted."""
    with held_lane(sched, "cpu", holder_record(1000)):
        waiter = new_waiter(here, job, ram=1000, gpu=True)
        lease, reason = take(here, sched, waiter, 32000)
        if lease is None:
            waiter.remove()  # as a job that gave up: the next check is not queued behind it
            return reason
        lease.release()
        return ""


# ---------------------------------------------------------------------------- MR 1: the guard


def test_the_swap_guard_blocks_with_hysteresis(here, sched, swap) -> None:
    """R280: blocked above the limit, still after one low window, free after two in a row.

    It opens with a calm window: a first reading has no rate, and a joiner then refuses it as
    unknown (R363, P281), which `test_a_joiner_refuses_a_swap_sample_that_is_unknown_or_diluted`
    in test_real_ram.py pins.
    """
    swap.window(0)
    assert second(here, sched) == ""
    assert "blocked_since" not in swap.window(LIMIT)  # at the limit is not above it
    assert second(here, sched) == ""
    sample = swap.window(4000)
    assert sample["blocked_since"] and sample["low_windows"] == 0
    reason = second(here, sched)
    print("blocked:", reason)
    assert reason.startswith("swap-in 4000.0 kB/s") and f"swapin_max_kbps {LIMIT}" in reason
    assert swap.window(100)["low_windows"] == 1
    reason = second(here, sched)
    print("after one low window:", reason)
    assert reason.startswith("swap-in 100.0 kB/s") and "1 of 2" in reason
    sample = swap.window(100)
    assert "blocked_since" not in sample and "low_windows" not in sample
    assert second(here, sched) == ""


def test_the_blocked_ticket_says_swap(here, sched, swap) -> None:
    """The ticket's `blocked` kind, which the cross-lane freeze reads (R282)."""
    swap.window(4000)
    with held_lane(sched, "cpu", holder_record(1000)):
        lease, reason = take(here, sched, new_waiter(here, "B", gpu=True, ram=1000), 32000)
    assert lease is None
    assert sched.tickets()["B"]["blocked"] == {"kind": "swap", "reason": reason}


@pytest.mark.parametrize("between", [501, 999], ids=["just-above-half", "below-limit"])
def test_a_window_between_half_and_the_limit_restarts_the_count(
    here, sched, swap, between: int
) -> None:
    """The two low windows are consecutive."""
    swap.window(4000)
    assert swap.window(100)["low_windows"] == 1
    assert swap.window(between)["low_windows"] == 0
    assert swap.window(100)["low_windows"] == 1
    assert second(here, sched) != ""


def test_a_long_window_never_counts_as_a_low_one(here, sched, swap) -> None:
    """`window_s` is read: a rate diluted over an unpolled hour proves no calm window."""
    swap.window(4000)
    swap.window(100)
    sample = swap.window(100, seconds=3600)
    assert (sample["window_s"], sample["low_windows"]) == (3600, 0)
    assert second(here, sched) != ""


def test_a_long_window_above_the_limit_still_blocks(here, sched, swap) -> None:
    """An average above the limit over any window means the host swapped that much."""
    assert swap.window(4000, seconds=3600)["blocked_since"]
    assert second(here, sched) != ""


def test_an_unknown_rate_keeps_the_block(here, sched, swap) -> None:
    """A counter that went back (a reboot) is no low window."""
    swap.window(4000)
    swap.window(100)
    swap.pages = 0
    sample = swap.window(0)
    assert sample["kbps"] is None and sample["blocked_since"] and sample["low_windows"] == 0


def test_a_sample_taken_before_the_limit_was_set_blocks_at_once(
    here, sched, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The current rate is judged, not only the next window's."""
    sched.host.write_config(lanes.TWO)
    unguarded = Swap(here, sched, monkeypatch)
    assert "blocked_since" not in unguarded.window(4000)
    sched.host.write_config(GUARDED)
    assert second(here, sched).startswith("swap-in 4000.0 kB/s")


def test_a_lone_job_is_never_swap_blocked(here, sched, swap) -> None:
    """R280: the second lane only."""
    swap.window(4000)
    lease, reason = take(here, sched, new_waiter(here, "B", ram=1000), 32000)
    assert lease is not None, reason
    lease.release()


@pytest.mark.parametrize("config", [lanes.TWO, "heavy_lanes: 1\n" + f"swapin_max_kbps: {LIMIT}\n"])
def test_the_guard_is_off_without_a_limit_or_a_second_lane(here, sched, swap, config: str) -> None:
    """No default for `swapin_max_kbps`; turning either off drops the kept block."""
    assert swap.window(4000)["blocked_since"]
    sched.host.write_config(config)
    assert "blocked_since" not in swap.window(4000)
    assert here.job_status()["swap_guard"] == {
        "state": "off",
        "swapin_max_kbps": LIMIT if "swapin" in config else None,
    }
    if "heavy_lanes: 2" in config:
        assert second(here, sched) == ""


def test_the_guard_is_judged_again_under_the_mutex(here, sched, swap, monkeypatch) -> None:
    """A job found lone, then not, is refused by the guard under the mutex, holding nothing."""
    swap.window(4000)
    seen = iter([[], [("H.json", 0)]])
    monkeypatch.setattr(here, "_co_holders", lambda *a: next(seen))
    lease, reason = take(here, sched, new_waiter(here, "B", ram=1000, gpu=True), 32000)
    assert lease is None and reason.startswith("swap-in "), reason
    for name in ("heavy-job.gpu.lock", "heavy-job.admit.lock"):
        assert not lanes.locked(sched.lock.parent / name)


def test_a_younger_job_does_not_pass_a_swap_blocked_head_once_the_lane_frees(here, sched) -> None:
    """Kept on purpose: `_fits` counts a swap block as fitting, so a stale one holds the order."""
    sched.host.write_config(GUARDED)
    v2(sched, "H", ram=100, minutes=1, blocked={"kind": "swap"})
    assert waits_behind(here, sched, v2(sched, "B")) == "H"


# ------------------------------------------------------------------------- MR 2: job status


def text(here) -> list[str]:
    """`job status` as lines, in process (the fake clock stays in force)."""
    return here._job_status_lines(here.job_status())


def test_job_status_with_one_lane_adds_only_the_lanes_line(here, sched, monkeypatch) -> None:
    """R290: today's lines, then nothing of the lanes but one line."""
    monkeypatch.setattr(here, "gpu_apps", lambda: None)
    monkeypatch.setattr(here, "non_cooperating", lambda: [])
    Swap(here, sched, monkeypatch).window(100)
    with here.acquire("solo", ram_mb=100):
        data = here.job_status()
    lines = here._job_status_lines(data)
    print("\n".join(["job status, lanes = 1:", *lines]))
    assert lines[0] == "lanes: 1 (two-lane scheduling off)"
    assert lines[1].startswith("holder: solo (no rig, pid ")
    assert "swap-in: 100.0 kB/s (60 s)" in lines
    for word in ("lane cpu", "concurrent budget", "swap guard", "v1:", "[cpu]"):
        assert not any(word in line for line in lines), word
    assert (data["heavy_lanes"], data["heavy_lanes_source"]) == (1, "default")
    assert data["swap_guard"] == {"state": "off", "swapin_max_kbps": None}
    assert "lanes" not in data and "concurrent_budget_mb" not in data
    assert data["schema"] == "hacf.host-job-status/v1"


@pytest.mark.parametrize(
    ("config", "source"), [("", "default"), ("heavy_lanes: 1\n", "host.yml"),
                           ("heavy_lanes: 7\n", "default")],
)  # fmt: skip
def test_job_status_says_where_heavy_lanes_comes_from(here, sched, config, source) -> None:
    """An invalid value is not the source."""
    sched.host.write_config(config)
    assert here.job_status()["heavy_lanes_source"] == source


def test_job_status_with_two_lanes(here, sched, swap, monkeypatch) -> None:
    """R290: both holders, the queue's lanes, the budget, the rate and the guard."""
    monkeypatch.setattr(here, "gpu_apps", lambda: None)
    monkeypatch.setattr(here, "non_cooperating", lambda: [])
    monkeypatch.setattr(here, "mem_available_mb", lambda: 16000)
    monkeypatch.setattr(here, "_group_rss_mb", lambda pgid: 300)
    monkeypatch.setattr(here, "_groups_rss_mb", lambda table, groups: 300)
    swap.window(4000)
    cpu = holder_record(1000, pgid=11, peak_mb=1500)
    gpu = {**holder_record(2000, lane="gpu", pgid=12, peak_mb=400), "job": "G", "rig": "r",
           "token": "g" * 32, "ticket": "G.json"}  # fmt: skip
    v2(sched, "C", ram=100, minutes=1, blocked={"kind": "swap"})
    put_ticket(sched, "V", minutes=0.5)
    with held_lane(sched, "cpu", cpu), held_lane(sched, "gpu", gpu):
        data = here.job_status()
    lines = here._job_status_lines(data)
    print("\n".join(["job status, lanes = 2:", *lines]))
    assert (data["heavy_lanes"], data["heavy_lanes_source"]) == (2, "host.yml")
    assert data["lanes"]["cpu"]["job"] == "H" and data["lanes"]["gpu"]["job"] == "G"
    assert data["lanes"]["cpu"]["over_budget"] is True
    assert data["lanes"]["gpu"]["over_budget"] is False
    assert (data["lanes"]["gpu"]["rss_mb"], data["lanes"]["gpu"]["peak_mb"]) == (300, 400)
    assert data["holder"]["job"] == "H"
    assert [(e["job"], e["lane"], e["v1"]) for e in data["queue"]] == [
        ("C", "cpu", False), ("V", None, True)
    ]  # fmt: skip
    # committed: CPU max(1000, 1500*1.2) - 300 = 1500; GPU max(2000, 480) - 300 = 1700
    assert data["concurrent_budget_mb"] == 16000 - 3200 - 2048
    assert data["swap_guard"]["state"] == "blocked"
    assert "token" not in json.dumps(data["lanes"])
    assert lines[0] == "lanes: 2 (heavy_lanes from host.yml)"
    for wanted in (
        "lane cpu: H (no rig, pid ", "  rss 300 MB, peak 1500 MB, over-budget",
        "lane gpu: G (r, pid ", "  rss 300 MB, peak 400 MB",
        "concurrent budget: 10752 MB (MemAvailable - committed - headroom 2048 MB)",
        "swap-in: 4000.0 kB/s (over 60 s)",
        f"swap guard: blocked (swapin_max_kbps {LIMIT}) since ",
    ):  # fmt: skip
        assert any(line.startswith(wanted) for line in lines), (wanted, lines)
    assert any("[cpu, blocked: swap]" in line for line in lines), lines
    assert any("[v1: both lanes]" in line for line in lines), lines
    assert not any(line.startswith("holder:") for line in lines)


def test_job_status_with_only_a_gpu_holder_never_reads_as_idle(here, sched) -> None:
    """A reader of `holder` alone sees the GPU lane's job."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "gpu", holder_record(100, lane="gpu")):
        data = here.job_status()
    assert (data["holder"]["job"], data["holder"]["lane"]) == ("H", "gpu")
    assert data["lanes"]["cpu"] is None
    lines = here._job_status_lines(data)
    assert "lane cpu: none" in lines
    assert "swap guard: off (swapin_max_kbps not set)" in lines


def test_after_the_switch_back_a_gpu_lane_holder_is_still_named(here, sched) -> None:
    """The rollback window (R275): `heavy_lanes: 1` while a lane job still runs."""
    sched.host.write_config("heavy_lanes: 1\n")
    with held_lane(sched, "gpu", holder_record(100, lane="gpu")):
        lines = text(here)
    assert lines[1].startswith("holder: H (no rig, pid "), lines


def test_a_lane_held_with_no_record_is_unknown(here, sched) -> None:
    """The lane lock says busy; nobody is named."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "gpu", None):
        data = here.job_status()
    assert data["lanes"]["gpu"] == {"unknown": True}
    assert "lane gpu: unknown (the lane is held with no live holder record)" in (
        here._job_status_lines(data)
    )
    assert data["concurrent_budget_mb"] == data["mem_available_mb"] - 6144 - 2048


def test_job_status_names_each_lanes_reservation(here, sched) -> None:
    """The order `job run` uses: one per lane, not one for both."""
    sched.host.write_config(lanes.TWO)
    v2(sched, "C", ram=100, minutes=40)
    v2(sched, "G", gpu=True, ram=100, minutes=30)
    data = here.job_status()
    assert data["reservations"]["cpu"].startswith("reserved for: C ")
    assert data["reservations"]["gpu"].startswith("reserved for: G ")
    assert data["reserved"] == data["reservations"]["cpu"]
    lines = here._job_status_lines(data)
    for lane, job in (("cpu", "C"), ("gpu", "G")):
        assert any(ln.startswith(f"lane {lane}: reserved for: {job} ") for ln in lines), lines


def test_job_status_names_no_reservation_for_a_ticket_below_a_holder(here, sched) -> None:
    """R284: the scheduler reserves nothing for it, so status does not either."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), order.child_process() as pid:
        v2(sched, "nested", pid=pid, ram=100, minutes=40)
        data = here.job_status()
    assert data["reserved"] is None and data["reservations"] == {"cpu": None, "gpu": None}


@pytest.mark.parametrize("kind", ["ram", "swap"])
def test_job_status_says_a_reserved_short_head_holds_both_lanes(here, sched, kind) -> None:
    """R282."""
    sched.host.write_config(lanes.TWO)
    v2(sched, "G", gpu=True, ram=100, minutes=30, blocked={"kind": kind})
    data = here.job_status()
    assert data["reservations"]["cpu"] is None
    assert f"both lanes held for G (no rig, tier 0): short of {kind}" in (
        here._job_status_lines(data)
    )


def test_job_status_shows_each_lanes_unfit_head(here, sched) -> None:
    """S0's line, for the head of either lane."""
    sched.host.write_config(lanes.TWO)
    v2(sched, "C", ram=100, minutes=5)
    v2(sched, "G", gpu=True, ram=900_000_000, minutes=1)
    lines = text(here)
    assert any(ln.startswith("G: cannot start on this host now (") for ln in lines), lines


# ------------------------------------------------------- the readers of the legacy record only


def test_the_holder_line_names_a_gpu_lane_holder(here, sched) -> None:
    """An exclusive waiter, and `idle-point wait`, name who holds the legacy lock shared."""
    sched.host.write_config("heavy_lanes: 1\n")
    with held_lane(sched, "gpu", holder_record(100, lane="gpu")):
        assert here.holder_line(sched.lock).startswith("held by H (pid ")
        assert here._heavy_holder().startswith("held by H (pid ")
        lease, reason = take(here, sched, new_waiter(here, "B"), 32000)
    assert lease is None and reason.startswith("lock held by H (pid "), reason


def test_boundary_b4_names_a_rigs_gpu_lane_holder(here, sched) -> None:
    """B4 reads both records, not only the ticket."""
    with held_lane(sched, "gpu", {**holder_record(100, lane="gpu"), "rig": "r"}):
        problems = here.check_heavy("r")
    assert problems["ok"] is False
    assert "holds the heavy lock: job H (pid " in problems["reason"], problems


# ------------------------------------------------------------------- R290: status, status --md


def status_md(sched) -> tuple[dict, str]:
    """`status --json` and the written status.md."""
    done = finish(sched.start([PY, str(TOOL), "status", "--json"]))
    assert done[0] == 0, done[2]
    wrote = finish(sched.start([PY, str(TOOL), "status", "--md"]))
    assert wrote[0] == 0, wrote[2]
    return json.loads(done[1]), Path(wrote[1].strip()).read_text()


def test_status_md_shows_both_lanes_and_their_reservations(sched) -> None:
    """The cross-rig view follows `job status`."""
    sched.host.write_config(GUARDED)
    v2(sched, "C", ram=100, minutes=40)
    with held_lane(sched, "gpu", holder_record(100, lane="gpu")):
        report, written = status_md(sched)
    view = report["lane_view"]
    assert report["holder"]["lane"] == "gpu" and view["lanes"]["cpu"] is None
    assert view["reservations"]["cpu"].startswith("reserved for: C ")
    for wanted in ("lanes: 2 (heavy_lanes from host.yml)", "lane cpu: none", "lane gpu: H (",
                   "lane cpu: reserved for: C ", "concurrent budget: ",
                   f"swap guard: open (swapin_max_kbps {LIMIT})", "[cpu]"):  # fmt: skip
        assert wanted in written, (wanted, written)


def test_status_md_with_one_lane_adds_only_the_lanes_line(sched) -> None:
    """Today's heavy-job section otherwise."""
    report, written = status_md(sched)
    assert "lanes: 1 (two-lane scheduling off)" in written
    assert "holder: none" in written
    assert "concurrent budget" not in written and "swap guard" not in written
    assert "lane_view" not in report


def test_status_json_drops_the_lane_view_after_the_switch_back(sched) -> None:
    """status.json keeps keys an update does not name; a stale lane view is not one of them."""
    sched.host.write_config(lanes.TWO)
    status_md(sched)
    saved = sched.host.state / "status.json"
    assert "lane_view" in json.loads(saved.read_text())
    sched.host.write_config("heavy_lanes: 1\n")
    status_md(sched)
    assert "lane_view" not in json.loads(saved.read_text())


# ------------------------------------------------------------------------------ MR 4: --help


def test_help_names_the_lane_keys(tool, capsys) -> None:
    """MR 4: the keys and the dev-copy switch, in `--help` and so in the docstring."""
    with pytest.raises(SystemExit):
        tool.main(["--help"])
    shown = capsys.readouterr().out
    for name in ("heavy_lanes", "concurrent_headroom_mb", "undeclared_ram_mb", "swapin_max_kbps",
                 "gpu_busy_util_pct", "gpu_min_free_mb", "HACF_DEV_COPY"):  # fmt: skip
        assert name in shown and name in tool.__doc__, name
