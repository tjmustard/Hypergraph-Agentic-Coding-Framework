"""The older-client matrix: pinned releases beside a remote job (OPR.99.0.24.5, US-03, US-04).

The v0.6.8, v0.6.9 and v0.6.10 scheduler files, read from the public export commits and checked by
sha256, run as real processes over a state with a remote holder (its slot lock held and its record
written) and a `queue-remote/` ticket of a live process. Each admits a cpu and a `--gpu` job
exactly as on an empty state, and its `job status` reads the dirs. A commit a shallow clone lacks
skips with that reason. Every process runs on conftest.py's isolated host.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from . import test_mixed_versions as mixed
from .test_scheduler import Sched, finish

PY = sys.executable
SEAMS = ("HACF_HEAVY_LOCK_PATH", "HACF_HOST_STATE_DIR", "XDG_STATE_HOME", "XDG_CONFIG_HOME")
# release → (its public export commit, sha256 of its openrig/hacf/bin/hacf-host.py)
PINS = {
    "v0.6.8": mixed.REFERENCES["v0.6.8"],
    "v0.6.9": (
        "80c0c7aa0cf2a392b4c4598d965022e8b0a170a4",
        "9cc2b11cdc5c11bcb78637819af68b7ce91cbdb15aee03bba47d130b4b16df92",
    ),
    "v0.6.10": (
        "3163eb492906f78cd75eef565708747015b46498",
        "6317e1624db91441ee6d1cff9e22fa5a2b7771f6a30255fb542ef622cc9d2c47",
    ),
}
CONFIG = """\
heavy_lanes: {lanes}
remote:
  runners:
    runner-a: {{ssh: alias-a, os: linux}}
  remote_rigs: [rig-x]
  remote_jobs: ['^pytest']
"""


@pytest.fixture
def sched(host, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sched]:
    """The scheduler seams; leftover processes are stopped."""
    state = Sched(host, monkeypatch)
    yield state
    for proc in state.procs:
        if proc.poll() is None:
            proc.terminate()
        proc.communicate(timeout=30)


@pytest.fixture(params=list(PINS))
def old(request: pytest.FixtureRequest, sched, tmp_path: Path) -> Path:
    """A released scheduler written from git under tmp_path; a sha mismatch fails the test."""
    commit, sha = PINS[request.param]
    have = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    if have.returncode != 0:
        pytest.skip(f"the public {request.param} commit {commit[:12]} is not in this clone")
    source = subprocess.run(
        ["git", "show", f"{commit}:openrig/hacf/bin/hacf-host.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert hashlib.sha256(source).hexdigest() == sha
    # A released file may have no dev-copy refusal: only these seams keep it off the live lock.
    for name in SEAMS:
        assert Path(os.environ[name]).is_relative_to(tmp_path), name
    path = tmp_path / f"hacf-host-{request.param}.py"
    path.write_bytes(source)
    return path


def remote_state(sched) -> list[Path]:
    """A remote holder and a waiting remote ticket, both of this live process."""
    record = {
        "schema": "hacf.heavy-job/v1",
        "job": "pytest-far",
        "rig": "rig-x",
        "token": "t",
        "pid": os.getpid(),
        "runner": "runner-a",
        "slot": 1,
        "sha": "0" * 40,
        "tree": "1" * 40,
        "started": "2000-01-01T00:00:00Z",
        "remote": True,
    }
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    path = sched.lock.parent / "heavy-job.runner.runner-a.1.json"
    path.write_text(json.dumps(record))
    ticket = {
        "schema": "hacf.host/v1",
        "job": "pytest-waiting",
        "rig": "rig-x",
        "pid": os.getpid(),
        "token": "u",
        "tier": 0,
        "needs": {"ram_mb": 10**9, "gpu": True},
        "lane": "cpu",
        "enqueued_at": "2000-01-01T00:00:00Z",
        "blocked": None,
        "remote": True,
        "runner": None,
        "runner_tier": "linux",
        "candidates": ["runner-a"],
        "payload": {"repo": "proj", "sha": None, "tree": "1" * 40, "extra_sha": None,
                    "scan": "base"},
    }  # fmt: skip
    queued = sched.put_state("queue-remote/20000101T000000000000Z-1-far.json", ticket)
    return [path, queued]


def admitted(sched, old: Path, name: str, *flags: str) -> tuple:
    """`job run` by the old file: its exit code, output and the holder it became."""
    seen = sched.host.base / f"{name}.seen"
    lock_dir = sched.lock.parent
    code = (
        "import json, pathlib\n"
        f"d = pathlib.Path({str(lock_dir)!r})\n"
        "names = ('heavy-job.json', 'heavy-job.gpu.json')\n"
        "found = {n: json.loads((d / n).read_text())['job'] for n in names if (d / n).exists()}\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(found))\n"
    )
    argv = [PY, str(old), "job", "run", "--job", name, "--wait-s", "20", *flags, "--"]
    status, out, err = finish(sched.start([*argv, PY, "-c", code]))
    line = [x for x in (lock_dir / "heavy-job.log").read_text().splitlines() if " acquire " in x][
        -1
    ]
    waited = float(line.split("waited=")[1].split("s")[0])
    assert waited < 5, line
    holders = json.loads(seen.read_text())
    return status, out, err, sorted(holders), sorted(holders.values())


@pytest.mark.parametrize("lanes", [1, 2])
def test_an_old_client_beside_a_remote_job(sched, old: Path, lanes: int, record_property) -> None:
    """Admitted as on an empty state, same holder kind, no wait; its status reads the dirs."""
    sched.host.write_config(CONFIG.format(lanes=lanes))
    empty = [admitted(sched, old, "cpu"), admitted(sched, old, "gpu", "--gpu")]
    files = remote_state(sched)
    before = [p.read_bytes() for p in files]
    slot = os.open(
        sched.lock.parent / "heavy-job.runner.runner-a.1.lock", os.O_RDWR | os.O_CREAT, 0o600
    )
    try:
        fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        beside = [admitted(sched, old, "cpu"), admitted(sched, old, "gpu", "--gpu")]
        status = finish(sched.start([PY, str(old), "job", "status", "--json"]))
    finally:
        os.close(slot)
    assert beside == empty
    assert [r[:3] for r in beside] == [(0, "", ""), (0, "", "")]
    assert beside[0][4] == ["cpu"] and beside[1][4] == ["gpu"]
    assert status[0] == 0 and status[2] == "", status
    said = json.loads(status[1])
    assert said["holder"] is None and said["queue"] == []
    assert [p.read_bytes() for p in files] == before  # read by nobody, so untouched
    record_property("admitted", f"{old.name} lanes={lanes} kinds={[r[3] for r in beside]}")
