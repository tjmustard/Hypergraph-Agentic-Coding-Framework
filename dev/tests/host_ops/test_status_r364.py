"""Tests of how status names the runs-alone rule, R364 (OPR.99.0.31.5).

A job held because its rig had an over-budget release in the last 7 days is a `ram` block, as three
RAM refusals are. Status names the rule and its until-time; `kind`, `reason` and every admission
decision are unchanged. Every test runs on conftest.py's isolated host with a synthetic
heavy-job.log; nothing is the real host.
"""

from __future__ import annotations

import contextlib
import json
import re
import types
from datetime import timedelta
from pathlib import Path

import pytest

from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_real_ram as ram
from . import test_scheduler as scheduler
from . import test_status_view as view
from . import test_swap_status as swapping

sched = scheduler.sched
here = must_fix.here
new_waiter, put_ticket = must_fix.new_waiter, must_fix.put_ticket
take, held_lane, holder_record = lanes.take, lanes.held_lane, lanes.holder_record
ago, over, write_log, TIME = ram.ago, ram.over, ram.write_log, ram.TIME
TWO = lanes.TWO
UNKNOWN = "over-budget history unknown"


def hold(tool, sched, waiter, mem: int = 64000) -> str:
    """One `_take` that must be refused; its reason."""
    lease, reason = take(tool, sched, waiter, mem)
    assert lease is None, "admitted"
    return reason


def joining(tool, sched):
    """A GPU job of `rig-x`, to join a CPU holder."""
    return new_waiter(tool, "B", ram=1000, gpu=True, rig="rig-x")


def two_days_ago(sched) -> str:
    """A log with an over-budget release of `rig-x` 2 days ago; when its 7 days end."""
    when = ago(days=2)
    write_log(sched, over(when))
    return (when + timedelta(days=7)).strftime(TIME)


def status_texts(sched) -> tuple[str, str, dict, dict]:
    """`job status` and `status` as text, and the queue entry of each JSON form."""
    sched.host.rig.running("rig-x")
    texts = []
    for argv in (("job", "status"), ("status",)):
        done = view.cli(*argv)
        assert done.returncode == 0, done.stderr
        # `status` prints the path of the status.md it wrote
        texts.append(Path(done.stdout.strip()).read_text() if argv == ("status",) else done.stdout)
    report, _ = view.report_of(view.cli("status", "--json"))
    return texts[0], texts[1], sched.status()["queue"][0], report["queue"][0]


def queue_line(text: str, job: str = "B") -> str:
    """The one queue line of `job`."""
    (line,) = [x for x in text.splitlines() if f" {job} (" in x and "waiting" in x]
    return line


# ------------------------------------------------------------------------------ T1, T2: R364


def test_a_job_r364_holds_shows_the_rule_and_its_until_time(here, sched) -> None:
    """T1: the ticket holds the rule; both status forms name it; `blocked` stays `ram`."""
    sched.host.write_config(TWO)
    until = two_days_ago(sched)
    with held_lane(sched, "cpu", holder_record(500)):
        reason = hold(here, sched, joining(here, sched))
        assert reason.endswith(f"; it runs alone until {until}"), reason
        assert sched.tickets()["B"]["blocked"] == {
            "kind": "ram", "reason": reason, "rule": "R364", "until": until,
        }  # fmt: skip
        job_text, host_text, job_entry, host_entry = status_texts(sched)
    for text in (job_text, host_text):
        line = queue_line(text)
        print(line)
        assert line.endswith(f" [gpu, blocked: runs alone (R364) until {until}]"), line
    for entry in (job_entry, host_entry):
        assert entry["blocked"] == "ram"
        assert (entry["blocked_rule"], entry["blocked_until"]) == ("R364", until)


def test_an_unreadable_log_shows_the_history_as_unknown(here, sched) -> None:
    """T2: no until-time can be given."""
    sched.host.write_config(TWO)
    sched.lock.with_suffix(".log").mkdir(parents=True)  # a directory cannot be read
    with held_lane(sched, "cpu", holder_record(500)):
        assert hold(here, sched, joining(here, sched)) == UNKNOWN
        assert sched.tickets()["B"]["blocked"] == {
            "kind": "ram", "reason": UNKNOWN, "rule": "R364", "until": None,
        }  # fmt: skip
        job_text, host_text, job_entry, _ = status_texts(sched)
    for text in (job_text, host_text):
        line = queue_line(text)
        print(line)
        assert line.endswith(f" [gpu, blocked: runs alone (R364), {UNKNOWN}]"), line
    assert (job_entry["blocked"], job_entry["blocked_until"]) == ("ram", None)


def test_the_one_lane_queue_line_names_the_rule_too(sched) -> None:
    """With one lane `status` has its own queue line."""
    until = "2099-01-02T03:04:05Z"
    put_ticket(
        sched, "B", rig="rig-x",
        blocked={"kind": "ram", "reason": "r", "rule": "R364", "until": until},
    )  # fmt: skip
    sched.host.rig.running("rig-x")
    line = queue_line(Path(view.cli("status").stdout.strip()).read_text())
    assert line.endswith(f" s, blocked: runs alone (R364) until {until}"), line


# ------------------------------------------------------------------------- T3: the other kinds


def test_a_ram_shortfall_still_shows_ram(here, sched) -> None:
    """T3: no rule, no until-time, the same words as before."""
    sched.host.write_config(TWO)
    with held_lane(sched, "cpu", holder_record(500)):
        reason = hold(here, sched, joining(here, sched), mem=2000)
        assert sched.tickets()["B"]["blocked"] == {"kind": "ram", "reason": reason}
        job_text, host_text, job_entry, _ = status_texts(sched)
    for text in (job_text, host_text):
        assert queue_line(text).endswith(" [gpu, blocked: ram]"), text
    assert (job_entry["blocked_rule"], job_entry["blocked_until"]) == (None, None)


@pytest.mark.parametrize("first", ["ram", "r364"])
def test_a_ticket_moving_between_ram_and_r364_is_rewritten(here, sched, first) -> None:
    """T3: same kind, another rule, so `publish` must write; keys others added are kept."""
    sched.host.write_config(TWO)
    two_days_ago(sched)
    waiter = joining(here, sched)
    mems = {"ram": 2000, "r364": 64000}
    second = "r364" if first == "ram" else "ram"
    with held_lane(sched, "cpu", holder_record(500)):
        hold(here, sched, waiter, mems[first])
        assert sched.tickets()["B"]["blocked"].get("rule") == ("R364" if first == "r364" else None)
        must_fix.edit_ticket(sched, "B", added="by another kit")
        hold(here, sched, waiter, mems[second])
        ticket = sched.tickets()["B"]
    assert ticket["blocked"].get("rule") == ("R364" if second == "r364" else None)
    assert ticket["blocked"]["kind"] == "ram"
    assert ticket["added"] == "by another kit"


# ------------------------------------------------------- T3b: the ticket follows the until-time


def test_a_later_release_moves_the_until_time(here, sched) -> None:
    """Same kind and rule, a newer over-budget release: the ticket takes its until-time."""
    sched.host.write_config(TWO)
    first = two_days_ago(sched)
    waiter = joining(here, sched)
    with held_lane(sched, "cpu", holder_record(500)):
        hold(here, sched, waiter)
        assert sched.tickets()["B"]["blocked"]["until"] == first
        enqueued = sched.tickets()["B"]["enqueued_at"]
        when = ago(days=1)
        later = (when + timedelta(days=7)).strftime(TIME)
        write_log(sched, over(ago(days=2)), over(when))
        hold(here, sched, waiter)
        job_text, host_text, job_entry, _ = status_texts(sched)
    assert job_entry["blocked_until"] == later != first
    assert sched.tickets()["B"]["enqueued_at"] == enqueued
    for text in (job_text, host_text):
        assert f"blocked: runs alone (R364) until {later}]" in queue_line(text), text


def test_a_history_that_becomes_readable_gives_the_until_time(here, sched) -> None:
    """Unknown, then known: the ticket is rewritten."""
    sched.host.write_config(TWO)
    log = sched.lock.with_suffix(".log")
    log.mkdir(parents=True)
    waiter = joining(here, sched)
    with held_lane(sched, "cpu", holder_record(500)):
        assert hold(here, sched, waiter) == UNKNOWN
        enqueued = sched.tickets()["B"]["enqueued_at"]
        log.rmdir()
        until = two_days_ago(sched)
        hold(here, sched, waiter)
        job_text, _, job_entry, _ = status_texts(sched)
    assert job_entry["blocked_until"] == until
    assert sched.tickets()["B"]["enqueued_at"] == enqueued
    assert f"blocked: runs alone (R364) until {until}]" in queue_line(job_text)


# -------------------------------------------------------------- T3c: the held line names R364


@pytest.mark.parametrize(
    ("detail", "why"),
    [
        ({"rule": "R364", "until": "2099-01-02T03:04:05Z"},
         "runs alone (R364) until 2099-01-02T03:04:05Z"),
        ({"rule": "R364", "until": None}, f"runs alone (R364), {UNKNOWN}"),
        ({}, "short of ram"),
    ],
    ids=["r364", "r364-unknown", "ram"],
)  # fmt: skip
def test_the_both_lanes_held_line_names_the_heads_rule(sched, detail, why) -> None:
    """A reserved, blocked head freezes both lanes; only an R364 head reads differently."""
    sched.host.write_config(TWO)
    put_ticket(
        sched, "H", rig="rig-x", ram=100, lane="cpu", minutes=120,
        blocked={"kind": "ram", "reason": "r", **detail},
    )  # fmt: skip
    job_text, host_text, _, _ = status_texts(sched)
    wanted = f"both lanes held for H (rig-x, tier 0): {why}"
    held = sched.status()["lanes_held"]
    print(held)
    assert held == wanted
    for text in (job_text, host_text):
        assert wanted in [x.rstrip() for x in text.splitlines()], text  # status.md pads


# --------------------------------------------------------------- T4: admission is unchanged

# name: (config, log, MemAvailable, the CPU holder's record or None, the expected decision)
DECISIONS = {
    "no history": (TWO, "none", 64000, {}, ("admitted", None)),
    "beside a holder, short": (TWO, "none", 2000, {}, ("waits", "ram")),
    "beside a holder, under the floor": (TWO, "none", 7000, {"ram": 3000}, ("waits", "ram")),
    "beside a peaked holder": (TWO, "none", 64000, {"peak_mb": 900}, ("waits", "ram")),
    "beside a holder, swap unknown": (swapping.GUARDED, "none", 64000, {}, ("waits", "swap")),
    "over budget 2 days ago": (TWO, "recent", 64000, {}, ("waits", "ram")),
    "over budget, and short": (TWO, "recent", 2000, {}, ("waits", "ram")),
    "unreadable log": (TWO, "unreadable", 64000, {}, ("waits", "ram")),
    "over budget 8 days ago": (TWO, "old", 64000, {}, ("admitted", None)),
    "another rig over budget": (TWO, "other", 64000, {}, ("admitted", None)),
    "alone, over budget": (TWO, "recent", 64000, None, ("admitted", None)),
    "alone, under the floor": (TWO, "recent", 100, None, ("waits", "ram")),
}  # fmt: skip


def decide(
    module: types.ModuleType, sched, monkeypatch, root: Path, name: str
) -> tuple[str, str | None, str]:
    """One `_take` of `module` on a fresh state dir and lock: what, its kind and its reason."""
    config, history, mem, holder, _ = DECISIONS[name]
    sched.host.write_config(config)
    monkeypatch.setenv("HACF_HOST_STATE_DIR", str(root / "state"))
    monkeypatch.setenv("HACF_HEAVY_LOCK_PATH", str(root / "heavy-job.lock"))
    sched.lock = root / "heavy-job.lock"
    root.mkdir(parents=True)
    releases = {"recent": {"days": 2}, "old": {"days": 8}, "other": {"days": 2}}
    if history == "unreadable":
        sched.lock.with_suffix(".log").mkdir()
    elif history != "none":
        rig = "rig-y" if history == "other" else "rig-x"
        write_log(sched, over(ago(**releases[history]), rig=rig))
    record = None if holder is None else holder_record(**{"ram": 500, **holder})
    with held_lane(sched, "cpu", record) if record else contextlib.nullcontext():
        waiter = new_waiter(module, "B", ram=1000, gpu=True, rig="rig-x")
        lease, reason = take(module, sched, waiter, mem)
        if lease is not None:
            lease.release()
            return "admitted", None, ""
        path = root / "state" / "queue" / waiter.name
        return "waits", json.loads(path.read_text())["blocked"]["kind"], reason


def test_every_decision_and_kind_is_as_before(here, sched, monkeypatch) -> None:
    """T4: the sequence pinned from the behaviour before this change."""
    base = sched.host.base / "decisions"
    got = {}
    for number, name in enumerate(DECISIONS):
        what, kind, reason = decide(here, sched, monkeypatch, base / str(number), name)
        got[name] = what, kind
        # with -s, one line per decision: a run on another copy of the tool can be compared
        print(f"decision {name}: {what} {kind} | {re.sub(r'[0-9-]+T[0-9:]+Z', '<t>', reason)}")
    assert got == {name: case[4] for name, case in DECISIONS.items()}


# ------------------------------------------------------------------------------ T5: mixed kits


def test_a_ticket_without_a_rule_renders_as_before(sched) -> None:
    """T5: an older kit's ticket."""
    put_ticket(sched, "B", rig="rig-x", lane="cpu", blocked={"kind": "ram", "reason": "r"})
    sched.host.write_config(TWO)
    job_text, host_text, job_entry, _ = status_texts(sched)
    for text in (job_text, host_text):
        assert queue_line(text).endswith(" [cpu, blocked: ram]"), text
    assert (job_entry["blocked_rule"], job_entry["blocked_until"]) == (None, None)


@pytest.mark.parametrize(
    ("extra", "rule", "until"),
    [
        ({"rule": "R364", "until": "2099-01-02T03:04:05Z"}, "R364", "2099-01-02T03:04:05Z"),
        ({"rule": "R364", "until": None}, "R364", None),
        ({"rule": 364, "until": ["x"]}, None, None),
        ({}, None, None),
    ],
    ids=["both", "unknown-history", "not-strings", "older-kit"],
)
def test_a_ticket_keeps_its_kind_whatever_the_rule(here, sched, extra, rule, until) -> None:
    """T5: `blocked` stays the kind string; the two new fields hold strings or None."""
    put_ticket(sched, "B", blocked={"kind": "ram", "reason": "r", **extra})
    data = sched.tickets()["B"]
    data.pop("file")
    ticket = here._ticket("B.json", data)
    assert (ticket.blocked, ticket.rule, ticket.until) == ("ram", rule, until)
