"""Tests of the two-lane scheduler beside older kits (OPR.99.0.22.6).

Every lock case runs against the v0.6.8 and the v0.6.9 scheduler files, read from git by commit,
checked by sha256 and run as real processes (a v1 client). A v1 client nested under a GPU-lane job
stops waiting after the 30 s that job's environment sets. Every process runs on conftest.py's
isolated host: temp state, lock and config, a fake `nvidia-smi` and a fake meminfo. Only these
tests' own temp host.yml ever sets `heavy_lanes: 2`.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from . import test_lanes as lanes
from . import test_must_fix as must_fix
from . import test_scheduler as scheduler
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
here, leases = must_fix.here, lanes.leases
finish, still_waiting, wait_for = scheduler.finish, scheduler.still_waiting, scheduler.wait_for

# (commit, sha256 of its openrig/hacf/bin/hacf-host.py): never a tag.
REFERENCES = {
    "v0.6.8": (
        "64bdb0fa9092d6696c32dea165b6ce105dab07ae",
        "47bb3bf0b5cc0c042c5683b84b7fa902e7a43f44fe07d803d52b5f1764b196c0",
    ),
    "v0.6.9": lanes.V069,
    "v0.6.11": (
        "07fe11184bb7fb97bd2c795897fd9bc65afcf839",
        "de7b386545ef14cb80cfe2c279759f3b061f5ca6830814ff245ed5f8c14d9138",
    ),
    "v0.6.12": lanes.V0612,
}
# The kits with no lanes: the old-holder tests below hold the legacy lock exclusively, a premise
# that v0.6.11 and v0.6.12 (which have lanes) do not share. They are LANE_KITS, below.
PRE_LANE = ("v0.6.8", "v0.6.9")
SEAMS = ("HACF_HEAVY_LOCK_PATH", "HACF_HOST_STATE_DIR", "XDG_STATE_HOME", "XDG_CONFIG_HOME")
MEM_MB = 16384  # `sched`'s MemAvailable
# --ram-mb of a head that needs 10 MB more than is available (ram + the 2,048 MB reserve): its own
# v1 client says it is short of RAM, while v2 adds the holder's RSS back and judges that it fits.
SHORT_MB = MEM_MB + 10 - 2048


@pytest.fixture(autouse=True)
def two_lanes(sched) -> None:
    """This test's own temp host.yml turns the lanes on."""
    sched.host.write_config(lanes.TWO)


@pytest.fixture(params=PRE_LANE)
def old(request: pytest.FixtureRequest, sched, tmp_path: Path) -> Path:
    """A reference scheduler written from git under tmp_path; a sha mismatch fails the test."""
    commit, sha = REFERENCES[request.param]
    source = subprocess.run(
        ["git", "show", f"{commit}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert hashlib.sha256(source).hexdigest() == sha
    # An older file has no dev-copy refusal: only these seams keep it off the live lock.
    for name in SEAMS:
        assert Path(os.environ[name]).is_relative_to(tmp_path), name
    path = tmp_path / f"hacf-host-{request.param}.py"
    path.write_bytes(source)
    return path


def old_argv(old: Path, sched, name: str, *flags: str, command: list[str] | None = None):
    """The argv of the old kit's `job run`; the default command records the name."""
    command = command or sched.record(name)
    return [PY, str(old), "job", "run", "--job", name, *flags, "--", *command]


def until(sched, name: str) -> tuple[list[str], Path]:
    """A command that records `name`, then runs until the returned file exists (at most 60 s)."""
    done = sched.host.base / f"{name}.done"
    code = (
        "import pathlib, time\n"
        f"open({str(sched.marker)!r}, 'a').write({name!r} + '\\n')\n"
        f"p = pathlib.Path({str(done)!r})\n"
        "end = time.monotonic() + 60\n"
        "while not p.exists() and time.monotonic() < end: time.sleep(0.02)\n"
    )
    return [PY, "-c", code], done


def lane_holder(sched, lane: str, *flags: str) -> tuple[subprocess.Popen, Path]:
    """A job of this kit holding `lane` until the returned file exists."""
    command, done = until(sched, "holder")
    gpu = ("--gpu",) if lane == "gpu" else ()
    proc = sched.job("holder", *gpu, *flags, command=command)
    wait_for(lambda: sched.ran() == ["holder"])
    assert lanes.read_json(lanes.record_file(sched, lane))["job"] == "holder"
    return proc, done


def acquired(sched) -> list[str]:
    """The jobs of the log's acquire lines, in order."""
    return [line.split()[3].removeprefix("job=") for line in lanes.log_lines(sched, "acquire")]


# ----------------------------------------------------------------- MR 1: the GPU child's short wait


@pytest.mark.parametrize(
    ("config", "flags", "caller", "seen"),
    [
        (lanes.TWO, ("--gpu",), None, "30"),
        (lanes.TWO, ("--gpu",), "3600", "30"),
        (lanes.TWO, ("--gpu",), "30", "30"),
        (lanes.TWO, ("--gpu",), "5", "5"),
        (lanes.TWO, ("--gpu",), "soon", "30"),
        (lanes.TWO, (), None, None),
        (lanes.TWO, (), "3600", "3600"),
        ("", ("--gpu",), None, None),
        ("heavy_lanes: 1\n", ("--gpu",), "3600", "3600"),
    ],
    ids=[
        "gpu-unset", "gpu-longer", "gpu-same", "gpu-lower", "gpu-unreadable",
        "cpu-unset", "cpu-set", "one-lane-unset", "one-lane-set",
    ],
)  # fmt: skip
def test_the_gpu_lanes_child_waits_30_s_at_most(sched, config, flags, caller, seen) -> None:
    """R284: only a GPU-lane child's environment changes, and a lower value of the caller stays."""
    sched.host.write_config(config)
    if caller is None:
        sched.monkeypatch.delenv("HACF_HEAVY_WAIT_S")
    else:
        sched.monkeypatch.setenv("HACF_HEAVY_WAIT_S", caller)
    out = sched.host.base / "wait.json"
    code = (
        "import json, os, pathlib\n"
        f"pathlib.Path({str(out)!r}).write_text(json.dumps(os.environ.get('HACF_HEAVY_WAIT_S')))\n"
    )
    done = finish(sched.job("j", *flags, "--wait-s", "5", command=[PY, "-c", code]))
    assert done[0] == 0, done[2]
    assert json.loads(out.read_text()) == seen


# ------------------------------------------------------------------------- MR 3: both lock orders


@pytest.mark.parametrize("lane", ["cpu", "gpu"])
def test_an_old_holder_holds_a_new_arrival_in_either_lane(sched, old, lane) -> None:
    """The old kit's EX on the legacy lock fails the new kit's SH until it is released."""
    command, done = until(sched, "old")
    holder = sched.start(old_argv(old, sched, "old", command=command))
    wait_for(lambda: sched.ran() == ["old"])
    new = sched.job("new", *(("--gpu",) if lane == "gpu" else ()))
    sched.queued("new")
    still_waiting(new)
    assert sched.ran() == ["old"]
    done.touch()
    assert finish(holder)[0] == 0
    code, _, err = finish(new)
    assert code == 0, err
    assert "new waiting: lock held by old " in err, err
    assert sched.ran() == ["old", "new"]


@pytest.mark.parametrize("lane", ["cpu", "gpu"])
def test_a_new_lane_holder_holds_an_old_arrival_to_its_wait(sched, old, lane) -> None:
    """The new kit's SH on the legacy lock fails the old kit's EX: it waits, then exits 75."""
    holder, done = lane_holder(sched, lane)
    assert lanes.locked(sched.lock) and not lanes.locked(sched.lock, fcntl.LOCK_SH)  # held SH
    began = time.monotonic()
    code, _, err = finish(sched.start(old_argv(old, sched, "old", "--wait-s", "1")))
    assert code == 75, err
    assert time.monotonic() - began >= 1
    assert "old waiting: " in err and "host busy: " in err, err
    assert sched.ran() == ["holder"]
    done.touch()
    assert finish(holder)[0] == 0


# ------------------------------------------------------------------------ MR 3: a reserved v1 head


@pytest.mark.parametrize("reserved", [True, False], ids=["reserved", "not-yet"])
@pytest.mark.parametrize("held", ["cpu", "gpu"])
def test_a_reserved_old_head_freezes_both_lanes(sched, old, held, reserved) -> None:
    """R283: the free lane admits nothing past it; before the reservation it backfills."""
    holder, done = lane_holder(sched, held, "--ram-mb", "1000")
    head = sched.start(old_argv(old, sched, "head", "--ram-mb", str(SHORT_MB), "--wait-s", "20"))
    sched.queued("head")
    assert sched.tickets()["head"]["blocked"]["kind"] == "ram"
    if reserved:
        sched.backdate("head", 30)
    free = () if held == "gpu" else ("--gpu",)
    arrival = sched.job("arrival", *free, "--ram-mb", "1000", "--wait-s", "3")
    code, _, err = finish(arrival)
    if reserved:
        assert code == 75, err
        assert "queued behind head " in err, err
        assert sched.ran() == ["holder"]
    else:
        assert code == 0, err
        assert sched.ran() == ["holder", "arrival"]
    assert head.poll() is None
    done.touch()
    assert finish(holder)[0] == 0


def test_an_old_ticket_below_a_lane_holder_never_freezes(sched, old) -> None:
    """R284: the same short head, 30 minutes old, started inside the GPU holder: no reservation."""
    inner = old_argv(old, sched, "inner", "--ram-mb", str(SHORT_MB), "--wait-s", "20")
    holder = sched.job("holder", "--gpu", "--ram-mb", "1000", command=inner)
    sched.queued("inner")
    assert sched.tickets()["inner"]["blocked"]["kind"] == "ram"
    sched.backdate("inner", 30)
    code, _, err = finish(sched.job("arrival", "--ram-mb", "1000", "--wait-s", "3"))
    assert code == 0, err
    assert sched.ran() == ["arrival"]
    assert holder.poll() is None and "inner" in sched.tickets()


# ------------------------------------------------------------------------- MR 3: nested old jobs


def test_a_nested_old_job_under_a_cpu_lane_job_runs_in_place(sched, old) -> None:
    """Its token is the one in heavy-job.json: no ticket and no admission, as today."""
    inner = old_argv(old, sched, "inner", "--ram-mb", "999999", "--wait-s", "0")
    code, _, err = finish(sched.job("outer", "--wait-s", "5", command=inner))
    assert code == 0, err
    assert sched.ran() == ["inner"]
    assert acquired(sched) == ["outer"]


def test_a_nested_old_job_under_a_gpu_lane_job_gives_up_in_30_s(sched, old) -> None:
    """R284: its token is in no file it reads, so it queues; the inherited 30 s ends the wait."""
    sched.monkeypatch.delenv("HACF_HEAVY_WAIT_S")  # the test sets no wait for the nested job
    inner = old_argv(old, sched, "inner")
    began = time.monotonic()
    outer = sched.job("outer", "--gpu", "--wait-s", "5", command=inner)
    code, _, err = finish(outer, timeout=45)
    took = time.monotonic() - began
    print(f"the nested old job gave up after {took:.1f} s")
    assert code == 75, err
    assert 29 <= took <= 40
    assert "host busy: " in err, err
    assert sched.ran() == []
    assert acquired(sched) == ["outer"]


# ------------------------------------------------------------------------------- MR 3: one lane


@pytest.mark.parametrize("config", ["", "heavy_lanes: 1\n"], ids=["absent", "one"])
def test_with_one_lane_the_two_kits_alternate(sched, old, config) -> None:
    """EX against EX in both directions, as today."""
    sched.host.write_config(config)
    command, done = until(sched, "new")
    first = sched.job("new", command=command)
    wait_for(lambda: sched.ran() == ["new"])
    assert lanes.locked(sched.lock, fcntl.LOCK_SH)  # held EX
    command, release = until(sched, "old")
    second = sched.start(old_argv(old, sched, "old", command=command))
    sched.queued("old")
    still_waiting(second)
    assert sched.ran() == ["new"]
    done.touch()
    assert finish(first)[0] == 0
    wait_for(lambda: sched.ran() == ["new", "old"])
    assert lanes.locked(sched.lock, fcntl.LOCK_SH)
    third = sched.job("again", "--gpu")
    sched.queued("again")
    still_waiting(third)
    assert sched.ran() == ["new", "old"]
    release.touch()
    assert finish(second)[0] == 0
    code, _, err = finish(third)
    assert code == 0, err
    assert sched.ran() == ["new", "old", "again"]
    assert not lanes.lane_lock(sched, "cpu").exists()
    assert not lanes.lane_lock(sched, "gpu").exists()


# ------------------------------------------------------------------- `cpu2` beside lane kits

LANE_KITS = {"v0.6.11": REFERENCES["v0.6.11"], "v0.6.12": REFERENCES["v0.6.12"]}


@pytest.fixture(params=list(LANE_KITS))
def kit(request: pytest.FixtureRequest, sched, monkeypatch):
    """A two-lane reference scheduler as a module, with the lanes and `cpu_lanes` on."""
    sched.host.write_config(lanes.BOTH)
    return lanes.reference(sched, *LANE_KITS[request.param])


def test_cpu2_refuses_beside_a_lane_kit_holder(here, kit, sched, leases) -> None:
    """A lane kit's `cpu` holder is an older kit."""
    old = lanes.admit(kit, sched, leases, "old-cpu", ram=500)
    assert old.lane == "cpu"
    assert lanes.refused(here, sched, "job-b") == (
        f"holder {old.ticket.name} runs an older kit: its RAM is unknown"
    )


def test_a_lane_kit_reads_a_protocol_3_record_as_a_lane_holder(here, kit, sched, leases) -> None:
    """The new record is not taken for a v1 holder's."""
    lanes.admit(here, sched, leases, "job-a")
    record = lanes.read_json(lanes.record_file(sched, "cpu"))
    assert record["proto"] == 3
    assert not kit._is_v1(record)


# --------------------------------------------------- T-9: an older kit's job beside `cpu2`


def status(sched, *flags: str) -> str:
    """`job status` of the current kit."""
    code, out, err = finish(sched.start([PY, str(TOOL), "job", "status", *flags]))
    assert code == 0, err
    return out


def alarm_lines(sched) -> list[str]:
    """The log's mixed-kit alarm lines."""
    return [line for line in lanes.log_lines(sched, "alarm") if " mixed-kit " in line]


def running(sched, name: str, lane: str, *flags: str):
    """A job of this kit, a process of its own, holding `lane`: (process, release file, ticket)."""
    command, done = until(sched, name)
    proc = sched.job(name, "--ram-mb", "100", *flags, command=command)
    wait_for(lambda: name in sched.ran())
    record = lanes.read_json(lanes.record_file(sched, lane))
    assert record["job"] == name
    return proc, done, record["ticket"]


def caught(here, sched, old, lane: str, beside: str) -> None:
    """The reference holder `old` in `lane` is reported beside the `cpu2` ticket."""
    ticket = old.ticket.name
    assert here._mixed_kits(sched.lock) == [(ticket, lane, "older", beside)]
    said = (
        f"alarm: holder {ticket} in {lane} runs an older kit; "
        f"it was admitted without seeing cpu2 holder {beside}"
    )
    assert said in status(sched).splitlines()
    assert json.loads(status(sched, "--json"))["alarms"] == [
        {"ticket": ticket, "lane": lane, "kit": "older", "beside": beside}
    ]
    watcher = types.SimpleNamespace(lane="cpu2", lock=sched.lock)
    clock = -math.inf
    for now in (0.0, 10.0, 61.0):  # the cpu2 holder's `run_job` loop, on a fake clock
        clock = here._alarm_tick(watcher, clock, now)
    assert clock == 61.0
    (line,) = alarm_lines(sched)
    assert line.endswith(f" job={old.job} lane={lane} mixed-kit beside={beside}")
    assert f" alarm pid={os.getpid()} " in line


def test_an_old_kit_gpu_job_is_caught(here, kit, sched, leases) -> None:
    """U2: it joins `cpu` and `cpu2` holders unseen (the documented residual) and is reported."""
    running(sched, "job-a", "cpu")
    _, _, beside = running(sched, "job-b", "cpu2")
    old = lanes.admit(kit, sched, leases, "old-gpu", ram=100, gpu=True)
    assert old.lane == "gpu"
    caught(here, sched, old, "gpu", beside)


def test_an_old_kit_cpu_job_queues_behind_a_cpu2_ticket(here, kit, sched, leases) -> None:
    """U1 as the SPEC words it does not happen (P277).

    The older kit cannot see the `cpu2` record, so it reads the live `cpu2` ticket as a waiting
    head of its own class and queues behind it. It is admitted only once `cpu2` ends; nothing
    joins unseen and `_mixed_kits` stays empty.
    """
    first, done_a, _ = running(sched, "job-a", "cpu")
    second, done_b, _ = running(sched, "job-b", "cpu2")
    done_a.touch()
    assert finish(first)[0] == 0
    assert lanes.refused(kit, sched, "old-cpu", ram=100).startswith("queued behind job-b ")
    assert here._mixed_kits(sched.lock) == []
    done_b.touch()
    assert finish(second)[0] == 0
    assert lanes.admit(kit, sched, leases, "old-cpu", ram=100).lane == "cpu"
    assert here._mixed_kits(sched.lock) == []


def test_an_older_cpu_lane_record_beside_cpu2_is_named(here, kit, sched, leases) -> None:
    """`_mixed_kits` on an older kit's `cpu` record, as a unit (the lane the SPEC's U1 meant)."""
    old = lanes.admit(kit, sched, leases, "old-cpu", ram=100)
    second = lanes.holder_record(100, lane="cpu2", proto=3, ticket="C.json")
    with lanes.held_lane(sched, "cpu2", second):
        assert here._mixed_kits(sched.lock) == [(old.ticket.name, "cpu", "older", "C.json")]


def test_an_old_kit_cpu_job_passes_an_unfitting_cpu2_ticket_and_is_named(
    here, kit, sched, leases
) -> None:
    """P288 F1: a `cpu2` ticket that does not fit and holds no reservation does not hold it.

    The `cpu2` holder declared 8,000 MB, and its ticket needs that plus the 2,048 MB headroom,
    more than the 9,000 MB now available; that is above the older job's own 6,144 MB floor and
    `cpu` is free. The older kit takes `cpu` by its lone rule, never seeing `cpu2`; this kit
    names it.
    """
    first, done_a, _ = running(sched, "job-a", "cpu")
    command, done_b = until(sched, "job-b")
    second = sched.job("job-b", "--ram-mb", "8000", command=command)
    wait_for(lambda: "job-b" in sched.ran())
    beside = lanes.read_json(lanes.record_file(sched, "cpu2"))["ticket"]
    done_a.touch()
    assert finish(first)[0] == 0
    old = lanes.admit(kit, sched, leases, "old-cpu", mem=9000)
    assert old.lane == "cpu"
    assert here._mixed_kits(sched.lock) == [(old.ticket.name, "cpu", "older", beside)]
    done_b.touch()
    assert finish(second)[0] == 0


def test_no_cpu2_beside_an_old_gpu_holder(here, kit, sched, leases) -> None:
    """A second job beside it runs as before; `cpu2` refuses."""
    old = lanes.admit(kit, sched, leases, "old-gpu", ram=100, gpu=True)
    running(sched, "job-a", "cpu")
    assert lanes.refused(here, sched, "job-b") == (
        f"holder {old.ticket.name} runs an older kit: its RAM is unknown"
    )


@pytest.fixture
def sleepers():
    """Two live processes to be holders."""
    procs = [subprocess.Popen(["sleep", "60"]) for _ in range(2)]
    yield [p.pid for p in procs]
    for proc in procs:
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("log", ["both-kit", "one-without", "unreadable"])
def test_a_third_job_needs_two_known_new_holders(here, sched, leases, sleepers, log) -> None:
    """Two protocol 3 holders: the third is admitted only when both lines carry `kit=`."""
    sched.host.write_config(lanes.BOTH)
    first, other = sleepers
    if log == "unreadable":
        sched.lock.with_suffix(".log").mkdir(parents=True)
    else:
        lanes.log_acquire(sched, first)
        # any version: kit= is checked for presence only, never compared
        lanes.log_acquire(sched, other, "" if log == "one-without" else " kit=0.6.12")
    two = lanes.holder_record(500, pid=first, proto=3, ticket="a.json", lane="cpu2")
    gpu = lanes.holder_record(700, pid=other, proto=3, ticket="g.json", lane="gpu")
    with lanes.held_lane(sched, "cpu2", two), lanes.held_lane(sched, "gpu", gpu):
        if log == "both-kit":
            assert lanes.admit(here, sched, leases, "job-c").lane == "cpu"
            leases.pop().release()
            return
        named = "g.json" if log == "one-without" else "a.json"
        assert lanes.refused(here, sched, "job-c") == (
            f"holder {named} runs an older or unknown kit: no third job beside it"
        )


def test_three_new_holders_raise_no_alarm(here, sched, leases) -> None:
    """Every holder is known-new."""
    sched.host.write_config(lanes.BOTH)
    lanes.admit(here, sched, leases, "job-a")
    lanes.admit(here, sched, leases, "job-b")
    lanes.admit(here, sched, leases, "job-g", gpu=True)
    assert here._mixed_kits(sched.lock) == []
    assert "alarms" not in json.loads(status(sched, "--json"))
    assert alarm_lines(sched) == []


@pytest.mark.parametrize("note", [None, "fallback=busy"], ids=["plain", "note"])
def test_a_lane_acquire_line_carries_the_kit(here, sched, leases, note) -> None:
    """`kit=` ends the line, before any note."""
    sched.host.write_config(lanes.TWO)
    waiter = must_fix.new_waiter(here, "job-a")
    waiter.note = note
    lease, reason = lanes.take(here, sched, waiter, 64000)
    assert lease is not None, reason
    leases.append(lease)
    (line,) = lanes.log_lines(sched, "acquire")
    tail = f" kit={here.HACF_HOST_VERSION}" + (f" {note}" if note else "")
    assert line.endswith(tail), line
