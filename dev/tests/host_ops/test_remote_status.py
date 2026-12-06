"""Tests of `job status` with runners (OPR.99.0.24.6, MR 1 and C8).

`job status` runs as a real process on conftest.py's isolated host. With a `remote:` config it
gains `runners`, `remote_queue` and `fallbacks`, read from the probe cache, the slot records, the
`queue-remote/` tickets and heavy-job.log; it never runs ssh. Without one it has none of them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .conftest import EXAMPLE, TOOL

PY = sys.executable
NEW_KEYS = {"runners", "remote_queue", "fallbacks"}
CONFIG = """\
remote:
  runners:
    runner-a: {ssh: alias-a, os: linux, slots: 2, max_job_s: 600}
    runner-m: {ssh: alias-m, os: macos, max_job_s: 600}
  remote_rigs: [rig-x]
  remote_jobs: ['^pytest']
"""
PLAIN = "heavy_lanes: 1\n"


def stamp(seconds_ago: float = 0.0) -> str:
    """A UTC time, that many seconds ago."""
    at = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def status(*flags: str) -> subprocess.CompletedProcess:
    """`job status` as a process, with a fixed MemAvailable and no GPU tool of the host's."""
    return subprocess.run(
        [PY, str(TOOL), "job", "status", *flags],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def data_of(done: subprocess.CompletedProcess) -> dict:
    """The JSON of a successful `job status --json`."""
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


class Far:
    """What the host keeps of its runners: the probe cache, slot records, tickets and the log."""

    def __init__(self, host) -> None:
        """The files live beside the heavy lock and under the host state dir."""
        self.host = host
        self.lock = Path(os.environ["HACF_HEAVY_LOCK_PATH"])

    def cache(self, **runners: dict) -> None:
        """Write the probe cache; a keyword's `_` is the runner name's `-`."""
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        named = {key.replace("_", "-"): value for key, value in runners.items()}
        body = {"schema": "hacf.host/v1", "runners": named}
        (self.lock.parent / "heavy-job.runners.json").write_text(json.dumps(body))

    def slot(self, runner: str, number: int, pid: int, **extra: object) -> None:
        """A runner slot's holder record."""
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "schema": "hacf.heavy-job/v1",
            "job": "pytest-held",
            "rig": "rig-x",
            "sha": "a" * 40,
            "tree": "b" * 40,
            "pid": pid,
            "runner": runner,
            "slot": number,
            "started": stamp(90),
            "remote": True,
            **extra,
        }
        path = self.lock.parent / f"heavy-job.runner.{runner}.{number}.json"
        path.write_text(json.dumps(record))

    def ticket(self, name: str, pid: int, **extra: object) -> None:
        """A ticket of `queue-remote/`."""
        ticket = {
            "schema": "hacf.host/v1",
            "job": name,
            "rig": "rig-x",
            "pid": pid,
            "token": "t-" + name,
            "needs": {"ram_mb": 0, "gpu": False},
            "lane": "cpu",
            "tier": 0,
            "enqueued_at": stamp(30),
            "remote": True,
            "runner": None,
            "runner_tier": "any",
            **extra,
        }
        path = self.host.state / "queue-remote" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ticket))

    def log(self, *lines: str) -> None:
        """heavy-job.log, as given."""
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        self.lock.with_suffix(".log").write_text("".join(f"{line}\n" for line in lines))


def acquire(seconds_ago: float, note: str = "") -> str:
    """A log `acquire` line at that time, with an optional note."""
    line = f"{stamp(seconds_ago)} acquire pid=7 job=pytest-x waited=1.0s rig=rig-x needs=0/0"
    return f"{line} {note}".rstrip()


def up(**extra: object) -> dict:
    """A probe cache entry that says up."""
    return {
        "state": "up", "reason": None, "blocked_until": None, "free_slots": 2, "slots": 2,
        "os": "linux", "at": stamp(10), **extra,
    }  # fmt: skip


def far_host(host) -> Far:
    """The host with `remote:` configured."""
    host.write_config(CONFIG)
    return Far(host)


# --- the keys with a `remote:` config ----------------------------------------------------------


def test_the_runners_come_from_the_probe_cache_and_say_unknown_without_an_entry(host) -> None:
    """A cached entry is shown as probed; a runner with none reads `unknown`; no ssh runs."""
    far = far_host(host)
    far.cache(runner_a=up(free_slots=1))
    runners = {r["name"]: r for r in data_of(status("--json"))["runners"]}
    assert list(runners) == ["runner-a", "runner-m"]
    assert runners["runner-a"] == {
        "name": "runner-a", "os": "linux", "slots": 2, "free_slots": 1, "state": "up",
        "reason": None, "blocked_until": None, "probed_at": runners["runner-a"]["probed_at"],
        "holders": [],
    }  # fmt: skip
    assert runners["runner-a"]["probed_at"].endswith("Z")
    assert runners["runner-m"] == {
        "name": "runner-m", "os": "macos", "slots": 1, "free_slots": None, "state": "unknown",
        "reason": None, "blocked_until": None, "probed_at": None, "holders": [],
    }  # fmt: skip
    assert host.ssh.calls == []


def test_a_blocked_and_a_down_runner_carry_their_reason(host) -> None:
    """The reason and the time a block ends come from the cache as it is."""
    far = far_host(host)
    until = stamp(-3600)
    far.cache(
        runner_a=up(state="down", reason="transport", free_slots=None),
        runner_m=up(state="blocked", reason="host busy", blocked_until=until, os="macos"),
    )
    runners = {r["name"]: r for r in data_of(status("--json"))["runners"]}
    assert (runners["runner-a"]["state"], runners["runner-a"]["reason"]) == ("down", "transport")
    assert runners["runner-m"]["state"] == "blocked"
    assert runners["runner-m"]["blocked_until"] == until
    text = status().stdout
    assert "runner-a" in text and "down" in text and "transport" in text
    assert f"blocked until {until}" in text


def test_a_live_slot_record_is_a_holder_and_a_dead_one_is_not(host) -> None:
    """The holders are the slot records whose process is alive."""
    far = far_host(host)
    far.cache(runner_a=up())
    gone = subprocess.Popen([PY, "-c", "pass"])
    gone.wait()
    far.slot("runner-a", 1, os.getpid())
    far.slot("runner-a", 2, gone.pid, job="pytest-dead")
    (runner,) = [r for r in data_of(status("--json"))["runners"] if r["name"] == "runner-a"]
    (holder,) = runner["holders"]
    assert holder == {
        "slot": 1, "job": "pytest-held", "rig": "rig-x", "sha": "a" * 40,
        "started": holder["started"],
    }  # fmt: skip
    assert "pytest-held" in status().stdout
    assert "pytest-dead" not in status().stdout


def test_the_remote_queue_lists_live_tickets_with_their_wait(host) -> None:
    """A ticket of queue-remote/: job, rig, runner, tier, enqueue time and how long it waited."""
    far = far_host(host)
    far.ticket("pytest-one", os.getpid(), runner="runner-a", runner_tier=None)
    far.ticket("pytest-two", os.getpid(), enqueued_at=stamp(120))
    gone = subprocess.Popen([PY, "-c", "pass"])
    gone.wait()
    far.ticket("pytest-dead", gone.pid)
    queue = data_of(status("--json"))["remote_queue"]
    assert [t["job"] for t in queue] == ["pytest-two", "pytest-one"]  # oldest first
    two = queue[0]
    assert set(two) == {"job", "rig", "runner", "runner_tier", "enqueued", "waited_s"}
    assert (two["rig"], two["runner"], two["runner_tier"]) == ("rig-x", None, "any")
    assert two["enqueued"].endswith("Z") and 119 <= two["waited_s"] <= 180
    assert (queue[1]["runner"], queue[1]["runner_tier"]) == ("runner-a", None)
    text = status().stdout
    assert "remote queue: 2" in text and "pytest-two" in text and "pytest-dead" not in text


def test_the_dead_ticket_is_left_where_it_is(host) -> None:
    """`job status` reads: it removes no ticket of queue-remote/."""
    far = far_host(host)
    gone = subprocess.Popen([PY, "-c", "pass"])
    gone.wait()
    far.ticket("pytest-dead", gone.pid)
    path = host.state / "queue-remote" / "pytest-dead.json"
    before = path.read_bytes()
    data_of(status("--json"))
    assert path.read_bytes() == before


def test_fallbacks_are_counted_by_reason_over_the_last_24_hours(host) -> None:
    """M6: `fallback=local reason=<r>` lines of heavy-job.log, newer than 24 h, by reason."""
    far = far_host(host)
    far.log(
        acquire(100, "fallback=local reason=down"),
        acquire(200, "fallback=local reason=blocked"),
        acquire(300, "fallback=local reason=blocked"),
        acquire(400, "fallback=local reason=busy"),
        acquire(500, "fallback=local reason=scan-unknown"),
        acquire(600),  # an acquire with no fallback
        acquire(86400 + 60, "fallback=local reason=down"),  # older than 24 h
        f"{stamp(700)} release pid=7 job=pytest-x held=1.0s rig=rig-x needs=0/0",
        "not a log line",
    )
    data = data_of(status("--json"))
    assert data["fallbacks"] == {"down": 1, "blocked": 2, "busy": 1, "scan-unknown": 1}
    assert "fallbacks to local (24 h): down 1, blocked 2, busy 1, scan-unknown 1" in status().stdout


def test_fallbacks_with_no_log_are_zero(host) -> None:
    """No heavy-job.log: every reason counts 0, never a missing key."""
    far_host(host)
    zero = {"down": 0, "blocked": 0, "busy": 0, "scan-unknown": 0}
    assert data_of(status("--json"))["fallbacks"] == zero


def test_status_still_reads_with_a_broken_cache_and_log(host) -> None:
    """A cache or log that cannot be read says unknown and zero, and `job status` still exits 0."""
    far = far_host(host)
    far.lock.parent.mkdir(parents=True, exist_ok=True)
    (far.lock.parent / "heavy-job.runners.json").write_text("{not json")
    far.lock.with_suffix(".log").write_bytes(b"\xff\xfe\x00 fallback=local reason=down\n")
    data = data_of(status("--json"))
    assert {r["state"] for r in data["runners"]} == {"unknown"}
    assert sum(data["fallbacks"].values()) == 0


# --- no `remote:` config: nothing is added ------------------------------------------------------


def test_without_remote_the_json_has_none_of_the_new_keys(host) -> None:
    """With the config's `remote:` removed the keys are the ones with it, less the new three."""
    far = far_host(host)
    far.cache(runner_a=up())
    far.ticket("pytest-one", os.getpid())
    far.log(acquire(100, "fallback=local reason=down"))
    with_remote = set(data_of(status("--json")))
    assert NEW_KEYS <= with_remote
    host.write_config(PLAIN)  # the cache, ticket and log stay where they are
    without = set(data_of(status("--json")))
    assert not without & NEW_KEYS
    assert without == with_remote - NEW_KEYS


def test_without_a_config_file_the_json_has_none_of_the_new_keys(host) -> None:
    """No host.yml at all."""
    assert not set(data_of(status("--json"))) & NEW_KEYS


def test_without_remote_the_text_is_slice_05s(host) -> None:
    """None of the new lines, and the last line is still the idle point's."""
    host.write_config(PLAIN)
    far = Far(host)
    far.log(acquire(100, "fallback=local reason=down"))
    text = status().stdout
    for word in ("runners", "remote queue", "fallbacks"):
        assert word not in text, word
    assert text.splitlines()[-1] == "idle point: none"


def test_with_remote_the_slice_05_lines_come_first_and_unchanged(host) -> None:
    """The new lines are added after the idle point line; nothing before it moves."""
    host.write_config(PLAIN)
    plain = status().stdout.splitlines()
    host.write_config(CONFIG)
    remote = status().stdout.splitlines()
    marker = plain.index("idle point: none")
    changed = [i for i, line in enumerate(plain[:marker]) if remote[i] != line]
    # MemAvailable moves between two runs; no other line may.
    assert all(plain[i].startswith("MemAvailable:") for i in changed), changed
    assert remote[marker] == "idle point: none"
    assert remote[marker + 1].startswith("runners: 2")


# --- the commented example of host.example.yml (MR 5) ------------------------------------------


def test_the_commented_remote_example_is_a_working_config(host) -> None:
    """Uncommented, `remote:` of host.example.yml passes `config check` and shows two runners."""
    lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
    start = lines.index("#   remote:")
    block = []
    for line in lines[start:]:
        if not line.startswith("#   "):
            break
        block.append(line[4:])
    host.write_config("\n".join(block) + "\n")
    done = subprocess.run(
        [PY, str(TOOL), "config", "check"], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
    runners = data_of(status("--json"))["runners"]
    assert [(r["name"], r["os"], r["state"]) for r in runners] == [
        ("runner-a", "linux", "unknown"),
        ("runner-b", "macos", "unknown"),
    ]
    assert host.ssh.calls == []
