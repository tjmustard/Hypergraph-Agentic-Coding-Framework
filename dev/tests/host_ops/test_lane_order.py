"""Tests of the per-lane order (OPR.99.0.22.5).

With `heavy_lanes: 2` each lane orders, backfills and reserves on its own; a reserved head short of
RAM or swap holds both lanes; a ticket below a lane holder never reserves. Every test runs on
conftest.py's isolated host: temp state and lock, a fake `nvidia-smi`, a fake `rig` and the P129
guard. Only these tests' own temp host.yml ever sets `heavy_lanes: 2`.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import subprocess
import sys

import pytest

from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler

PY = sys.executable
sched = scheduler.sched
here = must_fix.here
new_waiter, put_ticket = must_fix.new_waiter, must_fix.put_ticket
held_lane, holder_record, take = lanes.held_lane, lanes.holder_record, lanes.take
RAM_BLOCKED = {"kind": "ram", "reason": "short"}


@pytest.fixture(autouse=True)
def two_lanes(sched) -> None:
    """This test's own temp host.yml turns the lanes on."""
    sched.host.write_config(lanes.TWO)


def v2(sched, job: str, *, gpu: bool = False, **kwargs: object) -> str:
    """A queue ticket as this kit writes it: with its lane."""
    return put_ticket(sched, job, gpu=gpu, lane="gpu" if gpu else "cpu", **kwargs)


def waits_behind(tool, sched, mine: str, mem: int = 16000) -> str | None:
    """The job `_behind` makes `mine` wait for, in its lane's order; None when it may go."""
    tickets = tool.waiting_tickets(sched.host.state, sched.lock)
    (ticket,) = [t for t in tickets if t.name == mine]
    # The base's `_behind` takes no lane: passed only where it is taken, so a red run there shows
    # what the base decides rather than a TypeError.
    extra = {}
    if "lane" in inspect.signature(tool._behind).parameters:
        extra["lane"] = "gpu" if ticket.gpu else "cpu"
    ahead = tool._behind(mine, tickets, mem, tool.load_config()[0], False, **extra)
    return None if ahead is None else ahead.job


@contextlib.contextmanager
def child_process():
    """A live process below this one."""
    child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    try:
        yield child.pid
    finally:
        child.kill()
        child.wait()


# ----------------------------------------------------------------------- MR 1: one order per lane


def test_a_ticket_says_its_lane(here, sched) -> None:
    """R286: a waiter writes `lane`; a ticket without one is a v1 client's (R283)."""
    for job, gpu in (("C", False), ("G", True)):
        new_waiter(here, job, gpu=gpu).publish(None, here.load_config()[0])
    assert {job: t["lane"] for job, t in sched.tickets().items()} == {"C": "cpu", "G": "gpu"}


@pytest.mark.parametrize("head_gpu", [True, False], ids=["gpu-head", "cpu-head"])
def test_a_lane_backfills_past_the_other_lanes_head(here, sched, head_gpu: bool) -> None:
    """A head that does not fit holds nothing in the other lane, even once an older one could."""
    v2(sched, "H", gpu=head_gpu, ram=14000, minutes=1, blocked=RAM_BLOCKED)
    mine = v2(sched, "B", gpu=not head_gpu)
    assert waits_behind(here, sched, mine, mem=12000) is None
    v2(sched, "H", gpu=head_gpu, ram=100, minutes=30)  # now it fits and is reserved
    assert waits_behind(here, sched, mine, mem=12000) is None


def test_a_lane_keeps_todays_reservation_and_backfill(here, sched) -> None:
    """Within a lane: a reserved head holds the tickets behind it, a young short one does not."""
    v2(sched, "H", ram=100, minutes=30)
    mine = v2(sched, "B")
    assert waits_behind(here, sched, mine) == "H"
    v2(sched, "H", ram=14000, minutes=1, blocked=RAM_BLOCKED)
    assert waits_behind(here, sched, mine, mem=12000) is None


def test_a_v1_ticket_is_in_both_lane_orders(here, sched) -> None:
    """R283: with no `lane` key, an older fitting ticket holds both lanes' younger ones."""
    put_ticket(sched, "V", minutes=2)
    for gpu in (False, True):
        assert waits_behind(here, sched, v2(sched, f"B{gpu}", gpu=gpu)) == "V"


# ------------------------------------------------------------------------ MR 2: holders' tickets


def test_the_gpu_holders_own_ticket_does_not_order_its_lane_or_any(here, sched) -> None:
    """F8: the GPU holder's ticket is excluded, as the CPU holder's is."""
    v2(sched, "H", gpu=True, minutes=30)
    waiting_gpu, waiting_cpu = v2(sched, "G", gpu=True), v2(sched, "C")
    with held_lane(sched, "gpu", holder_record(lane="gpu")):  # its ticket is H.json
        order = [t.job for t in here.waiting_tickets(sched.host.state, sched.lock)]
        assert sorted(order) == ["C", "G"]
        assert waits_behind(here, sched, waiting_gpu) is None
        assert waits_behind(here, sched, waiting_cpu) is None


def test_the_gpu_holders_ticket_does_not_hold_a_cpu_job(here, sched) -> None:
    """End to end through `_take`: a younger CPU job joins the GPU holder."""
    v2(sched, "H", gpu=True, minutes=30)
    with held_lane(sched, "gpu", holder_record(1000, lane="gpu")):
        lease, reason = take(here, sched, new_waiter(here, "C", ram=1000), 16000)
        assert lease is not None, reason
        lease.release()


def test_a_gpu_holders_own_use_does_not_make_the_next_gpu_head_unfit(here, sched) -> None:
    """R271 with two lanes: the GPU holder is a HACF holder, for its RAM and its GPU use."""
    sched.host.smi.set(util=(95,))
    config = here.load_config()[0]
    head = v2(sched, "G", gpu=True, ram=100, minutes=30)
    with held_lane(sched, "gpu", holder_record(1000, lane="gpu")):
        (ticket,) = [t for t in here.live_tickets(sched.host.state) if t.name == head]
        fit = here._HostFit(config, 16000, sched.host.state, sched.lock)
        assert fit.unfit(ticket) is None
        assert here._holder_tree(sched.lock)


# --------------------------------------------------------------------- MR 3: the cross-lane freeze


@pytest.mark.parametrize("kind", ["ram", "swap"])
@pytest.mark.parametrize("head_gpu", [False, True], ids=["cpu-head", "gpu-head"])
def test_a_reserved_head_short_of_ram_or_swap_holds_both_lanes(
    here, sched, kind: str, head_gpu: bool
) -> None:
    """R282: no lane admits, not even an older ticket of the other lane."""
    older = v2(sched, "older", gpu=not head_gpu, minutes=40)
    v2(sched, "H", gpu=head_gpu, ram=100, minutes=30, blocked={"kind": kind})
    for gpu in (False, True):
        assert waits_behind(here, sched, v2(sched, f"B{gpu}", gpu=gpu)) in ("H", "older")
    assert waits_behind(here, sched, older) == "H"


def test_a_reserved_head_short_of_gpu_holds_the_gpu_lane_only(here, sched) -> None:
    """R282."""
    v2(sched, "H", gpu=True, ram=100, minutes=30, blocked={"kind": "gpu"})
    assert waits_behind(here, sched, v2(sched, "G", gpu=True)) == "H"
    assert waits_behind(here, sched, v2(sched, "C")) is None


def test_a_head_not_yet_reserved_holds_no_other_lane(here, sched) -> None:
    """A ram-blocked head freezes nothing until it is reserved."""
    v2(sched, "H", ram=100, minutes=1, blocked=RAM_BLOCKED)
    assert waits_behind(here, sched, v2(sched, "G", gpu=True)) is None


def test_the_freeze_reaches_a_take(here, sched) -> None:
    """Through `_take`: the GPU lane is free and the job fits, but the CPU head holds it."""
    v2(sched, "H", ram=100, minutes=30, blocked=RAM_BLOCKED)
    lease, reason = take(here, sched, new_waiter(here, "G", gpu=True), 16000)
    assert lease is None and reason.startswith("queued behind H "), reason


def test_an_unfit_head_freezes_nothing_and_keeps_index_0(here, sched) -> None:
    """The 12-01 head: 10,240 MB on 12,262 available is never reserved."""
    v2(sched, "H", ram=10240, minutes=30, blocked=RAM_BLOCKED)
    for gpu in (False, True):
        assert waits_behind(here, sched, v2(sched, f"B{gpu}", gpu=gpu), mem=12262) is None
    assert here.waiting_tickets(sched.host.state, sched.lock)[0].job == "H"


def test_a_reserved_v1_head_holds_both_lanes(here, sched) -> None:
    """R283: whatever it says it is blocked on."""
    put_ticket(sched, "V", minutes=30)
    for gpu in (False, True):
        assert waits_behind(here, sched, v2(sched, f"B{gpu}", gpu=gpu)) == "V"


def test_a_reserved_v1_head_holds_a_ticket_that_cannot_reserve_ahead_of_it(here, sched) -> None:
    """The freeze, beyond the order: an older GPU ticket that is unfit does not go either."""
    older = v2(sched, "unfit", gpu=True, ram=14000, minutes=40)
    put_ticket(sched, "V", minutes=30)
    assert waits_behind(here, sched, older, mem=12000) == "V"


@pytest.mark.parametrize("blocked", [None, RAM_BLOCKED], ids=["fits", "short"])
def test_a_v1_ticket_behind_an_older_ticket_does_not_hold_it(here, sched, blocked) -> None:
    """P180: a v1 client waits behind the older ticket, so holding that one would deadlock both."""
    older = v2(sched, "G", gpu=True, minutes=40)
    put_ticket(sched, "V", minutes=30, blocked=blocked)
    assert waits_behind(here, sched, older) is None
    assert waits_behind(here, sched, v2(sched, "C")) == "V"


# ----------------------------------------------------------------------- MR 4: below a lane holder


@pytest.mark.parametrize("kind", [None, "ram"])
def test_a_ticket_below_a_lane_holder_never_reserves_or_freezes(here, sched, kind) -> None:
    """R284: it keeps its place, holds no reservation and freezes no lane."""
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:  # holder: this process
        extra = {"blocked": {"kind": kind}} if kind else {}
        nested = v2(sched, "nested", pid=pid, ram=100, minutes=30, **extra)
        assert waits_behind(here, sched, v2(sched, "G", gpu=True)) is None
        order = here.waiting_tickets(sched.host.state, sched.lock)
        assert order[0].name == nested
        if kind:  # one that says it is short does not hold its own lane either
            assert waits_behind(here, sched, v2(sched, "C")) is None


def test_the_next_ticket_reserves_instead_of_a_nested_one(here, sched) -> None:
    """R284: as for an unfit head, the reservation passes to the next."""
    with held_lane(sched, "cpu", holder_record()), child_process() as pid:
        v2(sched, "nested", pid=pid, minutes=40, blocked=RAM_BLOCKED)
        v2(sched, "next", minutes=30, ram=100, blocked=RAM_BLOCKED)  # H.json is the holder's
        assert waits_behind(here, sched, v2(sched, "G", gpu=True)) == "next"


# ----------------------------------------------------------------------------- one lane: as before


def test_with_one_lane_a_nested_ticket_and_a_blocked_head_decide_as_before(here, sched) -> None:
    """MR 1-4 are two-lane rules: with one lane there is one order, and a nested ticket reserves."""
    sched.host.write_config("heavy_lanes: 1\n")
    with child_process() as pid:
        sched.lock.parent.mkdir(parents=True, exist_ok=True)
        lanes.record_file(sched, "cpu").write_text(json.dumps(holder_record()))
        v2(sched, "nested", pid=pid, gpu=True, minutes=30, ram=100, blocked=RAM_BLOCKED)
        mine = v2(sched, "C")
        tickets = here.waiting_tickets(sched.host.state, sched.lock)
        ahead = here._behind(mine, tickets, 16000, here.load_config()[0], False)
        assert ahead is not None and ahead.job == "nested"


# --------------------------------------------------------------------------------- unfit watching


def test_each_lanes_unfit_head_is_watched(here, sched) -> None:
    """R271 per lane: a GPU head behind a fitting CPU head still gets its line and its clock."""
    v2(sched, "C", minutes=5)
    waiter = new_waiter(here, "G", gpu=True, ram=14000, minutes=1)
    with held_lane(sched, "gpu", holder_record(lane="gpu")):
        lease, _ = take(here, sched, waiter, 12000)
    assert lease is None
    assert waiter.unfit_line is not None and waiter.unfit_line.startswith("G: cannot start")
    assert "unfit_since" in json.loads(waiter.path.read_text())
