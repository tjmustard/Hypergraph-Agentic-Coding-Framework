"""hyper_jobs.py: check the lease runs a proof cites against the heavy-job log (v0.6.18).

`hyper_spec.py proof` (behind `HACF_PROOF_JOBS=check` or `proofs.job_log: check`) and
`hyper_spec.py jobs` use this module. A proof cites each lease run as `job=<name> rc=<n>`
(with ` at=<UTC time of the release line>` when the name repeats) and a run outside the lease as
`run=manual rc=<n>`. The check compares each cited code with the `exit=` of the job log's release
line. It finds a mismatch; it does not prove a run happened.

The log is `heavy-job.log` beside the lock: `HACF_HEAVY_LOCK_PATH`, else
`${XDG_STATE_HOME:-~/.local/state}/hacf/heavy-job.lock`, with the suffix replaced by `.log` (as
`hacf-host.py` names it). This module only reads it, and a missing or unreadable log is one
warning, never a failure. Nothing here changes an exit code or refuses a proof. Standard library
only.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

SWITCH_VAR = "HACF_PROOF_JOBS"
RIG_VAR = "HACF_PROOF_RIG"
SESSION_VAR = "OPENRIG_SESSION_NAME"  # the variable hacf-host.py's job_rig reads
LOCK_VAR = "HACF_HEAVY_LOCK_PATH"
SESSION_RE = re.compile(r"[A-Za-z0-9._-]+@[A-Za-z0-9._-]+")
NAME = r"[A-Za-z0-9._:+-]+"
TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|\+00:00)"
JOB_RE = re.compile(rf"\bjob=({NAME})[ \t]+rc=(-?\d+)(?:[ \t]+at=({TIME}))?")
MANUAL_RE = re.compile(r"\brun=manual[ \t]+rc=(-?\d+)")
NO_EXIT = "no exit="


class Release(NamedTuple):
    """One release line of the job log."""

    at: datetime
    stamp: str
    job: str
    rig: str
    exit: int | None


class Citation(NamedTuple):
    """One `job=<name> rc=<n>` citation."""

    job: str
    rc: int
    at: str | None


def parse_time(text: str) -> datetime:
    """Parse a UTC time ending in `Z` or `+00:00` (Python 3.10 reads no `Z`); ValueError if bad."""
    text = text.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    value = datetime.fromisoformat(text)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def log_path(env: Mapping[str, str]) -> Path:
    """Return the job log's path: beside the lock, with the suffix `.log`."""
    override = env.get(LOCK_VAR)
    if override:
        return Path(override).with_suffix(".log")
    state = env.get("XDG_STATE_HOME", "")
    base = Path(state) if os.path.isabs(state) else Path.home() / ".local" / "state"
    return (base / "hacf" / "heavy-job.lock").with_suffix(".log")


def this_rig(env: Mapping[str, str]) -> str | None:
    """Return the rig to match: `HACF_PROOF_RIG`, else the part after `@` of the session name."""
    named = env.get(RIG_VAR)
    if named:
        return named
    session = env.get(SESSION_VAR, "")
    return session.split("@")[1] if SESSION_RE.fullmatch(session) else None


def release_lines(
    log: Path,
    name: str | None = None,
    rig: str | None = None,
    since: datetime | None = None,
) -> list[Release]:
    """Return the release lines of `log` (oldest first), narrowed by name, rig and time.

    Raises OSError when the log cannot be read. A line that does not parse is passed over.
    """
    text = log.read_text(encoding="utf-8", errors="replace")
    found = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[1] != "release":
            continue
        fields = dict(part.split("=", 1) for part in parts[2:] if "=" in part)
        try:
            stamp = parts[0]
            at = parse_time(stamp)
            code = int(fields["exit"]) if "exit" in fields else None
        except (ValueError, KeyError):
            continue
        job = fields.get("job")
        if job is None or (name is not None and job != name):
            continue
        if rig is not None and fields.get("rig") != rig:
            continue
        if since is not None and at < since:
            continue
        found.append(Release(at, stamp, job, fields.get("rig", "-"), code))
    return found


def citations(text: str) -> tuple[list[Citation], list[int]]:
    """Return the `job=` citations and the `run=manual` codes in a proof body."""
    jobs = [Citation(m.group(1), int(m.group(2)), m.group(3)) for m in JOB_RE.finditer(text)]
    manual = [int(m.group(1)) for m in MANUAL_RE.finditer(text)]
    return jobs, manual


def switch(env: Mapping[str, str], configured: object = None) -> tuple[bool, str | None]:
    """Return (check on, warning): the variable wins over `proofs.job_log` (`configured`).

    Unset is off and silent. A value other than `check` is off, with one warning naming it.
    """
    value, where = env.get(SWITCH_VAR) or None, SWITCH_VAR
    if value is None and configured is not None:
        value, where = str(configured), "proofs.job_log"
    if value is None:
        return False, None
    if value == "check":
        return True, None
    return False, f"{where}={value!r} is not `check`: the job check is off"


def _exits(lines: list[Release]) -> str:
    return ", ".join(sorted({NO_EXIT if x.exit is None else f"exit={x.exit}" for x in lines}))


def check(
    text: str,
    env: Mapping[str, str],
    since: datetime | None = None,
) -> tuple[list[str], tuple[int, int]]:
    """Return the warnings for a proof body, and (cited, manual) counts.

    One warning per problem; none changes an exit code. `since` is the slice's first `executing`
    event: a release line before it is not matched.
    """
    jobs, manual = citations(text)
    counts = (len(jobs), len(manual))
    if not jobs and not manual:
        return ["the proof cites no `job=<name> rc=<n>` and no `run=manual rc=<n>`"], counts
    if not jobs:
        return [], counts
    log = log_path(env)
    try:
        lines = release_lines(log)
    except OSError as exc:
        return [f"the job log cannot be read ({exc.__class__.__name__}): {log.name}"], counts
    warnings = []
    rig = this_rig(env)
    if rig is None:
        warnings.append(f"no rig named ({RIG_VAR} or {SESSION_VAR}): release lines match any rig")
    for cited in jobs:
        label = f"job={cited.job} rc={cited.rc}" + (f" at={cited.at}" if cited.at else "")
        match = [x for x in lines if x.job == cited.job and (rig is None or x.rig == rig)]
        if since is not None:
            match = [x for x in match if x.at >= since]
        if cited.at:
            try:
                want = parse_time(cited.at)
            except ValueError:
                want = None
            match = [x for x in match if x.at == want]
        if not match:
            warnings.append(f"{label}: no such release line for this rig since the slice began")
            continue
        if len({x.exit for x in match}) > 1:
            where = "at=" if cited.at else "no at="
            msg = (
                f"{label}: {len(match)} lines match with different exits ({_exits(match)}); {where}"
            )
            warnings.append(msg if cited.at else f"{msg} to say which")
            continue
        code = match[-1].exit
        if code is None:
            warnings.append(
                f"{label}: the release line has no exit= (release_export lines never do)"
            )
        elif code != cited.rc:
            warnings.append(f"{label}: the release line says exit={code}")
    return warnings, counts


def summary(counts: tuple[int, int], warnings: list[str]) -> str:
    """Return the `job_check` frontmatter value."""
    return f"{counts[0]} cited, {counts[1]} manual, {len(warnings)} warnings"


def section(warnings: list[str]) -> str:
    """Return the `## Job check` section that ends a proof artifact."""
    items = [f"- {w}" for w in warnings] or ["no warnings"]
    return "## Job check\n\n" + "\n".join(items) + "\n"


def citation_line(line: Release) -> str:
    """Return the line to cite for one release line."""
    code = "?" if line.exit is None else str(line.exit)
    return f"job={line.job} rc={code} at={line.stamp}"
