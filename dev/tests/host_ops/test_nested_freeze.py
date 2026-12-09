"""Tests of a job nested in a holder (OPR.99.0.26.3, V30).

With `heavy_lanes: 2` a job below a live holder, with or without a token, is never frozen by the
other class's head, skips its own class's reservation and the fits-ahead scan, is judged without
its ancestor holder's committed RAM, and as a `cpu2` holder's child gets the 30 s child wait.
Every test runs on conftest.py's isolated host with fake meminfo, records and processes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from .test_lane_order import RAM_BLOCKED, child_process, v2, waits_behind
from .test_mixed_versions import running

PY = sys.executable
sched = scheduler.sched
here = must_fix.here
leases = lanes.leases
finish = scheduler.finish
new_waiter, put_ticket, take = must_fix.new_waiter, must_fix.put_ticket, lanes.take
held_lane, holder_record = lanes.held_lane, lanes.holder_record
BOTH = lanes.BOTH


def parent_holder(sched, ram: int = 500, **extra) -> dict:
    """A known-new `cpu` holder record whose process is this test's parent: it is an ancestor.

    Its acquire line carries `kit=`, so a third job or `cpu2` is not held for its kit.
    """
    pid = os.getppid()
    lanes.log_acquire(sched, pid)
    return holder_record(ram, pid=pid, proto=3, **extra)


# ---------------------------------------------------------------- (a) the cross-class freeze


@pytest.mark.parametrize("kind", ["ram", "swap"])
def test_a_nested_ticket_is_not_frozen_by_the_other_classs_short_head(here, sched, kind) -> None:
    """V30: below the `cpu` holder, a token-less ticket waits for no GPU head; another one does."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:  # holder: this process
        v2(sched, "head", gpu=True, minutes=30, ram=100, blocked={"kind": kind, "reason": "short"})
        nested = v2(sched, "nested", pid=pid, ram=100)
        other = v2(sched, "other", ram=100)
        assert waits_behind(here, sched, nested) is None
        assert waits_behind(here, sched, other) == "head"


def test_a_v1_head_freezes_only_as_the_head_of_both_orders(here, sched) -> None:
    """K-5 (P180): a v1 ticket below a holder is never frozen; a v1 head still freezes the rest."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:
        put_ticket(sched, "v1head", minutes=40, ram=100, blocked=RAM_BLOCKED)  # no `lane`
        v1_nested = put_ticket(sched, "v1nested", pid=pid, ram=100)
        other = v2(sched, "other", ram=100)
        assert waits_behind(here, sched, other) == "v1head"
        assert waits_behind(here, sched, v1_nested) is None
        v2(sched, "gpuhead", gpu=True, minutes=30, ram=100, blocked=RAM_BLOCKED)
        assert waits_behind(here, sched, v1_nested) is None  # not frozen by a v2 head either


# --------------------------------------------------------------- (b) no reservation, no scan


def test_a_nested_ticket_does_not_wait_for_its_own_classs_reservation(here, sched) -> None:
    """A reserved or fitting head ahead holds a ticket that is not below a holder, not this one."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:
        v2(sched, "reserved", minutes=40, ram=100, blocked=RAM_BLOCKED)
        nested = v2(sched, "nested", pid=pid, ram=100, minutes=5)
        other = v2(sched, "other", ram=100, minutes=4)
        assert waits_behind(here, sched, nested) is None
        assert waits_behind(here, sched, other) == "reserved"


def test_a_nested_ticket_skips_the_fits_ahead_scan(here, sched) -> None:
    """Before any reservation another may only go while nothing ahead of it fits."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:
        v2(sched, "ahead", minutes=2, ram=100)  # fits, not yet reserved
        nested = v2(sched, "nested", pid=pid, ram=100, minutes=1)
        other = v2(sched, "other", ram=100, minutes=0)
        assert waits_behind(here, sched, nested) is None
        assert waits_behind(here, sched, other) == "ahead"


def test_a_nested_ticket_never_becomes_a_reservation(here, sched) -> None:
    """Unchanged (R284): the reservation passes to the next ticket."""
    sched.host.write_config(lanes.TWO)
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:
        v2(sched, "nested", pid=pid, minutes=40, blocked=RAM_BLOCKED)
        v2(sched, "next", minutes=30, ram=100, blocked=RAM_BLOCKED)
        assert waits_behind(here, sched, v2(sched, "G", gpu=True)) == "next"


def test_a_nested_job_takes_cpu2_past_a_reserved_cpu_head(here, sched, leases) -> None:
    """(ii) With `cpu_lanes: 2` the child is not held by a CPU head that waits for `cpu`."""
    sched.host.write_config(BOTH)
    with held_lane(sched, "cpu", parent_holder(sched)):
        # pid 1 is below no holder: this process is, and a nested head would not reserve
        put_ticket(sched, "head", minutes=40, ram=100, lane="cpu", pid=1, blocked=RAM_BLOCKED)
        lease, reason = take(here, sched, new_waiter(here, "N", ram=100), 64000)
        assert lease is not None, reason
        leases.append(lease)
        assert lease.lane == "cpu2"
        lease.release()
    with held_lane(sched, "cpu", holder_record(500, proto=3)):  # not an ancestor: it waits
        lanes.log_acquire(sched, os.getpid())
        lease, reason = take(here, sched, new_waiter(here, "M", ram=100), 64000)
        assert lease is None and reason.startswith("queued behind head"), reason


# ------------------------------------------------------------------- (c) without the ancestor's RAM


@pytest.mark.parametrize("peaked", [False, True], ids=["committed", "over-budget"])
def test_a_nested_job_is_judged_without_its_ancestors_ram(here, sched, peaked) -> None:
    """The parent's committed RAM and over-budget state are left out; its tree is counted."""
    sched.host.write_config(BOTH)
    extra = {"peak_mb": 9000} if peaked else {}
    with held_lane(sched, "cpu", parent_holder(sched, 4096, **extra)):
        waiter = new_waiter(here, "N", ram=1000, gpu=True)
        lease, reason = take(here, sched, waiter, 7000)  # 7000 - 1000 - 4096 < 2048 summed
        assert lease is not None, reason
        assert lease.concurrent is None  # only its own ancestor: the lone rule
        lease.release()
    with held_lane(sched, "cpu", holder_record(4096, proto=3)):  # an unrelated holder: summed
        lanes.log_acquire(sched, os.getpid())
        lease, reason = take(here, sched, new_waiter(here, "U", ram=1000, gpu=True), 7000)
        assert lease is None and "committed 4096 MB" in reason, reason


def test_a_third_holders_ram_still_holds_a_nested_job(here, sched) -> None:
    """With a third, unrelated holder the floor holds after its RAM (the ancestor's is left out)."""
    sched.host.write_config(BOTH)
    with held_lane(sched, "cpu", parent_holder(sched, 4096)):
        lanes.log_acquire(sched, os.getpid())
        with held_lane(sched, "cpu2", holder_record(3000, lane="cpu2", proto=3)):
            waiter = new_waiter(here, "N", ram=1000, gpu=True)
            lease, reason = take(here, sched, waiter, 7000)
            assert lease is None
            assert reason == "MemAvailable 7000 MB - committed 3000 MB < 6144 MB"


def test_the_ancestor_holder_is_the_one_the_job_descends_from(here, sched) -> None:
    """`_ancestor_holder` names the live holder above the process, else None."""
    mine = parent_holder(sched)
    stranger = holder_record(500, pid=os.getpid())  # this process is not its own ancestor
    assert here._ancestor_holder(new_waiter(here, "N"), [stranger, mine]) is mine
    assert here._ancestor_holder(new_waiter(here, "N"), [stranger, None]) is None


# ------------------------------------------------------------------------ (d) the child wait


@pytest.mark.parametrize(
    ("caller", "seen"), [(None, "30"), ("3600", "30"), ("30", "30"), ("5", "5")],
    ids=["unset", "longer", "same", "lower"],
)  # fmt: skip
def test_a_cpu2_holders_child_waits_30_s_at_most(sched, caller, seen) -> None:
    """R362 d: as a GPU lane's child does, since an older kit cannot read a cpu2 record."""
    sched.host.write_config(BOTH)
    if caller is None:
        sched.monkeypatch.delenv("HACF_HEAVY_WAIT_S")
    else:
        sched.monkeypatch.setenv("HACF_HEAVY_WAIT_S", caller)
    first, done, _ = running(sched, "job-a", "cpu")
    out = sched.host.base / "wait.json"
    cpu2 = lanes.record_file(sched, "cpu2")
    code = (
        "import json, os, pathlib\n"
        "seen = {'wait': os.environ.get('HACF_HEAVY_WAIT_S'),\n"
        f"        'cpu2': pathlib.Path({str(cpu2)!r}).exists()}}\n"
        f"pathlib.Path({str(out)!r}).write_text(json.dumps(seen))\n"
    )
    result = finish(sched.job("job-b", "--wait-s", "5", command=[PY, "-c", code]))
    done.touch()
    assert finish(first)[0] == 0
    assert result[0] == 0, result[2]
    assert json.loads(out.read_text()) == {"wait": seen, "cpu2": True}


def test_the_child_wait_keeps_its_name_and_value(here) -> None:
    """The constant is not renamed or changed; its comment says which lanes it covers."""
    assert here.GPU_CHILD_WAIT_S == 30
    assert "cpu2" in Path(here.__file__).read_text().split("GPU_CHILD_WAIT_S = 30", 1)[0][-300:]


def test_the_usage_text_says_a_nested_job_is_never_held_by_its_holder(here) -> None:
    """R368: one sentence."""
    assert "nested in a holder" in here.__doc__
