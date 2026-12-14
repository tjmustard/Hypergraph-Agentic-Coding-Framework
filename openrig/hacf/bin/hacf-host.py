#!/usr/bin/env python3
"""hacf-host.py: run this machine's HACF teams by one host config and one shared host state.

    hacf-host.py config check [--json]
    hacf-host.py status [--json | --md]
    hacf-host.py boundary <rig> [--json]
    hacf-host.py job run --job <name> [--ram-mb N] [--gpu] [--rig <r>] [--wait-s N] -- argv...
    hacf-host.py job status [--json]
    hacf-host.py job report [--hours N] [--json]
    hacf-host.py pause <rig> --reason <text> [--stop]
    hacf-host.py resume <rig>
    hacf-host.py park <rig>
    hacf-host.py restore <rig>
    hacf-host.py supervise --once [--dry-run]
    hacf-host.py supervisor install [--dry-run-mode] | remove | status
    hacf-host.py idle-point request --purpose <text> [--ttl <hours>]
    hacf-host.py idle-point wait [--timeout <s>] | release | status [--json]

Built so far: the host state, the host config, the priority tiers, the rig → project binding, a
ticket's rig, the one `rig` adapter, `config check`, the cross-rig status view (`status`), the slice
boundary, the writer of a rig's resume point (`rigs/<rig>.resume.md`), the heavy-job scheduler
(`job`), pause, resume, park and restore, auto-park (`supervise`, `supervisor`) and the idle
point (`idle-point`).

`status --json` shows the host from `rig ps --json`, the config and the state files: every rig
that is not stopped, mapped, ignored, in `priority`, recorded or in a paused file, with its HACF
state (running, paused-by-person, parked-waiting, restore-failed, unmapped or ignored; null when
its record cannot be read), what `rig ps` says (`ps_status`), parks in the last 24 h and the last
restore's seconds; the heavy job's holder and queue, the idle point, foreign heavy processes, the
supervisor, the last 20 park and restore lines of `supervisor.log` and MemAvailable. It writes
nothing. `status --md`, or `status` with no form, writes the same as `status.md` and
`status.json` in the state dir and prints the path of status.md. No form calls a model, the
network or a `rig` verb but `ps`.

`boundary` asks whether a rig mapped in `projects` is at a slice boundary, from fresh reads:
B1 every seat is idle, running, not stale and needs nothing; B2 no in-progress queue row is
addressed to the rig; B3 every slice under the project's missions/ has an at-rest hacf_status
(compiled, audited or superseded); B4 the rig holds no heavy-job lock and has no queued job.
Anything that cannot be read or judged is "no", with the reason. It writes nothing.

`job run` runs one heavy job at a time on this user's host. It queues a ticket
(`queue/<ticket>.json`), waits its turn, runs argv holding the lock at HACF_HEAVY_LOCK_PATH, else
${XDG_STATE_HOME:-~/.local/state}/hacf/heavy-job.lock, and exits with argv's code. Tickets go by
priority tier, then enqueue time. While the head does not fit, a later job that fits may run, until
the head has waited reserve_after_minutes; the host is then reserved for it. A head that could not
start even with no HACF job running keeps its place and reserves nothing. A ticket needs
MemAvailable >= max(the floor, --ram-mb + reserve_mb); --gpu also waits for foreign_heavy_patterns,
measured GPU utilisation (gpu_busy_util_pct) and free VRAM (gpu_min_free_mb). During an idle point
(`idle-point.json`) only a mapped rig that is not at a boundary is admitted. Inside a job (a valid
HACF_HEAVY_LOCK_HELD) argv runs in place. A wait that runs out is `host busy`, exit 75.
dev/scripts/host_gate.py of the HACF repository is a client of this code.

`job run --runner <name>` or `--runner-tier linux|macos|any` places an allow-listed job on a
slot of a `remote:` runner and exits with its code. It first refuses (exit 2) what may not leave
this host; a scan that cannot answer runs the job here. The job waits as a ticket in
`queue-remote/`, which the local queue never reads, first come first served per runner, then holds
`heavy-job.runner.<name>.<n>.lock` and its record beside the heavy lock: no host lock and no host
memory budget. A tier that includes this OS falls back to the local queue when its runners are
down or blocked (keeping the enqueue time) or have taken nothing for busy_fallback_min minutes (at
the back); a named runner or a tier without this OS waits and ends 75. Once a job is sent, its
code is the answer and it never runs here as well.
With such a `remote:` section, `job status` adds `runners`, `remote_queue` and `fallbacks` (the
local fallbacks of the last 24 h by reason), read from the probe cache, the slot records,
`queue-remote/` and heavy-job.log; it never runs ssh.

With `heavy_lanes: 2` a GPU job and a CPU job may hold together, and each lane applies the order,
backfill and reservation above to its own tickets (an older kit's ticket is in both). A reserved
head short of RAM or swap holds both lanes, and a job started inside a holder never reserves.
A second job starts only if `concurrent_headroom_mb` (2048) would still be free after its need and
the first job's unused need; a job that declares none counts as `undeclared_ram_mb` (6144). With
`swapin_max_kbps` set (no default), no second job starts once the host's swap-in rate passes it,
until two windows in a row are below half of it; a lone job is never held. `job status` and
`status` show both lanes, that budget and the guard.
`cpu_lanes: 2`, read only with `heavy_lanes: 2`, lets two CPU jobs hold together: lanes cpu and
cpu2, one CPU order, so up to three jobs may hold; a co-holder's headroom counts every other one.
A lane job's acquire line ends with `kit=`. No job takes cpu2, or joins as the third, beside a
holder whose record and `kit=` line do not show a kit that knows cpu2. An older two-lane kit does
not see cpu2 and may still join beside it: `job status` and heavy-job.log then show a mixed-kit
alarm naming both.
Setting `cpu_lanes: 1` stops new cpu2 jobs and stops none that runs.
With two lanes a job that joins other holders is also judged by measured RAM: no lane opens
beside a holder whose peak passed its budget (an undeclared one's budget is the admitter's
`undeclared_ram_mb`); the 6,144 MB floor holds after the other holders' committed RAM; a rig
with an over-budget release in heavy-job.log in the last 7 days runs alone; and while jobs
hold, the swap rate is sampled and a reading too old or unknown refuses a joiner. A lone job
is never held by these. heavy-job.log gains `swap` lines while two lane jobs hold and `exit=`
on a lane job's release line; `job report` summarises the last N hours of it (read only).
A job nested in a holder, with or without a token, is never held by its own holder's lane,
reservation or memory: no other class's head freezes it, it skips its class's reservation and
the fits-ahead scan, and it is judged without its ancestor holder's committed RAM.
A GPU-lane or cpu2 job's command inherits HACF_HEAVY_WAIT_S=30, or the caller's lower value,
so an older kit nested under it gives up instead of queueing behind its own parent.

Measurement; only the two-lane rules above read it. It covers the job's process tree (its group
and every descendant), so work moved to a new session (`setsid`) counts; a process that leaves the
tree by a double fork does not. The holder record carries `proto` and, once the command has
started, its process group `pgid` and the tree's peak resident memory `peak_mb`, which the release
line of heavy-job.log repeats. A holder from an older kit (neither `proto` nor `pgid`) is measured
from outside into heavy-job.peaks.json by waiting jobs and `job status`, which also keep the
host's swap-in rate over 60 s or more in heavy-job.swap.json. Both files sit beside the lock.

A ticket's rig is --rig, else OPENRIG_SESSION_NAME's, else the one rig host.yml `projects` binds
to the checkout this script sits in (at openrig/hacf/bin/; never the cwd), else none. With
HACF_DEV_COPY=1, a development copy, every verb refuses (exit 2) a lock, state or config path under
~/.local/state/hacf, ~/.config/hacf or ~/.local/share/hacf of the account's home. Remote placement
also refuses a results root inside the job's work tree.

Environment of `job`: HACF_HOST_MIN_MB (the floor, 6144), HACF_HEAVY_WAIT_S (3600; --wait-s),
HACF_HEAVY_POLL_S (10), HACF_TEST_WORKERS_SHARED (4), HACF_HOST_MEMINFO and HACF_HOST_VMSTAT
(test seams).

`pause`, `resume`, `park` and `restore` are the person's, or the operator's on the person's word.
They refuse a seat of a mapped rig (by OPENRIG_SESSION_NAME), an unmapped or ignored rig, and run
one at a time per rig. `pause` marks a rig at a slice boundary `paused-by-person`; --stop also
parks it. `park` writes the resume point, takes a snapshot and finds it in `rig snapshot list`,
reads the boundary again, runs `rig down` and checks that every seat stopped. `restore` waits for
MemAvailable >= seats x seat_ram_mb + reserve_mb, then accepts only a `fully_restored` result of
the recorded snapshot; a refusal with no seat running is retried after 2, 4 and 8 minutes. Anything
else marks the rig `restore-failed` and sends one question row to the project's question
destination, with no retry. `resume` restores a stopped rig and clears the mark. A rig named in a
`paused_files` file is paused by the person: this script reads those files and never writes them.

`supervise --once` is one tick of auto-park, off unless `autopark.enabled` is true. It parks a
mapped rig that has been, for `grace_minutes`, at a boundary with a question row it sent the
person and no row for it to act on, under `max_parks_per_day`; the grace counts no earlier than
the running seats' newest `lastActivityAt` in `rig ps`. At most one park per tick, the
lowest tier first. It restores a rig it parked (never a person's park) when a row for it can be
acted on, or every row it waited on is over: at most one per tick, the highest tier first, not
during an idle point, and without waiting for memory. Paused, unmapped and ignored rigs are left
alone, and anything unknown parks nothing. A stop signal marks a cut park or restore
restore-failed and sends the question row. Each decision is a line of `supervisor.log`.
--dry-run evaluates the same, enabled or not, runs no `rig` command that changes anything and
writes only the log and each rig's grace times.

`supervisor install` copies this script to ${XDG_DATA_HOME:-~/.local/share}/hacf/host/bin/ and
writes a systemd user service and timer (every 2 minutes) that run the copy, with this shell's
PATH (seat-bin entries left out) and the host variables that are set; it refuses without a systemd
user session, when `rig` is not on that PATH, and over a newer recorded version. `remove` takes
them away; `status` shows the record, the timer, the unit's PATH and rig, and what the last tick
queued. A seat of a mapped rig never runs supervise, install or
remove.

`idle-point` drains the host before maintenance. `request` writes `idle-point.json`, in force for
--ttl hours (default 6); a second request while one is in force exits 1. `release` removes it, and
`status` shows it; an expired one counts as absent everywhere, and an unreadable one as in force.
`wait` reads every 30 s for at most --timeout seconds (default 3600) until each rig `rig ps` does
not show stopped, `ignore_rigs` aside, is mapped and at a boundary, parked with no seat running, or
paused, and no job holds the heavy lock; an unmapped one is in flight. It exits 0 with `idle
reached`, 75 naming what is still in flight, or 1 when no idle point is in force. No idle-point
verb stops, parks, installs or upgrades anything. A seat of a mapped rig never runs request or
release.

`runner check <name> [--refresh] [--json]` asks a runner of host.yml's `remote:` section for its
state and prints it. Without --refresh neither end writes, and a cached window needs no call. It
runs `ssh` with a fixed command (no remote command, no forwarding, no agent) and five variables of
the environment. Exit 0 `up`; 1 `blocked` or `down`; 2 an unknown runner or no `remote:`. Inside a
cached block window no automatic path calls the runner; when a block was lifted early,
`runner check <name> --refresh` asks it and stores the answer.

State dir: HACF_HOST_STATE_DIR, else ${XDG_STATE_HOME:-~/.local/state}/hacf/host/
(XDG_STATE_HOME only when absolute). Every project's copy of this script shares it. Each JSON
file carries `"schema": "hacf.host/v1"` and is replaced atomically under a flock on state.lock;
an update keeps the keys it does not know. When any file there declares a newer major schema, this
script writes nothing: a verb that would write exits 75, and `status` prints what it can read.

Config: ${XDG_CONFIG_HOME:-~/.config}/hacf/host.yml (hacf.host-config/v1, every key optional; a
missing file means all defaults). host.example.yml beside the kit lists every key. The file is the
person's: this script never writes it.

A rig's routing is read by `seat-config.py` of its kit, the first of these that holds
bin/seat-config.py: the dir of the one rig spec of its name in `rig specs ls --json` (its live
spec); only when that listing succeeds with no rig spec of the name, $OPENRIG_HOME/specs/<rig>/
(default ~/.openrig) whose rig.yaml names the rig, with no symlink and all owned by this user;
else <project root>/openrig/hacf. With none it is unknown, and so is the routing of a kit older
than v0.6.7. One tick lists the specs once.

`rig` calls use HACF_HOST_RIG, else `rig` from PATH. `config check`, `status`, the boundary, the
resume point, `idle-point wait` and a drain's admission only read (`rig ps`, `rig queue list`).
Park and restore also run `rig snapshot`, `rig down`, `rig up --existing`, `rig restore`,
`rig send`, `rig queue create` and `rig gateway human list`; they and `supervise` also read
`rig specs ls`. `systemctl --user` is run only by
`supervisor` and, for `is-active`, by `status`.

Exit codes: 0 ok; 1 a check that failed (`config check` found a problem, or `boundary` found the
rig not at a boundary, or a pause, resume, park or restore that did not do what it says, or a
supervisor tick that could not read the host or left a rig restore-failed, or a `systemctl` step
of install or remove that failed, or an `idle-point request` over one in force, or a `wait` with
none in force); 2 a usage error, a refusal (such as an unmapped or ignored rig)
or a command error; 75 busy or timeout (newer state, another operation on the rig or another tick, a
person's restore still short of memory, or an `idle-point wait` that timed out), never a verdict.

Python 3.10+, standard library and PyYAML.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import fnmatch
import hashlib
import io
import json
import math
import os
import pwd
import re
import secrets
import select
import shutil
import signal
import stat
import statistics
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

try:
    import yaml
except ImportError:  # pragma: no cover - the CLI refuses; an importer gets the default config
    yaml = None  # type: ignore[assignment]

STATE_SCHEMA = "hacf.host/v1"
STATE_MAJOR = 1
CONFIG_SCHEMA = "hacf.host-config/v1"
STATUS_SCHEMA = "hacf.host-status/v1"
CHECK_SCHEMA = "hacf.host-config-check/v1"
IDLE_SCHEMA = "hacf.host-idle-point/v1"  # `idle-point status --json`
IDLE_TTL_H = 6.0
IDLE_WAIT_S = 3600
IDLE_POLL_S = 30.0
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_BUSY = 75  # EX_TEMPFAIL: retry later
RIG_NOT_RUN = 127
RIG_TIMED_OUT = 124
RIG_PS_TIMEOUT_S = 60.0
RIG_QUEUE_TIMEOUT_S = 60.0
GIT_TIMEOUT_S = 30.0
QUEUE_LIMIT = 10000
RIG_SNAPSHOT_TIMEOUT_S = 180.0
RIG_DOWN_TIMEOUT_S = 180.0
RIG_SEND_TIMEOUT_S = 60.0
SEAT_CONFIG_TIMEOUT_S = 60.0
SPEC_YAML_LIMIT = 1024 * 1024  # bytes of a specs dir's rig.yaml that are read
# argparse's words when a seat-config.py from before v0.6.7 is asked for the routing section.
OLD_KIT_ERROR = "argument --section: invalid choice: 'routing'"
OLD_KIT_REASON = "kit older than v0.6.7 (no routing section); upgrade the rig's HACF kit"
BODY_LIMIT = 60000  # characters: one argument of `rig queue create` stays under the kernel's limit
RESTORE_MARGIN_S = 60.0  # the adapter waits this much longer than `rig up --timeout`
RESTORE_POLL_S = 10.0
RETRY_DELAYS_S = (120.0, 240.0, 480.0)  # before a refused restore is tried again (R188)
RUNNING = "running"
PAUSED = "paused-by-person"
PARKED = "parked-waiting"
FAILED = "restore-failed"
RIG_STATES = (RUNNING, PAUSED, PARKED, FAILED)
STOPPED_NO_RECORD = "stopped (no record)"  # a view word, never a recorded state
LEAD_LOGICAL_ID = "orch.lead"  # the kit's lead member (R206)
ADVISOR_LOGICAL_ID = "advisor.lead"  # on the kernel rig (startup/protocol.md, discover)
# The source of a row this script sends from outside a seat. Inside one, OpenRig takes the seat.
ROW_SOURCE = "hacf-host@host"
# A person's address, as OpenRig 0.7.23 classes it: only it may carry --human-intent (P74).
HUMAN_ADDRESS_RE = re.compile(r"(human(-[A-Za-z0-9._-]+)?@(kernel|host)|[A-Za-z0-9._:-]+@external)")
# A rig name `rig up` reads as a name: no flag, no path, no spec file.
RIG_NAME_RE = re.compile(r"(?!.*\.(ya?ml|rigbundle|rigtopology)$)[A-Za-z0-9_][A-Za-z0-9._-]*", re.I)
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
# A slice's hacf_status at rest (R197). Every slice status is listed in
# .agents/scripts/hyper_spec.py:103-114 and its transitions in hyper_spec.py:181-189; every other
# value (executing, executed, audit_failed, blocked, an unknown or missing one) is in flight.
AT_REST = frozenset({"compiled", "audited", "superseded"})
# The front matter block, as hyper_openrig.FRONTMATTER_RE reads it.
FRONTMATTER_RE = re.compile(r"^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?=\r?\n|$)")
SESSION_RE = re.compile(r"[A-Za-z0-9._-]+@[A-Za-z0-9._-]+")
STATE_SCHEMA_RE = re.compile(r"hacf\.host/v([0-9]+)")
HACF_HOST_VERSION = "0.6.16"  # the release bumps it with HACF_VERSION; guards the installed copy
TICK_INTERVAL_S = 120  # the timer's period
TIMEOUT_PARK_S = 300  # TimeoutStartSec's share for a park: its snapshot and `rig down` (P75 a)
TIMEOUT_MARGIN_S = 60
UNIT_NAME = "hacf-host-supervise"
SYSTEMCTL_TIMEOUT_S = 60.0
NEEDS_SYSTEMD = "supervisor needs a systemd user session (systemctl --user)"
# Host variables the unit carries when the installing shell sets them (P82).
UNIT_VARIABLES = (
    "XDG_CONFIG_HOME",
    "XDG_STATE_HOME",
    "HACF_HOST_STATE_DIR",
    "HACF_HEAVY_LOCK_PATH",
    "HACF_HOST_RIG",
)
SEAT_BIN = "/.openrig/run/seat-bin/"  # a seat's shim dir: its `rig` works only inside that seat
ACTIVE_STATES = "pending,in-progress,blocked"
ACTIONABLE = ("pending", "in-progress")
GRACE_KEYS = ("eligible_since", "eligible_checked")  # P5's times in a rig record
LOG_TAIL_BYTES = 262_144
PARK_LOG_LINES = 20
# A park or a restore that ran, with its seconds: not a queued, deferred or would- line.
PARK_LOG_RE = re.compile(
    r"\S+ (park|restore) (\S+) (done|failed|aborted)(?: seconds=([0-9]+(?:\.[0-9]+)?))?(?: .*)?"
)
UNIT_STATES = ("active", "activating", "deactivating", "failed", "inactive", "reloading")
JOB_SCHEMA = "hacf.heavy-job/v1"  # the holder record beside the lock (R190)
JOB_STATUS_SCHEMA = "hacf.host-job-status/v1"
TOKEN_VAR = "HACF_HEAVY_LOCK_HELD"
HOLDER_PID_VAR = "HACF_HEAVY_LOCK_HOLDER_PID"
LOCK_PATH_VAR = "HACF_HEAVY_LOCK_PATH"
DEV_COPY_VAR = "HACF_DEV_COPY"  # "1": a development copy, which never opens the live dirs (R291)
# What a dev copy refuses: these dirs under the account's home, as `pwd` gives it.
LIVE_DIRS = ((".local", "state", "hacf"), (".config", "hacf"), (".local", "share", "hacf"))
DEFAULT_MIN_MB = 6144
DEFAULT_WAIT_S = 3600
# the most a GPU-lane or cpu2 job's child inherits (R284, R362 d): an older kit's child cannot
# validate a token against a lane record it does not read
GPU_CHILD_WAIT_S = 30
DEFAULT_POLL_S = 10.0
DEFAULT_SHARED_WORKERS = 4
KILL_GRACE_S = 10.0
REPORT_EVERY_S = 60.0
PS_TIMEOUT_S = 30.0
GPU_SAMPLE_GAP_S = 1.0  # between the two utilisation readings of a busy-looking GPU
# A record without `proto` (and without `pgid`) is a v1 holder's. A lane lease writes 3, which
# tells it from a kit that cannot see cpu2; a one-lane lease writes 2, as before.
RECORD_PROTO = 3
ONE_LANE_PROTO = 2
PEAK_SAMPLE_S = 1.0  # a job's tree is sampled at most this often
SWAP_WINDOW_S = 60  # the shared swap-in sample is rewritten once it is this old
SWAP_PAGE_KB = 4  # one pswpin page
SWAP_CLEAR_WINDOWS = 2  # the calm windows in a row that open a blocked swap guard
SWAP_KEYS = ("blocked_since", "low_windows")  # the guard's state in the swap sample
PEAKS_KEPT = 50  # entries of heavy-job.peaks.json; the oldest are dropped
PEAKS_SHOWN = 5  # entries `job status` shows
# A busy-GPU reason that came from a measurement (which a holder's own use explains), not a failure.
GPU_MEASURED_RE = re.compile(r"gpu busy: (utilisation |\d+ MB free )")
# Lanes have a lock and a record each; classes have an order, a reservation and a freeze. With
# `heavy_lanes: 2` a --gpu job is of class gpu, else cpu; the cpu class has lanes cpu and cpu2.
LANES = ("cpu", "cpu2", "gpu")
LANE_CLASSES = ("cpu", "gpu")
FIT_POLLS = 2  # the fitting polls an unfit head needs before it is reserved again
UNFIT_FYI_MIN = 30  # minutes unfit before the rig gets its one FYI row
INTERPRETER_RE = re.compile(r"(python[0-9.]*|bash|sh|dash|zsh)\Z")
# The state dir's JSON files, as globs relative to it.
STATE_GLOBS = ("*.json", "queue/*.json", "rigs/*.json", "queue-remote/*.json")

# The optional `remote:` section: remote CPU runners. Absent, every job runs on this host.
RUNNER_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
SSH_ALIAS_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # no user@, no leading -, no spaces
RUNNER_OSES = ("linux", "macos")
RUNNER_TIERS = ("linux", "macos", "any")
RUNNER_KEYS = ("ssh", "os", "slots", "tiers", "max_job_s")
REMOTE_DEFAULTS: dict = {  # `remote:` present: what each absent or invalid key is
    "runners": {},
    "remote_rigs": [],
    "remote_jobs": [],
    "verdict_jobs": ["^check$"],
    "busy_fallback_min": 20,
    "never_remote": ["oin", "kernel"],
}

DEFAULT_CONFIG: dict = {
    "priority": [],
    "projects": {},
    "ignore_rigs": [],
    "lore_review": [],
    "lore_review_remote": [],
    "lore_desk": None,
    "reserve_mb": 2048,
    "reserve_after_minutes": 10,
    "seat_ram_mb": 330,
    "foreign_heavy_patterns": [],
    "gpu_busy_util_pct": 30,
    "gpu_min_free_mb": 2048,
    "paused_files": [],
    "heavy_lanes": 1,  # 1: one heavy job; 2: one CPU job and one --gpu job (R274)
    "cpu_lanes": 1,  # 2, read only with heavy_lanes 2: a second CPU lane
    "concurrent_headroom_mb": 2048,
    "undeclared_ram_mb": 6144,
    "swapin_max_kbps": None,  # no default: absent means no swap limit
    "human": {"destinations": [], "tags": []},
    "autopark": {
        "enabled": False,
        "grace_minutes": 15,
        "max_parks_per_day": 3,
        "fyi_tags": ["hacf:update"],
        "restore_timeout_s": 900,
    },
    "state": {},
    "remote": None,
}


class StateError(Exception):
    """A state file that must not be overwritten, or a name outside the state dir."""


class NewerSchema(Exception):
    """The host state belongs to a newer HACF; this client writes nothing."""

    def __init__(self, major: int) -> None:
        """Build the line a mutating verb prints."""
        super().__init__(
            f"host state is schema v{major}; this hacf-host is v{STATE_MAJOR}: "
            "newer HACF owns it; waiting"
        )
        self.major = major


# ------------------------------------------------------------------------------------ paths


def _home(env: Mapping[str, str]) -> Path:
    return Path(env.get("HOME") or Path.home())


def _xdg(env: Mapping[str, str], name: str, *fallback: str) -> Path:
    """An XDG base dir: the variable only when absolute, else the fallback under HOME."""
    value = env.get(name, "")
    return Path(value) if os.path.isabs(value) else _home(env).joinpath(*fallback)


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """The host state dir: HACF_HOST_STATE_DIR, else ${XDG_STATE_HOME}/hacf/host."""
    env = os.environ if env is None else env
    override = env.get("HACF_HOST_STATE_DIR")
    if override:
        return Path(override)
    return _xdg(env, "XDG_STATE_HOME", ".local", "state") / "hacf" / "host"


def config_path(env: Mapping[str, str] | None = None) -> Path:
    """The host config file: ${XDG_CONFIG_HOME:-~/.config}/hacf/host.yml."""
    env = os.environ if env is None else env
    return _xdg(env, "XDG_CONFIG_HOME", ".config") / "hacf" / "host.yml"


def dev_copy_refusal(env: Mapping[str, str] | None = None, *more: Path) -> str | None:
    """The refusal line of a dev copy that would open a live path, else None (R291).

    With HACF_DEV_COPY=1, the lock, the host state dir, the config and each of `more` are resolved
    and refused when one equals or lies under a LIVE_DIRS dir of the account's home. That home comes
    from `pwd`, never HOME or an XDG variable. Nothing is opened to decide it. Placement (`_place`)
    also refuses a results root inside the job's work tree.
    """
    env = os.environ if env is None else env
    if env.get(DEV_COPY_VAR) != "1":
        return None
    home = pwd.getpwuid(os.getuid()).pw_dir
    live = [os.path.realpath(os.path.join(home, *parts)) for parts in LIVE_DIRS]
    for path in (heavy_lock_path(env), state_dir(env), config_path(env), *more):
        real = os.path.realpath(path)
        if any(real == top or real.startswith(top + os.sep) for top in live):
            return f"dev copy: refusing the live lock ({path})"
    return None


# ------------------------------------------------------------------------------------ state


def read_state(path: Path) -> dict | None:
    """The JSON object in `path`, or None when it is absent.

    Raises:
        StateError: The file exists and holds no readable JSON object.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as error:
        raise StateError(f"{path}: unreadable: {_one_line(error)}") from error
    if not isinstance(data, dict):
        raise StateError(f"{path}: not a JSON object")
    return data


def schema_major(data: Mapping) -> int | None:
    """The major version of a state file's `schema`, or None when it is not hacf.host."""
    schema = data.get("schema")
    match = STATE_SCHEMA_RE.fullmatch(schema) if isinstance(schema, str) else None
    return int(match[1]) if match else None


def scan_state(root: Path) -> tuple[dict[str, int], list[str]]:
    """Look at every state file under `root`; nothing is written.

    Returns:
        {relative name: major} of the files with a newer schema, and the relative names of the
        files that cannot be read.
    """
    newer: dict[str, int] = {}
    unreadable: list[str] = []
    for path in sorted({p for pattern in STATE_GLOBS for p in root.glob(pattern)}):
        name = path.relative_to(root).as_posix()
        try:
            data = read_state(path)
        except StateError:
            unreadable.append(name)
            continue
        major = None if data is None else schema_major(data)
        if major is not None and major > STATE_MAJOR:
            newer[name] = major
    return newer, unreadable


def _refuse_newer(root: Path) -> None:
    newer, _ = scan_state(root)
    if newer:
        raise NewerSchema(max(newer.values()))


@contextlib.contextmanager
def state_lock(root: Path) -> Iterator[None]:
    """Hold the exclusive flock on `root`/state.lock, creating the dir when needed.

    Raises:
        NewerSchema: A state file is newer. It is checked before anything is created, and again
            under the lock.
    """
    _refuse_newer(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root / "state.lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _refuse_newer(root)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock


def _write_atomic(target: Path, text: str) -> None:
    """Replace `target` with `text` through a temp file in the same dir."""
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)  # already gone after a successful replace


def update_state(name: str, mutate: Callable[[dict], object]) -> dict:
    """Read, change and atomically rewrite one state file under the state lock.

    The only way this script writes a JSON state file. `mutate` changes the dict in place, so
    keys it does not touch, unknown ones included, are kept.

    Args:
        name: The file's path relative to the state dir, such as `rigs/<rig>.json`.
        mutate: Changes the current content ({} for a new file).

    Returns:
        The content written.

    Raises:
        NewerSchema: The host state is newer; nothing is written.
        StateError: The name leaves the state dir, or the existing file is not a
            hacf.host/v1 object.
    """
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or not relative.name:
        raise StateError(f"{name}: not a file name inside the state dir")
    root = state_dir()
    target = root / relative
    with state_lock(root):
        current = read_state(target)
        if current is not None and schema_major(current) != STATE_MAJOR:
            raise StateError(f"{target}: not a {STATE_SCHEMA} file; left as it is")
        data = current or {}
        mutate(data)
        data["schema"] = STATE_SCHEMA
        _write_atomic(target, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return data


# ------------------------------------------------------------------------------------ config


def _one_line(value: object) -> str:
    """`value` as text that stays on one line."""
    text = str(value)
    return text if text.isprintable() else " ".join(text.split()).encode("unicode_escape").decode()


class _Check:
    """The problems found in one config file, one line each."""

    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, key: str, reason: str) -> None:
        self.problems.append(f"host.yml: {_one_line(key)}: {_one_line(reason)}")

    def mapping(self, key: str, value: object) -> bool:
        if isinstance(value, dict):
            return True
        self.add(key, "expected a mapping")
        return False

    def lore_desk(self, value: object) -> dict[str, str] | None:
        """The operator's note of the lore session's name; nothing in HACF reads it."""
        if not self.mapping("lore_desk", value):
            return None
        before = len(self.problems)
        for key, name in value.items():
            if key != "session":
                self.add(f"lore_desk.{key}", "unknown key")
            elif not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._@-]{1,64}", name):
                self.add("lore_desk.session", "expected 1 to 64 letters, digits or . _ @ -")
        return value if len(self.problems) == before else None

    def strings(self, key: str, value: object) -> list[str] | None:
        """A list of strings, or None after reporting each problem."""
        if not isinstance(value, list):
            self.add(key, "expected a list")
            return None
        bad = [i for i, item in enumerate(value) if not isinstance(item, str)]
        for i in bad:
            self.add(f"{key}[{i}]", "expected a string")
        return None if bad else list(value)

    def integer(self, key: str, value: object, *, positive: bool) -> int | None:
        ok = isinstance(value, int) and not isinstance(value, bool)
        if ok and (value > 0 or not positive):
            return value
        self.add(key, "expected a positive integer" if positive else "expected an integer")
        return None

    def ranged(self, key: str, value: object, low: int, high: int | None) -> int | None:
        ok = isinstance(value, int) and not isinstance(value, bool)
        if ok and value >= low and (high is None or value <= high):
            return value
        span = f"of {low} or more" if high is None else f"from {low} to {high}"
        self.add(key, f"expected an integer {span}")
        return None

    def priority(self, value: object) -> list | None:
        """Tiers: each a rig name or a list of rig names, no rig named twice."""
        if not isinstance(value, list):
            self.add("priority", "expected a list")
            return None
        seen: set[str] = set()
        before = len(self.problems)
        for i, tier in enumerate(value):
            nested = isinstance(tier, list)
            for j, name in enumerate(tier if nested else [tier]):
                key = f"priority[{i}][{j}]" if nested else f"priority[{i}]"
                if not isinstance(name, str) or not name:
                    wanted = "a rig name" if nested else "a rig name or a list of rig names"
                    self.add(key, f"expected {wanted}")
                elif name in seen:
                    self.add(key, f"rig {name} is named twice in priority")
                else:
                    seen.add(name)
        return value if len(self.problems) == before else None

    def projects(self, value: object) -> dict[str, str] | None:
        """The rig → project root binding.

        A root that fails a check on disk stays bound: the rig is still mapped, and a later
        reader treats an unreadable root as unknown. An entry of the wrong type is dropped.
        """
        if not self.mapping("projects", value):
            return None
        bound: dict[str, str] = {}
        for rig_name, root in value.items():
            key = f"projects.{rig_name}"
            if not isinstance(rig_name, str) or not rig_name:
                self.add(key, "expected a rig name")
                continue
            if not isinstance(root, str):
                self.add(key, "expected a project root path")
                continue
            bound[rig_name] = root
            if not os.path.isabs(root):
                self.add(key, "the project root is not absolute")
            elif not os.path.isdir(root):
                self.add(key, "the project root does not exist")
            elif not os.path.isdir(os.path.join(root, "missions")):
                self.add(key, "the project root has no missions/ dir")
        return bound

    def patterns(self, value: object) -> list[str] | None:
        items = self.strings("foreign_heavy_patterns", value)
        if items is None:
            return None
        before = len(self.problems)
        for i, pattern in enumerate(items):
            try:
                re.compile(pattern)
            except (re.error, RecursionError, OverflowError) as error:
                self.add(f"foreign_heavy_patterns[{i}]", f"not a regular expression: {error}")
        return items if len(self.problems) == before else None

    def paused_files(self, value: object) -> list[str] | None:
        items = self.strings("paused_files", value)
        if items is None:
            return None
        before = len(self.problems)
        for i, item in enumerate(items):
            if not os.path.isabs(os.path.expanduser(item)):
                self.add(f"paused_files[{i}]", "not an absolute path (after ~ expansion)")
        return items if len(self.problems) == before else None

    def section(self, name: str, value: object, resolved: dict) -> None:
        """Merge the `human` or `autopark` mapping into `resolved`, key by key."""
        if not self.mapping(name, value):
            return
        for key, item in value.items():
            path = f"{name}.{key}"
            if key not in resolved:
                self.add(path, "unknown key")
                continue
            default = DEFAULT_CONFIG[name][key]
            if isinstance(default, bool):
                checked = item if isinstance(item, bool) else None
                if checked is None:
                    self.add(path, "expected true or false")
            elif isinstance(default, int):
                checked = self.integer(path, item, positive=True)
            else:
                checked = self.strings(path, item)
            if checked is not None:
                resolved[key] = checked

    def remote(self, value: object) -> dict | None:
        """The normalized `remote:` section; None when it is not a mapping.

        An empty or null section is every default with no runner. A runner with a problem is
        left out. A faulty `remote_rigs` or `remote_jobs` allows nothing; a faulty
        `verdict_jobs` or `never_remote` keeps the default and its own good entries, so a
        typo never loosens either list.
        """
        if value is not None and not self.mapping("remote", value):
            return None
        resolved = copy.deepcopy(REMOTE_DEFAULTS)
        for key, item in (value or {}).items():
            path = f"remote.{key}"
            if key not in resolved:
                self.add(path, "unknown key")
            elif key == "runners":
                if self.mapping(path, item):
                    resolved[key] = self.runners(item)
            elif key == "busy_fallback_min":
                if self.ranged(path, item, 0, None) is not None:
                    resolved[key] = item
            else:
                fault = {
                    "remote_rigs": _string_fault,
                    "never_remote": _entry_fault,
                }.get(key, _regex_fault)
                good, clean = self.each(path, item, fault)
                if clean:
                    resolved[key] = good
                elif key in ("verdict_jobs", "never_remote"):
                    resolved[key] += [entry for entry in good if entry not in resolved[key]]
        return resolved

    def each(
        self, key: str, value: object, fault: Callable[[object], str | None]
    ) -> tuple[list, bool]:
        """The items of a list that pass `fault`, and whether the whole value did."""
        if not isinstance(value, list):
            self.add(key, "expected a list")
            return [], False
        good = []
        for i, item in enumerate(value):
            reason = fault(item)
            if reason is None:
                good.append(item)
            else:
                self.add(f"{key}[{i}]", reason)
        return good, len(good) == len(value)

    def runners(self, value: Mapping) -> dict[str, dict]:
        """The runners without a problem, each with every key."""
        found: dict[str, dict] = {}
        for name, spec in value.items():
            path = f"remote.runners.{name}"
            if not isinstance(name, str) or not RUNNER_NAME_RE.fullmatch(name):
                self.add(path, "not a runner name")
                continue
            if not self.mapping(path, spec):
                continue
            before = len(self.problems)
            for key in spec:
                if key not in RUNNER_KEYS:
                    self.add(f"{path}.{key}", "unknown key")
            for key in ("ssh", "os"):
                if key not in spec:
                    self.add(f"{path}.{key}", "required")
            alias = spec.get("ssh")
            if "ssh" in spec and not (isinstance(alias, str) and SSH_ALIAS_RE.fullmatch(alias)):
                self.add(f"{path}.ssh", "not a plain ssh alias")
            system = spec.get("os")
            if "os" in spec and system not in RUNNER_OSES:
                self.add(f"{path}.os", "expected linux or macos")
            slots = self.ranged(f"{path}.slots", spec.get("slots", 1), 1, 4)
            limit = self.ranged(f"{path}.max_job_s", spec.get("max_job_s", 3600), 60, 86400)
            tiers = [system, "any"]
            if "tiers" in spec:
                tiers, _ = self.each(f"{path}.tiers", spec["tiers"], _tier_fault)
            if len(self.problems) == before:
                found[name] = {
                    "ssh": alias,
                    "os": system,
                    "slots": slots,
                    "tiers": tiers,
                    "max_job_s": limit,
                }
        return found


def _string_fault(item: object) -> str | None:
    return None if isinstance(item, str) else "expected a string"


def _entry_fault(item: object) -> str | None:
    return None if isinstance(item, str) and item else "expected a non-empty string"


def _tier_fault(item: object) -> str | None:
    return None if item in RUNNER_TIERS else "expected linux, macos or any"


def _regex_fault(item: object) -> str | None:
    if not isinstance(item, str):
        return "expected a string"
    try:
        re.compile(item)
    except (re.error, RecursionError, OverflowError):
        return "not a valid regex"
    return None


def check_config(data: Mapping) -> tuple[dict, list[str]]:
    """Check a parsed host config.

    Returns:
        The config with every key (a default where the file's value is absent or invalid) and one
        `host.yml: <key path>: <reason>` line per problem.
    """
    check = _Check()
    config = copy.deepcopy(DEFAULT_CONFIG)
    for key, value in data.items():
        if key == "schema":
            if value != CONFIG_SCHEMA:
                check.add(key, f"expected {CONFIG_SCHEMA}")
            continue
        if key not in config:
            check.add(str(key), "unknown key")
            continue
        if key in ("human", "autopark"):
            check.section(key, value, config[key])
            continue
        if key == "remote":
            checked = check.remote(value)
        elif key == "lore_desk":
            checked = check.lore_desk(value)
        elif key == "priority":
            checked = check.priority(value)
        elif key == "projects":
            checked = check.projects(value)
        elif key == "foreign_heavy_patterns":
            checked = check.patterns(value)
        elif key == "gpu_busy_util_pct":
            checked = check.ranged(key, value, 1, 100)
        elif key == "cpu_lanes":
            checked = check.ranged(key, value, 1, 2)
        elif key == "heavy_lanes":
            checked = check.ranged(key, value, 1, 2)
        elif key in ("gpu_min_free_mb", "concurrent_headroom_mb", "undeclared_ram_mb"):
            checked = check.ranged(key, value, 0, None)
        elif key == "swapin_max_kbps":
            checked = check.integer(key, value, positive=True)
        elif key == "paused_files":
            checked = check.paused_files(value)
        elif key in ("ignore_rigs", "lore_review", "lore_review_remote"):
            checked = check.strings(key, value)
        elif key == "state":  # only the shape: hacf-state.py checks what is inside
            checked = value if check.mapping(key, value) else None
        else:
            checked = check.integer(key, value, positive=key == "reserve_after_minutes")
        if checked is not None:
            config[key] = checked
    for i, name in enumerate(config["ignore_rigs"]):
        if name in config["projects"]:
            check.add(f"ignore_rigs[{i}]", f"rig {name} is in both projects and ignore_rigs")
    for key in ("lore_review", "lore_review_remote"):
        for i, name in enumerate(config[key]):
            if name not in config["projects"]:
                check.add(f"{key}[{i}]", f"rig {name} is not in projects")
    return config, check.problems


def load_config(path: Path | None = None) -> tuple[dict, list[str]]:
    """Read and check the host config; a missing or empty file is all defaults."""
    path = config_path() if path is None else path
    if yaml is None:
        return check_config({})[0], ["host.yml: (top level): PyYAML is not installed"]
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = None
    except OSError as error:
        reason = f"cannot be read: {error.strerror}"
        return check_config({})[0], [f"host.yml: (top level): {_one_line(reason)}"]
    except (yaml.YAMLError, ValueError, RecursionError) as error:
        reason = f"not valid YAML: {error}"
        return check_config({})[0], [f"host.yml: (top level): {_one_line(reason)}"]
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return check_config({})[0], ["host.yml: (top level): expected a mapping"]
    return check_config(data)


# ------------------------------------------------------------------------------- remote refusal


def remote_refusal(
    *,
    config: Mapping,
    runner: str | None,
    runner_tier: str | None,
    gpu: bool,
    rig: str | None,
    job: str,
    work_tree_root: str | os.PathLike | None,
) -> str | None:
    """Why this job may not run on a remote runner: the first reason that applies, else None.

    It reads nothing but its arguments.

    Args:
        config: The checked host config.
        runner: The runner asked for by name, else None.
        runner_tier: The tier asked for, else None.
        gpu: Whether the job is a `--gpu` job.
        rig: The job's rig, else None.
        job: The job's name.
        work_tree_root: The top of the git work tree holding the job's cwd, else None.

    Returns:
        The reason. A `never_remote` reason names the configured entry, never a path.
    """
    if gpu:
        return "--gpu jobs never run remotely"
    if work_tree_root is None:
        return "not inside a git work tree"
    remote = config.get("remote")
    if not remote or not remote["runners"]:
        return "no remote runners configured"
    if runner is not None and runner not in remote["runners"]:
        return f"unknown runner {runner}"
    if runner_tier is not None:
        if runner_tier not in RUNNER_TIERS:
            return f"unknown runner tier {runner_tier}"
        if not any(runner_tier in spec["tiers"] for spec in remote["runners"].values()):
            return f"no runner offers tier {runner_tier}"
    if rig is None:
        return "no rig: remote placement needs a rig on remote.remote_rigs"
    if rig not in remote["remote_rigs"]:
        return f"rig {rig} is not on remote.remote_rigs"
    if not any(re.search(pattern, job) for pattern in remote["remote_jobs"]):
        return f"job {job} is not on remote.remote_jobs"
    names = [name.casefold() for name in (rig, *Path(work_tree_root).parts)]
    for entry in remote["never_remote"]:
        if any(name.startswith(entry.casefold()) for name in names):
            return f"never_remote: {entry}"
    return None


# ------------------------------------------------------------------------------- remote payload
#
# What a remote job ships: its cwd work tree as an exact git tree, packed as a tar, plus HACF's
# untracked ledger and, where the shipped tree declares one, a bundle of its public history. A
# tree holding a release export profile ships only what that export would publish. The source
# repository is only read: no object, ref or index of it is written.

PRIVATE_PATHS = ("dev/tests/private_records", "dev/tests/fixtures/recorded-raw")  # never shipped
LEDGER_EXTRA = "spec/compiled/architecture.yml"  # untracked in HACF, shipped as an extra
HACF_PROFILE = "dev/release_export.yml"  # a payload holding it is scanned by it
RUNNER_DIR = ".hacf-runner"  # the payload's reserved top-level path
HISTORY_MEMBER = f"{RUNNER_DIR}/history.bundle"
HISTORY_TABLE = "tool.hacf.runners.history"
PAYLOAD_GIT_TIMEOUT_S = 600
SCAN_TIMEOUT_S = 900
SCAN_RESULTS = {0: "clean", 1: "hit", 3: "unknown"}


class Payload(NamedTuple):
    """A built payload tar and what it holds."""

    path: Path
    repo: str  # the work tree root's basename
    sha: str | None  # HEAD, if any
    tree: str
    extra_sha: str | None  # sha256 of the ledger extra
    files: int  # the tar's members
    history_sha: str | None = None  # sha256 of the history bundle member
    history_blobs: Path | None = None  # every blob of the bundled history, for the scan


def _payload_env(tmp: Path | None = None, **extra: str) -> dict[str, str]:
    """The environment of a payload git call: no inherited GIT_ variable, no replaced object.

    With a tree written into `tmp`, objects are read from there too, falling back on the source.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_GRAFT_FILE=os.devnull)
    if tmp is not None and (tmp / "objects").is_dir():
        env["GIT_OBJECT_DIRECTORY"] = str(tmp / "objects")
        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = (tmp / "alternates").read_text(encoding="utf-8")
    env.update(extra)
    return env


def _git_run(
    root: Path, *args: str, env: dict[str, str] | None = None, stdin: bytes = b""
) -> subprocess.CompletedProcess:
    """`git -C <root> <args>`, never refreshing the index on disk."""
    try:
        return subprocess.run(
            ["git", "-C", str(root), "--no-optional-locks", *args],
            input=stdin,
            capture_output=True,
            env=env if env is not None else _payload_env(),
            timeout=PAYLOAD_GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Refused(f"git {args[0]} could not run") from None


def _git_out(
    root: Path, *args: str, env: dict[str, str] | None = None, stdin: bytes = b""
) -> bytes:
    """A payload git call that must succeed; its stdout."""
    done = _git_run(root, *args, env=env, stdin=stdin)
    if done.returncode != 0:
        raise Refused(f"git {args[0]} failed")
    return done.stdout


def _git_line(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return os.fsdecode(_git_out(root, *args, env=env)).rstrip("\n")


def source_root(cwd: str | os.PathLike) -> Path | None:
    """The top of the git work tree holding `cwd`; None when there is none."""
    try:
        done = _git_run(Path(cwd), "rev-parse", "--show-toplevel")
    except Refused:
        return None
    top = os.fsdecode(done.stdout).rstrip("\n")
    return Path(top) if done.returncode == 0 and top else None


def _dirty_paths(status: bytes) -> int:
    """The entries of `status --porcelain=v1 -z` that the index does not hold as on disk."""
    fields = iter(status.split(b"\0"))
    dirty = 0
    for entry in fields:
        if not entry:
            continue
        if entry[0:1] in (b"R", b"C") or entry[1:2] in (b"R", b"C"):
            next(fields, None)  # a rename or copy is followed by its origin
        if entry[1:2] != b" ":  # includes `??`, an untracked file
            dirty += 1
    return dirty


def payload_tree(root: Path, tmp: Path, *, dirty_ok: bool = False) -> tuple[str, str | None]:
    """The tree a remote job ships, and HEAD's sha if there is one.

    A clean index ships HEAD's tree. A staged change ships the index's tree, which is written
    into `tmp`: later reads of it need `_payload_env(tmp)`.

    Args:
        root: The top of the work tree.
        tmp: The caller's private directory.
        dirty_ok: Answer for a work tree that differs from the index too: the index's tree.

    Raises:
        Refused: The work tree differs from the index, or git cannot answer.
    """
    root, tmp = Path(root), Path(tmp).resolve()
    status = _git_out(
        root, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none", "-z"
    )
    dirty = _dirty_paths(status)
    if dirty and not dirty_ok:
        raise Refused(f"unstaged change or untracked file ({dirty} paths); stage them or commit")
    found = _git_run(root, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    head = os.fsdecode(found.stdout).strip() if found.returncode == 0 else None
    if head is not None:
        staged = _git_run(root, "diff", "--cached", "--quiet", "--ignore-submodules=none")
        if staged.returncode == 0:
            return _git_line(root, "rev-parse", f"{head}^{{tree}}"), head
        if staged.returncode != 1:
            raise Refused("git diff failed")
    index = root / _git_line(root, "rev-parse", "--git-path", "index")
    if not index.is_file():
        raise Refused("nothing to ship: no commit and no staged file")
    objects = root / _git_line(root, "rev-parse", "--git-path", "objects")
    # `write-tree` also saves its cache into the index it reads, so it gets a copy: the real
    # index must neither change nor name a tree that exists only in `tmp`.
    shutil.copyfile(index, tmp / "index")
    (tmp / "objects").mkdir(exist_ok=True)
    (tmp / "alternates").write_text(str(objects.resolve()), encoding="utf-8")
    env = _payload_env(
        tmp,
        GIT_INDEX_FILE=str(tmp / "index"),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="core.splitIndex",  # a split index would write beside the real one
        GIT_CONFIG_VALUE_0="false",
    )
    return _git_line(root, "write-tree", env=env), head


def _tree_has(root: Path, tree: str, path: str, env: dict[str, str]) -> bool:
    return _git_run(root, "cat-file", "-e", f"{tree}:{path}", env=env).returncode == 0


def _ledger_extra(root: Path, tree: str, env: dict[str, str]) -> bytes | None:
    """HACF's ledger when the shipped tree is HACF's and does not hold it, else None."""
    if not _tree_has(root, tree, HACF_PROFILE, env) or _tree_has(root, tree, LEDGER_EXTRA, env):
        return None
    path = root / LEDGER_EXTRA
    if not os.path.lexists(path):
        return None
    # A link, the file's or a parent's, would ship something from outside the work tree.
    plain = os.path.join(os.path.realpath(root), *LEDGER_EXTRA.split("/"))
    if os.path.realpath(path) != plain or not path.is_file():
        raise Refused(f"{LEDGER_EXTRA} is not a plain file in the work tree")
    return path.read_bytes()


def _release_version(value: str) -> tuple[int, int, int]:
    major, minor, patch = value.split(".")
    return int(major), int(minor), int(patch)


def _selector_covers(selector: str, latest: tuple[int, int, int]) -> bool:
    """Whether a profile's `versions:` selector (`all`, `<v>`, `<=<v>`, `>=<v>`) covers it."""
    if selector == "all":
        return True
    operator = selector[:2] if selector[:2] in ("<=", ">=") else ""
    bound = _release_version(selector[len(operator) :])
    return {"<=": latest <= bound, ">=": latest >= bound}.get(operator, latest == bound)


def _export_excludes(root: Path, tree: str, env: dict[str, str]) -> list[str]:
    """What the shipped tree's release export leaves out of its latest release; [] without one.

    Raises:
        Refused: The tree holds a profile whose exclude rows cannot be read, so what is
            private is unknown.
    """
    if not _tree_has(root, tree, HACF_PROFILE, env):
        return []
    unreadable = f"{HACF_PROFILE}: its exclude rows cannot be read"
    if yaml is None:
        raise Refused(unreadable)
    text = _git_out(root, "cat-file", "blob", f"{tree}:{HACF_PROFILE}", env=env)
    try:
        document = yaml.safe_load(text.decode("utf-8"))
        latest = max(_release_version(release["version"]) for release in document["releases"])
        paths = [
            row["path"] for row in document["exclude"] if _selector_covers(row["versions"], latest)
        ]
    except (yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError):
        raise Refused(unreadable) from None
    if not all(isinstance(path, str) and path for path in paths):
        raise Refused(unreadable)
    return paths


def _tar_dir(tar: tarfile.TarFile, name: str) -> None:
    info = tarfile.TarInfo(name)
    info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, 0
    tar.addfile(info)


def _tar_file(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = len(data), 0o644, 0
    tar.addfile(info, io.BytesIO(data))


def build_payload(root: Path, tmp: Path) -> Payload:
    """The payload tar of the work tree at `root`, built in the private directory `tmp`.

    The private test records never ship. A tree holding a release export profile also ships
    nothing the profile's exclude rows cover; any other ships the rest of its tree.

    Raises:
        Refused: The work tree is not shippable, or its export profile or history declaration
            does not hold.
    """
    root, tmp = Path(root).resolve(), Path(tmp).resolve()
    tree, head = payload_tree(root, tmp)
    env = _payload_env(tmp)
    top = _git_out(root, "ls-tree", "--name-only", "--full-tree", "-z", tree, env=env)
    if any(os.fsdecode(name).casefold() == RUNNER_DIR for name in top.split(b"\0")):
        raise Refused(f"the tree uses the reserved path {RUNNER_DIR}/")
    ledger = _ledger_extra(root, tree, env)
    path = tmp / "payload.tar"
    excluded = [f":(exclude){private}" for private in PRIVATE_PATHS]
    excluded += [f":(exclude,literal){path}" for path in _export_excludes(root, tree, env)]
    _git_out(
        root, "archive", "--format=tar", f"--output={path}", tree, "--", ".", *excluded, env=env
    )
    history = history_bundle(root, tree, tmp)
    try:
        with tarfile.open(path) as tar:
            names = set(tar.getnames())
        with tarfile.open(path, "a") as tar:
            if ledger is not None:
                for parent in ("spec", "spec/compiled"):  # `git archive` skips untracked dirs
                    if parent not in names:
                        _tar_dir(tar, parent)
                _tar_file(tar, LEDGER_EXTRA, ledger)
            if history is not None:
                _tar_dir(tar, RUNNER_DIR)
                _tar_file(tar, HISTORY_MEMBER, history[0].read_bytes())
        with tarfile.open(path) as tar:
            files = len(tar.getmembers())
    except tarfile.TarError:
        raise Refused("the payload tar could not be written") from None
    return Payload(
        path=path,
        repo=root.name,
        sha=head,
        tree=tree,
        extra_sha=None if ledger is None else hashlib.sha256(ledger).hexdigest(),
        files=files,
        history_sha=None if history is None else history[1],
        history_blobs=None if history is None else tmp / "history-blobs.tar",
    )


# Python 3.10 has no tomllib. This reads the one table of `key = value` lines asked for, whose
# values are strings or lists of strings.
_TOML_SKIP = re.compile(r"(?:\s|#[^\n]*)*")
_TOML_KEY = re.compile(r"([A-Za-z0-9_-]+)[ \t]*=[ \t]*")
_TOML_STRING = re.compile(r""""(?:[^"\\\n]|\\.)*"|'[^'\n]*'""")
_TOML_INTEGER = re.compile(r"[+-]?(?:0|[1-9](?:_?[0-9])*)(?![0-9A-Za-z_.:-])")
_TOML_LINE_END = re.compile(r"[ \t]*(?:#[^\n]*)?(?:\r?\n|\Z)")


def _toml_string(text: str, pos: int) -> tuple[str, int]:
    match = _TOML_STRING.match(text, pos)
    if not match:
        raise ValueError("not valid TOML")
    raw = match[0]
    value = raw[1:-1] if raw.startswith("'") else json.loads(raw)
    return value, match.end()


def _mini_toml_table(text: str, name: str, *, ints: bool = False) -> dict | None:
    """The table `[name]` of a TOML text, None when it has no such header.

    A value is a string or a list of strings, and with `ints` also a decimal integer.
    """
    head = re.search(rf"(?m)^[ \t]*\[[ \t]*{re.escape(name)}[ \t]*\][ \t]*(?:#.*)?$", text)
    if head is None:
        return None
    table: dict = {}
    pos = head.end()
    while True:
        pos = _TOML_SKIP.match(text, pos).end()
        if pos == len(text) or text[pos] == "[":
            return table
        key = _TOML_KEY.match(text, pos)
        if not key or key[1] in table:
            raise ValueError("not valid TOML")
        pos = key.end()
        if text.startswith("[", pos):
            items: list[str] = []
            pos = _TOML_SKIP.match(text, pos + 1).end()
            while not text.startswith("]", pos):
                item, pos = _toml_string(text, pos)
                items.append(item)
                pos = _TOML_SKIP.match(text, pos).end()
                if text.startswith(",", pos):
                    pos = _TOML_SKIP.match(text, pos + 1).end()
                elif not text.startswith("]", pos):
                    raise ValueError("not valid TOML")
            table[key[1]], pos = items, pos + 1
        elif ints and (number := _TOML_INTEGER.match(text, pos)):
            table[key[1]], pos = int(number[0]), number.end()
        else:
            table[key[1]], pos = _toml_string(text, pos)
        end = _TOML_LINE_END.match(text, pos)
        if not end:
            raise ValueError("not valid TOML")
        pos = end.end()


def _toml_table(text: str, name: str, *, ints: bool = False) -> dict | None:
    """The table `[name]` of a pyproject.toml, None when absent.

    Raises:
        ValueError: The text cannot be read, or `name` is not a table.
    """
    try:
        import tomllib
    except ImportError:
        return _mini_toml_table(text, name, ints=ints)
    try:
        node: object = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise ValueError("not valid TOML") from None
    for part in name.split("."):
        if not isinstance(node, dict):
            raise ValueError("not a table")
        if part not in node:
            return None
        node = node[part]
    if not isinstance(node, dict):
        raise ValueError("not a table")
    return node


def _history_declaration(root: Path, tree: str, env: dict[str, str]) -> tuple[list, str] | None:
    """`(refs, published)` of the shipped tree's history table, None without one."""
    if not _tree_has(root, tree, "pyproject.toml", env):
        return None
    where = f"pyproject.toml: {HISTORY_TABLE}"
    try:
        text = _git_out(root, "cat-file", "blob", f"{tree}:pyproject.toml", env=env)
        table = _toml_table(text.decode("utf-8"), HISTORY_TABLE)
    except UnicodeDecodeError:
        raise Refused(f"{where}: not UTF-8") from None
    except ValueError as error:
        raise Refused(f"{where}: {error}") from None
    if table is None:
        return None
    for key in table:
        if key not in ("refs", "published"):
            raise Refused(f"{where}: {key}: unknown key")
    refs, published = table.get("refs"), table.get("published")
    if not (isinstance(refs, list) and refs and all(isinstance(r, str) and r for r in refs)):
        raise Refused(f"{where}: refs: expected a non-empty list of strings")
    if not (isinstance(published, str) and published.startswith("refs/")):
        raise Refused(f"{where}: published: expected a full ref name")
    return refs, published


def _published_refs(
    root: Path, patterns: list[str], published: str, env: dict[str, str]
) -> list[tuple[str, str]]:
    """`(ref, object id)` of every matching ref, each proven to lie on the published ref."""
    if _git_run(root, "show-ref", "--verify", "-q", published, env=env).returncode != 0:
        raise Refused(f"history: {published} not found")
    tip = _git_run(root, "rev-parse", "-q", "--verify", f"{published}^{{commit}}", env=env)
    if tip.returncode != 0:
        raise Refused(f"history: {published} not found")
    tip_sha = os.fsdecode(tip.stdout).strip()
    listing = _git_line(root, "for-each-ref", "--format=%(objectname) %(refname)", env=env)
    matched = []
    for line in listing.split("\n") if listing else []:
        sha, ref = line.split(" ", 1)
        if not any(fnmatch.fnmatchcase(ref, pattern) for pattern in patterns):
            continue
        off = f"history: {ref} is not on {published}"
        commit = _git_run(root, "rev-parse", "-q", "--verify", f"{sha}^{{commit}}", env=env)
        if commit.returncode != 0:
            raise Refused(off)
        code = _git_run(
            root,
            "merge-base",
            "--is-ancestor",
            os.fsdecode(commit.stdout).strip(),
            tip_sha,
            env=env,
        ).returncode
        if code == 1:
            raise Refused(off)
        if code != 0:
            raise Refused("git merge-base failed")
        matched.append((ref, sha))
    if not matched:
        raise Refused("history: no ref matches")
    return matched


def _blob_tar(repo: Path, path: Path, env: dict[str, str]) -> None:
    """Every blob reachable in `repo`, once, under the first path that names it."""
    names: dict[bytes, bytes] = {}
    for line in _git_out(repo, "rev-list", "--objects", "--all", env=env).split(b"\n"):
        if line:
            sha, _, name = line.partition(b" ")
            names.setdefault(sha, name)
    wanted = b"".join(sha + b"\n" for sha in names)
    kinds = _git_out(repo, "cat-file", "--batch-check", env=env, stdin=wanted)
    blobs = [row.split()[0] for row in kinds.split(b"\n") if row.split()[1:2] == [b"blob"]]
    wanted = b"".join(sha + b"\n" for sha in blobs)
    out = _git_out(repo, "cat-file", "--batch", env=env, stdin=wanted)
    pos = 0
    with tarfile.open(path, "w", format=tarfile.PAX_FORMAT) as tar:
        for sha in blobs:
            end = out.index(b"\n", pos)
            size = int(out[pos:end].split()[2])
            _tar_file(tar, os.fsdecode(names[sha] or sha), out[end + 1 : end + 1 + size])
            pos = end + 1 + size + 1


def history_bundle(root: Path, tree_id: str, tmp: Path) -> tuple[Path, str, int] | None:
    """The public history the shipped tree declares, bundled in `tmp`.

    Every blob of that history is also written to `<tmp>/history-blobs.tar` for the scan.

    Args:
        root: The top of the work tree.
        tree_id: The shipped tree, whose pyproject.toml declares the history.
        tmp: The caller's private directory.

    Returns:
        `(bundle, sha256, commits)`, or None when the tree declares no history.

    Raises:
        Refused: The declaration is malformed, or a ref is not on the published one.
    """
    root, tmp = Path(root).resolve(), Path(tmp).resolve()
    env = _payload_env(tmp)
    declared = _history_declaration(root, tree_id, env)
    if declared is None:
        return None
    matched = _published_refs(root, *declared, env=env)
    # A throwaway repository that borrows the source's objects holds just the matched refs, so
    # the bundle is built with nothing written into the source.
    scratch, plain = tmp / "history", _payload_env()
    objects = (root / _git_line(root, "rev-parse", "--git-path", "objects")).resolve()
    form = _git_line(root, "rev-parse", "--show-object-format")
    _git_out(tmp, "init", "-q", f"--object-format={form}", str(scratch), env=plain)
    alternates = scratch / ".git" / "objects" / "info" / "alternates"
    alternates.parent.mkdir(parents=True, exist_ok=True)
    alternates.write_bytes(os.fsencode(objects) + b"\n")
    updates = "".join(f"create {ref} {sha}\n" for ref, sha in matched)
    _git_out(scratch, "update-ref", "--stdin", env=plain, stdin=os.fsencode(updates))
    bundle = tmp / "history.bundle"
    _git_out(scratch, "bundle", "create", "-q", str(bundle), "--all", env=plain)
    commits = int(_git_line(scratch, "rev-list", "--count", "--all", env=plain))
    _blob_tar(scratch, tmp / "history-blobs.tar", plain)
    return bundle, hashlib.sha256(bundle.read_bytes()).hexdigest(), commits


def scan_payload(payload: Payload, root: Path) -> dict:
    """The scanner's report of a payload; what it cannot answer is `unknown`.

    The scanner is the script beside this one. A payload holding HACF's profile is scanned by
    it, any other by the base rules.
    """
    try:
        with tarfile.open(payload.path) as tar:
            hacf = HACF_PROFILE in tar.getnames()
    except (OSError, tarfile.TarError):
        hacf = False
    unknown = {"result": "unknown", "profile": "hacf" if hacf else "base", "files": 0, "labels": []}
    script = Path(__file__).resolve().parent / "hacf-payload-scan.py"
    argv = [sys.executable, str(script), "--tar", str(payload.path)]
    if payload.history_blobs is not None:
        argv += ["--tar", str(payload.history_blobs)]
    if hacf:
        argv += ["--profile", str(Path(root) / HACF_PROFILE)]
    try:
        done = subprocess.run(
            [*argv, "--json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=SCAN_TIMEOUT_S,
            check=False,
        )
        report = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return unknown
    result = SCAN_RESULTS.get(done.returncode)
    if result is None or not isinstance(report, dict) or report.get("result") != result:
        return unknown
    labels = report.get("labels")
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
        return unknown
    return {**unknown, "result": result, "files": report.get("files", 0), "labels": labels}


# ------------------------------------------------------------------------------- remote transport
#
# The client side of the runner protocol. A request is the line `HACF-RUNNER 1`, one line of JSON
# and, for a run, the payload's length on a line and its bytes; stdin then stays open, and closing
# it means stop. A response is frames of one channel byte, a 4-byte big-endian length and the
# bytes: `O` the job's stdout, `E` its stderr, `R` the results tar, `X` the final JSON, after which
# nothing follows. Every failure of the transport is exit 75 with a reason, never a verdict.

RUNNER_PROTO = 1
RUNNER_FRAME_MAX = 1 << 20
RUNNER_RESULTS_MAX = 256 << 20
RUNNER_RESULTS_KEPT = 20  # result dirs under the results root
RUNNER_EOF_WAIT_S = 15.0  # after stdin closes, and after ssh exits with its output still open
RUNNER_PROBE_TIMEOUT_S = 60.0
RUNNER_DEADLINE_SLACK_S = 120  # past the runner's max_job_s, the client gives up on the link
RUNNER_PROBE_AGE_S = 60  # a cached probe younger than this is used
RUNNER_CACHE = "heavy-job.runners.json"  # beside the heavy lock
# No remote command: the runner's key forces the entry. No agent, forwarding or `SendEnv`.
SSH_OPTIONS = (
    "-a",
    "-x",
    "-o",
    "BatchMode=yes",
    "-o",
    "ClearAllForwardings=yes",
    "-o",
    "ConnectTimeout=10",
)
SSH_ENV_KEYS = ("PATH", "HOME", "USER", "LOGNAME", "LANG")


class RemoteResult(NamedTuple):
    """What a remote run came to."""

    code: int  # the job's exit code, or 75 with a reason
    reason: str | None  # why there is no verdict; None for a job that ran to its end
    results_dir: Path | None  # where its results were extracted
    peak_mb: int | None


def runner_results_root(env: Mapping[str, str] | None = None) -> Path:
    """${XDG_STATE_HOME:-~/.local/state}/hacf/runner-results."""
    env = os.environ if env is None else env
    return _xdg(env, "XDG_STATE_HOME", ".local", "state") / "hacf" / "runner-results"


def _send_request(
    fd: int, head: bytes, payload: io.BufferedIOBase | None, length: int, stop: threading.Event
) -> None:
    """Write the request to `fd`, keep it open until `stop`, then close it (the writer thread).

    A payload shorter than the length announced closes it at once: the far end must not wait.
    """

    def put(data: bytes) -> bool:
        view = memoryview(data)
        while view and not stop.is_set():
            if select.select([], [fd], [], 0.1)[1]:
                with contextlib.suppress(BlockingIOError):
                    view = view[os.write(fd, view) :]
        return not view

    try:
        os.set_blocking(fd, False)
        if not put(head):
            return
        while length:
            chunk = payload.read(min(length, 1 << 16))
            if not chunk or not put(chunk):
                return
            length -= len(chunk)
        stop.wait()
    except OSError:
        pass  # the far end stopped reading: its answer says why
    finally:
        os.close(fd)


def _ssh_exchange(
    alias: str,
    head: bytes,
    payload: io.BufferedIOBase | None,
    length: int,
    sinks: Mapping[bytes, Callable[[bytes], object]],
    timeout: float | None = None,
    deadline_s: float | None = None,
) -> tuple[dict | None, str]:
    """One request over ssh: `(the X frame's object, "")`, or `(None, why there is none)`.

    Each frame before `X` goes to its channel's sink; a channel with no sink is a fault. SIGINT or
    SIGTERM closes ssh's stdin and gives `X` RUNNER_EOF_WAIT_S to arrive. ssh runs in its own
    session, so a terminal's Ctrl-C reaches it only through that close; its stderr is the caller's.
    The reasons are `ssh`, `transport`, `results too large` and `interrupted`. `timeout` ends the
    exchange at once. `deadline_s` closes stdin when it passes, gives `X` RUNNER_EOF_WAIT_S and
    then kills ssh: `transport timeout`, whatever arrived meanwhile.
    """
    received: list[int] = []
    stop = threading.Event()
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for number in (signal.SIGINT, signal.SIGTERM):
            if signal.getsignal(number) not in (signal.SIG_IGN, None):
                previous[number] = signal.signal(number, lambda got, _frame: received.append(got))
    proc = writer = None
    try:
        env = {key: os.environ[key] for key in SSH_ENV_KEYS if key in os.environ}
        read_end, write_end = os.pipe()
        try:
            proc = subprocess.Popen(
                ["ssh", *SSH_OPTIONS, alias],
                stdin=read_end,
                stdout=subprocess.PIPE,
                env=env,
                start_new_session=True,
            )
        except OSError:
            os.close(write_end)
            return None, "ssh"
        finally:
            os.close(read_end)
        writer = threading.Thread(
            target=_send_request, args=(write_end, head, payload, length, stop), daemon=True
        )
        writer.start()
        overdue: list[bool] = []
        answer, why = _read_frames(proc, sinks, stop, received, timeout, deadline_s, overdue)
        stop.set()
        if overdue:
            return None, "transport timeout"  # ssh is killed below
        if answer is None and why:
            if received:
                return None, "interrupted"
            return None, why
        try:
            code = proc.wait(timeout=RUNNER_EOF_WAIT_S)
        except subprocess.TimeoutExpired:
            code = None
        if answer is not None:
            return answer, ""
        if received:
            return None, "interrupted"
        return None, "ssh" if code == 255 else "transport"
    finally:
        stop.set()
        if proc is not None:
            if proc.poll() is None:
                _killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            proc.stdout.close()
        if writer is not None:
            writer.join()
        for number, handler in previous.items():
            signal.signal(number, handler)


def _read_frames(
    proc: subprocess.Popen,
    sinks: Mapping[bytes, Callable[[bytes], object]],
    stop: threading.Event,
    received: list[int],
    timeout: float | None,
    deadline_s: float | None,
    overdue: list[bool],
) -> tuple[dict | None, str]:
    """Demultiplex ssh's stdout up to `X`.

    Returns `(X's object, "")`; `(None, why)` for a fault, a timeout or a wait that ran out; and
    `(None, "")` at the end of the stream, where ssh's exit code says which fault it was. Once
    `deadline_s` passes, `overdue` is filled and stdin closed; the stream is read on for
    RUNNER_EOF_WAIT_S.
    """
    fd = proc.stdout.fileno()
    buffer, results = bytearray(), 0
    deadline = math.inf if timeout is None else time.monotonic() + timeout
    limit = math.inf if deadline_s is None else time.monotonic() + deadline_s
    told = exited = False
    quiet = math.inf  # once ssh has exited: how long its open stdout may stay silent
    while True:
        now = time.monotonic()
        if received and not told:
            told = True
            stop.set()  # closes ssh's stdin: the entry stops its job and answers
            deadline = min(deadline, now + RUNNER_EOF_WAIT_S)
        if now >= limit:
            overdue.append(True)
            limit = math.inf
            stop.set()
            deadline = min(deadline, now + RUNNER_EOF_WAIT_S)
        if not exited and proc.poll() is not None:
            exited, quiet = True, now + RUNNER_EOF_WAIT_S
        if now >= deadline:
            return None, "transport"
        if not select.select([fd], [], [], 0.1)[0]:
            if time.monotonic() >= quiet:
                return None, ""
            continue
        chunk = os.read(fd, 1 << 16)
        if not chunk:
            return None, ""
        buffer += chunk
        while len(buffer) >= 5:
            channel, size = bytes(buffer[:1]), struct.unpack_from(">I", buffer, 1)[0]
            if size > RUNNER_FRAME_MAX or (channel != b"X" and channel not in sinks):
                return None, "transport"
            if len(buffer) < 5 + size:
                break
            data = bytes(buffer[5 : 5 + size])
            del buffer[: 5 + size]
            if channel == b"X":
                try:
                    answer = json.loads(data.decode("utf-8"))
                except (ValueError, RecursionError):
                    return None, "transport"
                if buffer or not isinstance(answer, dict):
                    return None, "transport"
                return answer, ""
            if channel == b"R":
                results += size
                if results > RUNNER_RESULTS_MAX:
                    return None, "results too large"
            sinks[channel](data)
        if exited:  # slow sinks are not silence: the wait starts again after them
            quiet = time.monotonic() + RUNNER_EOF_WAIT_S


def _request_head(meta: Mapping) -> bytes:
    line = json.dumps(meta, separators=(",", ":")).encode()
    return b"HACF-RUNNER %d\n%s\n" % (RUNNER_PROTO, line)


def _runner_reason(reason: object) -> str:
    """A reason the far end gave, as one bounded line."""
    if reason == "protocol":
        return f"runner entry outdated: install {HACF_HOST_VERSION}"
    return _one_line(reason)[:300]


def _relay(stream: object) -> Callable[[bytes], None]:
    """A sink writing to `stream`'s bytes, flushed; a reader that went away ends the relaying."""
    broken: list[bool] = []

    def write(data: bytes) -> None:
        if broken:
            return
        try:
            stream.flush()  # text written before these bytes goes first
            stream.buffer.write(data)
            stream.buffer.flush()
        except (OSError, ValueError):
            broken.append(True)

    return write


def remote_exec(
    runner: Mapping,
    meta: Mapping,
    payload_path: Path,
    results_root: Path,
    *,
    deadline_s: float | None = None,
) -> RemoteResult:
    """Run one job on a runner and bring back its output, exit code and results.

    The job's stdout and stderr are relayed as they arrive. Results are verified against their
    length and sha256, checked member by member and extracted into `results_root/<job-id>/`,
    where the newest RUNNER_RESULTS_KEPT dirs are kept.

    Args:
        runner: One runner of the checked config's `remote.runners`.
        meta: The request's meta, as the protocol names its keys.
        payload_path: The payload tar.
        results_root: Where job results are kept (see `runner_results_root`).
        deadline_s: The seconds the whole exchange may take; None for no limit.

    Returns:
        The job's code with no reason; else the runner's refusal, or 75 with `ssh`, `transport`,
        `transport timeout`, `interrupted`, `results too large`, `results` or `payload`.
    """

    def failed(reason: str) -> RemoteResult:
        return RemoteResult(EXIT_BUSY, reason, None, None)

    try:
        payload = open(payload_path, "rb")
    except OSError:
        return failed("payload")
    with payload:
        length = os.fstat(payload.fileno()).st_size
        head = _request_head(meta) + b"%d\n" % length
        digest, received = hashlib.sha256(), [0]
        try:
            with tempfile.TemporaryFile() as tar_file:

                def keep(data: bytes) -> None:
                    tar_file.write(data)
                    digest.update(data)
                    received[0] += len(data)

                sinks = {b"O": _relay(sys.stdout), b"E": _relay(sys.stderr), b"R": keep}
                answer, why = _ssh_exchange(
                    runner["ssh"], head, payload, length, sinks, deadline_s=deadline_s
                )
                if answer is None:
                    return failed(why)
                code, reason = answer.get("code"), answer.get("reason")
                if type(code) is not int or not 0 <= code <= 255:
                    return failed("transport")
                peak = answer.get("peak_mb") if type(answer.get("peak_mb")) is int else None
                if reason is not None:  # a refusal or a stop: there are no results to take
                    if code == 0:
                        return failed("transport")
                    return RemoteResult(code, _runner_reason(reason), None, peak)
                size, sha = answer.get("results_len"), answer.get("results_sha256")
                if type(size) is not int or size != received[0] or sha != digest.hexdigest():
                    return failed("transport")
                tar_file.seek(0)
                results_dir = _extract_results(tar_file, Path(results_root), str(meta.get("job")))
        except (tarfile.TarError, ValueError, EOFError):
            return failed("transport")
        except OSError:
            return failed("results")  # this host could not keep them
    if results_dir is None:
        return failed("transport")
    _prune_results(Path(results_root), results_dir)
    return RemoteResult(code, None, results_dir, peak)


def _result_members(tar: tarfile.TarFile) -> list[tuple[tarfile.TarInfo, tuple[str, ...]]] | None:
    """Each member with its path parts; None when one may not be extracted.

    Only dirs and regular files, relative names with no `..`, no name twice, and no file where
    another member needs a dir.
    """
    found: list[tuple[tarfile.TarInfo, tuple[str, ...]]] = []
    dirs: set[tuple[str, ...]] = set()
    files: set[tuple[str, ...]] = set()
    total = 0
    for info in tar:
        parts = tuple(part for part in info.name.split("/") if part not in ("", "."))
        if info.name.startswith("/") or ".." in parts or "\0" in info.name:
            return None
        regular = info.isreg() and info.sparse is None and bool(parts)
        if not (info.isdir() or regular):
            return None
        total += info.size if info.isreg() else 0
        if total > RUNNER_RESULTS_MAX or parts in files or (info.isreg() and parts in dirs):
            return None
        dirs.update(parts[:end] for end in range(1, len(parts)))
        (files if info.isreg() else dirs).add(parts)
        found.append((info, parts))
    return None if files & dirs else found


def _extract_results(tar_file: io.BufferedIOBase, root: Path, job: str) -> Path | None:
    """Extract the results tar into a new `<job-id>` dir under `root`; None, and nothing, if unsafe.

    Raises:
        tarfile.TarError: It is no tar.
        OSError: This host cannot write it; the dir is removed.
    """
    with tarfile.open(fileobj=tar_file, mode="r:") as tar:
        members = _result_members(tar)
        if members is None:
            return None
        name = re.sub(r"[^A-Za-z0-9._-]", "_", job).lstrip(".")[:100] or "job"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = root / f"{name}-{utcnow():%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
        target.mkdir(mode=0o700)
        try:
            for info, parts in members:
                path = target.joinpath(*parts)
                if info.isdir():
                    path.mkdir(mode=0o755, parents=True, exist_ok=True)
                    continue
                path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
                with os.fdopen(fd, "wb") as out:
                    source = tar.extractfile(info)
                    shutil.copyfileobj(source, out)
                    if out.tell() != info.size:
                        raise tarfile.ReadError("short member")
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
    return target


def _prune_results(root: Path, newest: Path) -> None:
    """Keep the RUNNER_RESULTS_KEPT newest dirs directly under `root`, `newest` among them."""
    with contextlib.suppress(OSError):
        top = os.path.realpath(root)
        found = []
        for entry in os.scandir(top):
            if entry.is_dir(follow_symlinks=False) and entry.name != newest.name:
                found.append((entry.stat(follow_symlinks=False).st_mtime_ns, entry.name))
        for _, name in sorted(found, reverse=True)[RUNNER_RESULTS_KEPT - 1 :]:
            path = os.path.join(top, name)
            if os.path.realpath(path) == path:
                shutil.rmtree(path, ignore_errors=True)


def _probe_cache(path: Path) -> dict:
    """The cache's content; {} when it cannot be read."""
    try:
        return read_state(path) or {}
    except StateError:
        return {}


def _ask_runner(runner: Mapping) -> dict:
    """One `op: probe` and what it says now, as a cache entry; any failure is `down`."""
    entry: dict = dict.fromkeys(
        ("reason", "blocked_until", "free_slots", "slots", "os", "entry_version", "proto",
         "mem_avail_mb", "min_free_mb")
    )  # fmt: skip
    entry.update(state="down", at=_utc())
    answer, why = _ssh_exchange(
        runner["ssh"], _request_head({"op": "probe"}), None, 0, {}, RUNNER_PROBE_TIMEOUT_S
    )
    if answer is None:
        return {**entry, "reason": why}
    code, state, reason = answer.get("code"), answer.get("state"), answer.get("reason")
    if code != 0 or state not in ("up", "blocked") or not isinstance(answer.get("os"), str):
        refused = reason is not None and code != 0
        return {**entry, "reason": _runner_reason(reason) if refused else "transport"}
    for key in ("free_slots", "slots", "proto", "mem_avail_mb", "min_free_mb"):
        entry[key] = answer.get(key) if type(answer.get(key)) is int else None
    for key in ("blocked_until", "os", "entry_version"):
        value = answer.get(key)
        entry[key] = _one_line(value)[:100] if isinstance(value, str) else None
    entry.update(state=state, reason=None if reason is None else _runner_reason(reason))
    if entry["os"] != runner["os"]:
        entry.update(state="down", reason="os mismatch", blocked_until=None)
    return entry


def _cached_probe(name: str, max_age_s: float) -> dict | None:
    """The cached entry `probe` answers with instead of asking the runner, else None."""
    known = _probe_cache(heavy_lock_path().parent / RUNNER_CACHE).get("runners")
    entry = known.get(name) if isinstance(known, dict) else None
    if isinstance(entry, dict) and entry.get("state") in ("up", "blocked", "down"):
        now, at = utcnow(), _parse_utc(entry.get("at"))
        until = _parse_utc(entry.get("blocked_until"))
        if entry["state"] == "blocked" and until is not None and now < until:
            return entry
        if at is not None and 0 <= (now - at).total_seconds() < max_age_s:
            return entry
    return None


def probe(
    name: str,
    runner: Mapping,
    *,
    max_age_s: float = RUNNER_PROBE_AGE_S,
    store: bool = True,
    refresh: bool = False,
) -> dict:
    """The state of a runner: `up`, `blocked` or `down`, from the cache or a fresh probe.

    A cached entry younger than `max_age_s` is returned as it is, and a `blocked` one whose
    `blocked_until` is still ahead is returned whatever its age, with no ssh.

    Args:
        name: The runner's name in the config.
        runner: Its checked config.
        max_age_s: How old an entry may be.
        store: Keep a fresh answer in the cache; False writes nothing.
        refresh: Ignore the cached entry, a block window included, and ask the runner. Only
            `runner check --refresh` sets it.

    Raises:
        NewerSchema: The answer cannot be stored under a newer HACF's state.
    """
    path = heavy_lock_path().parent / RUNNER_CACHE
    held = None if refresh else _cached_probe(name, max_age_s)
    if held is not None:
        return held
    entry = _ask_runner(runner)
    if store and entry["reason"] != "interrupted":  # the caller's signal says nothing of it
        with state_lock(state_dir()):
            data = _probe_cache(path)
            if (schema_major(data) or STATE_MAJOR) <= STATE_MAJOR:
                if not isinstance(data.get("runners"), dict):
                    data["runners"] = {}
                data["runners"][name] = entry
                data["schema"] = STATE_SCHEMA
                _write_atomic(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return entry


# ------------------------------------------------------------------------------- tiers, tickets


def tier_of(rig_name: str | None, priority: Sequence) -> int:
    """The index of the tier holding the rig; an unlisted rig or None ranks below them all."""
    for index, tier in enumerate(priority):
        if rig_name in (tier if isinstance(tier, list) else [tier]):
            return index
    return len(priority)


def checkout_root(script: Path) -> Path | None:
    """The checkout holding this script at openrig/hacf/bin/; None for any other copy of it."""
    path = script.resolve()
    if path.parent.parts[-3:] != ("openrig", "hacf", "bin"):
        return None
    return path.parents[3]


def _rig_of_checkout(root: Path) -> str | None:
    """The one rig host.yml `projects` binds to `root`; None when none or several do.

    A relative project root is passed over: it would be resolved against the cwd.
    """
    config, _ = load_config()
    here = root.resolve()
    names = [
        name
        for name, project in config["projects"].items()
        if os.path.isabs(os.path.expanduser(project))
        and Path(os.path.expanduser(project)).resolve() == here
    ]
    return names[0] if len(names) == 1 else None


def job_rig(
    args: argparse.Namespace, env: Mapping[str, str], root: Path | None = None
) -> str | None:
    """A ticket's rig (R288), the first of --rig, the session's and the checkout's, else None.

    The session's is the part after `@` of OPENRIG_SESSION_NAME; the checkout's is the rig of
    `root`, the calling script's own checkout (never the cwd).
    """
    if args.rig:
        return args.rig
    session = env.get("OPENRIG_SESSION_NAME", "")
    if SESSION_RE.fullmatch(session):
        return session.split("@")[1]
    return None if root is None else _rig_of_checkout(root)


# ------------------------------------------------------------------------------- the adapter


def rig(*argv: str, timeout: float) -> tuple[int, str, str]:
    """Run `rig <argv>`: the one place this script calls OpenRig.

    HACF_HOST_RIG names the binary, else `rig` from PATH. The command runs in its own process
    group, and the whole group is killed at the timeout.

    Returns:
        (exit code, stdout, stderr); 127 when it cannot be run, 124 when it timed out.
    """
    command = [os.environ.get("HACF_HOST_RIG") or "rig", *argv]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        return RIG_NOT_RUN, "", f"cannot run {command[0]}: {error.strerror}"
    try:
        out, err = process.communicate(timeout=timeout)
        return process.returncode, out, err
    except subprocess.TimeoutExpired:
        _kill_group(process)
        out, err = process.communicate()
        return RIG_TIMED_OUT, out, f"{err}timed out after {timeout:g} s"
    finally:
        if process.poll() is None:  # interrupted: leave nothing running
            _kill_group(process)
            process.wait()


def _kill_group(process: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def parse_json(text: str) -> object | None:
    """The JSON value in `text`, or None on a parse error."""
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def json_rig(*argv: str, timeout: float) -> object | None:
    """`rig <argv>`'s stdout parsed as JSON, or None on a parse error.

    The exit code is not looked at; a caller that needs it uses `rig` and `parse_json`.
    """
    return parse_json(rig(*argv, timeout=timeout)[1])


def _exit_reason(rc: int, err: str) -> str:
    """A failed `rig` call: its exit code and the last line of its stderr."""
    detail = (err.strip().splitlines() or [""])[-1]
    return f"exit {rc}" + (f": {detail}" if detail else "")


def _rig_objects(*argv: str, timeout: float) -> tuple[list[dict] | None, str]:
    """`rig <argv>`'s stdout as a JSON list of objects: (list, "") or (None, why not)."""
    rc, out, err = rig(*argv, timeout=timeout)
    if rc != 0:
        return None, _exit_reason(rc, err)
    items = parse_json(out)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return None, "its output is not a JSON list of objects"
    return items, ""


def rig_statuses() -> tuple[dict[str, list[str]] | None, str]:
    """Each rig `rig ps --json` shows, with the status of every row of that name.

    Returns:
        ({name: statuses}, "") or (None, why the answer is unknown).
    """
    rc, out, err = rig("ps", "--json", timeout=RIG_PS_TIMEOUT_S)
    if rc != 0:
        return None, _exit_reason(rc, err)
    rows = parse_json(out)
    if not isinstance(rows, list) or not all(
        isinstance(r, dict) and isinstance(r.get("name"), str) and isinstance(r.get("status"), str)
        for r in rows
    ):
        return None, "its output is not a list of rigs with a name and a status"
    found: dict[str, list[str]] = {}
    for row in rows:
        found.setdefault(row["name"], []).append(row["status"])
    return found, ""


def _not_stopped(statuses: Mapping[str, list[str]]) -> list[str]:
    return sorted(name for name, seen in statuses.items() if any(s != "stopped" for s in seen))


def running_rigs() -> tuple[list[str] | None, str]:
    """The names of the rigs `rig ps --json` shows running or partly running.

    Returns:
        (names, "") or (None, why the answer is unknown).
    """
    statuses, why = rig_statuses()
    return (None, why) if statuses is None else (_not_stopped(statuses), "")


# ------------------------------------------------------------------------------- boundary


def _bound_root(rig_name: str, config: Mapping) -> str | None:
    """The project root the config binds the rig to; None when unmapped or ignored (R185)."""
    if rig_name in config["ignore_rigs"]:
        return None
    return config["projects"].get(rig_name)


def _unmapped_line(rig_name: str) -> str:
    return f"{_one_line(rig_name)} is not mapped in host.yml projects"


def _result(problems: Sequence[str], at_rest: str) -> dict:
    """One check's answer: ok with `at_rest` as its reason, else every problem."""
    reason = "; ".join(problems) if problems else at_rest
    return {"ok": not problems, "reason": _one_line(reason)}


def _shown(value: object) -> str:
    """A field's value as a reason prints it."""
    return value if isinstance(value, str) else json.dumps(value)


def _seat_problems(node: Mapping) -> list[str]:
    """Why one node of `rig ps --nodes` is not at rest (R205); empty when it is."""
    problems = []
    activity = node.get("agentActivity")
    if not isinstance(activity, dict):
        problems.append("agentActivity missing")
    else:
        if "state" not in activity:
            problems.append("agentActivity.state missing")
        elif activity["state"] != "idle":
            problems.append(f"agentActivity.state {_shown(activity['state'])}")
        # `stale` is optional: OpenRig sets it on a reading that no longer holds.
        if activity.get("stale", False) is not False:
            problems.append(f"agentActivity.stale {_shown(activity['stale'])}")
    for key, wanted in (("needsAttention", False), ("arbitratedNeedsInput", False)):
        if key not in node:
            problems.append(f"{key} missing")
        elif node[key] is not wanted:  # null is "no answer", never false
            problems.append(f"{key} {_shown(node[key])}")
    if "lifecycleState" not in node:
        problems.append("lifecycleState missing")
    elif node["lifecycleState"] != "running":
        problems.append(f"lifecycleState {_shown(node['lifecycleState'])}")
    return problems


def check_seats(rig_name: str) -> dict:
    """B1: every seat of the rig is at rest, from the live `rig ps --nodes` fields."""
    nodes, why = _rig_objects(
        "ps", "--nodes", "--rig", rig_name, "--full", "--json", timeout=RIG_PS_TIMEOUT_S
    )
    if nodes is None:
        return _result([f"unknown: rig ps failed: {why}"], "")
    if not nodes:
        return _result(["unknown: rig ps lists no node"], "")
    problems = []
    for index, node in enumerate(nodes):
        name = node.get("canonicalSessionName") or node.get("logicalId") or f"node {index}"
        problems += [f"{name}: {problem}" for problem in _seat_problems(node)]
    return _result(problems, f"{len(nodes)} seats idle")


def _queue_rows(states: str) -> tuple[list[dict] | None, str]:
    """The host's queue rows in `states`: (rows, "") or (None, why they are unknown).

    A full page is returned with why it may be incomplete.
    """
    rows, why = _rig_objects(
        "queue",
        "list",
        "-A",
        "--state",
        states,
        "--json",
        "--limit",
        str(QUEUE_LIMIT),
        timeout=RIG_QUEUE_TIMEOUT_S,
    )
    if rows is None:
        return None, f"rig queue list failed: {why}"
    if not all(isinstance(row.get("destinationSession"), str) for row in rows):
        return None, "rig queue list failed: a row has no destinationSession"
    if len(rows) >= QUEUE_LIMIT:
        return rows, f"the list reached --limit {QUEUE_LIMIT} and may be incomplete"
    return rows, ""


def _of_rig(session: object, rig_name: str) -> bool:
    return isinstance(session, str) and session.endswith(f"@{rig_name}")


def check_queue(rig_name: str) -> dict:
    """B2: no in-progress row is addressed to a seat of the rig."""
    rows, why = _queue_rows("in-progress")
    problems = [f"unknown: {why}"] if why else []
    busy = [
        str(row.get("qitemId") or "a row without an id")
        for row in rows or []
        if _of_rig(row["destinationSession"], rig_name)
    ]
    if busy:
        problems.insert(0, f"in-progress: {', '.join(busy)}")
    return _result(problems, "no in-progress row is addressed to the rig")


def _cannot_read(error: OSError) -> str:
    if isinstance(error, FileNotFoundError):
        return "cannot be read: no such file"
    return f"cannot be read: {error.strerror}"


def _subdirs(parent: Path) -> tuple[list[Path], list[tuple[Path, str]]]:
    """The directories in `parent` (hidden names passed over) and the entries it cannot judge.

    Raises:
        OSError: `parent` cannot be listed.
    """
    found: list[Path] = []
    unknown: list[tuple[Path, str]] = []
    for name in sorted(os.listdir(parent)):
        if name.startswith("."):
            continue
        entry = parent / name
        try:
            mode = entry.stat().st_mode
        except OSError as error:  # a dangling link included
            unknown.append((entry, _cannot_read(error)))
            continue
        if stat.S_ISDIR(mode):
            found.append(entry)
    return found, unknown


def _spec_status(spec: Path) -> tuple[str | None, str]:
    """A SPEC.md's front matter `hacf_status`: (status, "") or (None, why it is unknown)."""
    try:
        if not stat.S_ISREG(spec.stat().st_mode):  # a fifo would block the read
            return None, "SPEC.md is not a file"
        text = spec.read_text(encoding="utf-8")
    except OSError as error:
        return None, f"SPEC.md {_cannot_read(error)}"
    except UnicodeDecodeError:
        return None, "SPEC.md cannot be read: not UTF-8"
    match = FRONTMATTER_RE.match(text)
    if match is None:
        return None, "no front matter"
    try:
        data = yaml.safe_load(match[1])
    except Exception:  # PyYAML raises more than YAMLError; every failure means unknown
        return None, "front matter is not valid YAML"
    if not isinstance(data, dict):
        return None, "front matter is not a mapping"
    if "hacf_status" not in data:
        return None, "no hacf_status"
    status = data["hacf_status"]
    if not isinstance(status, str):
        return None, "hacf_status is not a string"
    return status, ""


def slice_statuses(root: str) -> tuple[list[tuple[str, str | None, str]] | None, str]:
    """Every `missions/*/slices/*/SPEC.md` under the bound root, read directly (R185, R197).

    Returns:
        ([(slice dir relative to the root, status or None, why it is unknown)], ""), or
        (None, why the whole project is unknown). A path that cannot be read is listed with a
        status of None, never left out.
    """
    if not os.path.isabs(root):
        return None, f"the project root {root} is not absolute"
    base = Path(root)
    try:
        missions, unknown = _subdirs(base / "missions")
    except OSError as error:
        return None, f"{base / 'missions'} {_cannot_read(error)}"
    found: list[tuple[str, str | None, str]] = []

    def note(path: Path, status: str | None, why: str) -> None:
        found.append((path.relative_to(base).as_posix(), status, why))

    for path, why in unknown:
        note(path, None, why)
    for mission in missions:
        slices = mission / "slices"
        try:
            directories, unknown = _subdirs(slices)
        except FileNotFoundError as error:
            if slices.is_symlink():
                note(slices, None, _cannot_read(error))
            continue  # a mission without slices
        except OSError as error:
            note(slices, None, _cannot_read(error))
            continue
        for path, why in unknown:
            note(path, None, why)
        for directory in directories:
            spec = directory / "SPEC.md"
            try:
                spec.lstat()
            except FileNotFoundError:
                continue  # nothing to read: not a slice yet
            except OSError as error:
                note(directory, None, f"SPEC.md {_cannot_read(error)}")
                continue
            note(directory, *_spec_status(spec))
    return sorted(found, key=lambda item: item[0]), ""


def check_slices(root: str) -> dict:
    """B3: no slice of the rig's bound project is in flight."""
    slices, why = slice_statuses(root)
    if slices is None:
        return _result([f"unknown: {why}"], "")
    problems = [
        f"{name}: {why}" if status is None else f"{name}: hacf_status {status}"
        for name, status, why in slices
        if status not in AT_REST
    ]
    return _result(problems, f"{len(slices)} slices at rest")


def heavy_lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The heavy-job lock, at host_gate.py's path (R190)."""
    env = os.environ if env is None else env
    override = env.get(LOCK_PATH_VAR)
    if override:
        return Path(override)
    return _xdg(env, "XDG_STATE_HOME", ".local", "state") / "hacf" / "heavy-job.lock"


def _usable_pid(pid: object) -> bool:
    return isinstance(pid, int) and not isinstance(pid, bool) and pid > 0


def pid_alive(pid: object) -> bool:
    """Whether `pid` names a running (not zombie) process."""
    if not _usable_pid(pid):
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        return text.rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def _holder_problems(rig_name: str) -> list[str]:
    """Each lane's holder record that is the rig's or unjudgeable."""
    lock = heavy_lock_path()
    return [
        problem for lane in LANES for problem in _record_problems(rig_name, record_path(lock, lane))
    ]


def _record_problems(rig_name: str, path: Path) -> list[str]:
    """One holder record, when it is the rig's or cannot be judged.

    A record without `rig` (an older client's) is attributed to no rig, and one whose process is
    gone holds nothing.
    """
    try:
        record = read_state(path)
    except StateError as error:
        return [f"unknown: the heavy lock's holder record: {error}"]
    if record is None:
        return []
    holder = record.get("rig")
    if holder is None:
        return []
    if not isinstance(holder, str):
        return [f"unknown: {path}: rig is not a name"]
    if holder != rig_name:
        return []
    pid = record.get("pid")
    if not _usable_pid(pid):
        return [f"unknown: {path}: names the rig with no usable pid"]
    if not pid_alive(pid):
        return []
    return [f"holds the heavy lock: job {record.get('job')} (pid {pid})"]


def _ticket_problems(rig_name: str, root: Path) -> list[str]:
    """The live tickets of the rig in `queue/*.json` (SuperPRD §5.4), and those it cannot judge."""
    queue = root / "queue"
    try:
        names = sorted(os.listdir(queue))
    except FileNotFoundError as error:
        if not queue.is_symlink():
            return []  # nothing has ever been queued
        return [f"unknown: the ticket queue {_cannot_read(error)}"]
    except OSError as error:
        return [f"unknown: the ticket queue {_cannot_read(error)}"]
    problems = []
    for name in names:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        label = f"queue/{name}"
        try:
            ticket = read_state(queue / name)
        except StateError as error:
            problems.append(f"unknown: {error}")
            continue
        if ticket is None:
            if (queue / name).is_symlink():
                problems.append(f"unknown: {label}: unreadable")
            continue  # removed since the listing
        if schema_major(ticket) != STATE_MAJOR:
            problems.append(f"unknown: {label}: not a {STATE_SCHEMA} ticket")
            continue
        owner = ticket.get("rig")
        if owner is None:
            continue
        if not isinstance(owner, str):
            problems.append(f"unknown: {label}: rig is not a name")
        elif owner == rig_name:
            pid = ticket.get("pid")
            if not _usable_pid(pid):
                problems.append(f"unknown: {label}: names the rig with no usable pid")
            elif pid_alive(pid):
                problems.append(f"queued job {ticket.get('job')} (pid {pid}, {label})")
    return problems


def check_heavy(rig_name: str) -> dict:
    """B4: the rig neither holds the heavy-job lock nor has a queued job."""
    root = state_dir()
    newer, _ = scan_state(root)
    problems = []
    if newer:  # a newer HACF may keep its holder and tickets elsewhere
        problems.append(f"unknown: the host state holds a newer schema v{max(newer.values())}")
    problems += _holder_problems(rig_name) + _ticket_problems(rig_name, root)
    return _result(problems, "no heavy lock held and no job queued")


def boundary(rig_name: str, root: str) -> dict:
    """Whether the rig bound to `root` is at a slice boundary (SuperPRD §5.9), read afresh.

    Anything that cannot be read or judged makes its check not ok, with the reason.
    """
    checks = {
        "B1": check_seats(rig_name),
        "B2": check_queue(rig_name),
        "B3": check_slices(root),
        "B4": check_heavy(rig_name),
    }
    at_boundary = all(check["ok"] for check in checks.values())
    return {"rig": rig_name, "at_boundary": at_boundary, "checks": checks}


def _boundary_lines(report: Mapping) -> list[str]:
    """One line per check, then the verdict."""
    lines = [
        f"{name}: {'ok' if check['ok'] else 'no'} - {check['reason']}"
        for name, check in report["checks"].items()
    ]
    return [*lines, f"at boundary: {'yes' if report['at_boundary'] else 'no'}"]


# ------------------------------------------------------------------------------- resume point


def _git_head(root: str) -> str:
    """`git -C <root> rev-parse HEAD`, or `unknown`."""
    if not os.path.isabs(root):
        return "unknown"
    # GIT_DIR and its kin would override -C.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        done = subprocess.run(
            ["git", "-C", root, "rev-parse", "HEAD"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=GIT_TIMEOUT_S,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    head = done.stdout.strip()
    return head if done.returncode == 0 and head else "unknown"


def _slice_lines(root: str) -> list[str]:
    slices, why = slice_statuses(root)
    if slices is None:
        return [f"- unknown: {why}"]
    lines = []
    for name, status, why in slices:
        value = f"unknown, {why}" if status is None else status
        rest = "at rest" if status in AT_REST else "in flight"
        lines.append(f"- {name}: {value} ({rest})")
    return lines or ["- none"]


def _row_lines(rig_name: str) -> list[str]:
    """The active rows a seat of the rig sent or was sent, from one `rig queue list` call."""
    rows, why = _queue_rows("pending,in-progress,blocked")
    lines = []
    for row in rows or []:
        source, destination = row.get("sourceSession"), row["destinationSession"]
        if not (_of_rig(source, rig_name) or _of_rig(destination, rig_name)):
            continue
        tags = row.get("tags")
        tags = ", ".join(str(tag) for tag in tags) if isinstance(tags, list) else ""
        # Each field is made one line by itself, so an odd one does not escape the others.
        qitem, state, source, destination, summary, tags = map(
            _one_line,
            (
                row.get("qitemId"),
                row.get("state"),
                source,
                destination,
                row.get("summary") or "(no summary)",
                tags or "none",
            ),
        )
        lines.append(f"- {qitem} ({state}) {source} → {destination}: {summary} [tags: {tags}]")
    if why:
        lines.append(f"- unknown: {why}")
    return lines or ["- none"]


def write_resume_point(rig_name: str) -> Path:
    """Write `rigs/<rig>.resume.md`: where the rig's work stood (SuperPRD §5.6, park step 1).

    It holds the UTC time, the project root and its HEAD, each slice with its hacf_status, each
    active queue row sent by or to a seat of the rig, and the boundary checks. What cannot be
    read is written as unknown.

    Returns:
        The file's path.

    Raises:
        NewerSchema: The host state is newer; nothing is written.
        StateError: The rig is not mapped, or its name cannot name a file.
    """
    config, _ = load_config()
    root = _bound_root(rig_name, config)
    if root is None:
        raise StateError(_unmapped_line(rig_name))
    if not rig_name or "/" in rig_name or "\0" in rig_name or rig_name.startswith("."):
        raise StateError(f"{rig_name}: not a rig name a state file can carry")
    state = state_dir()
    _refuse_newer(state)  # before any read; state_lock checks again before the write
    *checks, verdict = _boundary_lines(boundary(rig_name, root))
    written = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        f"# Resume point: {rig_name}",
        "",
        f"- schema: {STATE_SCHEMA}",
        f"- written: {written}",
        f"- project: {root}",
        f"- HEAD: {_git_head(root)}",
        "",
        "## Boundary",
        "",
        *(f"- {line}" for line in (verdict, *checks)),
        "",
        "## Slices",
        "",
        *_slice_lines(root),
        "",
        "## Active queue rows",
        "",
        *_row_lines(rig_name),
    ]
    target = state / "rigs" / f"{rig_name}.resume.md"
    text = "".join(f"{_one_line(line) if line else ''}\n" for line in lines)
    with state_lock(state):
        _write_atomic(target, text)
    return target


# ------------------------------------------------------------------- pause, park, restore: state


class Refused(Exception):
    """A verb that may not act on this rig; the message says why (exit 2)."""


class RigBusy(Exception):
    """Another operation holds the rig (exit 75)."""


class Outcome(NamedTuple):
    """What a park or a restore did.

    `state` is the state it left the rig's record in, or None when it did not change it. `busy`
    marks a restore that never started because it could not get its memory in time.
    """

    verb: str
    rig: str
    ok: bool
    state: str | None
    reason: str
    steps: list[dict]
    busy: bool = False


def pause_for(seconds: float) -> None:
    """The engine's waits go through here."""
    time.sleep(seconds)


def clock() -> float:
    """The monotonic time the engine's bounded waits use."""
    return time.monotonic()


def _step(steps: list[dict], name: str, ok: bool, detail: str, result: object = None) -> bool:
    """Record one step of a park or a restore; returns `ok`.

    `result` is the JSON `rig` answered with, kept for the escalation row.
    """
    steps.append({"step": name, "ok": ok, "detail": _one_line(detail)})
    if result is not None:
        steps[-1]["result"] = result
    return ok


def host_log(verb: str, rig_name: str, detail: str) -> None:
    """Append `<utc> <verb> <rig> <detail>` to supervisor.log; newer state is left alone."""
    root = state_dir()
    line = f"{_utc()} {verb} {rig_name} {_one_line(detail)}\n"
    with contextlib.suppress(NewerSchema, OSError), state_lock(root):
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC
        fd = os.open(root / "supervisor.log", flags, 0o600)
        try:
            os.write(fd, line.encode(errors="replace"))
        finally:
            os.close(fd)


def rig_record(rig_name: str) -> dict:
    """`rigs/<rig>.json`, or {} when the rig has none.

    Raises:
        StateError: The record cannot be read or judged, so nothing may act on the rig.
    """
    path = state_dir() / "rigs" / f"{rig_name}.json"
    data = read_state(path)
    if data is None:
        return {}
    if schema_major(data) != STATE_MAJOR or data.get("state") not in RIG_STATES:
        raise StateError(
            f"{path}: not a {STATE_SCHEMA} rig record (state {_shown(data.get('state'))})"
        )
    return data


def unreadable_records() -> list[str]:
    """The rig records nothing can act on. They are only read: one may be a person's pause."""
    found = []
    for path in sorted((state_dir() / "rigs").glob("*.json")):
        try:
            rig_record(path.stem)
        except StateError:
            found.append(str(path))
    return found


@contextlib.contextmanager
def rig_operation(rig_name: str) -> Iterator[None]:
    """Hold `rigs/<rig>.lock`, so two operations never stop or start one rig at once.

    Raises:
        NewerSchema: The host state is newer; nothing is created.
        RigBusy: Another operation holds the rig.
    """
    root = state_dir()
    _refuse_newer(root)
    (root / "rigs").mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "rigs" / f"{rig_name}.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RigBusy(f"{rig_name}: another operation on this rig is running") from None
        yield
    finally:
        os.close(fd)


def paused_in_files(config: Mapping) -> tuple[dict[str, str], list[str]]:
    """The rigs the person's `paused_files` name; the files are only read (R183).

    A line's first word is a rig name; `#` starts a comment.

    Returns:
        ({rig: the file naming it}, one warning per file that cannot be read).
    """
    found: dict[str, str] = {}
    warnings: list[str] = []
    for item in config["paused_files"]:
        path = Path(os.path.expanduser(item))
        try:
            if not stat.S_ISREG(path.stat().st_mode):  # a fifo would block the read
                warnings.append(f"paused file {_one_line(path)} cannot be read: not a file")
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            why = _cannot_read(error) if isinstance(error, OSError) else "cannot be read: not UTF-8"
            warnings.append(f"paused file {_one_line(path)} {why}")
            continue
        for line in text.splitlines():
            words = line.partition("#")[0].split()
            if words:
                found.setdefault(words[0], str(path))
    return found, warnings


def paused_rigs(config: Mapping | None = None) -> tuple[set[str], list[str]]:
    """Every rig the person paused: records marked paused-by-person, and the paused files (R183).

    Returns:
        (rig names, warnings). A warning means the answer may be short: an unreadable file or
        record is never "nothing paused".
    """
    config = load_config()[0] if config is None else config
    listed, warnings = paused_in_files(config)
    names = set(listed)
    for path in sorted((state_dir() / "rigs").glob("*.json")):
        try:
            data = read_state(path)
        except StateError as error:
            warnings.append(str(error))
            continue
        if data is not None and data.get("state") == PAUSED:
            names.add(path.stem)
    return names, warnings


# ------------------------------------------------------------------- pause, park, restore: the rig


def rig_nodes(rig_name: str) -> tuple[list[dict] | None, str]:
    """The rig's nodes: (nodes, "") or (None, why they are unknown). No node is unknown."""
    nodes, why = _rig_objects(
        "ps", "--nodes", "--rig", rig_name, "--full", "--json", timeout=RIG_PS_TIMEOUT_S
    )
    if nodes is None:
        return None, f"rig ps failed: {why}"
    if not nodes:
        return None, "rig ps lists no node"
    if not all(isinstance(node.get("sessionStatus"), (str, type(None))) for node in nodes):
        return None, "rig ps shows a node with an unreadable sessionStatus"
    return nodes, ""


def _running_nodes(nodes: Sequence[Mapping]) -> list[str]:
    return [
        str(node.get("canonicalSessionName") or node.get("logicalId"))
        for node in nodes
        if node.get("sessionStatus") == "running"
    ]


def observe(rig_name: str) -> tuple[str, str]:
    """Whether the rig is up, from fresh reads of its nodes and its rig row (R205).

    Returns:
        ("running" | "stopped" | "partial" | "unknown", detail). Running: every node runs and the
        rig is not `stopped`. Stopped: no node runs and `rig ps` shows the rig `stopped`.
    """
    nodes, why = rig_nodes(rig_name)
    if nodes is None:
        return "unknown", why
    rows, why = _rig_objects("ps", "--json", timeout=RIG_PS_TIMEOUT_S)
    if rows is None:
        return "unknown", f"rig ps failed: {why}"
    statuses = [row.get("status") for row in rows if row.get("name") == rig_name]
    if not statuses:
        return "unknown", "rig ps does not list the rig"
    up = _running_nodes(nodes)
    detail = (
        f"{len(up)} of {len(nodes)} seats running, "
        f"rig status {', '.join(_shown(s) for s in statuses)}"
    )
    down = [status == "stopped" for status in statuses]
    if not up and all(down):
        return "stopped", detail
    if len(up) == len(nodes) and not any(down):
        return "running", detail
    return "partial", detail


def send_lead(rig_name: str, resume_point: object) -> tuple[bool, str]:
    """R206: tell the lead seat its rig is back. One `rig send`, never retried."""
    nodes, why = rig_nodes(rig_name)
    if nodes is None:
        return False, why
    leads = [
        node["canonicalSessionName"]
        for node in nodes
        if node.get("logicalId") == LEAD_LOGICAL_ID
        and isinstance(node.get("canonicalSessionName"), str)
    ]
    if len(leads) != 1:
        return False, f"no one {LEAD_LOGICAL_ID} seat in rig ps"
    message = (
        f"restored from park at {_utc()}; resume point: {resume_point or 'none recorded'}; "
        "re-read your queue"
    )
    rc, _, err = rig("send", leads[0], message, timeout=RIG_SEND_TIMEOUT_S)
    if rc != 0:
        return False, f"rig send {leads[0]}: {_exit_reason(rc, err)}"
    return True, f"sent to {leads[0]}"


# ------------------------------------------------------------------------------- the rig's kit

# `rig specs ls`'s answer while `one_spec_listing` is open, else None: every call reads it.
_spec_memo: list[tuple[list[dict] | None, str]] | None = None


@contextlib.contextmanager
def one_spec_listing() -> Iterator[None]:
    """Read `rig specs ls` at most once inside the block, and forget it afterwards."""
    global _spec_memo
    previous, _spec_memo = _spec_memo, []
    try:
        yield
    finally:
        _spec_memo = previous


def _spec_listing() -> tuple[list[dict] | None, str]:
    """`rig specs ls --json`: (its entries, "") or (None, why not)."""
    if _spec_memo:
        return _spec_memo[0]
    answer = _rig_objects("specs", "ls", "--json", timeout=RIG_PS_TIMEOUT_S)
    if _spec_memo is not None:
        _spec_memo.append(answer)
    return answer


def _live_spec_dir(rig_name: str) -> tuple[Path | None, str, bool]:
    """The dir of the one rig spec of the rig's name.

    Returns:
        (dir, "", False) or (None, what was found, whether the listing succeeded with no rig
        spec of the name).
    """
    listed, why = _spec_listing()
    if listed is None:
        return None, f"rig specs ls failed: {why}", False
    specs = [e for e in listed if e.get("kind") == "rig" and e.get("name") == rig_name]
    if len(specs) != 1:
        count = f"{len(specs)} rig specs" if specs else "no rig spec"
        return None, f"{count} named {rig_name} in rig specs ls", not specs
    path = specs[0].get("sourcePath")
    if not isinstance(path, str):
        path = specs[0].get("resolvedSourcePath")
    # A relative path would be read from this process's directory: a guess.
    if not (isinstance(path, str) and os.path.isabs(path) and os.path.basename(path) == "rig.yaml"):
        return None, f"the rig spec {rig_name} in rig specs ls names no rig.yaml path", False
    return Path(path).parent, "", False


def _specs_dir_fault(spec: Path, rig_name: str) -> str:
    """Why `spec` may not serve as the rig's kit, or "" when every check holds."""
    # Parents before their files: a linked bin/ would run a script from outside the dir.
    for part, is_kind, kind in (
        ("", stat.S_ISDIR, "a real dir"),
        ("rig.yaml", stat.S_ISREG, "a regular file"),
        ("bin", stat.S_ISDIR, "a real dir"),
        ("bin/seat-config.py", stat.S_ISREG, "a regular file"),
    ):
        subject = f"{part} is " if part else ""
        try:
            info = os.lstat(spec / part)
        except FileNotFoundError:
            return f"{subject}not there"
        except OSError as error:
            return f"{part} {_cannot_read(error)}".lstrip()
        if not is_kind(info.st_mode):
            return f"{subject}not {kind}"
        if info.st_uid != os.getuid():
            return f"{subject}not owned by this user"
    try:
        with open(spec / "rig.yaml", "rb") as stream:
            raw = stream.read(SPEC_YAML_LIMIT + 1)
    except OSError as error:
        return f"rig.yaml {_cannot_read(error)}"
    if len(raw) > SPEC_YAML_LIMIT:
        return f"rig.yaml is over {SPEC_YAML_LIMIT} bytes"
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except Exception:  # PyYAML raises more than YAMLError; every failure means unknown
        return "rig.yaml is not valid YAML"
    if not isinstance(data, dict):
        return "rig.yaml is not a mapping"
    name = data.get("name")
    if name != rig_name:
        shown = json.dumps(name) if name is None or isinstance(name, str) else "not a string"
        return f"rig.yaml name is {shown}"
    return ""


def _specs_dir(rig_name: str) -> tuple[Path | None, str]:
    """The rig's dir in OpenRig's specs dir: (dir, "") or (None, which check failed).

    The OpenRig home is $OPENRIG_HOME when set and not empty, else ~/.openrig.
    """
    if not RIG_NAME_RE.fullmatch(rig_name):  # so the name cannot leave the specs dir
        return None, f"specs dir not read: {rig_name!r} is not a rig name"
    home = os.environ.get("OPENRIG_HOME")
    spec = (Path(home) if home else _home(os.environ) / ".openrig") / "specs" / rig_name
    fault = _specs_dir_fault(spec, rig_name)
    if fault:
        return None, f"specs dir {_one_line(spec)}: {fault}"
    return spec, ""


def kit_dir(rig_name: str, root: str) -> tuple[Path | None, str]:
    """The HACF kit a rig's routing is read from.

    An installed rig's kit is its OpenRig live spec, found in the specs dir when the library
    does not list the rig yet; the HACF repository's is `<root>/openrig/hacf`. A kit is a dir
    holding the file bin/seat-config.py.

    Args:
        rig_name: The rig.
        root: Its bound project root.

    Returns:
        (the kit, "") or (None, "no kit for <rig>: <what was found>").
    """
    live, found, unlisted = _live_spec_dir(rig_name)
    if live is not None:
        if os.path.isfile(live / "bin" / "seat-config.py"):
            return live, ""
        found = f"live spec {live} has no bin/seat-config.py"
    elif unlisted:
        spec, why = _specs_dir(rig_name)
        if spec is not None:
            return spec, ""
        found = f"{found}; {why}"
    project = Path(root) / "openrig" / "hacf"
    if os.path.isfile(project / "bin" / "seat-config.py"):
        return project, ""
    return None, f"no kit for {rig_name}: {found}; {project} has none"


# ------------------------------------------------------------------------------- the escalation


def question_routing(
    rig_name: str, root: str, key: str = "question.destination"
) -> tuple[dict, dict]:
    """The rig kit's destination and tags (R199, v0.6.7 routing).

    Args:
        rig_name: The rig.
        root: The bound project root.
        key: `question.destination` or `update.destination`.

    Returns:
        ({"session": address} or {"rule": "discover"}, the tags mapping).

    Raises:
        Refused: The routing cannot be resolved.
    """
    kit, why = kit_dir(rig_name, root)
    if kit is None:
        raise Refused(why)
    command = [
        sys.executable, "-B", str(kit / "bin" / "seat-config.py"),
        "resolve", "--dir", str(kit), "--section", "routing", "--json",
    ]  # fmt: skip
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=SEAT_CONFIG_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused(f"seat-config.py did not run: {_one_line(error)}") from error
    if done.returncode == EXIT_USAGE and OLD_KIT_ERROR in done.stderr:
        raise Refused(OLD_KIT_REASON)  # no shim: an old kit's routing is not read any other way
    if done.returncode != 0:
        raise Refused(f"seat-config.py: {_exit_reason(done.returncode, done.stderr)}")
    data = parse_json(done.stdout)
    routing = data.get("routing") if isinstance(data, dict) else None
    cell = routing.get(key) if isinstance(routing, dict) else None
    value = cell.get("value") if isinstance(cell, dict) else None
    if not isinstance(value, dict):
        raise Refused(f"seat-config.py gave no {key.replace('.', ' ')}")
    tags = routing.get("tags")
    tags = tags.get("value") if isinstance(tags, dict) else None
    return value, tags if isinstance(tags, dict) else {}


def discover_destination() -> str:
    """protocol.md's discovery: the kernel's running advisor, else the one registered person.

    Raises:
        Refused: Either read failed, or there is not exactly one answer; nothing is guessed.
    """
    nodes, why = _rig_objects(
        "ps", "--nodes", "--rig", "kernel", "--full", "--json", timeout=RIG_PS_TIMEOUT_S
    )
    if nodes is None:
        raise Refused(f"discover: rig ps of the kernel failed: {why}")
    advisors = [
        node.get("canonicalSessionName")
        for node in nodes
        if node.get("logicalId") == ADVISOR_LOGICAL_ID and node.get("sessionStatus") == "running"
    ]
    if len(advisors) == 1 and isinstance(advisors[0], str):
        return advisors[0]
    if advisors:
        raise Refused("discover: the advisor's address is not one session")
    rc, out, err = rig("gateway", "human", "list", "--json", timeout=RIG_QUEUE_TIMEOUT_S)
    data = parse_json(out) if rc == 0 else None
    people = data.get("humans") if isinstance(data, dict) else None
    if not isinstance(people, list):
        raise Refused(f"discover: rig gateway human list failed: {_exit_reason(rc, err)}")
    addresses = [p.get("address") for p in people if isinstance(p, dict)]
    if len(addresses) != 1 or not isinstance(addresses[0], str):
        raise Refused(
            f"discover: {len(addresses)} people are registered; set routing question.destination"
        )
    return addresses[0]


def routed_address(value: Mapping, what: str) -> str:
    """The address a routing destination names: its session, or the discovered one (R199).

    Raises:
        Refused: Neither, or discovery failed; nothing is guessed.
    """
    session = value.get("session")
    if isinstance(session, str) and (
        SESSION_RE.fullmatch(session) or HUMAN_ADDRESS_RE.fullmatch(session)
    ):
        return session
    if value.get("rule") == "discover":
        return discover_destination()
    raise Refused(f"unknown {what} destination {_shown(value)}")


def _routing_tags(tags: Mapping, key: str, rig_name: str) -> list[str]:
    """The tags of a row about the rig: the routing tag `key`, rig:<rig>, then routing's extra."""
    extra = tags.get("extra")
    wanted = [str(tags.get(key) or f"hacf:{key}"), f"rig:{rig_name}"]
    return wanted + ([str(tag) for tag in extra] if isinstance(extra, list) else [])


def _create_row(
    destination: str, summary: str, tags: list[str], body: str, point: str, intent: str
) -> str:
    """One `rig queue create`: "" or why it failed.

    Only a person's address may carry --human-intent (P74).
    """
    command = [
        "queue", "create", "--destination", destination,
        "--summary", summary,
        "--tags", ",".join(tags),
        "--body", body[:BODY_LIMIT],
        "--evidence-ref", point,
    ]  # fmt: skip
    if HUMAN_ADDRESS_RE.fullmatch(destination):
        command += ["--human-intent", intent]
    if not os.environ.get("OPENRIG_SESSION_NAME"):
        command += ["--source", ROW_SOURCE]
    rc, _, err = rig(*command, timeout=RIG_QUEUE_TIMEOUT_S)
    return "" if rc == 0 else f"rig queue create to {destination}: {_exit_reason(rc, err)}"


def _resume_point_for(rig_name: str, recorded: object) -> str:
    """The rig's resume-point path, written now when the file is not there."""
    if isinstance(recorded, str) and os.path.isfile(recorded):
        return recorded
    path = state_dir() / "rigs" / f"{rig_name}.resume.md"
    if not path.is_file():
        with contextlib.suppress(NewerSchema, StateError, OSError):
            write_resume_point(rig_name)
    return str(path)


def escalate(
    outcome: Outcome, root: str, resume_point: object, evidence: str | None = None
) -> tuple[bool, str]:
    """Send the one question row about a restore-failed rig (MR 4, R199, P74).

    A person's address gets `--human-intent decision`; an agent seat gets no intent, which OpenRig
    refuses there. The options are in the body. The row's evidence is `evidence` when given (the
    record of a restore that could not start), else the resume point.

    Returns:
        (sent, the destination or why not). Either is also written to supervisor.log.
    """
    rig_name = outcome.rig
    try:
        value, tags = question_routing(rig_name, root)
        destination = routed_address(value, "question")
    except Refused as error:
        host_log("escalate", rig_name, f"not sent: {error}")
        return False, str(error)
    point = _resume_point_for(rig_name, resume_point)
    options = [f"A (recommended): restore it again (restore {rig_name})", "B: leave it stopped"]
    if evidence is not None:
        options = [
            f"A (recommended): read the record ({evidence}), start the rig yourself "
            f"(`rig up {rig_name} --existing`), then clear the mark (resume {rig_name})",
            "B: leave it stopped",
        ]
    result = {
        "verb": outcome.verb,
        "rig": rig_name,
        "state": outcome.state,
        "reason": outcome.reason,
        "steps": outcome.steps,
    }
    body = "\n".join(
        [
            f"The HACF host could not {outcome.verb} the rig {rig_name}: {outcome.reason}",
            f"It is marked {FAILED}. Nothing retries it.",
            "",
            *options,
            "",
            f"Resume point: {point}",
            "",
            "Result:",
            json.dumps(result, indent=2),
        ]
    )
    summary = f"HACF host: restore of {rig_name} needs the person (resume point {point})"
    tags = _routing_tags(tags, "question", rig_name)
    why = _create_row(destination, summary, tags, body, evidence or point, "decision")
    if why:
        host_log("escalate", rig_name, f"not sent: {why}")
        return False, why
    host_log("escalate", rig_name, f"sent to {destination}")
    return True, destination


def _fail(
    verb: str,
    rig_name: str,
    steps: list[dict],
    reason: str,
    snapshot: dict,
    evidence: str | None = None,
) -> Outcome:
    """Mark the rig restore-failed, keep what a later restore needs, and escalate once."""

    def mutate(data: dict) -> None:
        data.update(state=FAILED, since=_utc(), reason=_one_line(reason), snapshot=snapshot)

    record = update_state(f"rigs/{rig_name}.json", mutate)
    outcome = Outcome(verb, rig_name, False, FAILED, _one_line(reason), steps)
    root = _bound_root(rig_name, load_config()[0]) or ""
    sent, detail = escalate(outcome, root, record.get("resume_point"), evidence=evidence)
    _step(steps, "escalation", sent, f"sent to {detail}" if sent else f"not sent: {detail}")
    return outcome


def _mark_interrupted(rig_name: str, verb: str, snapshot: dict) -> None:
    """An operation stopped after it may have changed the rig: it is neither up nor parked."""

    def mutate(data: dict) -> None:
        reason = f"{verb} was interrupted"
        data.update(state=FAILED, since=_utc(), reason=reason, snapshot=snapshot)

    with contextlib.suppress(NewerSchema, StateError, OSError):
        update_state(f"rigs/{rig_name}.json", mutate)


# ------------------------------------------------------------------------------- the park engine


def _snapshot_verified(rig_name: str, steps: list[dict]) -> str | None:
    """Take a manual snapshot and find it, usable, in `rig snapshot list`; its id or None."""
    rc, out, err = rig("snapshot", rig_name, timeout=RIG_SNAPSHOT_TIMEOUT_S)
    created = re.search(r"^Snapshot created: (\S+)", out, re.M)
    if rc != 0 or created is None:
        why = _exit_reason(rc, err) if rc != 0 else "no `Snapshot created:` line"
        _step(steps, "snapshot", False, f"snapshot not verified: rig snapshot: {why}")
        return None
    snapshot = created[1]
    rc, out, err = rig("snapshot", "list", rig_name, timeout=RIG_SNAPSHOT_TIMEOUT_S)
    rows = [line.split() for line in out.splitlines()]
    if rc != 0:
        why = f"rig snapshot list: {_exit_reason(rc, err)}"
    elif ["ID", "Kind", "Status", "Created"] not in rows:
        why = "rig snapshot list printed no table"
    else:
        found = [row[2] for row in rows if len(row) >= 4 and row[0] == snapshot]
        if len(found) == 1 and found[0] not in ("failed", "unusable"):
            _step(steps, "snapshot", True, f"{snapshot} is {found[0]}")
            return snapshot
        why = f"{snapshot} is {found[0] if len(found) == 1 else 'not listed'}"
    _step(steps, "snapshot", False, f"snapshot not verified: {why}")
    return None


def _recheck(rig_name: str, root: str, by: str, p3: Callable[[], str] | None) -> str:
    """Why `rig down` must not run after all (R191), or "" when everything still holds."""
    report = boundary(rig_name, root)
    if not report["at_boundary"]:
        failed = [f"{k}: {v['reason']}" for k, v in report["checks"].items() if not v["ok"]]
        return "no longer at a boundary: " + "; ".join(failed)
    if by == "supervisor":
        if p3 is None:
            return "no P3 check was given"
        changed = p3()
        if changed:
            return changed
    listed, warnings = paused_in_files(load_config()[0])
    if warnings:
        return "; ".join(warnings)
    if rig_name in listed:
        return f"{rig_name} is listed in {listed[rig_name]}"
    return ""


def park_rig(
    rig_name: str,
    by: str,
    reason: str,
    *,
    p3: Callable[[], str] | None = None,
    waits_on: Sequence[str] = (),
) -> Outcome:
    """Stop a rig that is at a boundary, so it can be brought back (SuperPRD §5.6, steps 1-6).

    The caller sends any FYI row. A failure before `rig down` leaves the rig running; a stop that
    cannot be verified marks it restore-failed and escalates.

    Args:
        rig_name: A mapped rig. The caller has applied the refusals and holds rig_operation().
        by: Who parks it; "supervisor" must give `p3`.
        reason: Why, for the record.
        p3: The supervisor's re-check that the rig still waits on the same rows: "" or why not.
        waits_on: The rows the supervisor's park waits on.

    Raises:
        NewerSchema: The host state is newer.
        StateError: The rig is not mapped, or its record cannot be used.
    """
    steps: list[dict] = []
    rig_record(rig_name)
    point = str(write_resume_point(rig_name))
    _step(steps, "resume point", True, point)

    def aborted(why: str) -> Outcome:
        return Outcome("park", rig_name, False, None, why, steps)

    manual = _snapshot_verified(rig_name, steps)
    if manual is None:
        return aborted(steps[-1]["detail"])
    root = _bound_root(rig_name, load_config()[0])
    why = "the rig is no longer mapped" if root is None else _recheck(rig_name, root, by, p3)
    if not _step(steps, "re-check", not why, why or "still at a boundary"):
        return aborted(why)
    snapshot: dict = {"manual": manual, "down": None}
    try:
        rc, out, err = rig("down", rig_name, "--json", timeout=RIG_DOWN_TIMEOUT_S)
        data = parse_json(out)
        data = data if isinstance(data, dict) else {}
        if data.get("errors") == [] and isinstance(data.get("snapshotId"), str):
            snapshot["down"] = data["snapshotId"]
        errors = data.get("errors") or data.get("error")
        told = f"errors: {_shown(errors)}" if errors else f"down snapshot {snapshot['down']}"
        _step(steps, "rig down", rc == 0, f"{_exit_reason(rc, err)}; {told}", data or None)
        seen, detail = observe(rig_name)
        if not _step(steps, "verify", seen == "stopped", detail):
            return _fail(
                "park",
                rig_name,
                steps,
                f"the stop is not verified ({detail})",
                snapshot,
            )

        def mutate(record: dict) -> None:
            record.update(resume_point=point, snapshot=snapshot, waits_on=list(waits_on))
            if record.get("state") != PAUSED:  # `pause --stop`: it stays the person's pause
                record.update(state=PARKED, by=by, reason=reason, since=_utc())

        state = update_state(f"rigs/{rig_name}.json", mutate)["state"]
    except BaseException:
        _mark_interrupted(rig_name, "park", snapshot)
        raise
    _step(steps, "record", True, state)
    return Outcome("park", rig_name, True, state, reason, steps)


# ------------------------------------------------------------------------------- the restore engine


def _wait_for_ram(rig_name: str, wait_s: float, config: Mapping, steps: list[dict]) -> bool:
    """R203, R204: wait until the host has the rig's memory; no other rig is parked for it."""
    deadline = clock() + wait_s
    reported = ""
    while True:
        nodes, why = rig_nodes(rig_name)
        if nodes is not None:
            need = len(nodes) * config["seat_ram_mb"] + config["reserve_mb"]
            available = mem_available_mb()
            if available is None or available >= need:
                have = "unknown" if available is None else f"{available} MB"
                return _step(steps, "memory", True, f"{have}, needs {need} MB")
            why = f"MemAvailable {available} MB < {need} MB"
        if why != reported:
            print(f"restore {rig_name} waiting: {_one_line(why)}", flush=True)
            reported = why
        left = deadline - clock()
        if left <= 0:
            return _step(steps, "memory", False, f"gave up waiting: {why}")
        pause_for(min(RESTORE_POLL_S, left))


def _up_existing(rig_name: str, down: str, timeout: int) -> tuple[bool, bool, str, object]:
    """`rig up --existing` once: (verified, refused before a launch, detail, its JSON)."""
    rc, out, err = rig(
        "up", rig_name, "--existing", "--json", "--timeout", str(timeout),
        timeout=timeout + RESTORE_MARGIN_S,
    )  # fmt: skip
    data = parse_json(out)
    if not isinstance(data, dict):
        return False, rc == 2, f"rig up: {_exit_reason(rc, err or out)}; no JSON result", None
    result = data.get("rigResult")
    # OpenRig 0.7.23 and 0.7.24 name the snapshot only here, at the top level (P108).
    selected = data.get("snapshotId")
    detail = (
        f"rig up: exit {rc}, rigResult {_shown(result)}, snapshot {_shown(selected)} "
        f"kind {_shown(data.get('snapshotKind'))} (expected {down})"
    )
    if data.get("code") or data.get("error"):
        detail += f", {_shown(data.get('code'))}: {_shown(data.get('error'))}"
    if rc == 0 and result == "fully_restored" and selected == down:
        return True, False, detail, data
    # A 409 is exit 1: its body carries a code and no result of a launch (R188).
    conflict = rc == 1 and bool(data.get("code")) and result in (None, "not_attempted")
    return False, rc == 2 or conflict, detail, data


def _restore_manual(rig_name: str, manual: str, timeout: int) -> tuple[bool, bool, str, object]:
    """`rig restore <id>` once, polled to its end.

    Returns:
        (verified, refused before a launch, detail, the finished attempt's JSON or None).
    """
    rc, out, err = rig("restore", manual, "--rig", rig_name, timeout=timeout)
    attempt = re.search(r"^Restore attempt id: (\S+)", out, re.M)
    if rc != 0 or attempt is None:
        why = _exit_reason(rc, err) if rc != 0 else "no `Restore attempt id:` line"
        return False, rc == 2, f"rig restore {manual}: {why}", None
    deadline = clock() + timeout
    while True:
        rc, out, err = rig(
            "restore", "status", attempt[1], "--rig", rig_name, "--json",
            timeout=RIG_PS_TIMEOUT_S,
        )  # fmt: skip
        if rc == 0:  # a finished attempt; until then the command fails
            data = parse_json(out)
            original = data.get("originalResult") if isinstance(data, dict) else None
            result = original.get("rigResult") if isinstance(original, dict) else None
            detail = f"restore attempt {attempt[1]}: rigResult {_shown(result)}"
            return result == "fully_restored", False, detail, data
        left = deadline - clock()
        if left <= 0:
            why = _exit_reason(rc, err)
            return False, False, f"restore attempt {attempt[1]}: timed out; last: {why}", None
        pause_for(min(RESTORE_POLL_S, left))


def restore_rig(rig_name: str, ram_wait_s: float | None = None) -> Outcome:
    """Bring a stopped rig back from its recorded snapshot, accepting only a whole restore (R188).

    With the `rig down` snapshot: `rig up --existing`, which must select it. Without: `rig restore`
    of the manual one. A refusal with no seat running is retried after 2, 4 and 8 minutes.
    Everything else short of `fully_restored` marks restore-failed and escalates, with no retry.
    On success the lead seat is told, then the record says running.

    Args:
        rig_name: A mapped rig. The caller has applied the refusals and holds rig_operation().
        ram_wait_s: The longest wait for memory; None means `autopark.restore_timeout_s`. The
            supervisor gives 0, so that a tick stays within its unit's time limit (P81).

    Raises:
        NewerSchema: The host state is newer.
        StateError: The rig's record cannot be used.
    """
    steps: list[dict] = []
    record = rig_record(rig_name)
    held = record.get("snapshot")
    held = held if isinstance(held, dict) else {}
    down = held.get("down") if isinstance(held.get("down"), str) else None
    manual = held.get("manual") if isinstance(held.get("manual"), str) else None
    if down is None and manual is None:
        why = "no recorded snapshot to restore"
        _step(steps, "snapshot", False, why)
        return Outcome("restore", rig_name, False, None, why, steps)
    config = load_config()[0]
    wait_s = config["autopark"]["restore_timeout_s"] if ram_wait_s is None else ram_wait_s
    if not _wait_for_ram(rig_name, wait_s, config, steps):
        return Outcome("restore", rig_name, False, None, steps[-1]["detail"], steps, busy=True)
    _refuse_newer(state_dir())  # the wait may have been long
    timeout = config["autopark"]["restore_timeout_s"]
    delays = list(RETRY_DELAYS_S)
    try:
        while True:
            if down is not None:
                ok, refused, detail, data = _up_existing(rig_name, down, timeout)
            else:
                ok, refused, detail, data = _restore_manual(rig_name, str(manual), timeout)
            _step(steps, "restore", ok, detail, data)
            if ok or not refused or not delays:
                break
            delay = delays.pop(0)
            if not _nothing_runs(rig_name, steps):
                break
            print(f"restore {rig_name} refused; retrying in {delay:g} s", flush=True)
            pause_for(delay)
            if not _nothing_runs(rig_name, steps):
                break
        if not ok:
            return _fail("restore", rig_name, steps, detail, held)
        sent, told = send_lead(rig_name, record.get("resume_point"))
        _step(steps, "lead message", sent, told if sent else f"failed: {told}")
        mark_running(rig_name)
    except BaseException:
        _mark_interrupted(rig_name, "restore", held)
        raise
    return Outcome("restore", rig_name, True, RUNNING, detail, steps)


def _nothing_runs(rig_name: str, steps: list[dict]) -> bool:
    """Whether `rig ps` shows that no seat of the rig runs; unknown is not that."""
    nodes, why = rig_nodes(rig_name)
    if nodes is not None:
        up = _running_nodes(nodes)
        why = f"running: {', '.join(up)}" if up else ""
    if why:
        _step(steps, "retry", False, f"not retried: {why}")
    return not why


def unusable(record: Mapping) -> str:
    """Why a supervisor's park cannot be restored from its record (P83, P85), or ""."""
    held = record.get("snapshot")
    held = held if isinstance(held, dict) else {}
    if not any(isinstance(held.get(k), str) and held[k] for k in ("down", "manual")):
        return "no snapshot id"
    parks = record.get("parks")
    if not isinstance(parks, list) or not parks:
        return "no parks entry"
    return ""


def fail_unusable(rig_name: str, why: str) -> Outcome:
    """Mark a rig whose restore cannot start restore-failed and ask once. Nothing is launched.

    Args:
        rig_name: A mapped rig with a readable record. The caller holds rig_operation().
        why: What `unusable` found.
    """
    held = rig_record(rig_name).get("snapshot")
    held = held if isinstance(held, dict) else {}
    record = str(state_dir() / "rigs" / f"{rig_name}.json")
    reason = f"it cannot start: the record is unusable: {why}"
    try:
        return _fail("restore", rig_name, [], reason, held, evidence=record)
    except BaseException:
        _mark_interrupted(rig_name, "restore", held)  # the caller then still asks (P81)
        raise


def mark_running(rig_name: str) -> None:
    """Clear a pause or a park: the record says running and holds no snapshot to restore."""

    def mutate(data: dict) -> None:
        data.update(state=RUNNING, since=_utc(), waits_on=[])
        for key in ("by", "reason", "snapshot", *GRACE_KEYS):
            data.pop(key, None)

    update_state(f"rigs/{rig_name}.json", mutate)


# ------------------------------------------------------------------- the heavy job: processes


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def min_mb() -> int:
    """The MemAvailable floor in MB (HACF_HOST_MIN_MB, default 6144)."""
    return int(_env_number("HACF_HOST_MIN_MB", DEFAULT_MIN_MB))


def mem_available_mb() -> int | None:
    """MemAvailable in MB, or None when the host has no readable figure (RAM isn't checked)."""
    source = os.environ.get("HACF_HOST_MEMINFO") or "/proc/meminfo"
    try:
        text = Path(source).read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    match = re.search(r"^MemAvailable:\s+(\d+)", text, re.M)
    return int(match[1]) // 1024 if match else None


def utcnow() -> datetime:
    """The UTC time the supervisor's grace and park cap use."""
    return datetime.now(timezone.utc)


def _utc() -> str:
    return utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _ppid(pid: int) -> int | None:
    """The parent of `pid` (from /proc, else ps), or None when it cannot be read."""
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        return int(stat_text.rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        pass
    if Path("/proc/self").exists():
        return None
    try:  # no /proc (macOS): ps
        out = subprocess.run(
            ["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True, check=False
        )
        return int(out.stdout.strip())
    except (OSError, ValueError):
        return None


def _ancestors(pid: int) -> list[int]:
    """`pid` and its ancestors, nearest first (stops at pid 1 or an unreadable parent)."""
    chain: list[int] = []
    while pid > 1 and pid not in chain:
        chain.append(pid)
        parent = _ppid(pid)
        if parent is None:
            break
        pid = parent
    return chain


def ancestor_pids() -> set[str]:
    """This process and its ancestors: the shell that started the job is never "another run"."""
    return {str(pid) for pid in _ancestors(os.getpid())}


def _parents() -> dict[int, int]:
    """Each pid → its parent pid, one snapshot of the host (from /proc, else ps)."""
    found: dict[int, int] = {}
    proc = Path("/proc")
    if proc.is_dir():
        for entry in proc.iterdir():
            if entry.name.isdigit():
                parent = _ppid(int(entry.name))
                if parent is not None:
                    found[int(entry.name)] = parent
        return found
    try:  # no /proc (macOS): ps
        out = subprocess.run(
            ["ps", "-eo", "pid=,ppid="], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return found
    for line in out.splitlines():
        fields = line.split()
        if len(fields) == 2 and all(f.isdigit() for f in fields):
            found[int(fields[0])] = int(fields[1])
    return found


def _descendants(roots: set[int]) -> set[int]:
    """`roots` and every process below one of them."""
    children: dict[int, list[int]] = {}
    for pid, parent in _parents().items():
        children.setdefault(parent, []).append(pid)
    found, todo = set(roots), list(roots)
    while todo:
        for child in children.get(todo.pop(), ()):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


def is_heavy_process(line: str) -> bool:
    """Whether a `pgrep -a` line is a real check.sh or pytest run.

    The pgrep pattern also matches any process whose arguments merely mention pytest, such as an
    agent whose permission settings allow it, `grep pytest` or an editor open on a pytest file.
    Only a process that runs one counts: a pytest or check.sh executable, an interpreter running
    that script or `-m pytest`/`-mpytest`, or `uv run` of any of these.
    """
    argv = line.split()[1:]
    if not argv:
        return False
    first = os.path.basename(argv[0])
    if _runs_heavy(argv[0]):
        return True
    if first in ("uv", "uvx") and "run" in argv:
        rest = argv[argv.index("run") + 1 :]
        return any(_runs_heavy(a) or _pytest_module(rest, i) for i, a in enumerate(rest))
    if INTERPRETER_RE.match(first):
        rest = argv[1:]
        for i, arg in enumerate(rest):
            if _pytest_module(rest, i):
                return True
            if not arg.startswith("-"):
                return _runs_heavy(arg)  # the script the interpreter runs
    return False


def _runs_heavy(arg: str) -> bool:
    """Whether one argument is a pytest executable or the check.sh script."""
    return os.path.basename(arg) in ("pytest", "py.test") or arg.endswith("dev/scripts/check.sh")


def _pytest_module(argv: list[str], i: int) -> bool:
    """Whether `argv[i]` starts `-m pytest` or `-mpytest`."""
    if argv[i] in ("-mpytest", "-mpy.test"):
        return True
    return argv[i] == "-m" and i + 1 < len(argv) and argv[i + 1] in ("pytest", "py.test")


def _process_lines() -> list[str]:
    """`<pid> <argv joined by spaces>` for every process of this user, like `pgrep -a`."""
    lines = []
    proc = Path("/proc")
    if not proc.is_dir():
        out = subprocess.run(
            ["ps", "-U", str(os.getuid()), "-o", "pid=,command="],
            capture_output=True,
            text=True,
            check=False,
        )
        return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    uid = os.getuid()
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            argv = (entry / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        except OSError:
            continue
        text = " ".join(a.decode("utf-8", "replace") for a in argv if a)
        if text:
            lines.append(f"{entry.name} {text}")
    return lines


def heavy_processes() -> list[str]:
    """This user's processes that really run pytest or check.sh (`is_heavy_process`)."""
    return [ln for ln in _process_lines() if is_heavy_process(ln)]


def non_cooperating(lines: list[str] | None = None) -> list[str]:
    """Heavy processes outside this job and outside every queued or holding HACF job.

    Not this process or an ancestor, not the live holder and not a descendant of the holder, and
    none of the cooperating set (`cooperating_pids`).
    """
    lines = heavy_processes() if lines is None else lines
    lock = heavy_lock_path()
    own = {int(p) for p in ancestor_pids()} | cooperating_pids(state_dir(), lock)
    record = read_record(lock)
    holder = record.get("pid") if record and pid_alive(record.get("pid")) else None
    others = []
    for line in lines:
        try:
            pid = int(line.split(" ", 1)[0])
        except ValueError:
            continue
        if pid in own or (holder is not None and holder in _ancestors(pid)):
            continue
        others.append(line)
    return others


def workers_hint(lines: list[str] | None = None) -> int | None:
    """HACF_TEST_WORKERS_SHARED (default 4) when a non-cooperating heavy process exists, else None.

    `lines` replaces the live process list (tests pass synthetic `pgrep -a` lines).
    """
    if not non_cooperating(lines):
        return None
    return int(_env_number("HACF_TEST_WORKERS_SHARED", DEFAULT_SHARED_WORKERS))


# ---------------------------------------------------------------- the heavy job: record, token


def record_path(lock: Path, lane: str | None = None) -> Path:
    """A holder record beside the lock: `heavy-job.<lane>.json` for cpu2 and gpu, else the legacy.

    The CPU lane and a one-lane holder write `heavy-job.json`, which older kits read.
    """
    # By name: the cpu lane's record is the legacy one.
    own = lane in ("cpu2", "gpu")
    return lock.parent / f"heavy-job.{lane}.json" if own else lock.with_suffix(".json")


def lane_lock_path(lock: Path, lane: str) -> Path:
    """`heavy-job.<lane>.lock`, in the legacy lock's directory."""
    return lock.parent / f"heavy-job.{lane}.lock"


def admit_lock_path(lock: Path) -> Path:
    """The admission mutex, `heavy-job.admit.lock`, in the legacy lock's directory."""
    return lock.parent / "heavy-job.admit.lock"


def log_path(lock: Path) -> Path:
    """The append-only acquire/release log beside the lock (`heavy-job.log`)."""
    return lock.with_suffix(".log")


def read_record(lock: Path, lane: str | None = None) -> dict | None:
    """A holder record beside `lock`, or None when it is absent or unreadable."""
    try:
        data = json.loads(record_path(lock, lane).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == JOB_SCHEMA else None


def _write_record(lock: Path, record: dict) -> None:
    """Write the holder record atomically (temp file + rename), only while the lock is held."""
    target = record_path(lock, record.get("lane"))
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def _comm(pid: int) -> str:
    """The process's name as one log word; "-" when it cannot be read."""
    try:
        name = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "-"
    return "_".join(name.split()) or "-"


def _log(lease: Lease, event: str, seconds: float) -> None:
    """Append one line: UTC time, event, pid, job, seconds waited (or held), rig and needs.

    A second lane's acquire line ends with `concurrent=<t1>[,<t2>] need=<n> available=<a>`,
    the other holders' tickets in lane order, where `need` is this job's RAM plus the other
    jobs' unused RAM. A lane's acquire line then
    has `kit=<version>`. A release line ends with
    `peak_mb=` when the job's tree was sampled, then `over-budget` when it passed its declaration,
    then, for a lane's lease, `exit=<code>`.
    A lease's note follows: where a remote job runs, on both lines; why a job fell back to this
    host, on its acquire line.
    """
    what = "waited" if event == "acquire" else "held"
    line = (
        f"{_utc()} {event} pid={os.getpid()} job={lease.job} {what}={seconds:.1f}s "
        f"rig={lease.rig or '-'} needs={lease.ram_mb}/{int(lease.gpu)}"
    )
    if event == "acquire" and lease.rig is None:  # who started a job no rig is named for
        line += f" rigless_parent={_comm(os.getppid())}"
    if event == "acquire" and lease.concurrent is not None:
        others, needed, available = lease.concurrent
        line += f" concurrent={','.join(others)} need={needed} available={available}"
    if event == "acquire" and lease.lane is not None:
        line += f" kit={HACF_HOST_VERSION}"
    if event == "release" and lease.peak_mb is not None:
        line += f" peak_mb={lease.peak_mb}"
        if _over_budget(lease.ram_mb, lease.peak_mb):
            line += " over-budget"
    if event == "release" and lease.lane is not None and lease.exit_code is not None:
        line += f" exit={lease.exit_code}"
    if lease.note and (event == "acquire" or lease.remote):
        line += f" {lease.note}"
    line += "\n"
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC
    fd = os.open(log_path(lease.lock), flags, 0o600)
    try:
        os.write(fd, line.encode())
    finally:
        os.close(fd)


def token_valid(env: Mapping[str, str] | None = None) -> bool:
    """Whether `env` (default os.environ) holds a valid re-entrancy token for the current lock.

    Valid: HACF_HEAVY_LOCK_HELD equals the token of a lane's record, that record's pid is
    alive, and that pid is this process or an ancestor (or equals HACF_HEAVY_LOCK_HOLDER_PID when
    that is set).
    """
    env = os.environ if env is None else env
    token = env.get(TOKEN_VAR)
    if not token:
        return False
    lock = heavy_lock_path()
    for lane in LANES:
        record = read_record(lock, lane)
        if record and secrets.compare_digest(str(record.get("token", "")), token):
            break
    else:
        return False
    pid = record.get("pid")
    if not pid_alive(pid):
        return False
    named = env.get(HOLDER_PID_VAR)
    if named:
        return named == str(pid)
    return pid in _ancestors(os.getpid())


def holder_line(lock: Path, lane: str | None = None) -> str:
    """Who holds the lock, for the wait message; a dead holder is reported stale, never named.

    With no `lane`, the legacy record, else another lane's: its holder holds the legacy lock too.
    """
    names = (lane,) if lane else LANES
    records = [r for r in (read_record(lock, name) for name in names) if r]
    record = next((r for r in records if pid_alive(r.get("pid"))), records[0] if records else None)
    if record is None:
        return "the lock is held (no holder record yet)"
    if not pid_alive(record.get("pid")):
        return f"the lock is held; the holder record (pid {record.get('pid')}) is stale"
    try:
        started = datetime.strptime(str(record.get("started_at")), "%Y-%m-%dT%H:%M:%SZ")
        age = int(
            datetime.now(timezone.utc).timestamp()
            - started.replace(tzinfo=timezone.utc).timestamp()
        )
        held = f"{age // 60}m{age % 60:02d}s"
    except ValueError:
        held = "unknown time"
    return f"held by {record.get('job')} (pid {record.get('pid')}, {record.get('cwd')}, for {held})"


def _probe_locked(lock: Path) -> bool | None:
    """Whether some process holds the lock now (a non-blocking probe), None when no file exists."""
    try:
        fd = os.open(lock, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


# ----------------------------------------------------------------- the heavy job: measurement
# Recorded and shown. The one admission use: the two-lane rule reads a holder's `pgid`, `peak_mb`
# and tree RSS (`_committed_mb`).


def peaks_path(lock: Path) -> Path:
    """The peaks of older kits' holders, beside the lock (`heavy-job.peaks.json`)."""
    return lock.with_suffix(".peaks.json")


def swap_path(lock: Path) -> Path:
    """The shared swap-in sample beside the lock (`heavy-job.swap.json`)."""
    return lock.with_suffix(".swap.json")


def _proc_table() -> dict[int, tuple[int, int, int]]:
    """Each pid → (parent pid, process group, resident bytes), one snapshot of the host."""
    found: dict[int, tuple[int, int, int]] = {}
    proc = Path("/proc")
    if proc.is_dir():
        page = os.sysconf("SC_PAGE_SIZE")
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                stat_text = (entry / "stat").read_text(encoding="ascii", errors="replace")
                fields = stat_text.rsplit(")", 1)[1].split()
                found[int(entry.name)] = (int(fields[1]), int(fields[2]), int(fields[21]) * page)
            except (OSError, ValueError, IndexError):
                continue
        return found
    try:  # no /proc (macOS): ps reports KB
        out = subprocess.run(
            ["ps", "-eo", "pid=,ppid=,pgid=,rss="], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return found
    for line in out.splitlines():
        words = line.split()
        if len(words) == 4 and all(word.isdigit() for word in words):
            found[int(words[0])] = (int(words[1]), int(words[2]), int(words[3]) * 1024)
    return found


def _groups_rss_mb(table: Mapping[int, tuple[int, int, int]], groups: set[int]) -> int | None:
    """The summed resident memory of the processes in `groups` in MB; None when there is none."""
    sizes = [rss for _, pgid, rss in table.values() if pgid in groups]
    return sum(sizes) // (1024 * 1024) if sizes else None


def _tree_below(table: Mapping[int, tuple[int, int, int]], root: int) -> set[int]:
    """Every process whose ppid chain reaches `root` in this snapshot; never `root` itself."""
    children: dict[int, list[int]] = {}
    for pid, (parent, _, _) in table.items():
        children.setdefault(parent, []).append(pid)
    found: set[int] = set()
    todo = [root]
    while todo:
        for pid in children.get(todo.pop(), ()):
            if pid != root and pid not in found:
                found.add(pid)
                todo.append(pid)
    return found


def _tree_rss_mb(
    table: Mapping[int, tuple[int, int, int]],
    root: int,
    *,
    include_root: bool,
    pgid: int | None = None,
) -> int | None:
    """The resident memory in MB of a job's process tree (its group and every descendant).

    The tree is every process below `root`, `root` itself with `include_root`, and every member of
    `pgid` when given, each counted once; None when that set is empty. A descendant that started a
    group or session of its own (`setsid`) is counted. One that left the tree by a double fork
    (reparented to init or a subreaper) and is in no counted group is not.
    """
    members = _tree_below(table, root)
    if include_root and root in table:
        members.add(root)
    if pgid is not None:
        members.update(pid for pid, (_, group, _) in table.items() if group == pgid)
    rows = {pid: table[pid] for pid in members}
    return _groups_rss_mb(rows, {group for _, group, _ in rows.values()})


def _group_rss_mb(pgid: int) -> int | None:
    """The tree of the job whose child leads group `pgid`, in MB now; None when it has no process.

    The job's process tree (its group and every descendant); see `_tree_rss_mb` for the
    double-fork limit.
    """
    return _tree_rss_mb(_proc_table(), pgid, include_root=True, pgid=pgid)


def _update_record(lease: Lease, **changed: object) -> None:
    """Add keys to this lease's own holder record; another's record is never written."""
    record = read_record(lease.lock, lease.lane)
    if record and record.get("token") == lease.token:
        _write_record(lease.lock, {**record, **changed})


def _sample_peak(lease: Lease, pgid: int) -> None:
    """Keep the peak of the job's tree on the lease and, as it rises, in the record."""
    with contextlib.suppress(OSError):
        rss = _group_rss_mb(pgid)
        if rss is None or (lease.peak_mb is not None and rss <= lease.peak_mb):
            return
        lease.peak_mb = rss
        flag = {"over_budget": True} if _over_budget(lease.ram_mb, rss) else {}
        _update_record(lease, peak_mb=rss, **flag)


def _over_budget(ram_mb: int, peak_mb: int) -> bool:
    """Whether a job's peak passed the RAM it declared (R279); undeclared is never over."""
    return 0 < ram_mb < peak_mb


def _is_v1(record: Mapping) -> bool:
    """Whether the holder record is an older kit's, which carries no measurement of itself."""
    return "proto" not in record and "pgid" not in record


def _outside_rss_mb(record: Mapping, table: Mapping[int, tuple[int, int, int]]) -> int | None:
    """A v1 holder's job from outside: everything below the record pid, in MB.

    The job's process tree (its group and every descendant). The record pid is the older kit's own
    scheduler, so it is never counted. Work that left the tree by a double fork is not counted.
    """
    return _tree_rss_mb(table, record["pid"], include_root=False)


def _token_tail(record: Mapping) -> str | None:
    """The last characters of the holder's token, which name its peak; never the token."""
    token = record.get("token")
    return token[-min(8, len(token) // 2) :] if isinstance(token, str) and len(token) > 1 else None


def _read_object(path: Path) -> dict:
    """A measurement file's object; {} when it is absent or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def read_peaks(lock: Path) -> list[dict]:
    """The entries of heavy-job.peaks.json, oldest first."""
    entries = _read_object(peaks_path(lock)).get("entries")
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict) and _is_count(e.get("peak_mb"))]


def _sample_v1(lock: Path) -> None:
    """Keep a live v1 holder's peak in the peaks file; its record is only read."""
    record = _holding(lock)
    if record is None or not _is_v1(record):
        return
    tail = _token_tail(record)
    rss = None if tail is None else _outside_rss_mb(record, _proc_table())
    if rss is None:
        return
    entries, now = read_peaks(lock), _utc()
    entry = next((e for e in entries if e.get("token_tail") == tail), None)
    if entry is None:
        entry = {
            "job": record.get("job"),
            "rig": record.get("rig"),
            "token_tail": tail,
            "peak_mb": rss,
            "first_seen": now,
        }
        entries.append(entry)
    entry["peak_mb"] = max(rss, entry["peak_mb"])
    entry["last_seen"] = now
    _write_atomic(peaks_path(lock), json.dumps({"entries": entries[-PEAKS_KEPT:]}) + "\n")


def _pswpin() -> int | None:
    """Pages swapped in since boot (HACF_HOST_VMSTAT, else /proc/vmstat), or None."""
    source = os.environ.get("HACF_HOST_VMSTAT") or "/proc/vmstat"
    try:
        text = Path(source).read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    match = re.search(r"^pswpin (\d+)$", text, re.M)
    return int(match[1]) if match else None


def _swap_limit(config: Mapping) -> int | None:
    """`swapin_max_kbps` while the guard is on (two lanes and a limit, R280), else None."""
    return config["swapin_max_kbps"] if config["heavy_lanes"] == 2 else None


def _guard_state(sample: Mapping, limit: int | None, window_ended: bool) -> dict:
    """The guard's keys for `sample`: `blocked_since` and `low_windows`, or {} when it is open.

    A rate above the limit blocks, whatever its window's length. Once blocked, only
    SWAP_CLEAR_WINDOWS windows in a row below half the limit open it. A window longer than two
    sample windows (nothing polled meanwhile) is an average too diluted to show calm, and an
    unknown rate shows nothing: both start the count over. `window_ended` says `sample` closes a
    new window; otherwise its figures were judged already and only a first block is added.
    """
    if limit is None:
        return {}
    rate, window = sample.get("kbps"), sample.get("window_s")
    since, low = sample.get("blocked_since"), sample.get("low_windows")
    since = since if isinstance(since, str) else None
    low = low if _is_count(low) else 0
    known = isinstance(rate, (int, float))
    if known and rate > limit and (window_ended or since is None):
        return {"blocked_since": since or _utc(), "low_windows": 0}
    if since is None:
        return {}
    if window_ended:
        short = isinstance(window, (int, float)) and window <= 2 * SWAP_WINDOW_S
        low = low + 1 if known and short and rate < limit / 2 else 0
    return {} if low >= SWAP_CLEAR_WINDOWS else {"blocked_since": since, "low_windows": low}


def _swap_blocked(lock: Path, config: Mapping) -> str | None:
    """Why the swap guard lets no second job start, or None."""
    limit = _swap_limit(config)
    if limit is None:
        return None
    sample = _read_object(swap_path(lock))
    state = _guard_state(sample, limit, False)
    if not state:
        return None
    rate = sample.get("kbps")
    return (
        f"swap-in {'unknown' if rate is None else rate} kB/s, swapin_max_kbps {limit}: no second "
        f"job since {state['blocked_since']}; {state['low_windows']} of {SWAP_CLEAR_WINDOWS} "
        f"windows below {limit / 2:g} kB/s"
    )


def _sample_swap(lock: Path, limit: int | None) -> dict | None:
    """Rewrite the shared swap sample when it is SWAP_WINDOW_S old, with the guard's state.

    Returns the sample when a new window was written, else None.

    `kbps` is the rate since the sample it replaces, over `window_s` seconds (longer than the
    window when nothing polled meanwhile); null without an earlier reading to compare with.
    `limit` is `_swap_limit`'s: None drops the guard's keys.
    """
    path = swap_path(lock)
    last, now = _read_object(path), utcnow().timestamp()
    at, pages = last.get("at"), last.get("pswpin")
    known = isinstance(at, (int, float)) and _is_count(pages)
    if known and 0 <= now - at < SWAP_WINDOW_S:
        kept = {key: value for key, value in last.items() if key not in SWAP_KEYS}
        judged = {**kept, **_guard_state(last, limit, False)}
        if judged != last:
            _write_atomic(path, json.dumps(judged) + "\n")
        return None
    current = _pswpin()
    if current is None:
        return None
    rate = window = None
    if known and now > at and current >= pages:
        window = round(now - at, 1)
        rate = round((current - pages) * SWAP_PAGE_KB / (now - at), 2)
    sample = {"pswpin": current, "at": now, "kbps": rate, "window_s": window}
    judged = {**sample, **{key: last[key] for key in SWAP_KEYS if key in last}}
    sample.update(_guard_state(judged, limit, True))
    _write_atomic(path, json.dumps(sample) + "\n")
    return sample


def _measure(lock: Path, config: Mapping) -> None:
    """What every poller and `job status` records; a failure here never reaches the caller."""
    for sample, args in ((_sample_swap, (_swap_limit(config),)), (_sample_v1, ())):
        with contextlib.suppress(OSError, ValueError, TypeError, ArithmeticError):
            sample(lock, *args)


def _holder_measure(
    record: Mapping, table: Mapping[int, tuple[int, int, int]], peaks: Sequence[Mapping]
) -> tuple[int, int] | None:
    """A live holder's (resident MB now, peak MB), or None when it cannot be measured."""
    rss = peak = None
    if _usable_pid(record.get("pgid")):
        rss = _tree_rss_mb(table, record["pgid"], include_root=True, pgid=record["pgid"])
        peak = record.get("peak_mb")
    elif _is_v1(record):
        rss = _outside_rss_mb(record, table)
        tail = _token_tail(record)
        peak = next((e["peak_mb"] for e in peaks if e.get("token_tail") == tail), None)
    if rss is None:
        return None
    return rss, max(rss, peak) if _is_count(peak) else rss


def _measured(lock: Path) -> dict:
    """`job status`'s optional measurement keys; a figure that is not known has no key."""
    found: dict = {}
    entries = read_peaks(lock)
    holders = _holders(lock)  # the first is the one `holder` names
    measured = _holder_measure(holders[0], _proc_table(), entries) if holders else None
    if measured is not None:
        found["holder_rss_mb"], found["holder_peak_mb"] = measured
    if entries:
        found["v1_peaks"] = entries[-PEAKS_SHOWN:]
    rate = _read_object(swap_path(lock)).get("kbps")
    if isinstance(rate, (int, float)):
        found["swapin_kbps"] = rate
    return found


# ---------------------------------------------------------------------- the heavy job: tickets


def _parse_utc(value: object) -> datetime | None:
    """An ISO time ending in Z (or with an offset) as an aware datetime, else None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class Ticket(NamedTuple):
    """One live `queue/<name>`: a job waiting for the lock, or holding it."""

    name: str
    job: str
    rig: str | None
    pid: int
    tier: int
    ram_mb: int
    gpu: bool
    enqueued: datetime
    # why its owner says it cannot be admitted: "ram", "gpu", "drain", "kit" or "swap"
    blocked: str | None
    fit_polls: int | None = None  # fitting polls since it was last unfit; None: never unfit
    lane: str | None = None  # "cpu" or "gpu"; None: a v1 client's ticket, in both lane orders
    rule: str | None = None  # the rule behind `blocked`, where status names it: "R364"
    until: str | None = None  # when that rule ends; None: unknown, or no rule

    @property
    def order(self) -> tuple[int, datetime, str]:
        """The admission order: tier, then enqueue time (the name breaks a tie)."""
        return (self.tier, self.enqueued, self.name)

    @property
    def label(self) -> str:
        """`<job> (<rig>, tier N)`."""
        return f"{_one_line(self.job)} ({_one_line(self.rig or 'no rig')}, tier {self.tier})"


def _ticket(name: str, data: Mapping) -> Ticket | None:
    """The ticket in `data`, or None when a field it is ordered by is missing or of a wrong type."""
    needs = data.get("needs")
    enqueued = _parse_utc(data.get("enqueued_at"))
    owner, blocked = data.get("rig"), data.get("blocked")
    if (
        schema_major(data) != STATE_MAJOR
        or not isinstance(data.get("job"), str)
        or not (owner is None or isinstance(owner, str))
        or not _is_count(data.get("tier"))
        or not isinstance(needs, dict)
        or not _is_count(needs.get("ram_mb"))
        or not isinstance(needs.get("gpu"), bool)
        or enqueued is None
    ):
        return None
    kind = blocked.get("kind") if isinstance(blocked, dict) else None
    polls, lane = data.get("fit_polls"), data.get("lane")
    detail = blocked if isinstance(blocked, dict) else {}
    rule, until = detail.get("rule"), detail.get("until")
    return Ticket(
        name, data["job"], owner, data["pid"], data["tier"], needs["ram_mb"], needs["gpu"],
        enqueued, kind if isinstance(kind, str) else None, polls if _is_count(polls) else None,
        lane if lane in LANE_CLASSES else None, rule if isinstance(rule, str) else None,
        until if isinstance(until, str) else None,
    )  # fmt: skip


def live_tickets(root: Path, prune: bool = True) -> list[Ticket]:
    """The tickets whose process is alive, in admission order.

    A ticket whose process is gone is deleted here, by whoever sees it, unless the host state is
    newer or `prune` is False (`status` writes nothing). A file that cannot be read or judged is
    passed over.
    """
    found, dead = [], []
    for path in sorted((root / "queue").glob("*.json")):
        try:
            data = read_state(path)
        except StateError:
            continue
        if data is None or schema_major(data) != STATE_MAJOR or not _usable_pid(data.get("pid")):
            continue
        if not pid_alive(data["pid"]):
            dead.append(path)
            continue
        ticket = _ticket(path.name, data)
        if ticket is not None:
            found.append(ticket)
    if dead and prune:
        with contextlib.suppress(NewerSchema, OSError), state_lock(root):
            for path in dead:
                path.unlink(missing_ok=True)
    return sorted(found, key=lambda t: t.order)


def _holding(lock: Path) -> dict | None:
    """The record of a live holder (the legacy one first), else None."""
    return next(iter(_holders(lock)), None)


def _holders(lock: Path) -> list[dict]:
    """The records of the live holders in lane order; the first lane's is the legacy record."""
    records = (read_record(lock, lane) for lane in LANES)
    return [r for r in records if r and pid_alive(r.get("pid"))]


def _live_record(lock: Path, lane: str) -> dict | None:
    """The lane's record when its process is alive, else None."""
    record = read_record(lock, lane)
    return record if record and pid_alive(record.get("pid")) else None


def _ticket_name(record: Mapping | None) -> str:
    """The holder's ticket as one word, "-" when there is none."""
    ticket = (record or {}).get("ticket")
    return _one_line(ticket) if isinstance(ticket, str) and ticket else "-"


def waiting_tickets(root: Path, lock: Path, prune: bool = True) -> list[Ticket]:
    """The live tickets that are not a holder's, in admission order."""
    held = [r.get("ticket") for r in _holders(lock)]
    return [t for t in live_tickets(root, prune) if t.name not in held]


def _ticket_pids(root: Path, lock: Path, prune: bool = False) -> set[int]:
    """Every live ticket's owner (waiting or holding) and each live holder record's pid."""
    pids = {ticket.pid for ticket in live_tickets(root, prune)}
    pids.update(record["pid"] for record in _holders(lock))
    return pids


def cooperating_pids(root: Path, lock: Path, prune: bool = False) -> set[int]:
    """HACF's own processes: each of `_ticket_pids` with its ancestors and descendants.

    So a waiting job, the wrapper above it and the workers below it are never "another run".
    A snapshot: a caller reads it again at each check.
    """
    owners = _ticket_pids(root, lock, prune)
    if not owners:
        return set()
    found = _descendants(owners)
    for pid in owners:
        found.update(_ancestors(pid))
    return found


# -------------------------------------------------------------------- the heavy job: admission


def _expired(point: Mapping) -> bool:
    """Whether an idle point's `expires_at` has passed; without a usable one it has not."""
    expires = _parse_utc(point.get("expires_at"))
    return expires is not None and expires <= utcnow()


def idle_point(root: Path) -> dict | None:
    """The idle point in force (`idle-point.json` before its `expires_at`), else None.

    A file that cannot be read or judged is in force: unknown never admits a ticket a drain holds.
    """
    path = root / "idle-point.json"
    try:
        data = read_state(path)
    except StateError as error:
        return {"purpose": f"unknown: {error}"}
    if data is None or _expired(data):
        return None
    purpose = data.get("purpose")
    return {**data, "purpose": purpose if isinstance(purpose, str) else "unknown"}


def _in_flight(rig_name: str | None, config: Mapping) -> bool:
    """Whether a drain admits the rig: mapped, and not at a boundary (R187).

    B1-B3 only. B4 asks whether the rig holds or queues a heavy job, which the asking ticket
    itself does, so counting it would put every rig in flight.
    """
    root = None if rig_name is None else _bound_root(rig_name, config)
    if root is None:
        return False
    checks = (lambda: check_seats(rig_name), lambda: check_queue(rig_name),
              lambda: check_slices(root))  # fmt: skip
    return not all(check()["ok"] for check in checks)


def _needed_mb(ram_mb: int, config: Mapping) -> int:
    """R189: MemAvailable must reach max(the floor, ram_mb + reserve_mb)."""
    return max(min_mb(), ram_mb + config["reserve_mb"])


def _ps_args() -> dict[int, str] | None:
    """Each pid → args of every process on the host (`ps -eo pid=,args=`), None when ps fails."""
    try:
        done = subprocess.run(
            ["ps", "-eo", "pid=,args="],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=PS_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    found = {}
    for line in done.stdout.splitlines():
        pid, _, args = line.strip().partition(" ")
        if pid.isdigit():
            found[int(pid)] = args.strip()
    return found


def foreign_heavy(
    patterns: Sequence[str], root: Path, lock: Path, prune: bool = True
) -> list[str] | None:
    """`<pid> <args>` of each process matching a foreign_heavy_patterns regex (D3).

    HACF's own are never foreign: this process and its ancestors, the cooperating set (every
    ticket's and the holder's process, with ancestors and descendants: a waiting job's command
    line names what it will run), and the holder's descendants.

    Returns:
        The lines, or None when the processes cannot be listed.
    """
    if not patterns:
        return []
    processes = _ps_args()
    if processes is None:
        return None
    ours = set(_ancestors(os.getpid())) | cooperating_pids(root, lock, prune)
    record = _holding(lock)
    holder = record.get("pid") if record else None
    matchers = [re.compile(p) for p in patterns]
    found = []
    for pid, args in sorted(processes.items()):
        if pid in ours or not any(m.search(args) for m in matchers):
            continue
        if holder is not None and holder in _ancestors(pid):
            continue
        found.append(f"{pid} {_one_line(args)}")
    return found


def _smi_lines(smi: str, query: str, form: str) -> list[str]:
    """The non-empty lines of one `nvidia-smi` query.

    Raises:
        ValueError: It did not run or did not exit 0; the message says which.
    """
    try:
        done = subprocess.run(
            [smi, query, f"--format={form}"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=PS_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(_one_line(error)) from error
    if done.returncode != 0:
        raise ValueError(f"exit {done.returncode}")
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def _gpu_reading(smi: str) -> tuple[int, int]:
    """(utilisation %, free MB) now; over several GPUs the highest and the lowest.

    Raises:
        ValueError: nvidia-smi failed, or a line is not three numbers.
    """
    query = "--query-gpu=utilization.gpu,memory.free,memory.total"
    readings = []
    for line in _smi_lines(smi, query, "csv,noheader,nounits"):
        try:
            util, free, _total = (int(field) for field in line.split(","))
        except ValueError:
            raise ValueError(f"unparsable: {_one_line(line)}") from None
        readings.append((util, free))
    if not readings:
        raise ValueError("unparsable: no output")
    return max(u for u, _ in readings), min(f for _, f in readings)


def _gpu_busy(
    config: Mapping,
    root: Path,
    lock: Path,
    *,
    prune: bool = True,
    sleep: Callable[[float], None] | None = None,
) -> str | None:
    """Why a --gpu job must wait (R270), or None.

    A foreign_heavy_patterns match; or utilisation at or above gpu_busy_util_pct in two readings
    GPU_SAMPLE_GAP_S apart; or less than gpu_min_free_mb free; or nvidia-smi failing. A listed
    compute app alone is never a reason. Without nvidia-smi only the pattern check applies, and
    the lock serialises the rest (P70).
    """
    foreign = foreign_heavy(config["foreign_heavy_patterns"], root, lock, prune)
    if foreign is None:
        return "gpu busy: ps failed"
    if foreign:
        return f"gpu busy: {foreign[0]}"
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    limit, floor = config["gpu_busy_util_pct"], config["gpu_min_free_mb"]
    try:
        util, free = _gpu_reading(smi)
        if free < floor:
            return f"gpu busy: {free} MB free (< {floor} MB)"
        if util < limit:
            return None
        (time.sleep if sleep is None else sleep)(GPU_SAMPLE_GAP_S)
        again, _ = _gpu_reading(smi)
    except ValueError as error:
        return f"gpu busy: nvidia-smi failed ({error})"
    if again < limit:
        return None
    return f"gpu busy: utilisation {util}% and {again}% (≥ {limit}%)"


def gpu_apps() -> list[dict] | None:
    """The compute apps nvidia-smi lists, for information only; None when it cannot be asked."""
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return None
    query = "--query-compute-apps=pid,process_name,used_memory"
    try:
        lines = _smi_lines(smi, query, "csv,noheader,nounits")
    except ValueError:
        return None
    apps = []
    for line in lines:
        fields = [field.strip() for field in line.split(",")]
        if len(fields) < 3 or not fields[0].isdigit():
            continue
        used = int(fields[-1]) if fields[-1].isdigit() else None
        apps.append({"pid": int(fields[0]), "name": ", ".join(fields[1:-1]), "used_mb": used})
    return apps


def _holder_tree(lock: Path) -> set[int]:
    """Each live holder record's process and its descendants (empty with no holder)."""
    pids = {record["pid"] for record in _holders(lock)}
    return _descendants(pids) if pids else set()


def _rss_mb(pids: set[int]) -> int:
    """The summed resident memory of `pids` in MB; a process that cannot be read counts 0."""
    total = 0
    for pid in pids:
        try:
            fields = Path(f"/proc/{pid}/statm").read_text(encoding="ascii").split()
            total += int(fields[1]) * os.sysconf("SC_PAGE_SIZE")
            continue
        except (OSError, ValueError, IndexError):
            if Path("/proc/self").exists():
                continue
        try:  # no /proc (macOS): ps reports KB
            out = subprocess.run(
                ["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=False
            ).stdout
            total += int(out.strip()) * 1024
        except (OSError, ValueError):
            pass
    return total // (1024 * 1024)


def _holder_uses_gpu(lock: Path) -> bool:
    """Whether a live holder declared --gpu or has a process among the compute apps."""
    records = _holders(lock)
    if not records:
        return False
    for record in records:
        needs = record.get("needs")
        if isinstance(needs, dict) and needs.get("gpu") is True:
            return True
    tree = _holder_tree(lock)
    return any(app["pid"] in tree for app in gpu_apps() or ())


_UNREAD = object()


class _HostFit:
    """One reading of the host that heads are judged against (R271); each part is read once."""

    def __init__(
        self,
        config: Mapping,
        mem: int | None,
        root: Path,
        lock: Path,
        prune: bool = True,
        gpu_busy: object = _UNREAD,
    ) -> None:
        """`mem` is MemAvailable; `gpu_busy` is a `_gpu_busy` verdict already taken."""
        self.config, self.mem, self.root, self.lock = config, mem, root, lock
        self.prune = prune
        self._busy = gpu_busy
        self._rss: int | None = None
        self._gpu: object = _UNREAD

    def _ram_reason(self, ram_mb: int) -> str | None:
        needed = _needed_mb(ram_mb, self.config)
        if self.mem is None or needed <= self.mem:
            return None
        if self._rss is None:
            self._rss = _rss_mb(_holder_tree(self.lock))
        available = self.mem + self._rss
        if needed <= available:
            return None
        return f"need {needed} MB, available {available} MB ({self._rss} MB of it in HACF holders)"

    def _gpu_reason(self) -> str | None:
        if self._gpu is _UNREAD:
            busy = self._busy
            if busy is _UNREAD:
                busy = _gpu_busy(self.config, self.root, self.lock, prune=self.prune)
            if busy and GPU_MEASURED_RE.match(busy) and _holder_uses_gpu(self.lock):
                busy = None  # the holder's own use: it ends with the holder
            self._gpu = busy
        return self._gpu

    def unfit(self, job: Ticket | _Waiter) -> str | None:
        """Why `job` could not start even with no HACF job running, or None."""
        reason = self._ram_reason(job.ram_mb)
        if reason is None and job.gpu:
            reason = self._gpu_reason()
        return reason


def _unfit_line(job: str, reason: str) -> str:
    """The line a waiter prints and `job status` shows for an unfit head."""
    return (
        f"{_one_line(job)}: cannot start on this host now ({reason}); not reserved; keeps its place"
    )


def _recovering(ticket: Ticket) -> bool:
    """Whether a ticket that was unfit has not yet had FIT_POLLS fitting polls."""
    return ticket.fit_polls is not None and ticket.fit_polls < FIT_POLLS


def _reserved_since(ticket: Ticket, config: Mapping) -> datetime | None:
    """Since when the host is reserved for `ticket`, the first that may be (P48), else None."""
    since = ticket.enqueued + timedelta(minutes=config["reserve_after_minutes"])
    return since if datetime.now(timezone.utc) >= since else None


def _fits(ticket: Ticket, mem: int | None, config: Mapping) -> bool:
    """Whether a ticket ahead could run now: its owner says it is not short, nor does `mem`."""
    if ticket.blocked in ("ram", "gpu"):
        return False
    return mem is None or mem >= _needed_mb(ticket.ram_mb, config)


def _lane_order(order: Sequence[Ticket], lane: str) -> list[Ticket]:
    """`lane`'s order: its own tickets and every v1 one (R282, R283)."""
    return [t for t in order if t.lane in (lane, None)]


def _below(ticket: Ticket, holders: frozenset[int]) -> bool:
    """Whether the ticket's process descends from a lane holder's (R284)."""
    return bool(holders) and not holders.isdisjoint(_ancestors(ticket.pid)[1:])


def _ancestor_holder(subject: object, records: Iterable[Mapping | None]) -> Mapping | None:
    """The live holder record whose process `subject` (a ticket or a waiter) descends from.

    A waiter is this process. A job nested in a holder's command never waits for, nor is held by,
    the holder it runs under (V30).
    """
    pid = getattr(subject, "pid", None)
    above = set(_ancestors(pid if isinstance(pid, int) else os.getpid())[1:])
    for record in records:
        if record is not None and record.get("pid") in above and pid_alive(record["pid"]):
            return record
    return None


def _reservation(
    order: Sequence[Ticket], config: Mapping, host: _HostFit, holders: frozenset[int]
) -> Ticket | None:
    """The ticket the order is reserved for, else None.

    The first that is not unfit, recovering from it or below a lane holder, once it has waited
    reserve_after_minutes (P48, R271, R284). `holders` is empty with one lane.
    """
    for ticket in order:
        if host.unfit(ticket) is None and not _recovering(ticket) and not _below(ticket, holders):
            return ticket if _reserved_since(ticket, config) is not None else None
    return None


def _frozen_by(
    mine: str,
    order: Sequence[Ticket],
    config: Mapping,
    host: _HostFit,
    holders: frozenset[int],
) -> Ticket | None:
    """The reserved head of either lane that lets `mine` into neither (R282, R283), else None.

    A v2 head freezes both while it says it is short of ram or swap. A v1 head freezes both only
    as the head of both orders (P180): a v1 client keeps one order, so while an older ticket is
    ahead of it in the other lane it waits for that one, and holding that one would deadlock both.
    """
    heads = [_reservation(_lane_order(order, c), config, host, holders) for c in LANE_CLASSES]
    for head in heads:
        if head is None or head.name == mine:
            continue
        if head.lane is None:
            if heads[0] == heads[1]:
                return head
        elif head.blocked in ("ram", "swap"):
            return head
    return None


def _behind(
    mine: str,
    tickets: Sequence[Ticket],
    mem: int | None,
    config: Mapping,
    drained: bool,
    host: _HostFit | None = None,
    lane: str | None = None,
) -> Ticket | None:
    """The ticket `mine` must wait for, or None when it may take the lock (R194, P48, R271).

    A ticket below a live lane holder waits for none: its own lane's lock and the memory rules
    decide it (V30).

    The head may. The reservation goes to the first ticket that is not unfit (nor recovering from
    it), once it has waited reserve_after_minutes; an unfit one keeps its place and reserves
    nothing. Before that, another may only while nothing ahead of it fits. In a drain, the tickets
    it holds back are not in the order. With two lanes, `lane` is the lane of `mine`: the other
    lane's head may freeze it, and otherwise these rules apply within its own lane's order.
    """
    order = [t for t in tickets if t.name == mine or not (drained and t.blocked == "drain")]
    if drained:  # a rig-less ticket is held back whether or not its owner has said so yet
        order = [t for t in order if t.name == mine or t.rig is not None]
    if host is None:
        host = _HostFit(config, mem, state_dir(), heavy_lock_path())
    holders: frozenset[int] = frozenset()
    if lane is not None:
        holders = frozenset(r["pid"] for r in _holders(host.lock))
        own = next((t for t in order if t.name == mine), None)
        if own is not None and _below(own, holders):
            return None  # V30: below a live holder, it is held by locks and memory alone (R362)
        frozen = _frozen_by(mine, order, config, host, holders)
        if frozen is not None:
            return frozen
        order = _lane_order(order, lane)
    if not order or order[0].name == mine:
        return None
    ahead = []
    for ticket in order:
        if ticket.name == mine:
            break
        ahead.append(ticket)
    reserved = _reservation(ahead, config, host, holders)
    if reserved is not None:
        return reserved
    for ticket in ahead:
        if _fits(ticket, mem, config) and host.unfit(ticket) is None:
            return ticket
    return None


# ----------------------------------------------------------------------- the heavy job: two lanes
# With `heavy_lanes: 2` a CPU job and a --gpu job may hold together. Each holds its lane lock EX and
# the legacy lock SH; a one-lane or older holder takes the legacy lock EX. So the switch is safe to
# flip either way: an EX taker waits for every SH, and an SH taker waits for an EX holder (R275).


def _committed_mb(record: Mapping | None, config: Mapping) -> int:
    """The RAM a lane holder may still take: its effective RAM less what its tree holds now.

    The effective RAM is max(declared, peak x 1.2), where an undeclared job declares
    `undeclared_ram_mb`. Without a live pid, a `pgid` or a record, nothing can be measured and the
    whole declared amount counts (R277-R279).
    """
    needs = (record or {}).get("needs")
    ram = needs.get("ram_mb") if isinstance(needs, dict) else None
    declared = ram if _is_count(ram) and ram > 0 else config["undeclared_ram_mb"]
    if record is None or not pid_alive(record.get("pid")) or not _usable_pid(record.get("pgid")):
        return declared
    peak = record.get("peak_mb")
    effective = max(declared, (peak * 6 + 4) // 5) if _is_count(peak) else declared
    return max(0, effective - (_group_rss_mb(record["pgid"]) or 0))


def _cpu_lanes(config: Mapping) -> int:
    """The CPU lanes in effect: 2 only with `heavy_lanes: 2` and `cpu_lanes: 2`.

    Only taking cpu2 asks; every read covers all the lanes.
    """
    return 2 if config["heavy_lanes"] == 2 and config["cpu_lanes"] == 2 else 1


def _busy(path: Path) -> bool:
    """Whether a lane lock is held.

    The probe is shared: two admitters probing at once never make a free lane look busy to each
    other, which would swap the lone rule for the headroom rule.
    """
    free = _try_lock(path, fcntl.LOCK_SH)
    if free is not None:
        os.close(free)
    return free is None


def _busy_lanes(lock: Path, lane: str) -> list[tuple[str, dict | None]]:
    """Every other held lane as (name, record).

    Busy is what the lane lock says, not what the record's pid says (R278).
    """
    return [
        (other, read_record(lock, other))
        for other in LANES
        if other != lane and (_lane_busy if other == "cpu2" else _busy)(lane_lock_path(lock, other))
    ]


def _co_holders(
    lock: Path, lane: str, config: Mapping, waiter: object = None
) -> list[tuple[str, int]]:
    """Every other holder as (its ticket, its committed MB); [] when the other lanes are free.

    A `waiter` nested in a holder does not count that holder (V30): its tree is already in
    MemAvailable and its committed RAM is the child's own budget.
    """
    busy = _busy_lanes(lock, lane)
    parent = None if waiter is None else _ancestor_holder(waiter, [r for _, r in busy])
    return [
        (_ticket_name(record), _committed_mb(record, config))
        for _, record in busy
        if parent is None or record is not parent
    ]


OVER_BUDGET_DAYS = 7  # a rig with an over-budget release this recent runs alone (R364)
LOG_EVENT_KEYS = re.compile(r"(\w+)=(\S+)")


class _LogRead(NamedTuple):
    """The whole lines of heavy-job.log's last FALLBACK_LOG_TAIL bytes."""

    events: list  # (time, event, fields, the line) of each line with a time and an event
    readable: bool  # False: the log exists and could not be read
    partial_from: datetime | None  # when the read began inside a longer log, else None
    partial: bool  # the log is longer than the read


def _read_log(lock: Path) -> _LogRead:
    """The log's last FALLBACK_LOG_TAIL bytes as whole lines; a missing log is empty.

    A torn first line (a read that began inside one) and a torn last line (no newline yet) are
    dropped.
    """
    try:
        with open(log_path(lock), "rb") as log:
            size = log.seek(0, os.SEEK_END)
            log.seek(max(0, size - FALLBACK_LOG_TAIL))
            raw = log.read()
    except FileNotFoundError:
        return _LogRead([], True, None, False)
    except OSError:
        return _LogRead([], False, None, False)
    partial = size > FALLBACK_LOG_TAIL
    lines = raw.decode("utf-8", errors="replace").split("\n")
    lines.pop()  # after the last newline: empty, or a line still being written
    if partial and lines:
        lines.pop(0)  # it began before the read
    events = []
    for line in lines:
        words = line.split()
        at = _parse_utc(words[0]) if len(words) >= 2 else None
        if at is not None:
            events.append((at, words[1], dict(LOG_EVENT_KEYS.findall(line)), line))
    return _LogRead(events, True, events[0][0] if events else None, partial)


def _budget_of(needs: object, config: Mapping) -> int:
    """A release line's budget: its declared RAM, else the admitter's `undeclared_ram_mb`."""
    declared = str(needs).split("/")[0]
    ram = int(declared) if declared.isdigit() else 0
    return ram if ram > 0 else config["undeclared_ram_mb"]


def _overbudget_hold(lock: Path, waiter: _Waiter, config: Mapping) -> tuple[str, str | None] | None:
    """Why this rig runs alone (R364) and until when, or None when it may join.

    The until-time is None when the history cannot be read, so no end can be given.
    """
    now = utcnow()
    since = now - timedelta(days=OVER_BUDGET_DAYS)
    seen = _read_log(lock)
    unknown = "over-budget history unknown"
    if not seen.readable:
        return unknown, None
    if seen.partial and (seen.partial_from is None or seen.partial_from > since):
        return unknown, None  # the read begins inside the window: older releases may be unread
    rig = waiter.rig or "-"
    found = None
    for at, event, fields, _ in seen.events:
        peak = fields.get("peak_mb", "")
        if event != "release" or fields.get("rig") != rig or at < since or not peak.isdigit():
            continue
        budget = _budget_of(fields.get("needs"), config)
        if int(peak) > budget:
            found = (at, fields.get("job", "-"), int(peak), budget)
    if found is None:
        return None
    at, job, peak, budget = found
    until = (at + timedelta(days=OVER_BUDGET_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    reason = (
        f"rig {rig} ran {job} over budget ({peak} > {budget} MB) at "
        f"{at.strftime('%Y-%m-%dT%H:%M:%SZ')}; it runs alone until {until}"
    )
    return reason, until


def _overbudget_refusal(lock: Path, waiter: _Waiter, config: Mapping) -> str | None:
    """Why this rig runs alone: an over-budget release of its in the last 7 days (R364)."""
    held = _overbudget_hold(lock, waiter, config)
    return None if held is None else held[0]


def _peaked_holder(lock: Path, lane: str, config: Mapping, waiter: object = None) -> str | None:
    """Why no lane opens beside a holder that peaked over its budget, or None (R360).

    A holder's budget is its declared RAM, else the admitter's `undeclared_ram_mb`; its peak is the
    record's `peak_mb`. Nothing is written to a record for this.
    """
    busy = _busy_lanes(lock, lane)
    parent = None if waiter is None else _ancestor_holder(waiter, [r for _, r in busy])
    for _, record in busy:
        if record is None or record is parent or not pid_alive(record.get("pid")):
            continue
        peak = record.get("peak_mb")
        needs = record.get("needs")
        ram = needs.get("ram_mb") if isinstance(needs, dict) else None
        budget = ram if _is_count(ram) and ram > 0 else config["undeclared_ram_mb"]
        if _is_count(peak) and peak > budget:
            return f"holder {_ticket_name(record)} peaked {peak} MB over its {budget} MB budget"
    return None


def _swap_unknown(lock: Path, config: Mapping) -> str | None:
    """With the guard on, why a sample too old or without a rate cannot let a joiner in (R363)."""
    if _swap_limit(config) is None:
        return None
    sample = _read_object(swap_path(lock))
    rate, window = sample.get("kbps"), sample.get("window_s")
    known = isinstance(rate, (int, float)) and isinstance(window, (int, float))
    if known and window <= 2 * SWAP_WINDOW_S:
        return None
    return "swap rate unknown, retry"


def _co_refusal(
    lock: Path,
    lane: str,
    waiter: _Waiter,
    available: int | None,
    config: Mapping,
    others: Sequence[tuple[str, int]],
) -> dict | None:
    """The `blocked` of a job joining `others` that the rules refuse, or None (R360-R364).

    Only for a joiner: a lone job never comes here. Each rule judges the joiner against every
    other holder.
    """
    committed = sum(mb for _, mb in others)
    if short := _second_job_short(waiter.ram_mb, available, committed, config):
        return {"kind": "ram", "reason": short}
    needed = _needed_mb(waiter.ram_mb, config)
    if available is not None and available - committed < needed:  # V64: the floor after the others
        reason = f"MemAvailable {available} MB - committed {committed} MB < {needed} MB"
        return {"kind": "ram", "reason": reason}
    if peaked := _peaked_holder(lock, lane, config, waiter):
        return {"kind": "ram", "reason": peaked}
    if swapping := _swap_blocked(lock, config) or _swap_unknown(lock, config):
        return {"kind": "swap", "reason": swapping}
    if held := _overbudget_hold(lock, waiter, config):
        return {"kind": "ram", "reason": held[0], "rule": "R364", "until": held[1]}
    return None


def _log_tail(lock: Path) -> str | None:
    """The last FALLBACK_LOG_TAIL bytes of heavy-job.log, or None when it cannot be read."""
    try:
        with open(log_path(lock), "rb") as log:
            size = log.seek(0, os.SEEK_END)
            log.seek(max(0, size - FALLBACK_LOG_TAIL))
            return log.read().decode("utf-8", errors="replace")
    except OSError:
        return None


def _last_acquire(lines: Sequence[str], pid: object) -> int | None:
    """The index of the last acquire line of `pid`."""
    wanted = ["acquire", f"pid={pid}"]
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].split()[1:3] == wanted:
            return index
    return None


def _kit(record: Mapping | None, tail: str | None) -> str:
    """A holder's kit: "new", "older" or "unknown".

    New needs both a protocol 3 record and `kit=` on its process's last acquire line, so a lost
    or forged one errs to older. No value of `kit=` is compared.
    """
    if record is None or not pid_alive(record.get("pid")):
        return "older"
    proto = record.get("proto")
    if not _is_count(proto) or proto < RECORD_PROTO:
        return "older"
    if tail is None:
        return "unknown"
    lines = tail.splitlines()
    index = _last_acquire(lines, record["pid"])
    if index is None:
        return "unknown"
    return "new" if any(word.startswith("kit=") for word in lines[index].split()[3:]) else "older"


def _kit_refusal(lock: Path, lane: str) -> str | None:
    """Why `lane` may not be taken beside the present holders' kits, or None.

    cpu2 needs every other holder to be known-new; so does the third holder of any lane.
    """
    others = _busy_lanes(lock, lane)
    if not others:
        return None
    # By name: only cpu2 is invisible to an older kit.
    if lane != "cpu2" and len(others) < 2:
        return None
    tail = _log_tail(lock)
    for _, record in others:
        if _kit(record, tail) == "new":
            continue
        name = _ticket_name(record)
        if lane == "cpu2":
            return f"holder {name} runs an older kit: its RAM is unknown"
        return f"holder {name} runs an older or unknown kit: no third job beside it"
    return None


def _mixed(lock: Path) -> list[tuple[dict, str, str, str]]:
    """(record, lane, kit, the cpu2 ticket) of each holder not known-new beside a cpu2 holder.

    An older admitter (v0.6.10-0.6.12) knows cpu and gpu only. With cpu free while cpu2 holds,
    its CPU job first queues behind cpu2's ticket while that ticket fits the free memory or holds
    a reservation; otherwise it joins by the lone rule, or by the headroom against the GPU holder
    alone. Its GPU job joins the same way with cpu in place of gpu. Neither counts cpu2's
    committed RAM, and this kit cannot refuse them: it reports them. `_kit_refusal` bars the
    reverse order.
    """
    # By name: the alarm is about the lane an older kit cannot see.
    second = _live_record(lock, "cpu2")
    if second is None:
        return []
    tail = _log_tail(lock)
    found = []
    for lane in LANES:
        record = None if lane == "cpu2" else _live_record(lock, lane)
        if record is not None and (kit := _kit(record, tail)) != "new":
            found.append((record, lane, kit, _ticket_name(second)))
    return found


def _mixed_kits(lock: Path) -> list[tuple[str, str, str, str]]:
    """(ticket, lane, "older"|"unknown", the cpu2 ticket) of each mixed-kit holder."""
    return [(_ticket_name(record), lane, kit, beside) for record, lane, kit, beside in _mixed(lock)]


def _alarmed(tail: str, pid: object) -> bool:
    """Whether the log already has an alarm for `pid` since its last acquire line."""
    lines = tail.splitlines()
    index = _last_acquire(lines, pid)
    wanted = ["alarm", f"pid={pid}"]
    return any(line.split()[1:3] == wanted for line in lines[0 if index is None else index :])


def _raise_alarms(lock: Path) -> None:
    """Log each mixed-kit holder once; a failure here never reaches the caller."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        found = _mixed(lock)
        if not found:
            return
        fd = os.open(log_path(lock), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)  # between two reporters; the log's writers take none
            for record, lane, _, beside in found:
                tail = _log_tail(lock)
                if tail is None or _alarmed(tail, record["pid"]):
                    continue
                job = _one_line(str(record.get("job")))
                line = f"{_utc()} alarm pid={record['pid']} job={job} lane={lane} "
                os.write(fd, f"{line}mixed-kit beside={beside}\n".encode())
        finally:
            os.close(fd)


def _log_swap(lock: Path, sample: Mapping, holders: int) -> None:
    """Append one `swap` line: what an operator needs to retune `undeclared_ram_mb` (R379)."""
    rate, window = sample.get("kbps"), sample.get("window_s")
    line = (
        f"{_utc()} swap kbps={'-' if rate is None else rate} "
        f"window_s={'-' if window is None else window} holders={holders}\n"
    )
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC
    fd = os.open(log_path(lock), flags, 0o600)
    try:
        os.write(fd, line.encode())
    finally:
        os.close(fd)


def _swap_tick(lease: Lease, last: float, now: float) -> float:
    """A lane holder keeps the swap sample current, once per SWAP_WINDOW_S; when it last did.

    Beside another lane holder a new sample also leaves a `swap` line. A failure here never
    reaches the job.
    """
    if lease.lane is None or now - last < SWAP_WINDOW_S:
        return last
    with contextlib.suppress(OSError, ValueError, TypeError, ArithmeticError):
        config = load_config()[0]
        if config["heavy_lanes"] == 2:
            fresh = _sample_swap(lease.lock, _swap_limit(config))
            holders = len(_holders(lease.lock)) if fresh is not None else 0
            if holders >= 2:
                _log_swap(lease.lock, fresh, holders)
    return now


def _alarm_tick(lease: Lease, last: float, now: float) -> float:
    """A cpu2 holder's look for mixed kits, once per SWAP_WINDOW_S; when it last looked."""
    # By name: only the cpu2 holder watches while it runs.
    if lease.lane != "cpu2" or now - last < SWAP_WINDOW_S:
        return last
    _raise_alarms(lease.lock)
    return now


def _target_lane(lock: Path, kind: str, config: Mapping) -> str:
    """The lane a job of class `kind` would take now.

    A CPU job takes cpu2 only while cpu is held and cpu2 is free; else it is judged for, and waits
    for, cpu.
    """
    # By name: only the cpu class has a second lane.
    if kind != "cpu" or _cpu_lanes(config) != 2 or not _busy(lane_lock_path(lock, "cpu")):
        return kind
    return kind if _busy(lane_lock_path(lock, "cpu2")) else "cpu2"


def _second_job_short(
    ram_mb: int, available: int | None, committed: int, config: Mapping
) -> str | None:
    """Why a job may not join the other holders, or None when the headroom is left (R276).

    `committed` is the sum of what every other holder may still take.
    """
    headroom = config["concurrent_headroom_mb"]
    ram = ram_mb or config["undeclared_ram_mb"]
    if available is None:
        return "MemAvailable unknown: the headroom for a second job cannot be shown"
    if available - ram - committed >= headroom:
        return None
    return (
        f"MemAvailable {available} MB - need {ram} MB - committed {committed} MB "
        f"< headroom {headroom} MB"
    )


def _try_lock(path: Path, mode: int) -> int | None:
    """A descriptor holding `mode` on `path`, or None at once when it is taken."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except BaseException:
        os.close(fd)
        raise
    return fd


# ------------------------------------------------------------------- the heavy job: unfit heads


class _Unchanged(Exception):
    """Leave the ticket file as it is."""


def _edit_ticket(name: str, edit: Callable[[dict], bool]) -> bool:
    """Apply `edit` to a ticket that still exists; True when it changed and was written.

    `edit` returns False to leave the file alone. A ticket that is gone is never made again.
    """

    def mutate(data: dict) -> None:
        if "pid" not in data or not edit(data):
            raise _Unchanged

    try:
        update_state(f"queue/{name}", mutate)
    except (_Unchanged, NewerSchema, StateError, OSError):
        return False
    return True


def _mark_unfit(data: dict) -> bool:
    if _parse_utc(data.get("unfit_since")) is not None:
        return False
    data["unfit_since"] = _utc()
    return True


def _count_fit(name: str, reason: str | None) -> None:
    """A waiter's own count: 0 while unfit, then one per fitting poll up to FIT_POLLS."""

    def edit(data: dict) -> bool:
        polls = data.get("fit_polls")
        if reason is not None:
            marked = _mark_unfit(data)
            data["fit_polls"] = 0
            return marked or polls != 0
        if not _is_count(polls) or polls >= FIT_POLLS:
            return False
        data["fit_polls"] = polls + 1
        if data["fit_polls"] >= FIT_POLLS:
            data.pop("unfit_since", None)
        return True

    _edit_ticket(name, edit)


def _send_unfit_fyi(ticket: Ticket, reason: str, minutes: int, config: Mapping) -> None:
    """The one FYI row about a head unfit for UNFIT_FYI_MIN, routed as the park FYI (R199)."""
    job, rig_name = _one_line(ticket.job), ticket.rig
    what = f"{job} cannot start on this host"
    root = None if rig_name is None else config["projects"].get(rig_name)
    if root is None:
        why = "no rig" if rig_name is None else "the rig has no project in host.yml"
        host_log("fyi", rig_name or "-", f"not sent: {what} ({why}): {reason}")
        return
    try:
        value, tags = question_routing(rig_name, root, "update.destination")
        destination = routed_address(value, "update")
    except Refused as error:
        host_log("fyi", rig_name, f"not sent: {what}: {error}")
        return
    body = "\n".join(
        [
            f"The heavy job {job} of rig {rig_name} has been unfit to start for {minutes} minutes:",
            f"{reason}.",
            "It keeps its place in the queue and holds no reservation, so later jobs may run.",
        ]
    )
    point = str(state_dir() / "queue" / ticket.name)
    tags = _routing_tags(tags, "update", rig_name)
    why = _create_row(destination, f"HACF host: {what}", tags, body, point, "update")
    host_log("fyi", rig_name, f"not sent: {why}" if why else f"sent to {destination}")


def _watch_head(ticket: Ticket, reason: str, config: Mapping) -> None:
    """Date an unfit head's unfitness and, after UNFIT_FYI_MIN, send its FYI row once."""
    _edit_ticket(ticket.name, _mark_unfit)
    found: list[int] = []

    def claim(data: dict) -> bool:
        since = _parse_utc(data.get("unfit_since"))
        if since is None or "unfit_fyi_at" in data:
            return False
        minutes = int((utcnow() - since).total_seconds() // 60)
        if minutes < UNFIT_FYI_MIN:
            return False
        found.append(minutes)
        data["unfit_fyi_at"] = _utc()  # written before the row is sent: once only
        return True

    if _edit_ticket(ticket.name, claim):
        _send_unfit_fyi(ticket, reason, found[0], config)


def _watch_heads(mine: str, host: _HostFit, config: Mapping, drained: bool) -> str | None:
    """Look after the unfit tickets at the front of each order; the line for `mine` if it is one.

    There is one order with one lane, and one per lane with two.
    """
    line = None
    order = [
        t
        for t in waiting_tickets(host.root, host.lock)
        if not (drained and (t.blocked == "drain" or t.rig is None))
    ]
    two = config["heavy_lanes"] == 2
    for front in [_lane_order(order, c) for c in LANE_CLASSES] if two else [order]:
        for ticket in front:
            reason = host.unfit(ticket)
            if reason is None:
                if ticket.fit_polls is None:  # a client that counts nothing: its clock starts over
                    _edit_ticket(ticket.name, lambda d: d.pop("unfit_since", None) is not None)
                break
            _watch_head(ticket, reason, config)
            if ticket.name == mine:
                line = _unfit_line(ticket.job, reason)
    return line


class _Waiter:
    """This process's ticket from enqueue to release."""

    def __init__(self, job: str, rig_name: str | None, ram_mb: int, gpu: bool) -> None:
        """A ticket not yet written; it is dated now."""
        now = datetime.now(timezone.utc)
        self.job, self.rig, self.ram_mb, self.gpu = job, rig_name, ram_mb, gpu
        self.token = secrets.token_hex(16)
        self.enqueued_at = now.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        self.name = f"{now:%Y%m%dT%H%M%S%fZ}-{os.getpid()}-{secrets.token_hex(4)}.json"
        self.root = state_dir().absolute()
        self.path = self.root / "queue" / self.name
        self.unfit_line: str | None = None  # set while this ticket is an unfit head
        self.note: str | None = None  # for the acquire line: why a job fell back to this host

    def publish(self, blocked: dict | None, config: Mapping) -> None:
        """Write the ticket, or its changed `blocked` verdict; keys added by others are kept.

        The verdict has changed when its kind, its rule or that rule's until-time has.

        Raises:
            NewerSchema: The host state is newer, whether or not there is anything to write.
        """
        _refuse_newer(self.root)
        try:
            current = read_state(self.path)
        except StateError:
            current = None
        if current is not None and "blocked" in current:
            before = current["blocked"] if isinstance(current["blocked"], dict) else {}
            after = blocked or {}
            keys = ("kind", "rule", "until")
            if [before.get(k) for k in keys] == [after.get(k) for k in keys]:
                return

        def mutate(data: dict) -> None:
            defaults = {
                "job": self.job,
                "rig": self.rig,
                "pid": os.getpid(),
                "token": self.token,
                "needs": {"ram_mb": self.ram_mb, "gpu": self.gpu},
                "lane": "gpu" if self.gpu else "cpu",
                "tier": tier_of(self.rig, config["priority"]),
                "enqueued_at": self.enqueued_at,
            }
            for key, value in defaults.items():
                data.setdefault(key, value)
            data["blocked"] = blocked

        update_state(f"queue/{self.name}", mutate)

    def remove(self) -> None:
        """Delete the ticket; under a newer schema it stays and its dead pid retires it."""
        if not self.path.exists():
            return
        with contextlib.suppress(NewerSchema, OSError), state_lock(self.root):
            self.path.unlink(missing_ok=True)


# ------------------------------------------------------------------------ the heavy job: lease


class HostBusy(Exception):
    """The bounded wait ran out; `reason` is the last thing that kept the job waiting."""

    def __init__(self, reason: str) -> None:
        """Keep the reason for the `host busy` line."""
        super().__init__(reason)
        self.reason = reason


# Leases this process holds, so a stop signal that lands before the caller has one still frees it.
_LEASES: set[Lease] = set()


class Lease:
    """A held lock (or a re-entrant pass-through when `fd` is None); a context manager."""

    def __init__(self, lock: Path, fd: int | None, token: str, job: str, waited: float) -> None:
        """A lease on `lock`; `fd` is the locked descriptor (None: re-entrant)."""
        self.lock, self.fd, self.token, self.job, self.waited = lock, fd, token, job, waited
        self.started = time.monotonic()
        self.rig: str | None = None
        self.ram_mb, self.gpu = 0, False
        self.ticket: _Waiter | None = None
        self.peak_mb: int | None = None  # of the command's group, when `run_job` sampled it
        self.lane: str | None = None  # one of LANES with two lanes
        self.lane_fd: int | None = None
        # (the other tickets in lane order, need, available)
        self.concurrent: tuple[Sequence[str], int, int] | None = None
        self.exit_code: int | None = None  # what `run_job` returns, for a lane's release line
        self.note: str | None = None  # ends its log lines
        self.remote = False  # a runner slot: the note is on the release line too

    @property
    def reentrant(self) -> bool:
        """True when an ancestor holds the lock and this lease only passes its token on."""
        return self.fd is None

    @property
    def fds(self) -> tuple[int, ...]:
        """The held lock descriptors: the legacy lock's and, with two lanes, the lane lock's."""
        return tuple(fd for fd in (self.fd, self.lane_fd) if fd is not None)

    def env(self) -> dict[str, str]:
        """What a child needs to run inside this lease."""
        return {TOKEN_VAR: self.token}

    def release(self) -> None:
        """Remove our record and ticket, log the release and unlock (no-op if re-entrant/done)."""
        if self.fd is None:
            return
        _LEASES.discard(self)
        try:
            record = read_record(self.lock, self.lane)
            if record and record.get("token") == self.token:
                record_path(self.lock, self.lane).unlink(missing_ok=True)
            if self.ticket is not None:
                self.ticket.remove()
            _log(self, "release", time.monotonic() - self.started)
        finally:
            for fd in self.fds:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            self.fd = self.lane_fd = None

    def __enter__(self) -> Lease:
        """The lease itself."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Release on leaving the block."""
        self.release()


def _take(
    waiter: _Waiter,
    lock: Path,
    mem: Callable[[], int | None],
    waited: Callable[[], float],
    lock_word: str,
) -> tuple[Lease | None, str]:
    """One admission check (R187, R189, R190, R194): (the lease, "") or (None, why not yet).

    With `heavy_lanes: 2` the take itself is `_take_lane`; with 1 (or absent) it is the legacy
    lock alone.
    """
    config, _ = load_config()
    root = waiter.root
    drain = idle_point(root)
    available = mem()  # (b) memory first, without the lock
    needed = _needed_mb(waiter.ram_mb, config)
    kind = None
    if config["heavy_lanes"] == 2:
        kind = "gpu" if waiter.gpu else "cpu"
    # Read outside the mutex only to publish `blocked`: `_take_lane` judges again under it.
    others: list[tuple[str, int]] = []
    refusal = None  # of the holders' kits
    if kind is not None:
        target = _target_lane(lock, kind, config)
        others = _co_holders(lock, target, config, waiter)
        refusal = _kit_refusal(lock, target)
    _refuse_newer(root)  # nothing is written under a newer HACF's state
    _measure(lock, config)  # before the verdict: the swap guard reads this sample
    _raise_alarms(lock)
    blocked = None
    busy: object = _UNREAD
    if drain is not None and not _in_flight(waiter.rig, config):
        blocked = {"kind": "drain", "reason": f"idle point: {_one_line(drain['purpose'])}"}
    elif refusal:  # not "ram" or "swap": a head that waits for a kit freezes nothing
        blocked = {"kind": "kit", "reason": refusal}
    elif others and (joined := _co_refusal(lock, target, waiter, available, config, others)):
        blocked = joined  # a lone job is never held by these
    elif not others and available is not None and available < needed:
        blocked = {"kind": "ram", "reason": f"MemAvailable {available} MB < {needed} MB"}
    elif waiter.gpu and (busy := _gpu_busy(config, root, lock)):
        blocked = {"kind": "gpu", "reason": busy}
    waiter.publish(blocked, config)
    host = _HostFit(config, available, root, lock, gpu_busy=busy)
    if blocked is None or blocked["kind"] != "drain":
        _count_fit(waiter.name, host.unfit(waiter))
    waiter.unfit_line = _watch_heads(waiter.name, host, config, drain is not None)
    if blocked is not None:
        return None, blocked["reason"]
    tickets = waiting_tickets(root, lock)
    ahead = _behind(waiter.name, tickets, available, config, drain is not None, host, kind)
    if ahead is not None:
        return None, f"queued behind {ahead.label}"
    if kind is not None:
        return _take_lane(waiter, lock, kind, config, mem, waited, lock_word)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # (e)
        except BlockingIOError:
            line = holder_line(lock)
            return None, f"{lock_word}{line}" if line.startswith("held by") else line
        available = mem()  # memory again, holding the lock
        if available is not None and available < needed:
            fcntl.flock(fd, fcntl.LOCK_UN)
            short = f"MemAvailable {available} MB < {needed} MB"
            return None, f"{short} right after acquiring; released"
        lease = Lease(lock, fd, waiter.token, waiter.job, waited())
        fd = -1  # the lease owns it now
        return _hold(lease, waiter), ""
    finally:
        if fd >= 0:
            os.close(fd)  # closing the descriptor releases the lock


def _hold(lease: Lease, waiter: _Waiter) -> Lease:
    """Write the holder record of a lease that has its locks, and log the acquire."""
    lease.rig, lease.ram_mb, lease.gpu = waiter.rig, waiter.ram_mb, waiter.gpu
    lease.ticket, lease.note = waiter, waiter.note
    record = {
        "schema": JOB_SCHEMA,
        "pid": os.getpid(),
        "token": waiter.token,
        "job": waiter.job,
        "cwd": os.getcwd(),
        "started_at": _utc(),
        "needs": {"ram_mb": waiter.ram_mb, "gpu": waiter.gpu},
        "ticket": waiter.name,
        "proto": ONE_LANE_PROTO if lease.lane is None else RECORD_PROTO,
    }
    if waiter.rig is not None:
        record["rig"] = waiter.rig
    if lease.lane is not None:
        record["lane"] = lease.lane
    _LEASES.add(lease)
    try:
        # The line first: a reader that sees the record finds the `kit=` line of its pid already,
        # so it is never taken for an older kit in between (P279).
        _log(lease, "acquire", lease.waited)
        _write_record(lease.lock, record)
    except BaseException:
        lease.release()
        raise
    return lease


def _take_lane(
    waiter: _Waiter,
    lock: Path,
    kind: str,
    config: Mapping,
    mem: Callable[[], int | None],
    waited: Callable[[], float],
    lock_word: str,
) -> tuple[Lease | None, str]:
    """Take a lane of class `kind` under the admission mutex, never waited for (R275, R276).

    Under the mutex no other admitter can evaluate between reading the other lanes and writing this
    lane's record, so two jobs never both pass the lone rule.
    """
    admit = _try_lock(admit_lock_path(lock), fcntl.LOCK_EX)
    if admit is None:
        return None, "admitting, retry"
    held: list[int] = []
    try:
        lane = _target_lane(lock, kind, config)
        others = _co_holders(lock, lane, config, waiter)  # (1) the other lanes' records and locks
        available = mem()  # (2) MemAvailable
        short = None  # (3) the rule: R189 alone, the headroom beside other jobs
        if refusal := _kit_refusal(lock, lane):
            short = refusal
        elif others:
            joined = _co_refusal(lock, lane, waiter, available, config, others)
            short = joined["reason"] if joined else None
        elif available is not None and available < _needed_mb(waiter.ram_mb, config):
            short = f"MemAvailable {available} MB < {_needed_mb(waiter.ram_mb, config)} MB"
        if short:
            return None, short
        wanted = ((lane_lock_path(lock, lane), fcntl.LOCK_EX, lane), (lock, fcntl.LOCK_SH, None))
        for path, mode, record_of in wanted:  # (4) the lane lock, then the legacy lock shared
            fd = _try_lock(path, mode)
            if fd is None:
                line = holder_line(lock, record_of)
                return None, f"{lock_word}{line}" if line.startswith("held by") else line
            held.append(fd)
        lease = Lease(lock, held[1], waiter.token, waiter.job, waited())
        lease.lane, lease.lane_fd = lane, held[0]
        if others:
            ram = waiter.ram_mb or config["undeclared_ram_mb"]
            tickets = [ticket for ticket, _ in others]
            lease.concurrent = (tickets, ram + sum(mb for _, mb in others), available)
        held = []  # the lease owns them now
        return _hold(lease, waiter), ""  # (5) this lane's record
    finally:
        for fd in held:
            os.close(fd)
        os.close(admit)  # (6) release the mutex


def acquire(
    job: str,
    wait_s: float | None = None,
    *,
    rig_name: str | None = None,
    ram_mb: int = 0,
    gpu: bool = False,
    mem: Callable[[], int | None] | None = None,
    out=None,
    prog: str = "hacf-host",
    lock_word: str = "lock ",
    waiter: _Waiter | None = None,
    note: str | None = None,
) -> Lease:
    """Take the heavy-job lock for `job` through the ticket queue.

    A valid inherited token returns a re-entrant Lease at once, with no ticket. Messages go to
    `out` (stderr). `mem` replaces the MemAvailable reader, `prog` names the caller and
    `lock_word` starts the reason that names the holder. `waiter` is a ticket the caller already
    has in `queue/`; `note` ends the acquire line.

    Raises:
        HostBusy: The bounded wait ran out.
        NewerSchema: The host state is newer; nothing was written and the lock was not taken.
    """
    out = sys.stderr if out is None else out
    mem = mem_available_mb if mem is None else mem
    lock = heavy_lock_path()
    if os.environ.get(TOKEN_VAR):
        if token_valid():
            return Lease(lock, None, os.environ[TOKEN_VAR], job, 0.0)
        if LOCK_PATH_VAR not in os.environ:  # under the override an inherited token is dropped
            print(f"{prog}: ignoring an invalid {TOKEN_VAR}; acquiring", file=out, flush=True)
    wait_s = _env_number("HACF_HEAVY_WAIT_S", DEFAULT_WAIT_S) if wait_s is None else wait_s
    poll = max(0.01, _env_number("HACF_HEAVY_POLL_S", DEFAULT_POLL_S))
    waiter = _Waiter(job, rig_name, ram_mb, gpu) if waiter is None else waiter
    waiter.note = note or waiter.note
    lock.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    last_report: float | None = None
    said_unfit = False
    lease = None
    try:
        while True:
            lease, reason = _take(waiter, lock, mem, lambda: time.monotonic() - start, lock_word)
            if lease is not None:
                return lease
            now = time.monotonic()
            due = last_report is None or now - last_report >= REPORT_EVERY_S
            if waiter.unfit_line and (due or not said_unfit):
                print(f"{prog}: {waiter.unfit_line}", file=out, flush=True)
            said_unfit = waiter.unfit_line is not None
            if now - start >= wait_s:
                raise HostBusy(reason)
            if due:
                print(f"{prog}: {job} waiting: {reason}", file=out, flush=True)
                last_report = now
            time.sleep(min(poll, max(0.0, wait_s - (now - start))))
    finally:
        if lease is None:
            waiter.remove()


# -------------------------------------------------------------------------- the heavy job: run


def _killpg(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _job_groups(child: int) -> set[int]:
    """The process groups of a job's tree now: the child's and that of each descendant.

    The child leads its own group. Our own group and ids that `killpg` reads as "mine" or init's
    are never returned. A process that already left the tree by a double fork is not found.
    """
    groups = {child}
    with contextlib.suppress(OSError):
        table = _proc_table()
        groups.update(table[pid][1] for pid in _tree_below(table, child))
    return {group for group in groups if group > 1 and group != os.getpgrp()}


class _Stopped(BaseException):
    """A stop signal arrived while `job run` had no command to forward it to."""


def run_job(argv: list[str], take: Callable[[], Lease]) -> int:
    """Run argv holding the lock `take` returns; its exit code, or 75 when the wait runs out.

    SIGTERM, SIGINT and SIGHUP are handled from before `take` is called. Until the command has
    started, one ends the run: no command, the lease released, exit 128 + signal. After that the
    first one is forwarded to every process group of the command's tree, read just before it, then
    SIGKILL after the grace.

    With a valid re-entrancy token argv replaces this process, and no ticket is written.
    """
    if token_valid():  # an ancestor holds it: run in place
        os.execvp(argv[0], argv)
    received: list[int] = []
    child: subprocess.Popen | None = None
    deferred = False  # True: the handler only records, as the code looks at `received` itself
    forwarded = False
    groups: set[int] = set()  # the command's tree's groups, read before the first signal

    def forward() -> None:
        nonlocal forwarded
        if child is not None and received and not forwarded:
            forwarded = True
            # Before signalling: once a parent dies its descendants leave the tree.
            groups.update(_job_groups(child.pid))
            for group in groups:
                _killpg(group, signal.SIGTERM)

    def on_signal(signum: int, _frame: object) -> None:
        if received:
            return
        received.append(signum)
        if child is None and not deferred:
            raise _Stopped
        forward()

    previous = {sig: signal.getsignal(sig) for sig in STOP_SIGNALS}
    # A handled signal reaches the command at its default; one ignored here stays ignored there.
    ignored = [sig for sig, handler in previous.items() if handler == signal.SIG_IGN]

    def ignore() -> None:
        for sig in ignored:
            signal.signal(sig, signal.SIG_IGN)

    held = set(_LEASES)
    lease: Lease | None = None
    try:
        for sig in STOP_SIGNALS:
            signal.signal(sig, on_signal)
        try:
            lease = take()
        except HostBusy as exc:
            print(f"host busy: {exc.reason}; retry later (exit {EXIT_BUSY})", file=sys.stderr)
            return EXIT_BUSY
        env = {**os.environ, **lease.env()}
        env.pop(HOLDER_PID_VAR, None)
        # An older kit nested under a GPU-lane job reads no token for it and would queue for an
        # hour behind its own parent: it inherits a short wait, unless the caller's is shorter.
        wait_s = _env_number("HACF_HEAVY_WAIT_S", DEFAULT_WAIT_S)
        if lease.lane in ("gpu", "cpu2") and not wait_s < GPU_CHILD_WAIT_S:
            env["HACF_HEAVY_WAIT_S"] = str(GPU_CHILD_WAIT_S)
        deferred = True  # a signal during Popen must not lose the child it is starting
        if received:
            raise _Stopped
        # The child holds the locked fds too (pass_fds), so a killed parent never frees a lock
        # while the job runs; the admission mutex is never among them. It gets its own process
        # group, apart from ours, so a signal can stop its whole tree.
        child = subprocess.Popen(
            argv,
            env=env,
            pass_fds=lease.fds,
            start_new_session=True,
            preexec_fn=ignore if ignored else None,
        )
        forward()
        # The child leads its own session and group (start_new_session), so its pid is the pgid.
        with contextlib.suppress(OSError):
            _update_record(lease, pgid=child.pid)
        sampled = looked = swapped = -math.inf
        deadline: float | None = None
        while True:
            try:
                code = child.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() - sampled >= PEAK_SAMPLE_S:
                    sampled = time.monotonic()
                    _sample_peak(lease, child.pid)
                looked = _alarm_tick(lease, looked, time.monotonic())
                swapped = _swap_tick(lease, swapped, time.monotonic())
                if received:
                    deadline = deadline or time.monotonic() + KILL_GRACE_S
                    if time.monotonic() >= deadline:
                        for group in groups:
                            _killpg(group, signal.SIGKILL)
        if received:  # the rest of the tree: the grace period, then SIGKILL
            deadline = deadline or time.monotonic() + KILL_GRACE_S
            alive = {group for group in groups if _group_alive(group)}
            while alive and time.monotonic() < deadline:
                time.sleep(0.1)
                # a group that emptied is dropped for good: its id may be reused
                alive = {group for group in alive if _group_alive(group)}
            for group in alive:
                _killpg(group, signal.SIGKILL)
        lease.exit_code = 128 - code if code < 0 else code
        return lease.exit_code
    except _Stopped:
        if lease is not None:
            lease.exit_code = 128 + received[0]
        return 128 + received[0]
    finally:
        deferred = True  # nothing may interrupt the release
        for lease_held in _LEASES - held:
            lease_held.release()
        for sig, handler in previous.items():
            if handler is not None:
                signal.signal(sig, handler)


# ------------------------------------------------------------------- the heavy job: on a runner
#
# `job run --runner` and `--runner-tier`. A remote job waits as a ticket in `queue-remote/`, which
# no reader of `queue/` opens, and holds one runner slot's lock beside the heavy lock: never the
# heavy lock or a lane's, and no host memory is counted for it. Whether it may fall back to this
# host is decided only before it is sent.

REMOTE_QUEUE = "queue-remote"
REMOTE_TICKET_KEYS = ("remote", "runner", "runner_tier", "payload", "candidates", "blocked")
MACOS_MARK_TABLE = "tool.hacf.runners.macos_verdict"


class _Placed(NamedTuple):
    """Where placement ended: an exit code, or a run on this host."""

    code: int | None = None  # the exit code of `job run`; None: run here
    waiter: _Waiter | None = None  # the ticket now in `queue/`
    note: str | None = None  # for the acquire line
    wait_s: float | None = None  # what is left of the bounded wait


class _Slot(NamedTuple):
    """A held runner slot."""

    runner: str
    number: int
    fd: int


def local_os() -> str:
    """`macos` or `linux`: this host's."""
    return "macos" if sys.platform == "darwin" else "linux"


def _macos_mark(root: Path, tree: str, env: dict[str, str], job: str) -> bool:
    """Whether the tree's pyproject.toml marks `job` as a verdict job macOS may run.

    Whatever cannot be read or is out of shape marks nothing.
    """
    try:
        blob = _git_out(root, "cat-file", "blob", f"{tree}:pyproject.toml", env=env)
        table = _toml_table(blob.decode("utf-8"), MACOS_MARK_TABLE, ints=True)
        if table is None:
            return False
        jobs, skips = table.get("jobs"), table.get("max_linux_only_skips")
        evidence = table.get("evidence")
        if not (isinstance(jobs, list) and all(isinstance(p, str) for p in jobs)):
            return False
        if not (_is_count(skips) and isinstance(evidence, str) and evidence.strip()):
            return False
        return any([re.compile(pattern).search(job) for pattern in jobs])
    except (Refused, ValueError, re.error, RecursionError, OverflowError):
        return False


def _candidates(
    config: Mapping, wanted: Mapping, root: Path, rig_name: str | None, job: str, no_mac: bool
) -> list[str]:
    """The runners this job may be placed on now, in config order.

    None once the config no longer allows the job; never a macOS one when `no_mac`.
    """
    if remote_refusal(
        config=config, **wanted, gpu=False, rig=rig_name, job=job, work_tree_root=root
    ):
        return []
    runners = config["remote"]["runners"]
    if wanted["runner"] is not None:
        names = [wanted["runner"]]
    else:
        names = [n for n, spec in runners.items() if wanted["runner_tier"] in spec["tiers"]]
    return [n for n in names if not (no_mac and runners[n]["os"] == "macos")]


def _remote_tickets(root: Path) -> list[tuple[datetime, str, dict]]:
    """The live tickets of `queue-remote/`, oldest first; a dead process's file is dropped.

    The caller holds the state lock.
    """
    found = []
    for path in (root / REMOTE_QUEUE).glob("*.json"):
        try:
            data = read_state(path)
        except StateError:
            continue
        if data is None or schema_major(data) != STATE_MAJOR or not _usable_pid(data.get("pid")):
            continue
        if not pid_alive(data["pid"]):
            path.unlink(missing_ok=True)
            continue
        enqueued = _parse_utc(data.get("enqueued_at"))
        if enqueued is not None:
            found.append((enqueued, path.name, data))
    return sorted(found, key=lambda t: t[:2])


def _slot_path(lock: Path, runner: str, number: int, kind: str) -> Path:
    """`heavy-job.runner.<name>.<n>.lock` or `.json`, beside the heavy lock."""
    return lock.parent / f"heavy-job.runner.{runner}.{number}.{kind}"


def _take_slot(
    lock: Path, waiter: _Waiter, name: str, slots: int, holder: Mapping, taken: list[_Slot]
) -> bool:
    """Take a free slot of `name` unless an older ticket may use that runner.

    The slot goes into `taken` as soon as it is locked, its record is written and the ticket
    leaves `queue-remote/`.
    """
    with state_lock(waiter.root):
        for _, other, data in _remote_tickets(waiter.root):
            if other == waiter.name:
                break
            wanted = data.get("candidates")
            if isinstance(wanted, list) and name in wanted:
                return False
        for number in range(1, slots + 1):
            fd = _try_lock(_slot_path(lock, name, number, "lock"), fcntl.LOCK_EX)
            if fd is None:
                continue
            taken.append(_Slot(name, number, fd))
            record = {
                **holder,
                "schema": JOB_SCHEMA,
                "token": waiter.token,
                "pid": os.getpid(),
                "runner": name,
                "slot": number,
                "started": _utc(),
                "remote": True,
            }
            text = json.dumps(record, sort_keys=True) + "\n"
            _write_atomic(_slot_path(lock, name, number, "json"), text)
            waiter.path.unlink(missing_ok=True)
            return True
    return False


def _free_slot(lock: Path, slot: _Slot) -> None:
    """Remove a held slot's record and unlock it."""
    try:
        _slot_path(lock, slot.runner, slot.number, "json").unlink(missing_ok=True)
    finally:
        os.close(slot.fd)  # closing the descriptor releases the lock


def _publish_remote(waiter: _Waiter, ticket: Mapping) -> None:
    """Write the remote ticket; keys added by others, and a changed enqueue time, are kept."""

    def mutate(data: dict) -> None:
        for key, value in ticket.items():
            if key in ("candidates", "blocked"):
                data[key] = value
            else:
                data.setdefault(key, value)

    update_state(f"{REMOTE_QUEUE}/{waiter.name}", mutate)


def _ticket_time(waiter: _Waiter) -> datetime:
    """The remote ticket's enqueue time, from its file where that can be read."""
    try:
        data = read_state(waiter.path) or {}
    except StateError:
        data = {}
    return _parse_utc(data.get("enqueued_at")) or _parse_utc(waiter.enqueued_at)


def _move_to_local(waiter: _Waiter, enqueued_at: str | None) -> None:
    """Make the remote ticket a local one: rewrite it and rename it into `queue/`.

    Args:
        waiter: The ticket's owner; its path moves too.
        enqueued_at: The new enqueue time; None keeps the first one.
    """
    target = waiter.root / "queue" / waiter.name
    with state_lock(waiter.root):
        try:
            data = read_state(waiter.path)
        except StateError:
            data = None
        if data is not None:
            for key in REMOTE_TICKET_KEYS:
                data.pop(key, None)
            if enqueued_at is not None:
                data["enqueued_at"] = enqueued_at
            _write_atomic(waiter.path, json.dumps(data, indent=2, sort_keys=True) + "\n")
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.replace(waiter.path, target)
    waiter.path = target
    waiter.enqueued_at = enqueued_at or waiter.enqueued_at


def _dispatch(
    lock: Path,
    waiter: _Waiter,
    slot: _Slot,
    runner: Mapping,
    payload: Payload,
    meta: dict,
    waited: float,
) -> int:
    """Send the job to the runner of the held slot; its code is `job run`'s."""
    lease = Lease(lock, None, waiter.token, waiter.job, waited)
    lease.rig, lease.ram_mb, lease.remote = waiter.rig, waiter.ram_mb, True
    short = [(value or "-")[:12] for value in
             (payload.sha, payload.tree, payload.extra_sha, payload.history_sha)]  # fmt: skip
    lease.note = (
        f"runner={slot.runner} slot={slot.number} os={runner['os']} sha={short[0]} "
        f"tree={short[1]} extra_sha={short[2]} history_sha={short[3]} "
        f"repo={'_'.join(payload.repo.split()) or '-'} scan={meta['scan']}"
    )
    _log(lease, "acquire", waited)
    began = time.monotonic()
    try:
        done = remote_exec(
            runner,
            {**meta, "max_job_s": runner["max_job_s"]},
            payload.path,
            runner_results_root(),
            deadline_s=runner["max_job_s"] + RUNNER_DEADLINE_SLACK_S,
        )
        lease.peak_mb = done.peak_mb
    finally:
        _free_slot(lock, slot)
        _log(lease, "release", time.monotonic() - began)
    if done.reason is not None:
        print(
            f"hacf-host.py job run: runner {slot.runner}: {done.reason} (exit {done.code})",
            file=sys.stderr,
        )
    return done.code


def _wait_for_slot(
    waiter: _Waiter,
    wanted: Mapping,
    root: Path,
    payload: Payload,
    meta: dict,
    no_mac: bool,
    wait_s: float | None,
) -> _Placed:
    """Queue the built payload until a runner takes it, it falls back, or the wait runs out.

    Args:
        waiter: The job's ticket, not yet written.
        wanted: `runner` and `runner_tier` as asked.
        root: The top of the work tree.
        payload: The scanned payload.
        meta: The request's meta, without `max_job_s`.
        no_mac: An unmarked verdict job: no macOS runner.
        wait_s: The bound of the whole wait; None for the default.
    """
    start = time.monotonic()
    total = _env_number("HACF_HEAVY_WAIT_S", DEFAULT_WAIT_S) if wait_s is None else wait_s
    poll = max(0.01, _env_number("HACF_HEAVY_POLL_S", DEFAULT_POLL_S))
    lock = heavy_lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    waiter.path = waiter.root / REMOTE_QUEUE / waiter.name
    named, tier = wanted["runner"], wanted["runner_tier"]
    may_fall_back = named is None and tier in ("any", local_os())
    holder = {"job": waiter.job, "rig": waiter.rig, "sha": payload.sha, "tree": payload.tree}
    ticket = {
        "job": waiter.job,
        "rig": waiter.rig,
        "pid": os.getpid(),
        "token": waiter.token,
        "needs": {"ram_mb": waiter.ram_mb, "gpu": False},
        "lane": "cpu",
        "enqueued_at": waiter.enqueued_at,
        "remote": True,
        "runner": named,
        "runner_tier": tier,
        "payload": {
            "repo": payload.repo,
            "sha": payload.sha,
            "tree": payload.tree,
            "extra_sha": payload.extra_sha,
            "scan": meta["scan"],
        },
    }
    published = last_report = None
    taken: list[_Slot] = []
    try:
        while True:
            config, _ = load_config()
            ticket["tier"] = tier_of(waiter.rig, config["priority"])
            names = _candidates(config, wanted, root, waiter.rig, waiter.job, no_mac)
            runners = config["remote"]["runners"] if names else {}
            ticket["candidates"] = names
            if published is None:
                ticket["blocked"] = None
                _publish_remote(waiter, ticket)
                published = (names, None)
            states: dict[str, dict] = {}
            for name in names:
                entry = states[name] = probe(name, runners[name])
                if entry["reason"] == "interrupted":
                    return _Placed(code=_gave_up("interrupted"))
                if entry["state"] != "up" or entry.get("free_slots") == 0:
                    continue
                if _take_slot(lock, waiter, name, runners[name]["slots"], holder, taken):
                    waited = time.monotonic() - start
                    code = _dispatch(
                        lock, waiter, taken.pop(), runners[name], payload, meta, waited
                    )
                    return _Placed(code=code)
            up = any(s["state"] == "up" for s in states.values())
            if names:
                down = all(s["state"] == "down" for s in states.values())
                why = "busy" if up else "down" if down else "blocked"
            else:  # nothing it may use: only the macOS mark, or no runner configured for it
                marked_out = _candidates(config, wanted, root, waiter.rig, waiter.job, False)
                why = "blocked" if marked_out else "down"
            if named in states and states[named]["state"] == "down":
                if runners[named]["os"] != local_os():
                    return _Placed(code=_gave_up("runner down"))
            waited = time.monotonic() - start
            if may_fall_back:
                move = None
                if not up:
                    move = (why, None)
                else:
                    limit = config["remote"]["busy_fallback_min"]
                    queued = (utcnow() - _ticket_time(waiter)).total_seconds()
                    if limit and queued > limit * 60:
                        move = ("busy", utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
                if move is not None:
                    note = f"fallback=local reason={move[0]}"
                    left = max(0.0, total - waited)
                    if token_valid():  # inside a held lock the job runs in place: no ticket
                        return _Placed(note=note, wait_s=left)
                    _move_to_local(waiter, move[1])
                    return _Placed(waiter=waiter, note=note, wait_s=left)
            if waited >= total:
                return _Placed(code=_gave_up("runner busy" if up else "runner down"))
            if published != (names, why):
                ticket["blocked"] = {"kind": why, "reason": f"runners: {why}"}
                _publish_remote(waiter, ticket)
                published = (names, why)
            if last_report is None or time.monotonic() - last_report >= REPORT_EVERY_S:
                print(f"hacf-host: {waiter.job} waiting for a runner: {why}", file=sys.stderr,
                      flush=True)  # fmt: skip
                last_report = time.monotonic()
            time.sleep(min(poll, max(0.0, total - waited)))
    finally:
        for slot in taken:  # locked, but never dispatched
            _free_slot(lock, slot)
        if waiter.path.parent.name == REMOTE_QUEUE:
            waiter.remove()


def _gave_up(reason: str) -> int:
    """Say why a remote job ends with no verdict; 75."""
    print(f"hacf-host.py job run: {reason}; retry later (exit {EXIT_BUSY})", file=sys.stderr)
    return EXIT_BUSY


def _place(args: argparse.Namespace, rig_name: str | None) -> _Placed:
    """Refuse, ship or keep here the job of `job run --runner` or `--runner-tier`.

    Raises:
        Refused: The job, or what it would ship, may not leave this host.
        NewerSchema: The host state is newer.
    """
    refusal = dev_copy_refusal(None, runner_results_root())
    if refusal:
        print(refusal, file=sys.stderr)
        return _Placed(code=EXIT_USAGE)
    config, problems = load_config()
    wanted = {"runner": args.runner, "runner_tier": args.runner_tier}
    root = source_root(os.getcwd())
    if root is not None and os.environ.get(DEV_COPY_VAR) == "1":
        results, tree = os.path.realpath(runner_results_root()), os.path.realpath(root)
        if results == tree or results.startswith(tree + os.sep):
            line = "dev copy: refusing the results root inside the work tree"
            print(f"{line} ({runner_results_root()})", file=sys.stderr)
            return _Placed(code=EXIT_USAGE)
    # `check_config` keeps what it can of a faulty `remote:`; never place on what is left
    prefixes = ("host.yml: remote:", "host.yml: remote.", "host.yml: (top level):")
    faults = [line for line in problems if line.startswith(prefixes)]
    if faults:
        reason = f"host.yml has a problem in remote: {_one_line(faults[0])}"
        if len(faults) > 1:
            reason += f" (+{len(faults) - 1} more; run hacf-host.py config check)"
        raise Refused(reason)
    refusal = remote_refusal(
        config=config, **wanted, gpu=args.gpu, rig=rig_name, job=args.job, work_tree_root=root
    )
    if refusal:
        raise Refused(refusal)
    _refuse_newer(state_dir())
    remote = config["remote"]
    verdict = any(re.search(pattern, args.job) for pattern in remote["verdict_jobs"])
    mac_only = args.runner_tier == "macos" or (
        args.runner is not None and remote["runners"][args.runner]["os"] == "macos"
    )
    unmarked = f"job {args.job} is a verdict job with no macOS mark in pyproject.toml"
    cwd_rel = _git_line(Path.cwd(), "rev-parse", "--show-prefix").rstrip("/")
    with tempfile.TemporaryDirectory(prefix="hacf-remote-") as private:
        tmp = Path(private).resolve()
        if verdict and mac_only:  # asked before the dirty tree: the mark of what the index holds
            (tmp / "mark").mkdir()
            try:
                tree, _ = payload_tree(root, tmp / "mark", dirty_ok=True)
                marked = _macos_mark(root, tree, _payload_env(tmp / "mark"), args.job)
            except (Refused, OSError):
                marked = False
            if not marked:
                raise Refused(unmarked)
        payload = build_payload(root, tmp)
        marked = verdict and _macos_mark(root, payload.tree, _payload_env(tmp), args.job)
        if verdict and mac_only and not marked:  # the tree that ships decides
            raise Refused(unmarked)
        report = scan_payload(payload, root)
        if report["result"] == "hit":
            raise Refused(f"pre-ship scan hit: {', '.join(report['labels'])}")
        if report["result"] != "clean":
            return _Placed(note="fallback=local reason=scan-unknown", wait_s=args.wait_s)
        meta = {
            "op": "run",
            "job": args.job,
            "rig": rig_name,
            "argv": args.command,
            "cwd_rel": cwd_rel,
            "scan": "clean" if report["profile"] == "hacf" else "base",
            "client_version": HACF_HOST_VERSION,
            "history_sha": payload.history_sha,
        }
        waiter = _Waiter(args.job, rig_name, args.ram_mb, False)
        return _wait_for_slot(
            waiter, wanted, root, payload, meta, verdict and not marked, args.wait_s
        )


def run_remote(args: argparse.Namespace) -> int:
    """`job run --runner` or `--runner-tier`: on a runner, else here as a local job.

    While it waits or builds, SIGTERM, SIGINT and SIGHUP end it with 128 + signal, leaving no
    ticket, slot or payload. During an ssh exchange, a probe or the run, each closes ssh's stdin
    and the job ends 75.
    """
    rig_name = job_rig(args, os.environ, checkout_root(Path(__file__)))
    received: list[int] = []

    def on_signal(signum: int, _frame: object) -> None:
        if received:
            return
        received.append(signum)
        raise _Stopped

    def hang_up(signum: int, frame: object) -> None:
        term = signal.getsignal(signal.SIGTERM)
        if term in (on_signal, signal.SIG_IGN, None):  # no exchange has its own handler
            on_signal(signum, frame)
        else:
            os.kill(os.getpid(), signal.SIGTERM)  # the transport's handler closes ssh's stdin

    previous = {sig: signal.getsignal(sig) for sig in STOP_SIGNALS}
    try:
        for sig, handler in previous.items():
            if handler not in (signal.SIG_IGN, None):
                signal.signal(sig, hang_up if sig == signal.SIGHUP else on_signal)
        placed = _place(args, rig_name)
    except _Stopped:
        return 128 + received[0]
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                signal.signal(sig, handler)
    if placed.code is not None:
        return placed.code

    def take() -> Lease:
        return acquire(
            args.job,
            placed.wait_s,
            rig_name=rig_name,
            ram_mb=args.ram_mb,
            waiter=placed.waiter,
            note=placed.note,
        )

    try:
        return run_job(args.command, take)
    finally:
        if placed.waiter is not None:
            placed.waiter.remove()


# ----------------------------------------------------------------------- the heavy job: status


def _queue_entries(tickets: Sequence[Ticket]) -> list[dict]:
    """The waiting tickets as status prints them: no token."""
    now = datetime.now(timezone.utc)
    return [
        {
            "ticket": t.name,
            "job": t.job,
            "rig": t.rig,
            "pid": t.pid,
            "tier": t.tier,
            "needs": {"ram_mb": t.ram_mb, "gpu": t.gpu},
            "enqueued_at": t.enqueued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "waiting_s": max(0, int((now - t.enqueued).total_seconds())),
            "blocked": t.blocked,
            "blocked_rule": t.rule,
            "blocked_until": t.until,
            "lane": t.lane,
            "v1": t.lane is None,
        }
        for t in tickets
    ]


def queue_entries() -> list[dict]:
    """The jobs waiting for the lock, in admission order."""
    return _queue_entries(waiting_tickets(state_dir(), heavy_lock_path()))


class _Heavy(NamedTuple):
    """One reading of the heavy job; `reserved` is the head and since when it holds the host.

    With two lanes `reservations` has one entry per lane, `reserved` is the earlier of them,
    `blocked_heads` has each lane's line and `frozen` is the head that holds both lanes.
    """

    holder: dict | None
    locked: bool | None
    tickets: list[Ticket]
    blocked_head: str | None
    reserved: tuple[Ticket, str] | None
    foreign: list[str]
    mem_mb: int | None
    drain: dict | None
    blocked_heads: list[str]
    reservations: dict[str, tuple[Ticket, str] | None] | None
    frozen: Ticket | None


def _head_view(
    order: Sequence[Ticket],
    config: Mapping,
    host: _HostFit,
    below: frozenset[int],
) -> tuple[str | None, tuple[Ticket, str] | None]:
    """One order's (blocked head line, reservation), as `_reservation` decides it."""
    blocked = reserved = None
    for ticket in order:
        reason = host.unfit(ticket)
        if reason is not None:
            if ticket is order[0]:
                blocked = _unfit_line(ticket.job, reason)
            continue
        if _recovering(ticket) or _below(ticket, below):
            continue
        since = _reserved_since(ticket, config)
        if since is not None:
            reserved = (ticket, since.strftime("%Y-%m-%dT%H:%M:%SZ"))
        break
    if blocked is None and reserved is None and order and not _fits(order[0], host.mem, config):
        blocked = f"blocked head: {_one_line(order[0].job)} needs {order[0].ram_mb} MB"
    return blocked, reserved


def _heavy_view(config: Mapping, prune: bool) -> _Heavy:
    """The holder, the queue, the head's block or reservation, foreign processes and memory."""
    root, lock = state_dir(), heavy_lock_path()
    holders = _holders(lock)  # a GPU lane's holder is never read as an idle host
    holder = None
    if holders:
        record = holders[0]
        holder = {
            "job": record.get("job"),
            "rig": record.get("rig"),
            "pid": record.get("pid"),
            "needs": record.get("needs"),
            "since": record.get("started_at"),
        }
        if "lane" in record:
            holder["lane"] = record["lane"]
    tickets = waiting_tickets(root, lock, prune)
    drain = idle_point(root)
    order = tickets
    if drain is not None:
        order = [t for t in tickets if t.blocked != "drain" and t.rig is not None]
    available = mem_available_mb()
    host = _HostFit(config, available, root, lock, prune)
    two = config["heavy_lanes"] == 2
    below = frozenset(r["pid"] for r in holders) if two else frozenset()
    orders = [_lane_order(order, c) for c in LANE_CLASSES] if two else [order]
    heads = [_head_view(queue, config, host, below) for queue in orders]
    lines = list(dict.fromkeys(line for line, _ in heads if line))  # a v1 head is in both
    found = [head for _, head in heads if head]
    reserved = min(found, key=lambda head: head[0].order) if found else None
    found_heads = (head for _, head in heads)
    reservations = dict(zip(LANE_CLASSES, found_heads, strict=True)) if two else None
    frozen = _frozen_by("", order, config, host, below) if two else None
    foreign = foreign_heavy(config["foreign_heavy_patterns"], root, lock, prune)
    foreign = ["unknown: ps failed"] if foreign is None else foreign
    return _Heavy(
        holder, _probe_locked(lock), tickets, "; ".join(lines) or None, reserved, foreign,
        available, drain, lines, reservations, frozen,
    )  # fmt: skip


def _reserved_line(reserved: tuple[Ticket, str] | None) -> str | None:
    return reserved and f"reserved for: {reserved[0].label} since {reserved[1]}"


def _order_keys(view: _Heavy) -> dict:
    """The two-lane status keys of the order: reservations, blocked heads and the freeze."""
    if view.reservations is None:
        return {}
    head = view.frozen
    held = None
    if head is not None:
        why = f"short of {head.blocked}" if head.lane else "an older kit's ticket heads both orders"
        if head.lane and head.rule == "R364":
            entry = {"blocked": head.blocked, "blocked_rule": head.rule}
            why = _blocked_text({**entry, "blocked_until": head.until})
        held = f"both lanes held for {head.label}: {why}"
    return {
        "reservations": {lane: _reserved_line(r) for lane, r in view.reservations.items()},
        "blocked_heads": view.blocked_heads,
        "lanes_held": held,
    }


def _lanes_source() -> str:
    """Where `heavy_lanes` comes from: "host.yml" when the file gives a valid value."""
    if yaml is None:
        return "default"
    try:
        data = yaml.safe_load(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError, yaml.YAMLError):
        return "default"
    if not isinstance(data, dict) or "heavy_lanes" not in data:
        return "default"
    problems = check_config(data)[1]
    bad = any(line.startswith("host.yml: heavy_lanes:") for line in problems)
    return "default" if bad else "host.yml"


def _lane_busy(path: Path) -> bool:
    """Whether a lane lock is held, probed shared (as `_busy` does); no file is made."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)  # closing releases the probe
    return False


def _lane_slot(lock: Path, lane: str, table: Mapping, peaks: Sequence[Mapping]) -> dict | None:
    """A lane's holder as status shows it (never its token), {"unknown": True} or None.

    The CPU lane's record is the legacy one: without a `lane` key it is an exclusive holder, which
    holds the whole host.
    """
    record = read_record(lock, lane)
    if not record or not pid_alive(record.get("pid")):
        return {"unknown": True} if _lane_busy(lane_lock_path(lock, lane)) else None
    slot = {
        "job": record.get("job"),
        "rig": record.get("rig"),
        "pid": record.get("pid"),
        "needs": record.get("needs"),
        "since": record.get("started_at"),
        "lane": record.get("lane"),
    }
    measured = _holder_measure(record, table, peaks)
    if measured is not None:
        slot["rss_mb"], slot["peak_mb"] = measured
    needs = record.get("needs")
    declared = needs.get("ram_mb") if isinstance(needs, dict) else None
    peak = slot.get("peak_mb", record.get("peak_mb"))
    slot["over_budget"] = record.get("over_budget") is True or (
        _is_count(declared) and _is_count(peak) and _over_budget(declared, peak)
    )
    return slot


def lane_view(config: Mapping, lock: Path, mem_mb: int | None) -> dict:
    """The lanes, the concurrent budget and the swap guard, as every status shows them.

    It writes nothing. `lanes` is there with two lanes, and while a cpu2 or GPU lane holder
    outlives a switch back to one (R275); the budget only with two. cpu2 is listed while it is
    switched on or held.
    """
    two = config["heavy_lanes"] == 2
    sample = _read_object(swap_path(lock))
    limit = _swap_limit(config)
    state = _guard_state(sample, limit, False)
    word = "off" if limit is None else "blocked" if state else "open"
    found: dict = {
        "heavy_lanes": config["heavy_lanes"],
        "heavy_lanes_source": _lanes_source(),
        "swap_guard": {"state": word, "swapin_max_kbps": config["swapin_max_kbps"], **state},
    }
    if isinstance(sample.get("kbps"), (int, float)):
        found["swapin_kbps"] = sample["kbps"]
        if isinstance(sample.get("window_s"), (int, float)):
            found["swapin_window_s"] = sample["window_s"]
    # By name: the cpu lane alone is a one-lane holder, which `holder` already names.
    extra = {lane for lane in ("cpu2", "gpu") if _live_record(lock, lane) is not None}
    if two or extra:
        table, peaks = _proc_table(), read_peaks(lock)
        # By name: cpu2 is the one lane a switch hides.
        listed = [n for n in LANES if n != "cpu2" or _cpu_lanes(config) == 2 or n in extra]
        found["lanes"] = {lane: _lane_slot(lock, lane, table, peaks) for lane in listed}
    if two:
        headroom = config["concurrent_headroom_mb"]
        committed = sum(
            _committed_mb(read_record(lock, lane), config)
            for lane, slot in found["lanes"].items()
            if slot is not None
        )
        found["concurrent_headroom_mb"] = headroom
        found["concurrent_budget_mb"] = None if mem_mb is None else mem_mb - committed - headroom
    return found


def lanes_line(view: Mapping) -> str:
    """Whether lanes are on."""
    if view["heavy_lanes"] != 2:
        return "lanes: 1 (two-lane scheduling off)"
    return f"lanes: 2 (heavy_lanes from {view['heavy_lanes_source']})"


def lane_holder_lines(view: Mapping) -> list[str]:
    """One holder (or `none`) per lane."""
    lines = []
    for lane, slot in view.get("lanes", {}).items():
        if slot is None:
            lines.append(f"lane {lane}: none")
            continue
        if slot.get("unknown"):
            lines.append(f"lane {lane}: unknown (the lane is held with no live holder record)")
            continue
        whole = "" if slot["lane"] else " (whole host: an exclusive holder)"
        lines.append(
            _one_line(
                f"lane {lane}: {slot['job']} ({slot['rig'] or 'no rig'}, pid {slot['pid']}, "
                f"{_needs_text(slot['needs'])}) since {slot['since']}{whole}"
            )
        )
        over = ", over-budget" if slot["over_budget"] else ""
        if "rss_mb" in slot:
            lines.append(f"  rss {slot['rss_mb']} MB, peak {slot['peak_mb']} MB{over}")
        elif over:
            lines.append("  over-budget")
    return lines


def budget_lines(view: Mapping) -> list[str]:
    """With two lanes: the concurrent budget now, the swap rate and the guard."""
    if view["heavy_lanes"] != 2:
        return []
    budget = view["concurrent_budget_mb"]
    rate = view.get("swapin_kbps")
    over = f" (over {view['swapin_window_s']:g} s)" if "swapin_window_s" in view else ""
    guard = view["swap_guard"]
    limit = guard["swapin_max_kbps"]
    if guard["state"] == "off":
        shown = "off (swapin_max_kbps not set)"
    elif guard["state"] == "open":
        shown = f"open (swapin_max_kbps {limit})"
    else:
        shown = (
            f"blocked (swapin_max_kbps {limit}) since {guard['blocked_since']}, "
            f"{guard['low_windows']} of {SWAP_CLEAR_WINDOWS} low windows"
        )
    return [
        "concurrent budget: "
        + (
            "unknown (MemAvailable unknown)"
            if budget is None
            else f"{budget} MB (MemAvailable - committed - headroom "
            f"{view['concurrent_headroom_mb']} MB)"
        ),
        "swap-in: " + ("unknown" if rate is None else f"{rate} kB/s{over}"),
        f"swap guard: {shown}",
    ]


def status_lane_lines(view: Mapping) -> list[str]:
    """host_gate.py status's lane lines: what `job status` says of lanes, swap and budget."""
    lines = [lanes_line(view), *lane_holder_lines(view), *budget_lines(view)]
    if view["heavy_lanes"] != 2 and "swapin_kbps" in view:
        lines.append(f"swap-in: {view['swapin_kbps']} kB/s (60 s)")
    return lines


def _blocked_text(entry: Mapping) -> str:
    """What holds a queued job: its `blocked` kind, or the runs-alone rule by name (R364)."""
    if entry.get("blocked_rule") != "R364":
        return entry["blocked"]
    until = entry.get("blocked_until")
    if until:
        return f"runs alone (R364) until {until}"
    return "runs alone (R364), over-budget history unknown"


def _lane_mark(entry: Mapping) -> str:
    """` [<lane>, blocked: <kind>]` of a queued job, with two lanes."""
    parts = ["v1: both lanes" if entry["v1"] else entry["lane"]]
    if entry["blocked"]:
        parts.append(f"blocked: {_blocked_text(entry)}")
    return f" [{', '.join(parts)}]"


def _order_lines(data: Mapping, blocked: str | None, reserved: str | None) -> list[str]:
    """The blocked head and reservation lines; with two lanes, each lane's and the freeze."""
    if "reservations" not in data:
        return [line for line in (blocked, reserved) if line]
    lines = list(data["blocked_heads"])
    lines += [f"lane {lane}: {line}" for lane, line in data["reservations"].items() if line]
    return lines + ([data["lanes_held"]] if data["lanes_held"] else [])


FALLBACK_REASONS = ("down", "blocked", "busy", "scan-unknown")
FALLBACK_WINDOW_S = 24 * 3600
FALLBACK_LOG_TAIL = 8 << 20  # the part of heavy-job.log `job status` reads, from its end
FALLBACK_RE = re.compile(r"(?:^|\s)fallback=local reason=([a-z-]+)(?:\s|$)")


def _probe_view(entry: object) -> dict:
    """The cache entry of a runner as status shows it; `unknown` for a missing or odd one."""
    if not isinstance(entry, dict) or entry.get("state") not in ("up", "blocked", "down"):
        entry = {}
    free = entry.get("free_slots")
    shown = {
        "state": entry.get("state", "unknown"),
        "reason": entry.get("reason"),
        "blocked_until": entry.get("blocked_until"),
        "probed_at": entry.get("at"),
        "free_slots": free if type(free) is int else None,
    }
    for key in ("reason", "blocked_until", "probed_at"):
        if not isinstance(shown[key], str):
            shown[key] = None
    return shown


def _slot_holders(lock: Path, name: str, slots: int) -> list[dict]:
    """The live jobs holding the runner's slots, from the slot records; nothing is locked."""
    found = []
    for number in range(1, slots + 1):
        try:
            data = json.loads(_slot_path(lock, name, number, "json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(data, dict) or data.get("schema") != JOB_SCHEMA:
            continue
        if not pid_alive(data.get("pid")):
            continue
        found.append(
            {
                "slot": number,
                "job": data.get("job"),
                "rig": data.get("rig"),
                "sha": data.get("sha"),
                "started": data.get("started"),
            }
        )
    return found


def _remote_queue_view(root: Path) -> list[dict]:
    """The live tickets of `queue-remote/`, oldest first. Unlike placement, it removes nothing."""
    now, found = utcnow(), []
    for path in sorted((root / REMOTE_QUEUE).glob("*.json")):
        try:
            data = read_state(path)
        except StateError:
            continue
        if data is None or schema_major(data) != STATE_MAJOR or not pid_alive(data.get("pid")):
            continue
        enqueued = _parse_utc(data.get("enqueued_at"))
        if enqueued is None:
            continue
        found.append(
            (
                enqueued,
                path.name,
                {
                    "job": data.get("job"),
                    "rig": data.get("rig"),
                    "runner": data.get("runner"),
                    "runner_tier": data.get("runner_tier"),
                    "enqueued": enqueued.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "waited_s": max(0, int((now - enqueued).total_seconds())),
                },
            )
        )
    return [entry for _, _, entry in sorted(found, key=lambda t: t[:2])]


def _fallback_counts(lock: Path) -> dict[str, int]:
    """Local fallbacks of the last 24 h by reason, from the acquire lines of heavy-job.log (M6)."""
    counts = dict.fromkeys(FALLBACK_REASONS, 0)
    text = _log_tail(lock)
    if text is None:
        return counts
    since = utcnow() - timedelta(seconds=FALLBACK_WINDOW_S)
    for line in text.splitlines():
        match = FALLBACK_RE.search(line)
        if match is None or match[1] not in counts:
            continue
        at = _parse_utc(line.split(" ", 1)[0])
        if at is not None and at > since:
            counts[match[1]] += 1
    return counts


def remote_status(config: Mapping, lock: Path, root: Path) -> dict:
    """The optional keys of `job status` for a host with `remote:` runners; {} without them.

    `runners`, `remote_queue` and `fallbacks` come from the probe cache, the slot records,
    `queue-remote/` and heavy-job.log. Nothing is probed and nothing is written.
    """
    remote = config.get("remote")  # None without a `remote:` section
    runners = remote["runners"] if remote else {}
    if not runners:
        return {}
    cached = _probe_cache(lock.parent / RUNNER_CACHE).get("runners")
    cached = cached if isinstance(cached, dict) else {}
    return {
        "runners": [
            {
                "name": name,
                "os": spec["os"],
                "slots": spec["slots"],
                **_probe_view(cached.get(name)),
                "holders": _slot_holders(lock, name, spec["slots"]),
            }
            for name, spec in runners.items()
        ],
        "remote_queue": _remote_queue_view(root),
        "fallbacks": _fallback_counts(lock),
    }


def _runner_lines(data: Mapping) -> list[str]:
    """The text of `runners`, `remote_queue` and `fallbacks`, when the status has them."""
    if "runners" not in data:
        return []
    lines = [f"runners: {len(data['runners'])}"]
    for runner in data["runners"]:
        free = "" if runner["free_slots"] is None else f", {runner['free_slots']} free"
        state = runner["state"]
        if runner["blocked_until"]:
            state += f" until {runner['blocked_until']}"
        if runner["reason"]:
            state += f" ({runner['reason']})"
        probed = f", probed {runner['probed_at']}" if runner["probed_at"] else ""
        slots = f"{runner['slots']} slot{'' if runner['slots'] == 1 else 's'}"
        lines.append(f"  {runner['name']} ({runner['os']}, {slots}{free}): {state}{probed}")
        for holder in runner["holders"]:
            lines.append(
                f"    slot {holder['slot']}: {holder['job']} ({holder['rig'] or 'no rig'}, "
                f"sha {str(holder['sha'] or 'unknown')[:12]}) since {holder['started']}"
            )
    lines.append(f"remote queue: {len(data['remote_queue'])}")
    for place, entry in enumerate(data["remote_queue"], 1):
        where = f"runner {entry['runner']}" if entry["runner"] else f"tier {entry['runner_tier']}"
        lines.append(
            f"  {place}. {entry['job']} ({entry['rig'] or 'no rig'}, {where}) "
            f"waiting {entry['waited_s']} s"
        )
    counts = ", ".join(f"{reason} {data['fallbacks'][reason]}" for reason in FALLBACK_REASONS)
    lines.append(f"fallbacks to local (24 h): {counts}")
    return lines


def _percentile(values: Sequence[float], share: float) -> float | None:
    """The nearest-rank percentile of `values`, None when there are none."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def _spread(values: Sequence[float]) -> dict:
    """count, median, p95 and max of `values` (None where there are none)."""
    return {
        "count": len(values),
        "median": statistics.median(values) if values else None,
        "p95": _percentile(values, 0.95),
        "max": max(values) if values else None,
    }


def job_report(hours: int, config: Mapping) -> dict:
    """What the last `hours` hours of heavy-job.log show, for retuning `undeclared_ram_mb` (R379).

    Reads the config and the log's tail only: no lock, no write.
    """
    seen = _read_log(heavy_lock_path())
    since = utcnow() - timedelta(hours=hours)
    undeclared_mb = config["undeclared_ram_mb"]
    acquires = pairs = trios = long_waits = killed = alarms = 0
    undeclared: list[int] = []
    over_rigs: dict[str, int] = {}
    swaps: list[float] = []
    for at, event, fields, line in seen.events:
        if at < since:
            continue
        if event == "acquire":
            acquires += 1
            together = fields.get("concurrent")
            pairs += bool(together) and "," not in together
            trios += bool(together) and "," in together
            waited = fields.get("waited", "").removesuffix("s")
            with contextlib.suppress(ValueError):
                long_waits += float(waited) > 1800
        elif event == "release":
            peak = fields.get("peak_mb", "")
            if peak.isdigit():
                if fields.get("needs", "").split("/")[0] in ("0", ""):
                    undeclared.append(int(peak))
                if int(peak) > _budget_of(fields.get("needs"), config):
                    rig = fields.get("rig", "-")
                    over_rigs[rig] = over_rigs.get(rig, 0) + 1
            killed += fields.get("exit") == "137"
        elif event == "swap":
            with contextlib.suppress(ValueError):
                swaps.append(float(fields.get("kbps", "")))
        elif event == "alarm" and " mixed-kit " in line:
            alarms += 1
    limit = config["swapin_max_kbps"]
    return {
        "hours": hours,
        "partial": (
            seen.partial_from.strftime("%Y-%m-%dT%H:%M:%SZ")
            if seen.partial and seen.partial_from is not None and seen.partial_from > since
            else None
        ),
        "acquires": acquires,
        "co_holder_acquires": {"one_other": pairs, "two_others": trios},
        "waited_over_30_minutes": long_waits,
        "undeclared_ram_mb": undeclared_mb,
        "undeclared_peaks_mb": {
            **_spread(undeclared),
            "over": {
                f"{factor}x": sum(peak > factor * undeclared_mb for peak in undeclared)
                for factor in (0.5, 1, 1.5, 2)
            },
        },
        "over_budget_rigs": dict(sorted(over_rigs.items())),
        "swap_kbps": {
            **_spread(swaps),
            "limit": limit,
            "over_limit": None if limit is None else sum(rate > limit for rate in swaps),
        },
        "exit_137": killed,
        "mixed_kit_alarms": alarms,
    }


def _figure(value: float | None) -> str:
    """A figure for the report, `-` when there is none."""
    return "-" if value is None else f"{value:g}"


def _job_report_lines(data: Mapping) -> list[str]:
    """`job report` as markdown."""
    peaks, swap = data["undeclared_peaks_mb"], data["swap_kbps"]
    lines = [f"# job report, last {data['hours']} h"]
    if data["partial"]:
        lines.append(f"partial: the log read starts at {data['partial']}")
    together = data["co_holder_acquires"]
    lines += [
        f"acquires: {data['acquires']}",
        f"co-holder acquires: {together['one_other']} beside one other, "
        f"{together['two_others']} beside two",
        f"acquires that waited over 30 min: {data['waited_over_30_minutes']}",
        f"undeclared releases with a peak (undeclared_ram_mb {data['undeclared_ram_mb']}): "
        f"{peaks['count']}, median {_figure(peaks['median'])}, p95 {_figure(peaks['p95'])}, "
        f"max {_figure(peaks['max'])} MB",
        "  over 0.5x / 1x / 1.5x / 2x: "
        + " / ".join(str(peaks["over"][key]) for key in ("0.5x", "1x", "1.5x", "2x")),
        "rigs with an over-budget release: "
        + (", ".join(f"{rig} {n}" for rig, n in data["over_budget_rigs"].items()) or "none"),
        f"swap-in samples: {swap['count']}, median {_figure(swap['median'])}, "
        f"p95 {_figure(swap['p95'])}, max {_figure(swap['max'])} kB/s"
        + ("" if swap["over_limit"] is None else f", {swap['over_limit']} over {swap['limit']}"),
        f"releases with exit=137: {data['exit_137']}",
        "  SIGKILL is what the OOM killer sends; the kernel log says which were OOM kills",
        f"mixed-kit alarms: {data['mixed_kit_alarms']}",
    ]
    return lines


def job_status() -> dict:
    """The holder, the queue, the head's block or reservation, heavy processes and memory."""
    config, _ = load_config()
    view = _heavy_view(config, prune=True)
    root, lock = state_dir(), heavy_lock_path()
    if not scan_state(root)[0]:  # under a newer HACF's state, nothing is written
        _measure(lock, config)
    data = {
        "schema": JOB_STATUS_SCHEMA,
        "holder": view.holder,
        "locked": view.locked,
        "queue": _queue_entries(view.tickets),
        "blocked_head": view.blocked_head,
        "reserved": _reserved_line(view.reserved),
        **_order_keys(view),
        "foreign_heavy": view.foreign,
        "non_cooperating": non_cooperating(),
        "ticket_pids": sorted(_ticket_pids(root, lock)),
        "cooperating_pids": sorted(cooperating_pids(root, lock)),
        "mem_available_mb": view.mem_mb,
        "min_mb": min_mb(),
        "idle_point": view.drain,
        **_measured(lock),
        **lane_view(config, lock, view.mem_mb),
    }
    apps = gpu_apps()
    if apps is not None:
        data["gpu_apps"] = apps
    data.update(remote_status(config, lock, root))
    _raise_alarms(lock)
    if mixed := _mixed_kits(lock):
        keys = ("ticket", "lane", "kit", "beside")
        data["alarms"] = [dict(zip(keys, entry, strict=True)) for entry in mixed]
    return data


def _needs_text(needs: object) -> str:
    """A ticket's or record's needs for a status line."""
    if not isinstance(needs, dict):
        return "needs unknown"
    return f"needs {needs.get('ram_mb')} MB" + (" + gpu" if needs.get("gpu") else "")


def _one_lane_holders(data: Mapping) -> list[dict]:
    """The holders a one-lane view names: more only just after a switch back from two lanes."""
    first = data["holder"]
    if not first:
        return []
    lanes = data.get("lanes") or {}
    # By name: `first` is the cpu lane's holder when that lane has one.
    others = (lanes.get(lane) or {} for lane in ("cpu2", "gpu"))
    return [first] + [slot for slot in others if slot.get("pid") not in (None, first["pid"])]


def _holder_text(holder: Mapping) -> str:
    return (
        f"holder: {holder['job']} ({holder['rig'] or 'no rig'}, pid {holder['pid']}, "
        f"{_needs_text(holder['needs'])}) since {holder['since']}"
    )


def _job_status_lines(data: Mapping) -> list[str]:
    two = data["heavy_lanes"] == 2
    lines = [lanes_line(data)]
    if two:
        lines += lane_holder_lines(data)
        if data["locked"] and not any(data["lanes"].values()):
            lines.append("holder: unknown (the lock is held with no live holder record)")
    else:
        holders = _one_lane_holders(data)
        if holders:
            lines.append(_holder_text(holders[0]))
        elif data["locked"]:
            lines.append("holder: unknown (the lock is held with no live holder record)")
        else:
            lines.append("holder: none")
        if "holder_rss_mb" in data:
            lines.append(f"  rss {data['holder_rss_mb']} MB, peak {data['holder_peak_mb']} MB")
        lines += [_holder_text(holder) for holder in holders[1:]]
    lines.append(f"queue: {len(data['queue'])}")
    for place, entry in enumerate(data["queue"], 1):
        lines.append(
            f"  {place}. {entry['job']} ({entry['rig'] or 'no rig'}, tier {entry['tier']}, "
            f"pid {entry['pid']}, {_needs_text(entry['needs'])}) waiting {entry['waiting_s']} s"
            f"{_lane_mark(entry) if two else ''}"
        )
    lines += _order_lines(data, data["blocked_head"], data["reserved"])
    for title, key in (
        ("foreign heavy processes", "foreign_heavy"),
        ("non-cooperating heavy processes", "non_cooperating"),
    ):
        lines.append(f"{title}: {len(data[key])}")
        lines += [f"  {line}" for line in data[key]]
    lines.append(f"cooperating processes: {len(data['cooperating_pids'])}")
    if "v1_peaks" in data:
        lines.append("v1 holder peaks:")
        lines += [
            f"  {entry.get('job')} ({entry.get('rig') or 'no rig'}): peak {entry['peak_mb']} MB, "
            f"last seen {entry.get('last_seen')}"
            for entry in data["v1_peaks"]
        ]
    if "gpu_apps" in data:
        lines.append("gpu apps (information only):")
        lines += [
            f"  {app['pid']}, {app['name']}, {app['used_mb']} MiB" for app in data["gpu_apps"]
        ] or ["  none"]
    lines.append(f"MemAvailable: {data['mem_available_mb']} MB (floor {data['min_mb']} MB)")
    if two:
        lines += budget_lines(data)
    elif "swapin_kbps" in data:
        lines.append(f"swap-in: {data['swapin_kbps']} kB/s (60 s)")
    point = data["idle_point"]
    lines.append(f"idle point: {point['purpose'] if point else 'none'}")
    lines += [
        f"alarm: holder {a['ticket']} in {a['lane']} runs an older kit; it was admitted without "
        f"seeing cpu2 holder {a['beside']}"
        for a in data.get("alarms", ())
    ]
    lines += _runner_lines(data)
    return [_one_line(line) for line in lines]


# ------------------------------------------------------------------------- auto-park: the predicate


def _row_tags(row: Mapping) -> set[str]:
    tags = row.get("tags")
    return {str(tag) for tag in tags} if isinstance(tags, list) else set()


def _actionable(row: Mapping, rig_name: str, fyi: set[str]) -> bool:
    """R181: a pending or in-progress row addressed to a seat of the rig that is not an FYI."""
    return (
        _of_rig(row["destinationSession"], rig_name)
        and row.get("state") in ACTIONABLE
        and not _row_tags(row) & fyi
    )


def _row_id(row: Mapping) -> str | None:
    qitem = row.get("qitemId")
    return qitem if isinstance(qitem, str) and qitem else None


def waits_on_person(
    rig_name: str, root: str, config: Mapping, rows: list[dict] | None, why: str
) -> tuple[list[str], list[str]]:
    """P3 (R186): the rig sent the person a question and has no row to act on.

    A question row is an active row a seat of the rig sent whose destination is a human
    destination, or whose tags hold a human tag. A row with an FYI tag is never one (P80).

    Args:
        rig_name: The rig.
        root: Its bound project, whose kit routes questions.
        config: The host config.
        rows: The host's active rows, or None when the list failed.
        why: Why that list is unknown or may be short, else "".

    Returns:
        (the question rows' ids, why P3 does not hold). No reason means it holds.
    """
    if rows is None or why:
        return [], [f"P3: unknown: {why}"]
    try:
        value, tags = question_routing(rig_name, root)
        destinations = {routed_address(value, "question"), *config["human"]["destinations"]}
    except Refused as error:
        return [], [f"P3: unknown: {error}"]
    human_tags = {str(tags.get("question") or "hacf:question"), *config["human"]["tags"]}
    fyi = set(config["autopark"]["fyi_tags"])
    questions: list[str] = []
    actionable: list[str] = []
    for row in rows:
        mine = _of_rig(row["destinationSession"], rig_name)
        if mine and row.get("state") not in ACTIVE_STATES.split(","):
            return [], [f"P3: unknown: {_row_id(row)}: state {_shown(row.get('state'))}"]
        if _actionable(row, rig_name, fyi):
            actionable.append(_row_id(row) or "a row without an id")
        found = _row_tags(row)
        asked = row["destinationSession"] in destinations or found & human_tags
        if asked and _of_rig(row.get("sourceSession"), rig_name) and not found & fyi:
            qitem = _row_id(row)
            if qitem is None:
                return [], ["P3: unknown: a question row has no id"]
            questions.append(qitem)
    reasons = []
    if actionable:
        reasons.append(f"P3: actionable rows for the rig: {', '.join(actionable)}")
    if not questions:
        reasons.append("P3: no human-question row")
    return sorted(questions), reasons


def _recent_parks(record: Mapping) -> int | None:
    """The record's parks in the last 24 h, or None when the list cannot be read.

    A time that cannot be read counts.
    """
    parks = record.get("parks", [])
    if not isinstance(parks, list):
        return None
    since = utcnow() - timedelta(hours=24)
    times = [_parse_utc(item) for item in parks]
    return sum(1 for at in times if at is None or at > since)


def _over_the_cap(record: Mapping, config: Mapping) -> str:
    """P1's cap (R181): why the rig may not be parked again in this 24 h, else "".

    A park list or time that cannot be read counts against the cap.
    """
    recent = _recent_parks(record)
    if recent is None:
        return "P1: park cap reached: the park list cannot be read"
    most = config["autopark"]["max_parks_per_day"]
    return f"P1: park cap reached ({recent} in 24 h, at most {most})" if recent >= most else ""


def timeout_start_s(config: Mapping) -> int:
    """The unit's TimeoutStartSec: a park, a restore and a margin (P75 a)."""
    return config["autopark"]["restore_timeout_s"] + TIMEOUT_PARK_S + TIMEOUT_MARGIN_S


# ------------------------------------------------------------------------------ auto-park: the tick


def _reset_grace(rig_name: str, record: Mapping, why: str) -> None:
    """P5: forget the rig's eligible time, logging the reset when it had one (R208)."""
    if not any(key in record for key in GRACE_KEYS):
        return

    def mutate(data: dict) -> None:
        for key in GRACE_KEYS:
            data.pop(key, None)

    update_state(f"rigs/{rig_name}.json", mutate)
    host_log("grace reset", f"{rig_name}:", why)


def _hold_grace(rig_name: str, record: Mapping, config: Mapping) -> datetime:
    """P5: keep the first time the rig was eligible and the latest check of it.

    The start is forgotten when nobody checked for longer than a working timer can leave (P80):
    what the rig did then was never seen.

    Returns:
        The time the rig has been eligible since.
    """
    now = utcnow().replace(microsecond=0)
    since = _parse_utc(record.get("eligible_since"))
    checked = _parse_utc(record.get("eligible_checked"))
    longest = timedelta(seconds=timeout_start_s(config) + TICK_INTERVAL_S)
    if since is not None and (since > now or checked is None or now - checked > longest):
        last = record.get("eligible_checked")
        host_log("grace reset", f"{rig_name}:", f"no check since {_shown(last)}")
        since = None
    since = now if since is None else since

    def mutate(data: dict) -> None:
        data.setdefault("state", RUNNING)
        data.setdefault("since", _utc())
        data["eligible_since"] = since.strftime("%Y-%m-%dT%H:%M:%SZ")
        data["eligible_checked"] = _utc()

    update_state(f"rigs/{rig_name}.json", mutate)
    return since


def _seat_times(nodes: Sequence[Mapping]) -> tuple[dict[str, datetime] | None, str]:
    """The `lastActivityAt` of each running seat: (seat -> time, "") or (None, why unknown)."""
    seen: dict[str, datetime] = {}
    for node in nodes:
        if node.get("sessionStatus") != "running":
            continue
        seat = str(node.get("canonicalSessionName") or node.get("logicalId"))
        at = _parse_utc(node.get("lastActivityAt"))
        if at is None:
            return None, f"OpenRig gives no lastActivityAt for {seat}"
        seen[seat] = at
    return seen, ""


def _decision_read(rig_name: str) -> tuple[datetime | None, Mapping[str, datetime], str]:
    """P5 (P107): the newest `lastActivityAt` of the rig's running seats, from a fresh read.

    OpenRig's own field only: the time of a seat's last pane output. Nothing else is consulted.

    Returns:
        (the newest time, or None when no seat runs; each running seat's time from the same read,
        which the park's re-check compares against (R3); why P5 is unknown or ""). One running seat
        with no readable time makes it unknown.
    """
    nodes, why = rig_nodes(rig_name)
    if nodes is None:
        return None, {}, f"P5: unknown: {why}"
    seen, why = _seat_times(nodes)
    if seen is None:
        return None, {}, f"P5: unknown: {why}"
    return max(seen.values(), default=None), seen, ""


def _last_output(rig_name: str) -> tuple[datetime | None, str]:
    """P5 (P107): the newest `lastActivityAt` of the rig's running seats, and why it is unknown."""
    newest, _, why = _decision_read(rig_name)
    return newest, why


def _seat_moved(rig_name: str, seen: Mapping[str, datetime] | None) -> str:
    """R3: why a park must stop, from a fresh `rig ps` read of each seat's `lastActivityAt`.

    Returns "" when every seat shows the time it showed at the decision. A later time, a missing
    or unreadable one, a seat that was not there, or a failed read aborts, and the supervisor.log
    line says which: `abort-park <rig>: <seat> active since decision` (or `unknown`).
    """
    nodes, why = rig_nodes(rig_name)
    now, why_times = (None, why) if nodes is None else _seat_times(nodes)
    if seen is None or now is None:
        reason = f"rig ps unreadable: {why_times or 'no decision times'}"
        host_log("abort-park", f"{rig_name}:", f"{rig_name} unknown: {reason}")
        return f"seat activity unknown: {reason}"
    for seat, at in now.items():
        if seat not in seen or at > seen[seat]:
            host_log("abort-park", f"{rig_name}:", f"{seat} active since decision")
            return f"{seat} active since decision"
    return ""


class _Due(NamedTuple):
    """A rig a tick may park or restore; `order` sorts the one to act on first."""

    order: tuple
    rig: str
    root: str
    rows: list[str]  # park: the question rows; restore: the trigger
    seen: Mapping[str, datetime] | None = None  # park: each running seat's lastActivityAt then


def _restore_trigger(
    rig_name: str, record: Mapping, config: Mapping, rows: list[dict], why: str
) -> str:
    """MR 3: the actionable row's id, or `waits_over`, or "" when the rig still waits.

    A list that may be short shows work, never that a wait is over.
    """
    fyi = set(config["autopark"]["fyi_tags"])
    work = sorted(_row_id(row) or "unknown" for row in rows if _actionable(row, rig_name, fyi))
    if work:
        return work[0]
    waits = record.get("waits_on")
    if why or not isinstance(waits, list) or not waits:
        return ""
    active = {_row_id(row) for row in rows}
    return "" if any(item in active for item in waits) else "waits_over"


class _Tick:
    """One pass: judge every mapped rig, then park at most one and restore at most one."""

    def __init__(self, config: Mapping, dry_run: bool) -> None:
        self.config = config
        self.dry_run = dry_run
        self.parks: list[_Due] = []
        self.restores: list[_Due] = []
        self.code = EXIT_OK

    def skip(self, rig_name: str, why: str) -> None:
        host_log("skip", f"{rig_name}:", why)

    def not_eligible(self, rig_name: str, record: Mapping, why: str) -> None:
        self.skip(rig_name, why)
        _reset_grace(rig_name, record, why)

    def run(self) -> int:
        config = self.config
        listed, warnings = paused_in_files(config)
        ps, why_ps = _rig_objects("ps", "--json", timeout=RIG_PS_TIMEOUT_S)
        rows, why_rows = _queue_rows(ACTIVE_STATES)
        if ps is None or why_rows:
            self.code = EXIT_FAIL
        for rig_name in sorted(config["projects"]):
            root = _bound_root(rig_name, config)
            if root is None or not RIG_NAME_RE.fullmatch(rig_name):
                continue
            # A rig that may be paused gets no state write at all (R183).
            if warnings:
                self.skip(rig_name, "; ".join(warnings))
            elif rig_name in listed:
                self.skip(rig_name, f"paused by the person: listed in {listed[rig_name]}")
            else:
                try:
                    statuses = (
                        None
                        if ps is None
                        else [row.get("status") for row in ps if row.get("name") == rig_name]
                    )
                    self.judge(rig_name, root, statuses, why_ps, rows, why_rows)
                except StateError as error:
                    self.skip(rig_name, str(error))
                    self.code = EXIT_FAIL
        self.park_one()
        self.restore_one()
        return self.code

    def judge(
        self,
        rig_name: str,
        root: str,
        statuses: list | None,
        why_ps: str,
        rows: list[dict] | None,
        why_rows: str,
    ) -> None:
        """Judge one rig and log its pass line: P1-P5 and what the pass did with it."""
        self.checks = {}
        verdict = "skip"
        try:
            verdict = self._judge(rig_name, root, statuses, why_ps, rows, why_rows)
        finally:
            self.pass_line(rig_name, verdict)

    def pass_line(self, rig_name: str, verdict: str) -> None:
        """One `pass <rig> P1=.. P5=.. -> <verdict>` line; a check not reached is `na`."""
        shown = " ".join(f"{k}={self.checks.get(k, 'na')}" for k in ("P1", "P2", "P3", "P4", "P5"))
        host_log("pass", rig_name, f"{shown} -> {verdict}")

    def _judge(
        self,
        rig_name: str,
        root: str,
        statuses: list | None,
        why_ps: str,
        rows: list[dict] | None,
        why_rows: str,
    ) -> str:
        """Put one rig that is not paused on the park or restore list, or say why not.

        Returns:
            What the pass did with the rig: park, restore, hold or skip.
        """
        record = rig_record(rig_name)
        state = record.get("state", RUNNING)
        if state == PAUSED:
            self.skip(rig_name, "paused by the person")
            return "skip"
        if statuses is None:
            self.not_eligible(rig_name, record, f"unknown: rig ps failed: {why_ps}")
            return "skip"
        if state == PARKED:
            return self.judge_parked(rig_name, root, record, statuses, rows, why_rows)
        if not statuses:
            return "skip"  # a rig OpenRig does not list is not evaluated
        if all(status == "stopped" for status in statuses):
            _reset_grace(rig_name, record, "rig ps shows it stopped")
            return "skip"
        # P4 (R187): an idle-point drain defers restores only; a park is allowed during one.
        self.checks["P4"] = "ok"
        capped = "P1: restore-failed" if state == FAILED else _over_the_cap(record, self.config)
        self.checks["P1"] = f"no:{capped.removeprefix('P1: ')}" if capped else "ok"
        if capped:
            self.not_eligible(rig_name, record, capped)
            return "hold"
        report = boundary(rig_name, root)
        bounds = [f"{k}: {v['reason']}" for k, v in report["checks"].items() if not v["ok"]]
        self.checks["P2"] = f"no:{'; '.join(bounds)}" if bounds else "ok"
        waits, unmet = waits_on_person(rig_name, root, self.config, rows, why_rows)
        self.checks["P3"] = f"no:{'; '.join(unmet).replace('P3: ', '')}" if unmet else "ok"
        reasons = bounds + unmet
        if reasons:
            self.not_eligible(rig_name, record, "; ".join(reasons))
            return "hold"
        output, seen_times, why = _decision_read(rig_name)
        self.checks["P5"] = f"no:{why.removeprefix('P5: ')}" if why else "ok"
        if why:
            self.not_eligible(rig_name, record, why)
            return "hold"
        since = _hold_grace(rig_name, record, self.config)
        # R208, P107: output seen between two ticks restarts the grace; a future time is now.
        start = since if output is None else max(since, min(output, utcnow()))
        grace = timedelta(minutes=self.config["autopark"]["grace_minutes"])
        if utcnow() - start < grace:
            self.checks["P5"] = "no:grace"
            stamp = since.strftime("%Y-%m-%dT%H:%M:%SZ")
            seen = "none" if output is None else output.astimezone(timezone.utc).isoformat()
            host_log(
                "eligible",
                f"{rig_name}:",
                f"since {stamp} last_activity={seen} waits_on={','.join(waits)}",
            )
            return "hold"
        # P77: the lowest tier first, then the earliest eligible.
        order = (-tier_of(rig_name, self.config["priority"]), since, rig_name)
        self.parks.append(_Due(order, rig_name, root, waits, seen_times))
        return "park"

    def judge_parked(
        self,
        rig_name: str,
        root: str,
        record: Mapping,
        statuses: list,
        rows: list[dict] | None,
        why_rows: str,
    ) -> str:
        if record.get("by") != "supervisor":  # P75 b
            host_log("skip", f"{rig_name}:", "parked by person")
            return "skip"
        if not statuses or any(status != "stopped" for status in statuses):
            self.skip(rig_name, "parked, and rig ps does not show it stopped")
            return "skip"
        if rows is None:
            self.skip(rig_name, f"unknown: {why_rows}")
            return "skip"
        trigger = _restore_trigger(rig_name, record, self.config, rows, why_rows)
        if not trigger:
            waits = record.get("waits_on")
            waits = ", ".join(map(str, waits)) if isinstance(waits, list) and waits else "no row"
            self.skip(rig_name, f"still waiting on {waits}")
            return "skip"
        parked = _parse_utc(record.get("since")) or utcnow()
        # P76: the highest tier first, then the earliest parked.
        order = (tier_of(rig_name, self.config["priority"]), parked, rig_name)
        self.restores.append(_Due(order, rig_name, root, [trigger]))
        return "restore"

    def park_one(self) -> None:
        if not self.parks:
            return
        first, *others = sorted(self.parks)
        for due in others:
            host_log("park queued:", due.rig, "(next tick)")
        if self.dry_run:
            host_log("would-park", first.rig, f"waits_on={','.join(first.rows)}")
            return
        try:
            with rig_operation(first.rig):
                self.park(first)
        except RigBusy as error:
            self.skip(first.rig, str(error))
        except (StateError, OSError) as error:
            self.code = EXIT_FAIL
            host_log("park", first.rig, f"failed {_one_line(error)}")
            with contextlib.suppress(StateError, OSError):
                record = rig_record(first.rig)
                _reset_grace(first.rig, record, f"park aborted: {_one_line(error)}")

    def park(self, due: _Due) -> None:
        """MR 2's park, under the rig's lock."""
        state = rig_record(due.rig).get("state", RUNNING)
        listed, warnings = paused_in_files(load_config()[0])
        if state != RUNNING or warnings or due.rig in listed:  # R183: not even a snapshot
            self.skip(due.rig, "its state changed during this tick")
            return

        def still_waits() -> str:
            """R191: P3 again, from a fresh queue read; any change aborts."""
            rows, why = _queue_rows(ACTIVE_STATES)
            config = load_config()[0]
            waits, unmet = waits_on_person(due.rig, due.root, config, rows, why)
            if unmet:
                return "; ".join(unmet)
            if waits != due.rows:
                return f"the question rows changed: {', '.join(waits)}"
            return _seat_moved(due.rig, due.seen)

        count = len(due.rows)
        started = clock()
        outcome = park_rig(
            due.rig,
            "supervisor",
            f"waits on {count} question rows",
            p3=still_waits,
            waits_on=due.rows,
        )
        took = f"seconds={clock() - started:.1f} waits_on={','.join(due.rows)}"
        if not outcome.ok:
            if outcome.state is None:  # the rig is still up: the next try waits a grace (P80)
                host_log("park", due.rig, f"aborted {took} {outcome.reason}")
                _reset_grace(due.rig, rig_record(due.rig), f"park aborted: {outcome.reason}")
            else:
                self.code = EXIT_FAIL
                host_log("park", due.rig, f"failed {took} {outcome.reason}")
            return

        def mutate(data: dict) -> None:
            parks = data.get("parks")
            data["parks"] = [*(parks if isinstance(parks, list) else []), _utc()]
            for key in GRACE_KEYS:
                data.pop(key, None)

        record = update_state(f"rigs/{due.rig}.json", mutate)
        host_log("park", due.rig, f"done {took}")
        _send_park_fyi(due.rig, due.root, count, str(record.get("resume_point")))

    def restore_one(self) -> None:
        if not self.restores:
            return
        if idle_point(state_dir()) is not None:  # R187
            for due in self.restores:
                self.skip(due.rig, "restore deferred by idle point")
            return
        due_rigs = sorted(self.restores)
        while due_rigs:
            if self.restore_next(due_rigs.pop(0)):
                break
        for due in due_rigs:
            host_log("restore queued:", due.rig, "(next tick)")

    def restore_next(self, due: _Due) -> bool:
        """Try one due rig; False when its restore cannot start, so the next may (P83)."""
        trigger = f"trigger={due.rows[0]}"
        try:
            if self.dry_run:
                why = unusable(rig_record(due.rig))
                host_log("would-fail" if why else "would-restore", due.rig, why or trigger)
                return not why
            with rig_operation(due.rig):
                return self.restore(due, trigger)
        except RigBusy as error:
            self.skip(due.rig, str(error))
        except (StateError, OSError) as error:
            self.code = EXIT_FAIL
            host_log("restore", due.rig, f"failed {_one_line(error)}")
        return True

    def restore(self, due: _Due, trigger: str) -> bool:
        """MR 3's restore, under the rig's lock, with no wait for memory (P81).

        Returns:
            Whether it used the tick's one restore.
        """
        record = rig_record(due.rig)
        listed, warnings = paused_in_files(load_config()[0])
        if (record.get("state"), record.get("by")) != (PARKED, "supervisor") or (
            warnings or due.rig in listed
        ):
            self.skip(due.rig, "its state changed during this tick")
            return True
        why = unusable(record)
        if why:
            self.code = EXIT_FAIL
            outcome = fail_unusable(due.rig, why)
            host_log("restore", due.rig, f"failed {trigger} {outcome.reason}")
            return False
        started = clock()
        outcome = restore_rig(due.rig, ram_wait_s=0)
        took = f"seconds={clock() - started:.1f} {trigger}"
        if outcome.ok:
            host_log("restore", due.rig, f"done {took}")
        elif outcome.busy:
            short = "MemAvailable" in outcome.reason
            why = f"ram {took} {outcome.reason}" if short else f"{outcome.reason} {took}"
            host_log("restore deferred", f"{due.rig}:", why)
        else:
            self.code = EXIT_FAIL
            host_log("restore", due.rig, f"failed {took} {outcome.reason}")
        return True


def _send_park_fyi(rig_name: str, root: str, count: int, point: str) -> None:
    """MR 2: one FYI row to the update destination; a failure is logged, never guessed (R199)."""
    try:
        value, tags = question_routing(rig_name, root, "update.destination")
        destination = routed_address(value, "update")
    except Refused as error:
        host_log("fyi", rig_name, f"not sent: {error}")
        return
    summary = f"HACF host: parked {rig_name} (waits on {count} question rows; resume point {point})"
    body = "\n".join(
        [
            f"The HACF host parked the rig {rig_name}: it only waits on {count} question rows.",
            "It restores the rig when a row for it can be acted on, or those rows are over.",
            "",
            f"Resume point: {point}",
        ]
    )
    tags = _routing_tags(tags, "update", rig_name)
    why = _create_row(destination, summary, tags, body, point, "update")
    host_log("fyi", rig_name, f"not sent: {why}" if why else f"sent to {destination}")


@contextlib.contextmanager
def supervise_lock() -> Iterator[None]:
    """Hold `supervise.lock`, so two ticks never park or restore side by side.

    Raises:
        NewerSchema: The host state is newer; nothing is created.
        RigBusy: Another tick is running.
    """
    root = state_dir()
    _refuse_newer(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root / "supervise.lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RigBusy("another supervisor tick is running") from None
        yield
    finally:
        os.close(fd)


@contextlib.contextmanager
def _stop_signals() -> Iterator[list[int]]:
    """Turn the first stop signal into _Stopped, so a cut park or restore is marked (P81).

    Later ones are only recorded, and so is every one once the caller has added to the list: the
    marking and its row must finish.
    """
    received: list[int] = []

    def on_signal(signum: int, _frame: object) -> None:
        received.append(signum)
        if len(received) == 1:
            raise _Stopped

    previous = {sig: signal.getsignal(sig) for sig in STOP_SIGNALS}
    try:
        for sig, handler in previous.items():
            if handler != signal.SIG_IGN:
                signal.signal(sig, on_signal)
        yield received
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                signal.signal(sig, handler)


def _ask_about_the_cut(before: set[str], config: Mapping) -> None:
    """P81: one question row for each rig a stop or an error cut in this tick.

    The engine marks such a rig restore-failed and sends nothing itself.
    """
    for rig_name in sorted(config["projects"]):
        root = _bound_root(rig_name, config)
        if root is None or rig_name in before:
            continue
        try:
            record = rig_record(rig_name)
        except StateError:
            continue
        reason = record.get("reason")
        verb = next((v for v in ("park", "restore") if reason == f"{v} was interrupted"), None)
        if record.get("state") == FAILED and verb:
            outcome = Outcome(verb, rig_name, False, FAILED, reason, [])
            escalate(outcome, root, record.get("resume_point"))


def _failed_rigs(config: Mapping) -> set[str]:
    found = set()
    for rig_name in config["projects"]:
        with contextlib.suppress(StateError):
            if rig_record(rig_name).get("state") == FAILED:
                found.add(rig_name)
    return found


def cmd_supervise(args: argparse.Namespace) -> int:
    """`supervise --once`: one tick of auto-park (SuperPRD §5.7)."""
    # A default for a broken key here could park sooner, or in another order.
    config = _host_refusals(("autopark", "priority"))
    _refuse_newer(state_dir())
    if not config["autopark"]["enabled"] and not args.dry_run:
        host_log("supervise", "-", "autopark disabled")
        print("autopark disabled")
        return EXIT_OK
    if args.dry_run:  # it changes no rig, so it needs no lock and writes none
        host_log("supervise", "-", "tick start (dry-run)")
        with one_spec_listing():
            return _Tick(config, True).run()
    with supervise_lock(), one_spec_listing():
        host_log("supervise", "-", "tick start")
        before = _failed_rigs(config)
        with _stop_signals() as received:
            try:
                code = _Tick(config, False).run()
                received.append(0)  # from here a first signal no longer raises
            except _Stopped:
                name = signal.Signals(received[0]).name
                host_log("supervise", "-", f"stopped by {name}")
                code = EXIT_FAIL
            _ask_about_the_cut(before, config)
            return code


# ----------------------------------------------------------------------- auto-park: the user timer


def systemctl(*argv: str) -> tuple[int, str, str]:
    """Run `systemctl --user <argv>` from PATH: (exit code, stdout, stderr); 127 if it cannot."""
    try:
        done = subprocess.run(
            ["systemctl", "--user", *argv],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=SYSTEMCTL_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return RIG_TIMED_OUT, "", f"timed out after {SYSTEMCTL_TIMEOUT_S:g} s"
    except OSError as error:
        return RIG_NOT_RUN, "", f"cannot run systemctl: {error.strerror}"
    return done.returncode, done.stdout, done.stderr


def unit_dir() -> Path:
    """The systemd user unit dir: ${XDG_CONFIG_HOME:-~/.config}/systemd/user."""
    return _xdg(os.environ, "XDG_CONFIG_HOME", ".config") / "systemd" / "user"


def copy_dir() -> Path:
    """Where the supervisor's copies live, away from every project (R193)."""
    return _xdg(os.environ, "XDG_DATA_HOME", ".local", "share") / "hacf" / "host" / "bin"


def _unit_text(value: str) -> str:
    """`value` inside a double-quoted unit setting: no escape or %-specifier is read in it.

    Raises:
        Refused: It holds a line break or another control character.
    """
    if not value.isprintable():
        raise Refused(f"{_one_line(value)}: a unit file cannot hold it")
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")


def _unit_environment() -> list[tuple[str, str]]:
    """P82: the variables the ticks need from the installing shell.

    PATH keeps its absolute entries, less seat-bin dirs; `rig` must resolve on it.

    Raises:
        Refused: `rig` (or HACF_HOST_RIG) does not resolve to a program a tick could run.
    """
    entries = [
        entry
        for entry in os.environ.get("PATH", "").split(os.pathsep)
        if os.path.isabs(entry) and SEAT_BIN not in os.path.realpath(entry) + os.sep
    ]
    path = os.pathsep.join(entries)
    name = os.environ.get("HACF_HOST_RIG") or "rig"
    found = shutil.which(name, path=path) if os.path.isabs(name) or "/" not in name else None
    if found is None or SEAT_BIN in os.path.realpath(found):
        raise Refused(
            f"rig does not resolve outside a seat: {name} on the PATH without seat-bin entries; "
            "run install from a login shell"
        )
    set_ones = [(key, os.environ[key]) for key in UNIT_VARIABLES if os.environ.get(key)]
    return [("PATH", path), *set_ones]


def _units(copy: Path, config: Mapping, dry_run_mode: bool) -> dict[str, str]:
    """The service and timer files, by name."""
    target = _unit_text(str(copy)).replace("$", "$$")  # ExecStart also expands $
    flag = " --dry-run" if dry_run_mode else ""
    service = [
        "[Unit]",
        "Description=HACF host supervisor: one auto-park tick",
        "",
        "[Service]",
        "Type=oneshot",
        *(f'Environment="{key}={_unit_text(value)}"' for key, value in _unit_environment()),
        f'ExecStart=/usr/bin/env python3 "{target}" supervise --once{flag}',
        "Nice=10",
        f"TimeoutStartSec={timeout_start_s(config)}",
    ]
    timer = [
        "[Unit]",
        "Description=HACF host supervisor, every 2 minutes",
        "",
        "[Timer]",
        "OnBootSec=2min",
        "OnUnitActiveSec=2min",
        "",
        "[Install]",
        "WantedBy=timers.target",
    ]
    return {
        f"{UNIT_NAME}.service": "".join(f"{line}\n" for line in service),
        f"{UNIT_NAME}.timer": "".join(f"{line}\n" for line in timer),
    }


def _version_key(text: object) -> tuple[int, ...] | None:
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+)*", text):
        return None
    return tuple(int(part) for part in text.split("."))


def _supervisor_record() -> dict | None:
    """`supervisor.json`, or None when nothing is recorded.

    Raises:
        StateError: It exists and cannot be read or judged.
    """
    path = state_dir() / "supervisor.json"
    data = read_state(path)
    if data is not None and schema_major(data) != STATE_MAJOR:
        raise StateError(f"{path}: not a {STATE_SCHEMA} file")
    return data


def _require_systemd() -> None:
    if systemctl("show-environment")[0] != 0:
        raise Refused(NEEDS_SYSTEMD)


def _systemctl_step(*argv: str) -> bool:
    rc, _, err = systemctl(*argv)
    if rc != 0:
        print(f"systemctl --user {' '.join(argv)}: {_exit_reason(rc, err)}", file=sys.stderr)
    return rc == 0


def supervisor_install(dry_run_mode: bool) -> int:
    """Copy this script, write the service and timer that run the copy, and start the timer."""
    config = _host_refusals(("autopark",))
    _refuse_newer(state_dir())
    _require_systemd()
    record = _supervisor_record()
    if record is not None:
        recorded = _version_key(record.get("version"))
        if recorded is None or recorded > _version_key(HACF_HOST_VERSION):
            raise Refused(
                f"supervisor.json records version {_shown(record.get('version'))}; this is "
                f"{HACF_HOST_VERSION}, and an older or unknown one is never installed over it"
            )
    source = Path(__file__).resolve()
    copy = copy_dir() / f"hacf-host-{HACF_HOST_VERSION}.py"
    units = _units(copy, config, dry_run_mode)  # every refusal comes before any write
    text = source.read_text(encoding="utf-8")
    _write_atomic(copy, text)
    copy.chmod(0o644)
    for name, content in units.items():
        _write_atomic(unit_dir() / name, content)
        (unit_dir() / name).chmod(0o644)
    if not _systemctl_step("daemon-reload"):
        return EXIT_FAIL
    if not _systemctl_step("enable", "--now", f"{UNIT_NAME}.timer"):
        return EXIT_FAIL

    def mutate(data: dict) -> None:
        data.update(version=HACF_HOST_VERSION, source=str(source), installed_at=_utc())
        data["dry_run_mode"] = dry_run_mode

    update_state("supervisor.json", mutate)
    mode = " in dry-run mode" if dry_run_mode else ""
    print(f"supervisor {HACF_HOST_VERSION} installed{mode}: {copy}")
    if not dry_run_mode and not config["autopark"]["enabled"]:
        print("autopark.enabled is false: each tick only logs `autopark disabled`")
    return EXIT_OK


def supervisor_remove() -> int:
    """Stop the timer, then remove the two units, the copies and the record."""
    _host_refusals()
    _refuse_newer(state_dir())
    _require_systemd()
    units = [unit_dir() / f"{UNIT_NAME}.{kind}" for kind in ("service", "timer")]
    if units[1].exists() and not _systemctl_step("disable", "--now", units[1].name):
        return EXIT_FAIL
    for path in [*units, *copy_dir().glob("hacf-host-*.py")]:
        path.unlink(missing_ok=True)
    reloaded = _systemctl_step("daemon-reload")
    if (state_dir() / "supervisor.json").exists():
        with state_lock(state_dir()):
            (state_dir() / "supervisor.json").unlink(missing_ok=True)
    print("supervisor removed")
    return EXIT_OK if reloaded else EXIT_FAIL


def _installed_setting(service: str, key: str) -> str | None:
    """An `Environment="KEY=value"` of the installed service, unescaped."""
    found = re.search(rf'^Environment="{key}=(.*)"$', service, re.M)
    if found is None:
        return None
    return re.sub(r'\\(["\\])|%(%)', lambda m: m[1] or m[2], found[1])


def _queued_lines() -> list[str]:
    """The `park queued:` and `restore queued:` lines of the latest tick in supervisor.log."""
    try:
        with open(state_dir() / "supervisor.log", "rb") as handle:
            handle.seek(max(0, handle.seek(0, os.SEEK_END) - LOG_TAIL_BYTES))
            lines = handle.read().decode(errors="replace").splitlines()
    except OSError:
        return []
    found: list[str] = []
    for line in lines:
        text = line.partition(" ")[2]
        if text.startswith("supervise - "):
            if "tick start" in text or "autopark disabled" in text:
                found = []
        elif text.startswith(("park queued: ", "restore queued: ")):
            found.append(text)
    return found


def supervisor_status() -> int:
    """Show the record, the timer, the unit's PATH and rig, warnings and the queued rigs."""
    config, notes = load_config()
    for line in notes:
        print(_one_line(line), file=sys.stderr)
    record = _supervisor_record()
    print("supervisor: " + ("not installed" if record is None else json.dumps(record, indent=2)))
    rc, out, err = systemctl("is-active", f"{UNIT_NAME}.timer")
    state = out.strip() or f"unknown ({_exit_reason(rc, err)})"
    print(f"timer: {_one_line(state)}")
    try:
        service = (unit_dir() / f"{UNIT_NAME}.service").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        service = None
    if service is not None:
        path = _installed_setting(service, "PATH") or ""
        name = _installed_setting(service, "HACF_HOST_RIG") or "rig"
        print(f"unit PATH: {path or 'none'}")
        found = shutil.which(name, path=path) or "not found on the unit's PATH"
        print(f"unit rig: {found}")
        limit = re.search(r"^TimeoutStartSec=([0-9]+)$", service, re.M)
        if limit is None or int(limit[1]) < timeout_start_s(config):
            print("warning: supervisor timeout below restore_timeout_s: re-run supervisor install")
    for line in _queued_lines():
        print(line)
    for path in unreadable_records():
        print(_one_line(f"unreadable record: {path}"))
    return EXIT_OK


def cmd_supervisor(args: argparse.Namespace) -> int:
    """`supervisor install|remove|status` (R193, R195)."""
    if args.action == "install":
        return supervisor_install(args.dry_run_mode)
    return supervisor_remove() if args.action == "remove" else supervisor_status()


# ------------------------------------------------------------------------------- the idle point


class _InForce(Exception):
    """An idle point is already in force."""


def _point_text(point: Mapping) -> str:
    """`<purpose> (requested by <who>, expires <when>)`."""
    return _one_line(
        f"{point.get('purpose', 'unknown')} (requested by "
        f"{point.get('requested_by', 'unknown')}, expires {point.get('expires_at', 'unknown')})"
    )


def request_idle_point(purpose: str, ttl_h: float) -> int:
    """Write `idle-point.json` unless one is in force: 0 written, 1 refused naming it.

    Raises:
        Refused: An empty purpose, or a --ttl past the last date.
        NewerSchema: The host state is newer.
    """
    if not purpose.strip():
        raise Refused("--purpose must say what the idle point is for")
    now = utcnow().replace(microsecond=0)
    try:
        expires = now + timedelta(seconds=math.ceil(ttl_h * 3600))
    except OverflowError:
        raise Refused(f"--ttl {ttl_h:g} is too long") from None
    by = os.environ.get("OPENRIG_SESSION_NAME") or os.environ.get("USER") or "unknown"
    point = {
        "purpose": _one_line(purpose.strip()),
        "requested_by": by,
        "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    def mutate(data: dict) -> None:
        if data and not _expired(data):  # another request got here first
            raise _InForce
        data.update(point)

    root = state_dir()
    _refuse_newer(root)
    current = idle_point(root)  # an unreadable one is in force, and is left as it is
    if current is None:
        try:
            update_state("idle-point.json", mutate)
        except _InForce:
            current = idle_point(root) or {}
    if current is not None:
        print(
            f"hacf-host.py idle-point request: one is already in force: {_point_text(current)}; "
            "release it first",
            file=sys.stderr,
        )
        return EXIT_FAIL
    print(f"idle point requested: {_point_text(point)}")
    return EXIT_OK


def release_idle_point() -> int:
    """Remove `idle-point.json`, in force, expired or unreadable."""
    root = state_dir()
    _refuse_newer(root)
    path = root / "idle-point.json"
    if os.path.lexists(path):
        with state_lock(root):
            point = idle_point(root)
            path.unlink(missing_ok=True)
        if point is not None:
            print(f"idle point released: {_point_text(point)}")
        else:
            print("no idle point is in force; removed the expired one")
        return EXIT_OK
    print("no idle point is requested; nothing to release")
    return EXIT_OK


def idle_status() -> dict:
    """The idle point and whether it is in force or has expired. It writes nothing."""
    root = state_dir()
    point = idle_point(root)
    held = point
    if point is None:
        with contextlib.suppress(StateError):
            held = read_state(root / "idle-point.json")
    return {
        "schema": IDLE_SCHEMA,
        "in_force": point is not None,
        "expired": point is None and held is not None,
        "idle_point": held,
    }


def _idle_rig(rig_name: str, config: Mapping, paused: set[str]) -> tuple[str, str]:
    """A rig that is not stopped: (why it is idle, "") or ("", why it is in flight)."""
    root = config["projects"].get(rig_name)
    if root is None:
        return "", "unmapped"  # R185: not even a paused file makes it idle
    if rig_name in paused:
        return "paused", ""
    try:
        parked = rig_record(rig_name).get("state") == PARKED
    except StateError:
        parked = False
    if parked:  # a parked rig someone started again is judged like any other
        nodes, _ = rig_nodes(rig_name)
        if nodes is not None and not _running_nodes(nodes):
            return "parked", ""
    report = boundary(rig_name, root)
    if report["at_boundary"]:
        return "boundary", ""
    failed = [f"{k}: {v['reason']}" for k, v in report["checks"].items() if not v["ok"]]
    return "", "; ".join(failed)


def _heavy_holder() -> str:
    """Who holds the heavy-job lock, or why that is unknown; "" when nobody does."""
    lock = heavy_lock_path()
    locked = _probe_locked(lock)
    if locked:
        return holder_line(lock)
    if locked is None and os.path.lexists(lock):
        return f"unknown: {lock} cannot be opened"
    return ""


def _idle_pass(config: Mapping) -> tuple[list[str], list[str]]:
    """One reading of the host: (`<rig>: <why idle>` each, `<what>: <why>` still in flight)."""
    paused, warnings = paused_rigs(config)
    for warning in warnings:  # a rig it may have named is judged at its boundary
        print(_one_line(warning), file=sys.stderr)
    ignored = set(config["ignore_rigs"])
    idle: dict[str, str] = {}
    busy: list[str] = []
    names, why = running_rigs()
    if names is None:
        busy.append(f"rigs: unknown: rig ps failed: {why}")
    else:
        for name in names:
            if name in ignored:
                continue
            state, why = _idle_rig(name, config, paused)
            if state:
                idle[name] = state
            else:
                busy.append(f"{name}: {why}")
        for name in set(config["projects"]) - ignored - set(names):  # stopped: named if held
            if name in paused:
                idle[name] = "paused"
            else:
                with contextlib.suppress(StateError):
                    if rig_record(name).get("state") == PARKED:
                        idle[name] = "parked"
    holder = _heavy_holder()  # read last: a job may have started meanwhile
    if holder:
        busy.append(f"heavy job: {holder}")
    lines = [_one_line(f"{name}: {state}") for name, state in sorted(idle.items())]
    return lines, [_one_line(line) for line in busy]


def wait_for_idle(timeout: float) -> int:
    """Read the host every 30 s until it is idle: 0, 75 at the timeout, 1 with no idle point.

    Raises:
        NewerSchema: The host state is newer; nothing can be judged.
    """
    root = state_dir()
    deadline = clock() + timeout
    while True:
        _refuse_newer(root)
        if idle_point(root) is None:
            print(
                "hacf-host.py idle-point wait: no idle point is in force: request first",
                file=sys.stderr,
            )
            return EXIT_FAIL
        idle, busy = _idle_pass(load_config()[0])
        if not busy:
            if idle_point(root) is None:  # it ended during the reading
                continue
            print("idle reached: " + (", ".join(idle) or "no rig is running"))
            return EXIT_OK
        left = deadline - clock()
        if left <= 0:
            print(f"idle not reached in {timeout:g} s; still in flight:", file=sys.stderr)
            for line in busy:
                print(f"  {line}", file=sys.stderr)
            return EXIT_BUSY
        pause_for(min(IDLE_POLL_S, left))


# --------------------------------------------------------------------------- the status view


def _park_history() -> tuple[list[str], dict[str, float], str | None]:
    """Read the whole of supervisor.log for the view.

    Returns:
        (the last park and restore lines, {rig: seconds of its last done restore}, the time of
        the last tick).
    """
    lines: deque[str] = deque(maxlen=PARK_LOG_LINES)
    restored: dict[str, float] = {}
    tick = None
    try:
        with open(state_dir() / "supervisor.log", encoding="utf-8", errors="replace") as handle:
            for line in handle:  # the skip lines of one day bury a cycle far from the end
                line = line.rstrip("\n")
                at, _, text = line.partition(" ")
                if text.startswith("supervise - "):
                    if "tick start" in text or "autopark disabled" in text:
                        tick = at
                    continue
                found = PARK_LOG_RE.fullmatch(line)
                if found is None:
                    continue
                lines.append(line)
                verb, rig_name, result, seconds = found.groups()
                if (verb, result) == ("restore", "done") and seconds is not None:
                    restored[rig_name] = float(seconds)
    except OSError:
        pass  # no log yet; an unreadable one shows no line
    return list(lines), restored, tick


def _rig_view(
    name: str,
    config: Mapping,
    listed: Mapping[str, str],
    paused_unknown: bool,
    stopped: bool = False,
) -> dict:
    """One rig's binding, tier and HACF state, from the config, its record and the paused files.

    The state is the record's mark; a paused file makes a running one paused-by-person (R183).
    An unmapped or ignored rig keeps that name (R185). A record that cannot be read gives null,
    unless a paused file names the rig. A mapped rig that `rig ps` shows stopped and that has no
    record at all reads `stopped (no record)`, not `running` (R15).
    """
    projects, ignored = config["projects"], name in config["ignore_rigs"]
    record: dict | None = {}
    if RIG_NAME_RE.fullmatch(name):
        try:
            record = rig_record(name)
        except StateError:
            record = None
    held = record or {}
    mark = held.get("state", RUNNING)
    since, reason = held.get("since"), held.get("reason")
    if ignored or name not in projects:
        state = "ignored" if ignored else "unmapped"
        since = None
        reason = None if mark == RUNNING else f"its record says {mark}"
    elif name in listed and (record is None or mark == RUNNING):
        state, since, reason = PAUSED, None, "listed in a paused file"
    else:
        state = None if record is None else mark
        if stopped and record == {}:
            state = STOPPED_NO_RECORD
    if record is None:
        reason = f"unreadable record: {state_dir() / 'rigs' / f'{name}.json'}"
    elif state == STOPPED_NO_RECORD:
        reason = "rig ps shows it stopped; HACF has no record of it"
    elif state == RUNNING:
        notes = [_over_the_cap(held, config).removeprefix("P1: ")]
        if paused_unknown:
            notes.append("a paused file cannot be read: it may be paused")
        reason = "; ".join(note for note in notes if note) or None
    waits = held.get("waits_on")
    row = {
        "name": name,
        "mapped": name in projects,
        "project": projects.get(name),
        "ignored": ignored,
        "tier": tier_of(name, config["priority"]),
        "state": state,
        "since": since,
        "reason": reason,
        "waits_on": waits if isinstance(waits, list) else [],
        "parks_24h": None if record is None else _recent_parks(held),
    }
    if name in listed:
        row["in_paused_file"] = listed[name]
    return row


def _supervisor_view(last_tick: str | None) -> dict:
    """`supervisor.json` (None when absent or unreadable), whether its timer is active, the tick."""
    try:
        record = _supervisor_record()
    except StateError:
        record = None  # status_report's notes name the file
    word = systemctl("is-active", f"{UNIT_NAME}.timer")[1].strip()
    return {
        "record": record,
        "is_active": word if word in UNIT_STATES else "unknown",
        "last_tick": last_tick,
    }


def status_report() -> tuple[dict, list[str]]:
    """The cross-rig view and the notes about what could not be read. It writes nothing.

    The rigs listed are those `rig ps` shows not stopped and those the config, a state record or
    a paused file names.
    """
    config, notes = load_config()
    root = state_dir()
    newer, unreadable = scan_state(root)
    notes += [f"{name}: newer schema (v{major})" for name, major in newer.items()]
    notes += [f"{name}: unreadable" for name in unreadable]
    notes += [f"unreadable record: {path}" for path in unreadable_records()]
    listed, warnings = paused_in_files(config)
    notes += warnings
    statuses, why = rig_statuses()
    if statuses is None:
        notes.append(f"rig ps failed: {why}; which rigs run is unknown")
    names = set(config["projects"]) | set(config["ignore_rigs"])
    names |= {p.stem for p in root.glob("rigs/*.json")}
    names |= {name for name in listed if RIG_NAME_RE.fullmatch(name)}
    names |= set(_not_stopped(statuses or {}))
    for tier in config["priority"]:
        names.update(tier if isinstance(tier, list) else [tier])
    park_log, restored, last_tick = _park_history()
    rigs = []
    for name in sorted(names):
        seen = None if statuses is None else statuses.get(name, ["not listed"])
        stopped = bool(seen) and all(word == "stopped" for word in seen or [])
        row = _rig_view(name, config, listed, bool(warnings), stopped)
        row["last_restore_s"] = restored.get(name)
        row["ps_status"] = None if seen is None else ", ".join(sorted(set(seen)))
        rigs.append(row)
    heavy = _heavy_view(config, prune=False)
    queue = _queue_entries(heavy.tickets)
    for entry in queue:
        entry["wait_s"] = entry.pop("waiting_s")
    reserved = None
    if heavy.reserved is not None:
        head, since = heavy.reserved
        reserved = {"job": head.job, "rig": head.rig, "tier": head.tier, "since": since}
    report = {
        "schema": STATUS_SCHEMA,
        "generated_at": _utc(),
        "config": config,
        "rigs": rigs,
        "rig_ps_error": None if statuses is not None else why,
        "holder": heavy.holder,
        "locked": heavy.locked,
        "queue": queue,
        "blocked_head": heavy.blocked_head,
        "reserved_for": reserved,
        "idle_point": heavy.drain,
        "foreign_heavy": heavy.foreign,
        "supervisor": _supervisor_view(last_tick),
        "park_log": park_log,
        "mem_available_mb": heavy.mem_mb,
        "state_dir": str(root),
        "newer_schema_files": sorted(newer),
    }
    view = lane_view(config, heavy_lock_path(), heavy.mem_mb)
    if "lanes" in view:  # with one lane the report has today's keys alone
        report["lane_view"] = {**view, **_order_keys(heavy)}
    return report, notes


def _or(value: object, absent: str = "-") -> str:
    """A value for a status.md line; `absent` for None or an empty list."""
    if value is None or value == []:
        return absent
    return _one_line(", ".join(map(str, value)) if isinstance(value, list) else value)


RIG_COLUMNS = (
    ("rig", "name"),
    ("state", "state"),
    ("rig ps", "ps_status"),
    ("tier", "tier"),
    ("since", "since"),
    ("parks 24 h", "parks_24h"),
    ("last restore (s)", "last_restore_s"),
    ("waits on", "waits_on"),
    ("paused file", "in_paused_file"),
    ("project", "project"),
    ("reason", "reason"),
)


def _rig_table(rigs: Sequence[Mapping]) -> list[str]:
    if not rigs:
        return ["no rig"]
    lines = [
        "| " + " | ".join(title for title, _ in RIG_COLUMNS) + " |",
        "|" + " --- |" * len(RIG_COLUMNS),
    ]
    for row in rigs:
        cells = []
        for _, key in RIG_COLUMNS:
            unknown = key in ("state", "ps_status", "parks_24h")
            cell = _or(row.get(key), "unknown" if unknown else "-")
            cells.append(cell.replace("|", "\\|"))
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _heavy_lines(report: Mapping) -> list[str]:
    view = report.get("lane_view") or {"heavy_lanes": 1}
    two = view["heavy_lanes"] == 2
    unknown = "holder: unknown: the lock is held with no live holder record"
    lines = [lanes_line(view)]
    if two:
        lines += lane_holder_lines(view)
        if report["locked"] and not any(view["lanes"].values()):
            lines.append(unknown)
    else:
        holders = _one_lane_holders({**view, "holder": report["holder"]})
        lines += [_one_line(_holder_text(holder)) for holder in holders]
        if not holders:
            lines.append(unknown if report["locked"] else "holder: none")
    lines.append("queue:" if report["queue"] else "queue: empty")
    for entry in report["queue"]:
        held = f", blocked: {_blocked_text(entry)}" if entry["blocked"] else ""
        held = _lane_mark(entry) if two else held
        lines.append(
            _one_line(
                f"- {entry['job']} ({entry['rig'] or 'no rig'}, tier {entry['tier']}, "
                f"{_needs_text(entry['needs'])}) waiting {entry['wait_s']} s{held}"
            )
        )
    reserved = report["reserved_for"]
    line = reserved and _one_line(
        f"reserved for: {reserved['job']} ({reserved['rig'] or 'no rig'}, tier "
        f"{reserved['tier']}) since {reserved['since']}"
    )
    lines += _order_lines(view, report["blocked_head"], line)
    lines.append("foreign heavy: " + ("" if report["foreign_heavy"] else "none"))
    lines += [f"- {_one_line(line)}" for line in report["foreign_heavy"]]
    lines.append(f"memory available (MB): {_or(report['mem_available_mb'], 'unknown')}")
    return lines + budget_lines(view)


def _supervisor_lines(report: Mapping) -> list[str]:
    supervisor = report["supervisor"]
    record = supervisor["record"]
    if record is None:
        present = os.path.lexists(state_dir() / "supervisor.json")
        version = "unknown: supervisor.json cannot be read" if present else "not installed"
        mode = "unknown" if present else "none"
    else:
        version = _or(record.get("version"), "unknown")
        if record.get("dry_run_mode"):
            mode = "dry-run"
        elif report["config"]["autopark"]["enabled"]:
            mode = "auto-park on"
        else:
            mode = "auto-park off (autopark.enabled is false)"
    return [
        f"version: {version}",
        f"mode: {mode}",
        f"timer: {supervisor['is_active']}",
        f"last tick: {_or(supervisor['last_tick'], 'none logged')}",
    ]


def status_markdown(report: Mapping, notes: Sequence[str]) -> str:
    """status.md: plain text with one table, for a terminal as well."""
    point = report["idle_point"]
    sections = (
        ("Rigs", _rig_table(report["rigs"]) + [f"note: {_one_line(note)}" for note in notes]),
        ("Heavy job", _heavy_lines(report)),
        ("Idle point", ["none" if point is None else f"in force: {_point_text(point)}"]),
        ("Supervisor", _supervisor_lines(report)),
        ("Park log", [_one_line(line) for line in report["park_log"]] or ["none"]),
    )
    out = [
        "# HACF host status",
        "",
        f"schema: {STATE_SCHEMA}",
        f"as of: {report['generated_at']}",
        f"state dir: {_one_line(report['state_dir'])}",
    ]
    for title, lines in sections:
        out += ["", f"## {title}", ""]
        # A table keeps its rows together; every other line stands alone when rendered.
        out += [line if line.startswith(("|", "- ")) else f"{line}  " for line in lines]
    return "\n".join(out) + "\n"


def write_status(report: Mapping, notes: Sequence[str]) -> Path:
    """Replace status.json and status.md in the state dir; returns the path of status.md.

    status.json is the report with the state files' `schema`; its own is under `report`.

    Raises:
        NewerSchema: The host state is newer; nothing is written.
        StateError: status.json exists and is not a state file; nothing is written.
    """

    def mutate(data: dict) -> None:
        data.pop("lane_view", None)  # an update keeps old keys; this one is only for lanes
        data.update(report, report=STATUS_SCHEMA)

    update_state("status.json", mutate)
    root = state_dir()
    path = root / "status.md"
    with state_lock(root):
        _write_atomic(path, status_markdown(report, notes))
    return path


def cmd_status(args: argparse.Namespace) -> int:
    """`--json` prints the view; `--md`, the default, writes it and prints status.md's path."""
    if not args.json:
        _refuse_newer(state_dir())
    report, notes = status_report()
    for line in notes:
        print(_one_line(line), file=sys.stderr)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(write_status(report, notes))
    return EXIT_OK


# ------------------------------------------------------------------------------------ verbs


def cmd_config_check(args: argparse.Namespace) -> int:
    """`config check`: problems fail the check; unmapped running rigs only warn."""
    path = config_path()
    config, problems = load_config(path)
    names, why = running_rigs()
    if names is None:
        warnings = [f"warning: rig ps failed ({_one_line(why)}); unmapped rigs were not checked"]
    else:
        known = set(config["projects"]) | set(config["ignore_rigs"])
        warnings = [
            f"warning: running rig {_one_line(name)} is unmapped: the idle point counts it in "
            "flight and it is never parked"
            for name in names
            if name not in known
        ]
    if args.json:
        report = {
            "schema": CHECK_SCHEMA,
            "ok": not problems,
            "path": str(path),
            "problems": problems,
            "warnings": warnings,
        }
        print(json.dumps(report, indent=2))
    else:
        for line in problems + warnings:
            print(line, file=sys.stderr)
        if not problems:
            print(f"host.yml: ok ({path})")
    return EXIT_FAIL if problems else EXIT_OK


def cmd_runner(args: argparse.Namespace) -> int:
    """`runner check <name>`: print the runner's state.

    Without `--refresh` it writes nothing, and a cached block window is the answer. With it the
    runner is asked and the answer is stored in the probe cache.
    """
    config, problems = load_config(config_path())
    remote = config["remote"]
    runners = remote["runners"] if remote else {}
    if args.name not in runners:
        for line in problems:
            print(line, file=sys.stderr)
        why = f"unknown runner {args.name}" if runners else "no remote runners configured"
        print(f"hacf-host.py runner check: {_one_line(why)}", file=sys.stderr)
        return EXIT_USAGE
    runner = runners[args.name]
    held = None if args.refresh else _cached_probe(args.name, 0)  # only a block window
    if held is None:
        found = probe(args.name, runner, max_age_s=0, store=args.refresh, refresh=args.refresh)
    else:
        found = held
    if args.json:
        print(json.dumps({**found, "cached": held is not None}, indent=2))
    else:
        value = {key: _or(found.get(key)) for key in found}
        reason = f" ({value['reason']})" if found.get("reason") else ""
        hint = f"; cached until {value['blocked_until']}, --refresh asks the runner" if held else ""
        print(
            f"runner {args.name}: {value['state']}{reason}, "
            f"entry {value.get('entry_version', '-')}, proto {value.get('proto', '-')}, "
            f"os {value.get('os', '-')}, "
            f"slots {value.get('free_slots', '-')}/{value.get('slots', '-')}, "
            f"memory {value.get('mem_avail_mb', '-')} MB (floor {value.get('min_free_mb', '-')})"
            f"{hint}"
        )
    return EXIT_OK if found["state"] == "up" else EXIT_FAIL


def cmd_boundary(args: argparse.Namespace) -> int:
    """`boundary <rig>`: exit 0 at a boundary, 1 not, 2 when the rig is not mapped."""
    config, notes = load_config()
    for line in notes:
        print(_one_line(line), file=sys.stderr)
    root = _bound_root(args.rig, config)
    if root is None:
        print(_unmapped_line(args.rig), file=sys.stderr)
        return EXIT_USAGE
    report = boundary(args.rig, root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("\n".join(_boundary_lines(report)))
    return EXIT_OK if report["at_boundary"] else EXIT_FAIL


def _hours(text: str) -> float:
    """A finite number of hours above zero."""
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError("must be a number of hours above 0")
    return value


def _report_hours(text: str) -> int:
    """An integer number of hours, 1 to 168."""
    value = int(text)
    if not 1 <= value <= 168:
        raise argparse.ArgumentTypeError("must be 1 to 168")
    return value


def _count(text: str) -> int:
    """A non-negative integer argument."""
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return value


def cmd_job(args: argparse.Namespace) -> int:
    """`job run` runs a command through the scheduler; `job status` shows it."""
    if args.action == "status":
        data = job_status()
        print(json.dumps(data, indent=2) if args.json else "\n".join(_job_status_lines(data)))
        return EXIT_OK
    if args.action == "report":
        report = job_report(args.hours, load_config()[0])
        print(json.dumps(report, indent=2) if args.json else "\n".join(_job_report_lines(report)))
        return EXIT_OK
    command = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
    if not command:
        print("hacf-host.py job run: needs a command after --", file=sys.stderr)
        return EXIT_USAGE
    if args.runner is not None or args.runner_tier is not None:
        args.command = command
        return run_remote(args)

    def take() -> Lease:
        return acquire(
            args.job,
            args.wait_s,
            rig_name=job_rig(args, os.environ, checkout_root(Path(__file__))),
            ram_mb=args.ram_mb,
            gpu=args.gpu,
        )

    return run_job(command, take)


def _acting_refusals(verb: str, rig_name: str) -> tuple[dict, str]:
    """The refusals every verb that stops or starts a rig applies, before any `rig` call.

    Returns:
        (the config, the rig's project root).

    Raises:
        Refused: A seat of a mapped rig (R200), a config this verb cannot trust, a name `rig`
            could misread, an unmapped or ignored rig, or an unreadable paused file.
        NewerSchema: The host state is newer.
    """
    config = _host_refusals()
    if not RIG_NAME_RE.fullmatch(rig_name):
        raise Refused(f"{rig_name}: not a rig name this verb takes")
    root = _bound_root(rig_name, config)
    if root is None:
        raise Refused(_unmapped_line(rig_name))
    _refuse_newer(state_dir())
    _, warnings = paused_in_files(config)
    if warnings:
        raise Refused("; ".join(warnings))
    return config, root


def _host_refusals(keys: Sequence[str] = (), never: str = "stops or starts a rig") -> dict:
    """The config, after the refusals that name no rig: the caller's seat and a broken config.

    Args:
        keys: Further config keys whose problems refuse: ones where a default would act more.
        never: What a seat of a mapped rig never does, for the refusal.

    Raises:
        Refused: A seat of a mapped rig (R200), or a config this verb cannot trust.
    """
    config, problems = load_config()
    session = os.environ.get("OPENRIG_SESSION_NAME", "")
    seat_of = session.split("@")[1] if "@" in session else None
    if seat_of in config["projects"]:
        raise Refused(
            f"{session} is a seat of the mapped rig {seat_of}: a HACF seat never {never}; "
            "the person, or the operator on the person's word, runs this"
        )
    # With one of these keys dropped, a paused or ignored rig could look free. A rig in both
    # projects and ignore_rigs drops nothing: ignored wins.
    unsafe = ("host.yml: (top level)", "host.yml: paused_files", "host.yml: ignore_rigs")
    broken = [p for p in problems if p.startswith(unsafe) and "in both projects" not in p]
    # A projects entry of the wrong type is dropped, which would unbind a seat's rig.
    broken += [p for p in problems if p.startswith("host.yml: projects") and "expected" in p]
    broken += [p for p in problems if p.startswith(tuple(f"host.yml: {key}" for key in keys))]
    if broken:
        raise Refused("; ".join(broken))
    return config


def _refuse_paused(rig_name: str, config: Mapping, record: Mapping) -> None:
    listed, _ = paused_in_files(config)
    if rig_name in listed:
        raise Refused(
            f"{rig_name} is already paused: {rig_name} is listed in {listed[rig_name]}; "
            "remove that line (HACF never edits it)"
        )
    if record.get("state") == PAUSED:
        raise Refused(f"{rig_name} is already paused (use resume {rig_name})")


def _report(outcome: Outcome) -> int:
    """Print each step and the result; the exit code."""
    for step in outcome.steps:
        print(f"{step['step']}: {step['detail']}")
    verdict = "done" if outcome.ok else f"failed: {outcome.reason}"
    state = f" ({outcome.state})" if outcome.state else ""
    print(f"{outcome.verb} {outcome.rig}: {verdict}{state}")
    if outcome.ok:
        return EXIT_OK
    return EXIT_BUSY if outcome.busy else EXIT_FAIL


def _at_boundary(rig_name: str, root: str) -> bool:
    """Read the boundary, printing the checks when the rig is not at one."""
    report = boundary(rig_name, root)
    if not report["at_boundary"]:
        print("\n".join(_boundary_lines(report)))
    return report["at_boundary"]


def _invoker() -> str:
    """Who runs a verb: the seat, else the login, else unknown."""
    return os.environ.get("OPENRIG_SESSION_NAME") or os.environ.get("USER") or "unknown"


def _manual(verb: str, rig_name: str, run: Callable[[], int]) -> int:
    """Run a manual verb and log one `manual <verb> <rig> by <invoker> -> <result>` line (R10).

    The line is not a supervisor cycle: the tick and park readers match their own verbs only.
    """
    by = _invoker()
    try:
        code = run()
    except Refused as error:
        host_log(f"manual {verb}", rig_name, f"by {by} -> refused: {error}")
        raise
    result = "done" if code == EXIT_OK else f"failed (exit {code})"
    host_log(f"manual {verb}", rig_name, f"by {by} -> {result}")
    return code


def cmd_pause(args: argparse.Namespace) -> int:
    """`pause <rig>`: mark a rig at a boundary as the person's; --stop also parks it."""
    config, root = _acting_refusals("pause", args.rig)
    return _manual("pause", args.rig, lambda: _pause(args, config, root))


def _pause(args: argparse.Namespace, config: Mapping, root: str) -> int:
    with rig_operation(args.rig):
        _refuse_paused(args.rig, config, rig_record(args.rig))
        if not _at_boundary(args.rig, root):
            return EXIT_FAIL
        by = _invoker()
        point = str(write_resume_point(args.rig))

        def mutate(data: dict) -> None:
            data.update(state=PAUSED, since=_utc(), by=by, reason=args.reason)
            data.update(resume_point=point, waits_on=[])
            for key in ("snapshot", *GRACE_KEYS):  # an older park's snapshot is not this pause's
                data.pop(key, None)

        update_state(f"rigs/{args.rig}.json", mutate)
        print(f"{args.rig}: {PAUSED}; resume point: {point}")
        if not args.stop:
            return EXIT_OK
        return _report(park_rig(args.rig, by, args.reason))


def cmd_resume(args: argparse.Namespace) -> int:
    """`resume <rig>`: restore it when it is stopped, then clear the mark."""
    config, _ = _acting_refusals("resume", args.rig)
    listed, _ = paused_in_files(config)
    if args.rig in listed:
        raise Refused(
            f"{args.rig} is listed in {listed[args.rig]}; remove that line (HACF never edits it)"
        )
    return _manual("resume", args.rig, lambda: _resume(args))


def _resume(args: argparse.Namespace) -> int:
    with rig_operation(args.rig):
        record = rig_record(args.rig)
        if record.get("state", RUNNING) == RUNNING:
            print(f"{args.rig}: not paused or parked; nothing to resume")
            return EXIT_OK
        seen, detail = observe(args.rig)
        if seen == "stopped":
            if not record.get("snapshot"):
                raise Refused(
                    f"{args.rig} is stopped and HACF recorded no snapshot of it; start it with "
                    f"`rig up {args.rig} --existing`, then resume"
                )
            return _report(restore_rig(args.rig))
        # A pause that never stopped the rig has no restore to judge: its mark may go.
        restored = record["state"] != PAUSED or bool(record.get("snapshot"))
        if seen == "unknown" or (seen == "partial" and restored):
            print(f"resume {args.rig}: failed: the rig is not whole or stopped ({detail})")
            return EXIT_FAIL
        sent, told = send_lead(args.rig, record.get("resume_point"))
        print(f"lead message: {told if sent else f'failed: {told}'}")
        mark_running(args.rig)
        print(f"resume {args.rig}: done ({RUNNING})")
        return EXIT_OK


def cmd_park(args: argparse.Namespace) -> int:
    """`park <rig>`: the person's park of a rig at a boundary."""
    config, root = _acting_refusals("park", args.rig)
    return _manual("park", args.rig, lambda: _park(args, config, root))


def _park(args: argparse.Namespace, config: Mapping, root: str) -> int:
    with rig_operation(args.rig):
        _refuse_paused(args.rig, config, rig_record(args.rig))
        if not _at_boundary(args.rig, root):
            return EXIT_FAIL
        return _report(park_rig(args.rig, "person", "manual park"))


def cmd_restore(args: argparse.Namespace) -> int:
    """`restore <rig>`: the person's restore of a parked or restore-failed rig."""
    config, _ = _acting_refusals("restore", args.rig)
    return _manual("restore", args.rig, lambda: _restore(args, config))


def _restore(args: argparse.Namespace, config: Mapping) -> int:
    with rig_operation(args.rig):
        record = rig_record(args.rig)
        _refuse_paused(args.rig, config, record)
        if record.get("state") not in (PARKED, FAILED):
            raise Refused(f"{args.rig} is not parked or restore-failed; nothing to restore")
        return _report(restore_rig(args.rig))


def cmd_idle_point(args: argparse.Namespace) -> int:
    """`idle-point request|wait|release|status` (R187, R198)."""
    if args.action in ("request", "release"):  # R200
        _host_refusals(never="drains the host or ends a drain")
    if args.action == "request":
        return request_idle_point(args.purpose, args.ttl)
    if args.action == "release":
        return release_idle_point()
    if args.action == "wait":
        for line in load_config()[1]:
            print(_one_line(line), file=sys.stderr)
        return wait_for_idle(args.timeout)
    report = idle_status()
    point = report["idle_point"]
    if args.json:
        print(json.dumps(report, indent=2))
    elif point is None:
        print("idle point: none")
    else:
        word = "" if report["in_force"] else "expired, counts as absent: "
        print(f"idle point: {word}{_point_text(point)}")
    return EXIT_OK


# verb → handler. A verb with sub-verbs has one handler per verb.
HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "job": cmd_job,
    "status": cmd_status,
    "boundary": cmd_boundary,
    "pause": cmd_pause,
    "resume": cmd_resume,
    "park": cmd_park,
    "restore": cmd_restore,
    "supervise": cmd_supervise,
    "supervisor": cmd_supervisor,
    "idle-point": cmd_idle_point,
    "config": cmd_config_check,
    "runner": cmd_runner,
}
SUB_VERBS = {
    "job": ("run", "status", "report"),
    "supervisor": ("install", "remove", "status"),
    "idle-point": ("request", "wait", "release", "status"),
    "config": ("check",),
    "runner": ("check",),
}
VERB_HELP = {
    "job": "run a heavy job through the scheduler, or show or report on it",
    "status": "show the host (--md, the default, or --json)",
    "boundary": "is a rig at a slice boundary",
    "pause": "pause a rig at a slice boundary",
    "resume": "resume a paused or parked rig",
    "park": "stop a rig at a slice boundary, with a snapshot",
    "restore": "restore a parked or restore-failed rig",
    "supervise": "one auto-park pass",
    "supervisor": "install, remove or show the auto-park timer",
    "idle-point": "drain the host before maintenance",
    "config": "check the host config",
    "runner": "ask a remote runner for its state",
}


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    summary, _, details = (__doc__ or "").partition("\n")
    parser = argparse.ArgumentParser(
        prog="hacf-host.py",
        description=f"{summary}\n{details}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="<verb>")
    for verb in HANDLERS:
        sub = verbs.add_parser(verb, help=VERB_HELP[verb], allow_abbrev=False)
        if verb == "status":
            form = sub.add_mutually_exclusive_group()
            form.add_argument("--json", action="store_true", help="print the status as JSON")
            form.add_argument("--md", action="store_true", help="write status.md and status.json")
        if verb in ("boundary", "pause", "resume", "park", "restore"):
            sub.add_argument("rig", help="a rig mapped in host.yml projects")
        if verb == "supervise":
            sub.add_argument("--once", action="store_true", required=True, help="run one tick")
            sub.add_argument("--dry-run", action="store_true", help="only log what it would do")
        if verb == "boundary":
            sub.add_argument("--json", action="store_true", help="print a JSON report")
        if verb == "pause":
            sub.add_argument("--reason", required=True, help="why, for the record")
            sub.add_argument("--stop", action="store_true", help="also park the rig")
        if verb in SUB_VERBS:
            actions = sub.add_subparsers(dest="action", required=True, metavar="<action>")
            for action in SUB_VERBS[verb]:
                leaf = actions.add_parser(action, allow_abbrev=False)
                if verb == "config" or (verb, action) in (("job", "status"), ("job", "report")):
                    leaf.add_argument("--json", action="store_true", help="print a JSON report")
                if (verb, action) == ("job", "report"):
                    leaf.add_argument(
                        "--hours", type=_report_hours, default=24, metavar="N",
                        help="the last N hours, 1-168 (default 24)",
                    )  # fmt: skip
                if verb == "runner":
                    leaf.add_argument("name", help="a runner of host.yml's remote.runners")
                    leaf.add_argument(
                        "--refresh", action="store_true",
                        help="ask the runner even inside a cached block window, and store it",
                    )  # fmt: skip
                    leaf.add_argument("--json", action="store_true", help="print a JSON report")
                if (verb, action) == ("idle-point", "status"):
                    leaf.add_argument("--json", action="store_true", help="print a JSON report")
                if (verb, action) == ("idle-point", "request"):
                    leaf.add_argument("--purpose", required=True, help="what it is for")
                    leaf.add_argument(
                        "--ttl", type=_hours, default=IDLE_TTL_H, metavar="HOURS",
                        help="it expires after this many hours (default 6)",
                    )  # fmt: skip
                if (verb, action) == ("idle-point", "wait"):
                    leaf.add_argument(
                        "--timeout", type=_count, default=IDLE_WAIT_S, metavar="S",
                        help="seconds to wait at most (default 3600)",
                    )  # fmt: skip
                if (verb, action) == ("supervisor", "install"):
                    leaf.add_argument(
                        "--dry-run-mode", action="store_true", help="the ticks only log"
                    )
                if (verb, action) == ("job", "run"):
                    leaf.add_argument("--job", required=True, help="the job's name")
                    leaf.add_argument("--ram-mb", type=_count, default=0, metavar="N")
                    leaf.add_argument("--gpu", action="store_true", help="the job needs the GPU")
                    leaf.add_argument(
                        "--rig", help="else OPENRIG_SESSION_NAME's, else this checkout's rig"
                    )
                    leaf.add_argument("--wait-s", type=float, metavar="N")
                    where = leaf.add_mutually_exclusive_group()
                    where.add_argument("--runner", metavar="NAME", help="run on this runner")
                    where.add_argument(
                        "--runner-tier", metavar="TIER", help="run on a runner: linux, macos, any"
                    )
                    leaf.add_argument("argv", nargs=argparse.REMAINDER, help="-- then the command")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one verb and return its exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS[args.verb]
    # The supervisor verbs also open the installed copy's dir, under XDG_DATA_HOME.
    refusal = dev_copy_refusal(None, *([copy_dir()] if args.verb == "supervisor" else []))
    if refusal:
        print(refusal, file=sys.stderr)
        return EXIT_USAGE
    if yaml is None:
        sys.stderr.write("hacf-host.py: PyYAML is not installed\n")
        return EXIT_USAGE
    try:
        return handler(args)
    except (NewerSchema, RigBusy) as error:
        print(_one_line(error), file=sys.stderr)
        return EXIT_BUSY
    except Refused as error:
        print(f"hacf-host.py {args.verb}: refused: {_one_line(error)}", file=sys.stderr)
        return EXIT_USAGE
    except (StateError, OSError) as error:
        print(f"hacf-host.py: {_one_line(error)}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
