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
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from . import test_lanes as lanes
from . import test_scheduler as scheduler

PY = sys.executable
sched = scheduler.sched
finish, still_waiting, wait_for = scheduler.finish, scheduler.still_waiting, scheduler.wait_for

# (commit, sha256 of its openrig/hacf/bin/hacf-host.py): never a tag.
REFERENCES = {
    "v0.6.8": (
        "64bdb0fa9092d6696c32dea165b6ce105dab07ae",
        "47bb3bf0b5cc0c042c5683b84b7fa902e7a43f44fe07d803d52b5f1764b196c0",
    ),
    "v0.6.9": lanes.V069,
}
SEAMS = ("HACF_HEAVY_LOCK_PATH", "HACF_HOST_STATE_DIR", "XDG_STATE_HOME", "XDG_CONFIG_HOME")
MEM_MB = 16384  # `sched`'s MemAvailable
# --ram-mb of a head that needs 10 MB more than is available (ram + the 2,048 MB reserve): its own
# v1 client says it is short of RAM, while v2 adds the holder's RSS back and judges that it fits.
SHORT_MB = MEM_MB + 10 - 2048


@pytest.fixture(autouse=True)
def two_lanes(sched) -> None:
    """This test's own temp host.yml turns the lanes on."""
    sched.host.write_config(lanes.TWO)


@pytest.fixture(params=list(REFERENCES))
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
