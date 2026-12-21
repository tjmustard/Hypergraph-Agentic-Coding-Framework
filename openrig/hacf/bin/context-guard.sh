#!/usr/bin/env bash
# usage: context-guard.sh --rig <rig> --project-root <dir> [--project-root <dir> ...] --caps <file> [--apply] [--arm-checkpoints] [--log <file>]
#
# The HACF context guard. One run is one tick: it restarts at most ONE idle, non-lead seat whose
# context is over its role's cap_tokens in --caps (caps.yml, checked against roles.yml beside it),
# and only at a durable point — the seat is idle, its usage sample is fresh or provably current
# (its transcript has not grown since the sample), it holds no pending, in-progress or blocked
# queue row, and no project root (or any of its worktrees) holds dirt that could be its own. A clean
# tree needs nothing more; a dirty one is judged per seat: all of a root's dirt must fit the scope of
# one live slice another seat holds, and the seat must not be the source of a live row whose slice
# scope is dirty or unreadable. Unknown means blocked. An untracked file under spec/active/ (other
# than the top-level FAILED_WORKFLOWS.md) blocks only the spec.* seats.
# A planned_handover role is never restarted. HACF_CTX_MAX is not read.
#
# With --arm-checkpoints, each tick first makes sure every running seat whose role's behaviour is
# checkpoint_message or planned_handover has exactly one active context-usage-threshold watchdog at
# its cap_tokens (it fires once per occupant, so one job serves every fresh launch). It registers
# a missing one (only with --apply), reports duplicates, and never updates or restarts anything on
# that path. Its one stop is a role's re-arm (caps.yml rearm_after_compaction: true): once the
# job has fired and the seat's context is below half its cap, the job is stopped and a new one
# registered at the cap.
#
# It fails closed: any field it cannot read, any rig call that fails, any root it cannot inspect
# means no restart this tick. orch-lead is never restarted. Without --apply (the default) it only
# reads (`rig ps`, `rig queue list`, `rig seat launch ... --stop --plan`) and logs what it would do.
#
# Every decision is one log line, to stdout and to the log
# (default $HOME/.hacf/<rig>/context-guard.log):
#   <UTC ts> rig=<r> mode=<dry-run|apply> seat=<session|-> tokens=<n|-> max=<cap|-> action=<...> reason=<text>
#
#   <UTC ts> rig=<r> mode=<...> note=HACF_CTX_MAX ignored; caps come from --caps   (when it is set)
#
# Ownership (v0.6.12): evaluated only when some worktree is dirty; a clean tree is decided as before.
# It reads each seat's live rows (`rig queue list -A --destination <seat> ... --limit 200`), the
# `slice:` and `mission:` tags, and the frontmatter of that slice's SPEC.md (status active,
# hacf_touches); only a root's main worktree is ever attributed, spec/active/ never. The skips:
#   uncommitted work not attributed to another seat's slice: <paths> in <wt>
#   uncommitted work spans slices <id>, <id> in <wt>
#   last handoff source of <qitem> (slice <id>, held by <seat>); its scope is dirty
#   ownership unknown (<why>), where <why> is one of: queue read failed: <session>;
#     queue read truncated: <session>; git status unreadable: <wt>; worktree list unreadable: <root>;
#     <qitem>: no source; source of <qitem>; slice unreadable
# A restart on a dirty tree ends `, tree dirty: N paths attributed to <seat> (<qitem>, slice <id>)`.
#
# Seat config (v0.6.6, R86): when seat-config.yml sits beside the --caps file, each role's
# cap_tokens, behaviour and reset_scope come from `bin/seat-config.py resolve --section context`
# (HACF's caps.yml default < a preset < the user's overrides.yml); the CLI and every decision below
# are unchanged. Without seat-config.yml the --caps file is read exactly as before. When the
# resolver refuses (an invalid overrides.yml, R70) the guard runs on the --caps file, which is
# HACF's defaults, logs `caps_source=defaults (seat config refused: <first line>)` and, with
# --apply, raises one durable alert per distinct refusal (queue rows to orch-lead@<rig> and
# operator-agent@kernel, then a marker under ~/.hacf/<rig>/guard-alerts/).
#
# Attribution (v0.6.9, R249): a sample that is not fresh is used only when the seat's resumeToken
# (independent of the sample) equals the sample's session id and its transcript has not grown;
# otherwise the seat is `unknown` and never capped. When the seat's own sample is not known, the
# guard searches OpenRig's context-usage directory ($HACF_CONTEXT_USAGE_DIR, else
# $OPENRIG_HOME/state/context-usage) for a sidecar whose session_id equals the resumeToken.
# A seat unknown for more than `unknown_alert_minutes` (optional key of --caps, default 60) raises
# one durable alert per rig per UTC day (state: ~/.hacf/<rig>/unknown-since.json). A running Claude
# seat with no context sample since its launch (`startupCompletedAt`) is unknown whatever its
# activity, and the alert names that cause. When the samples of a seat's folder land in
# <folder>.json (OpenRig's shared-folder attribution), the alert names that cause instead of a missing
# collector.
#
# Exit 0 when it ran (restart or not), 1 when a launch or the note to orch-lead failed, 2 on usage
# or a caps file it refuses.
set -euo pipefail

HACF_GUARD_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export HACF_GUARD_DIR

command -v python3 >/dev/null 2>&1 || { echo "context-guard.sh: python3 is not on PATH" >&2; exit 2; }

PROG=$(cat <<'PY'
import argparse
import datetime
import errno
import fcntl
import fnmatch
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

LEAD_ID = "orch.lead"
SPEC_PREFIX = "spec."
EXEMPT_SPEC_FILE = "spec/active/FAILED_WORKFLOWS.md"
CAPS_SCHEMA = "hacf.caps/v1"
BEHAVIOURS = ("planned_handover", "restart_at_durable_point", "checkpoint_message")
RESET_SCOPES = ("mission", "slice")
CHECKPOINT_BEHAVIOURS = ("checkpoint_message", "planned_handover")
WATCHDOG_POLICY = "context-usage-threshold"
WATCHDOG_INTERVAL = 300
CHECKPOINT_MESSAGES = {
    "checkpoint_message": (
        "context-guard checkpoint: your context passed %d tokens (openrig/hacf/caps.yml). "
        "Finish the step you are on. Do not commit and do not stash. Write a checkpoint note: "
        "python3 .agents/scripts/hyper_lore.py note --mission <your mission dir> with the tasks "
        "done, the next task, the files touched and <base>. Tell orch-lead in one line that you "
        "are ready for a fresh launch, then end your turn. If you already wrote the note for this "
        "slice, ignore this."),
    "planned_handover": (
        "context-guard handover: your context passed %d tokens (openrig/hacf/caps.yml). "
        "First check whether you compacted recently (your context fell since the last warning): "
        "if so, keep your state block current and hand over only if the person or the lead asks. "
        "At your next durable point, plan your handover (openrig-core "
        "retiring-and-inheriting-a-seat). The guard never restarts you."),
}
UNKNOWN_ALERT_MINUTES = 60
NO_SAMPLE_REASON = "unknown: no context sample since launch"
SAMPLE_SLACK = 2.0   # seconds: the transcript's mtime and sampledAt come from two writers
SAMPLED_AT_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:\d{2})")
ACTIVE_STATES = ("pending", "in-progress", "blocked")
OWNERSHIP_LIMIT = 200   # a destination read that returns this many rows may be cut off
SPEC_ACTIVE_PREFIX = "spec/active/"
RIG_TIMEOUT = 120
GIT_TIMEOUT = 60
# git must answer about the root it is pointed at, never about a repository named in the caller's env
GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")}


class Usage(Exception):
    pass


class CapsError(Exception):
    pass


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def load_caps(path):
    """{role: entry} from caps.yml, checked against roles.yml beside it; CapsError otherwise."""
    try:
        import yaml
    except ImportError:
        raise CapsError("PyYAML is not installed")

    def read(p):
        try:
            with open(p, encoding="utf-8") as f:
                return yaml.safe_load(f)
        except OSError as e:
            raise CapsError("cannot read %s (%s)" % (p, e.strerror or e))
        except yaml.YAMLError as e:
            raise CapsError("%s is not valid YAML (%s)" % (p, str(e).splitlines()[0]))

    data = read(path)
    roles_path = os.path.join(os.path.dirname(os.path.abspath(path)), "roles.yml")
    roles_doc = read(roles_path)
    if not isinstance(roles_doc, dict) or not isinstance(roles_doc.get("roles"), dict) \
            or not roles_doc["roles"]:
        raise CapsError("%s has no roles table" % roles_path)
    roles = set(roles_doc["roles"])
    if not isinstance(data, dict):
        raise CapsError("%s is not a mapping" % path)
    if data.get("schema") != CAPS_SCHEMA:
        raise CapsError("schema must be %s, got %r" % (CAPS_SCHEMA, data.get("schema")))
    seats = data.get("seats")
    if not isinstance(seats, dict):
        raise CapsError("seats must be a mapping of role to entry")
    missing = sorted(roles - set(seats))
    if missing:
        raise CapsError("no cap for role %s of roles.yml" % ", ".join(missing))
    unknown = sorted(str(r) for r in set(seats) - roles)
    if unknown:
        raise CapsError("unknown role %s (not in roles.yml)" % ", ".join(unknown))
    for role in sorted(seats):
        entry = seats[role]
        if not isinstance(entry, dict):
            raise CapsError("seats.%s must be a mapping" % role)
        cap = entry.get("cap_tokens")
        if not _is_int(cap) or cap <= 0:
            raise CapsError("seats.%s.cap_tokens must be a positive int, got %r" % (role, cap))
        if entry.get("behaviour") not in BEHAVIOURS:
            raise CapsError("seats.%s.behaviour unknown: %r" % (role, entry.get("behaviour")))
        if entry.get("reset_scope") not in RESET_SCOPES:
            raise CapsError("seats.%s.reset_scope unknown: %r" % (role, entry.get("reset_scope")))
        if "rearm_after_compaction" in entry and not isinstance(entry["rearm_after_compaction"], bool):
            raise CapsError("seats.%s.rearm_after_compaction must be true or false, got %r"
                            % (role, entry["rearm_after_compaction"]))
    reeval = data.get("reevaluate")
    if not isinstance(reeval, list) or not all(isinstance(x, str) for x in reeval):
        raise CapsError("reevaluate must be a list of strings")
    return seats


def resolve_seat_config(caps_path, caps):
    """(caps, caps_source, refusal): caps taken through seat-config.py when seat-config.yml sits
    beside the --caps file; the file's own caps and a refusal text when the resolver refuses."""
    directory = os.path.dirname(os.path.abspath(caps_path))
    if not os.path.isfile(os.path.join(directory, "seat-config.yml")):
        return caps, "file", None
    script = os.path.join(os.environ.get("HACF_GUARD_DIR", ""), "seat-config.py")
    try:
        r = subprocess.run([sys.executable, script, "resolve", "--section", "context", "--caps",
                            os.path.abspath(caps_path), "--dir", directory, "--json"],
                           capture_output=True, text=True, timeout=GIT_TIMEOUT,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return caps, "defaults", "seat-config.py: cannot run (%s)" % e
    if r.returncode != 0:
        text = r.stderr.strip() or "seat-config.py: exited %d" % r.returncode
        return caps, "defaults", text
    try:
        seats = json.loads(r.stdout)["seats"]
        merged, changed = {}, []
        for role, entry in caps.items():
            row = dict(entry)
            for key in ("cap_tokens", "behaviour", "reset_scope"):
                cell = seats[role][key]
                row[key] = cell["value"]
                if cell["source"] != "default":
                    changed.append("%s.%s=%s" % (role, key, cell["source"]))
            merged[role] = row
    except (ValueError, KeyError, TypeError, AttributeError):
        return caps, "defaults", "seat-config.py: unreadable output"
    return merged, "resolved", changed


def parse_sampled_at(text):
    """The epoch seconds of an ISO-8601 sampledAt with a zone, or None."""
    if not isinstance(text, str):
        return None
    m = SAMPLED_AT_RE.fullmatch(text)
    if not m:
        return None
    try:
        base = datetime.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    zone = m.group(3)
    if zone == "Z":
        offset = datetime.timedelta(0)
    else:
        sign = 1 if zone[0] == "+" else -1
        offset = sign * datetime.timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6]))
    when = base.replace(tzinfo=datetime.timezone(offset))
    return when.timestamp() + (float(m.group(2)) if m.group(2) else 0.0)


def alert_minutes(caps_path):
    """unknown_alert_minutes from the --caps file when it is a positive int, else the default."""
    try:
        import yaml
        with open(caps_path, encoding="utf-8") as f:
            v = (yaml.safe_load(f) or {}).get("unknown_alert_minutes")
    except Exception:
        return UNKNOWN_ALERT_MINUTES
    return v if _is_int(v) and v > 0 else UNKNOWN_ALERT_MINUTES


def usage_dir():
    """OpenRig's context-usage directory: the env override, else $OPENRIG_HOME/state/context-usage."""
    d = os.environ.get("HACF_CONTEXT_USAGE_DIR")
    if d:
        return d
    home = os.environ.get("OPENRIG_HOME") or os.path.join(os.path.expanduser("~"), ".openrig")
    return os.path.join(home, "state", "context-usage")


def short_reason(reason):
    """A reason without its parenthesised detail (which can carry ids)."""
    return reason.split(" (")[0]


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="context-guard.sh",
        usage="context-guard.sh --rig <rig> --project-root <dir> [--project-root <dir> ...] "
              "--caps <file> [--apply] [--arm-checkpoints] [--log <file>]")
    p.add_argument("--rig", required=True)
    p.add_argument("--project-root", action="append", required=True, dest="roots")
    p.add_argument("--caps", required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--arm-checkpoints", action="store_true", dest="arm")
    p.add_argument("--log")
    args = p.parse_args(argv)   # argparse exits 2 with the usage line
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.rig):
        p.error("--rig must be a rig name")
    return args


def clean_text(value):
    """A queue or file name made safe for one log line."""
    return "".join(c if c.isprintable() else "?" for c in str(value))


def capped(items, limit, joiner=", "):
    """At most `limit` sorted names, then (+N more)."""
    names = sorted(set(clean_text(i) for i in items))
    more = len(names) - limit
    return joiner.join(names[:limit]) + (" (+%d more)" % more if more > 0 else "")


def unknown_owner(why):
    return "ownership unknown (%s)" % why


def row_tags(row, prefix):
    tags = row.get("tags")
    if not isinstance(tags, list):
        return []
    return [t[len(prefix):] for t in tags if isinstance(t, str) and t.startswith(prefix)]


def row_slice(row):
    """The row's one slice id, or None when it has no readable slice."""
    ids = row_tags(row, "slice:")
    return ids[0] if len(ids) == 1 and ids[0] else None


def frontmatter(path):
    """A SPEC.md's frontmatter mapping, or None. Parsed only: no project code ever runs."""
    try:
        import yaml
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
        if lines[0].rstrip() != "---":
            return None
        end = next(i for i in range(1, len(lines)) if lines[i].rstrip() == "---")
        data = yaml.safe_load("\n".join(lines[1:end]))
    except Exception:  # whatever is wrong with it, it proves nothing
        return None
    return data if isinstance(data, dict) else None


def resolve_slices(mains, ids):
    """{slice id: (root index, mission dir, patterns)} for the ids that resolve: SPECs with that id
    exist in exactly one root's main worktree, exactly one there, active, with a string-list scope."""
    found = {}
    for index, main in enumerate(mains):
        if main is None:
            continue
        for path in glob.glob(os.path.join(glob.escape(main), "missions", "*", "slices", "*", "SPEC.md")):
            data = frontmatter(path)
            sid = data.get("id") if data else None
            if isinstance(sid, str) and sid in ids:
                found.setdefault(sid, []).append((index, path, data))
    resolved = {}
    for sid, hits in found.items():
        if len(hits) != 1:
            continue
        index, path, data = hits[0]
        touches = data.get("hacf_touches")
        if data.get("status") != "active" or not isinstance(touches, list) \
                or not all(isinstance(t, str) for t in touches):
            continue
        parts = os.path.relpath(path, mains[index]).split(os.sep)
        mission = parts[1]
        base = "missions/%s/" % glob.escape(mission)
        book = [base + "slices/%s/**" % glob.escape(parts[3])]
        book += [base + name for name in ("SPEC.md", "PROGRESS.md", "NOTES.md", "mission.yaml")]
        resolved[sid] = (index, mission, touches + book)
    return resolved


def in_scope(path, patterns):
    if path.startswith(SPEC_ACTIVE_PREFIX):   # the spec/active rule is never attributed
        return False
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def porcelain_z_paths(out):
    """Every path of `git status --porcelain=v1 -z` (both sides of a rename), or None."""
    if not out.endswith("\0"):
        return None
    paths, fields = [], iter(out[:-1].split("\0"))
    for entry in fields:
        if len(entry) < 4 or entry[2] != " ":
            return None
        paths.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            other = next(fields, "")
            if not other:
                return None
            paths.append(other)
    return paths


class Ownership:
    """Whose the dirt is, for one reading of a dirty tree.

    dirty: [(root index, worktree, is the main worktree, paths)]; rows: the live rows of this rig's
    seats; slices: resolve_slices(); blocked: a reason that holds for every seat."""

    def __init__(self, blocked=None, dirty=(), rows=(), slices=None):
        self.blocked = blocked
        self.dirty = dirty
        self.rows = rows
        self.slices = slices or {}

    def slice_of(self, row):
        """The row's slice id when it resolves and agrees with the row's mission tag, else None."""
        sid = row_slice(row)
        if sid not in self.slices:
            return None
        mission = self.slices[sid][1]
        return sid if all(m == mission for m in row_tags(row, "mission:")) else None

    def held_in(self, index, seat):
        """{slice id: [rows]} of the slices resolving in a root that a seat other than `seat` holds."""
        held = {}
        for row in self.rows:
            sid = self.slice_of(row)
            if sid is not None and self.slices[sid][0] == index and row["destinationSession"] != seat:
                held.setdefault(sid, []).append(row)
        return held

    def source_reason(self, seat):
        """A live row this seat sourced keeps the work its own."""
        unreadable = []
        for row in sorted(self.rows, key=lambda r: str(r.get("qitemId"))):
            if row.get("sourceSession") != seat or row["destinationSession"] == seat:
                continue
            sid = self.slice_of(row)
            if sid is None:
                unreadable.append(row.get("qitemId"))
                continue
            index, _, patterns = self.slices[sid]
            if any(i == index and any(in_scope(p, patterns) for p in paths)
                   for i, _, _, paths in self.dirty):
                return "last handoff source of %s (slice %s, held by %s); its scope is dirty" % (
                    clean_text(row.get("qitemId")), clean_text(sid),
                    clean_text(row["destinationSession"]))
        if unreadable:
            return unknown_owner("source of %s; slice unreadable" % capped(unreadable, 2))
        return None

    def judge(self, seat):
        """(reason the seat is blocked or None, text to add to a restart's reason)."""
        if self.blocked is not None:
            return self.blocked, ""
        reason = self.source_reason(seat)
        if reason is not None:
            return reason, ""
        parts = []
        for index, wt, is_main, paths in self.dirty:
            held = self.held_in(index, seat) if is_main else {}
            one = next((s for s in sorted(held)
                        if all(in_scope(p, self.slices[s][2]) for p in paths)), None)
            if one is None:
                loose = [p for p in paths
                         if not any(in_scope(p, self.slices[s][2]) for s in held)]
                if loose:
                    return "uncommitted work not attributed to another seat's slice: %s in %s" % (
                        capped(loose, 3), wt), ""
                spanned = [s for s in held if any(in_scope(p, self.slices[s][2]) for p in paths)]
                return "uncommitted work spans slices %s in %s" % (capped(spanned, 3), wt), ""
            seats = set(r["destinationSession"] for r in held[one])
            count, sid = len(set(paths)), clean_text(one)
            if len(seats) == 1:
                parts.append("%d paths attributed to %s (%s, slice %s)" % (
                    count, capped(seats, 2), capped([r.get("qitemId") for r in held[one]], 2), sid))
            else:
                parts.append("%d paths attributed to %s (slice %s)" % (
                    count, capped(seats, 2, " and "), sid))
        return None, ", tree dirty: " + "; ".join(parts)


class Guard:
    def __init__(self, args, caps, caps_source="file", refusal=None, changed=None):
        self.caps_source = caps_source
        self.refusal = refusal
        self.changed = changed or []
        self.rig = args.rig
        self.apply = args.apply
        self.mode = "apply" if args.apply else "dry-run"
        self.caps = caps
        self.roots = args.roots
        self.arm = args.arm
        self.notes = {}   # canonicalSessionName -> extra decision text (the stale-sample rule)
        self.fallback_tokens = {}   # canonicalSessionName -> tokens of a fallback sample
        self.unknown_minutes = alert_minutes(args.caps)
        self.state_dir = os.path.join(os.path.expanduser("~"), ".hacf", self.rig)
        self.log_path = args.log or os.path.join(self.state_dir, "context-guard.log")
        self.lock_path = os.path.join(self.state_dir, "context-guard.lock")

    # --- output ---------------------------------------------------------------------------
    def log(self, seat, tokens, action, reason, cap=None):
        self.write("seat=%s tokens=%s max=%s action=%s reason=%s" % (
            seat or "-", "-" if tokens is None else tokens, "-" if cap is None else cap,
            action, reason))

    def write(self, rest):
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = "%s rig=%s mode=%s %s" % (ts, self.rig, self.mode, rest)
        print(line, flush=True)
        fd = os.open(self.log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(line + "\n")

    # --- rig --------------------------------------------------------------------------------
    @staticmethod
    def run(argv, timeout=RIG_TIMEOUT, env=None):
        """(returncode, stdout); returncode None when the command could not run or timed out."""
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                               stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None, ""
        return r.returncode, r.stdout

    def rig_json(self, *argv):
        code, out = self.run(["rig", *argv])
        if code != 0:
            return None
        try:
            return json.loads(out)
        except ValueError:
            return None

    def read_ps(self):
        nodes = self.rig_json("ps", "--nodes", "--rig", self.rig, "--full", "--json")
        if not isinstance(nodes, list) or not all(isinstance(n, dict) for n in nodes):
            return None
        return nodes

    # --- one seat ---------------------------------------------------------------------------
    def tokens_of(self, node):
        session = node.get("canonicalSessionName")
        if isinstance(session, str) and session in self.fallback_tokens:
            return self.fallback_tokens[session]
        usage = node.get("contextUsage")
        t = usage.get("totalInputTokens") if isinstance(usage, dict) else None
        return t if isinstance(t, int) and not isinstance(t, bool) else None

    def cap_of(self, node):
        """The seat's role cap_tokens, or None when its profile has no cap."""
        entry = self.caps.get(node.get("profile")) if isinstance(node.get("profile"), str) else None
        return entry["cap_tokens"] if entry else None

    @staticmethod
    def transcript_check(usage):
        """None when the stale sample provably still holds, else the reason it does not."""
        path, sid = usage.get("transcriptPath"), usage.get("sessionId")
        if not isinstance(path, str) or not path:
            return "transcript unknown (no transcriptPath)"
        if not isinstance(sid, str) or not sid:
            return "transcript unknown (no sessionId)"
        if os.path.basename(path) != sid + ".jsonl":
            return "transcript unknown (%s is not %s.jsonl)" % (os.path.basename(path), sid)
        sampled = parse_sampled_at(usage.get("sampledAt"))
        if sampled is None:
            return "transcript unknown (sampledAt=%s)" % usage.get("sampledAt")
        try:
            mtime = os.stat(path).st_mtime
        except OSError as e:
            return "transcript unknown (stat failed: %s)" % (e.strerror or e)
        if mtime > sampled + SAMPLE_SLACK:
            return "transcript grew since sample"
        return None

    def fallback_sample(self, node):
        """(tokens, file name) of the newest sidecar sample attributable to the seat, else None.

        Attributable: its session_id equals the seat's resumeToken (equality only; the file name
        is never trusted, so a shared folder-named sidecar counts only through its own id), it
        was sampled no earlier than lastActivityAt - SAMPLE_SLACK, and its transcript has not
        grown since (transcript_check, which stats and never reads the transcript).
        """
        token = node.get("resumeToken")
        if not isinstance(token, str) or not token:
            return None
        last = parse_sampled_at(node.get("lastActivityAt"))
        if last is None:
            return None
        directory = usage_dir()
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            return None
        best = None
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(directory, name), encoding="utf-8") as f:
                    sample = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(sample, dict) or sample.get("session_id") != token:
                continue
            sampled = parse_sampled_at(sample.get("sampled_at"))
            window = sample.get("context_window")
            tokens = window.get("total_input_tokens") if isinstance(window, dict) else None
            if sampled is None or sampled < last - SAMPLE_SLACK or not _is_int(tokens):
                continue
            if self.transcript_check({"transcriptPath": sample.get("transcript_path"),
                                      "sessionId": token,
                                      "sampledAt": sample.get("sampled_at")}) is not None:
                continue
            if best is None or sampled > best[0]:
                best = (sampled, tokens, name)
        return None if best is None else (best[1], best[2])

    def has_sample_since_launch(self, node):
        """True when the seat has a context sample taken at or after its startupCompletedAt: its
        own known contextUsage, or a sidecar whose session_id equals its resumeToken. Without a
        readable launch time any such sample counts. It reads no transcript."""
        launch = parse_sampled_at(node.get("startupCompletedAt"))

        def since_launch(text):
            sampled = parse_sampled_at(text)
            return sampled is not None and sampled >= launch

        usage = node.get("contextUsage")
        if isinstance(usage, dict) and usage.get("availability") == "known":
            if launch is None or since_launch(usage.get("sampledAt")):
                return True
        token = node.get("resumeToken")
        if not isinstance(token, str) or not token:
            return False
        directory = usage_dir()
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            return False
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(directory, name), encoding="utf-8") as f:
                    sample = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(sample, dict) or sample.get("session_id") != token:
                continue
            sampled = parse_sampled_at(sample.get("sampled_at"))
            if sampled is not None and (launch is None or sampled >= launch):
                return True
        return False

    def why_not(self, node):
        """None when the seat is a candidate, else the reason it is not."""
        if node.get("logicalId") == LEAD_ID:
            return "orch.lead is exempt"
        profile = node.get("profile")
        entry = self.caps.get(profile) if isinstance(profile, str) else None
        if entry is None:
            return "unknown: no cap for profile %s" % profile
        if entry["behaviour"] == "planned_handover":
            return "planned handover seat (never restarted)"
        session = node.get("canonicalSessionName")
        if not isinstance(session, str) or not session:
            return "unknown: no canonicalSessionName"
        self.notes.pop(session, None)
        self.fallback_tokens.pop(session, None)
        if node.get("lifecycleState") != "running":
            return "not running (lifecycleState=%s)" % node.get("lifecycleState")
        activity = node.get("agentActivity")
        if not isinstance(activity, dict):
            return "unknown: no agentActivity"
        state = activity.get("state")
        if state != "idle":
            if state in (None, "unknown") or not isinstance(state, str):
                return "unknown: agentActivity.state=%s" % state
            return "busy (agentActivity.state=%s)" % state
        if activity.get("stale") is True:
            return "unknown: agentActivity is stale"
        usage = node.get("contextUsage")
        if not isinstance(usage, dict) or usage.get("availability") != "known":
            found = self.fallback_sample(node)
            if found is None:
                return "unknown (no attributable sample)"
            tokens, base = found
            self.fallback_tokens[session] = tokens
            self.notes[session] = ", fallback sample %s" % base
        else:
            tokens = self.tokens_of(node)
            if tokens is None:
                return "unknown: no totalInputTokens"
            if usage.get("fresh") is not True:
                token = node.get("resumeToken")
                if not isinstance(token, str) or not token:
                    return "unknown: no resumeToken (cannot attribute the sample)"
                if token != usage.get("sessionId"):
                    return "unknown: sample session differs from the seat's (resumeToken)"
                problem = self.transcript_check(usage)
                if problem is not None:
                    return problem
                self.notes[session] = ", stale sample, transcript unchanged since %s" % usage["sampledAt"]
        cap = entry["cap_tokens"]
        if tokens <= cap:
            return "under the cap (%d <= %d)" % (tokens, cap)
        for key in ("pendingWorkCount", "inProgressWorkCount", "blockedWorkCount"):
            v = node.get(key)
            if not isinstance(v, int) or isinstance(v, bool):
                return "unknown: %s=%s" % (key, v)
            if v != 0:
                return "holds queue rows (%s=%d)" % (key, v)
        rows = self.rig_json("queue", "list", "-A", "--destination", session,
                             "--state", ",".join(ACTIVE_STATES), "--json")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            return "unknown: queue list unreadable"
        held = [r.get("qitemId") for r in rows
                if r.get("state") in ACTIVE_STATES and r.get("destinationSession") == session]
        if held:
            return "holds queue rows (%s)" % ",".join(str(q) for q in held)
        return None

    # --- the project roots ----------------------------------------------------------------
    def git(self, cwd, *argv):
        return self.run(["git", "-C", cwd, *argv], timeout=GIT_TIMEOUT, env=GIT_ENV)

    def worktrees(self, root):
        """(worktree paths, the first entry's path or None), or None when git cannot list them."""
        code, out = self.git(root, "worktree", "list", "--porcelain")
        if code != 0:
            return None
        paths, cur = [], None
        for line in out.splitlines() + [""]:
            if line.startswith("worktree "):
                cur = {"path": line[len("worktree "):], "skip": False}
            elif cur is not None and (line == "bare" or line.startswith("prunable")):
                cur["skip"] = True
            elif line == "" and cur is not None:
                if not cur["skip"]:
                    paths.append(cur["path"])
                cur = None
        first = out.split("\n", 1)[0]
        return paths, first[len("worktree "):] if first.startswith("worktree ") else None

    def untracked_spec_active(self, wt):
        """True when spec/active/ holds a file git does not track (the top-level
        FAILED_WORKFLOWS.md excepted), None when unreadable."""
        active = os.path.join(wt, "spec", "active")
        if not os.path.lexists(active):
            return False
        if not os.path.isdir(active) or os.path.islink(active):
            return True
        code, out = self.git(wt, "ls-files", "-z", "--", "spec/active")
        if code != 0:
            return None
        tracked = set(p for p in out.split("\0") if p)
        errors = []
        for dirpath, dirnames, filenames in os.walk(active, onerror=errors.append):
            # a symlinked directory is listed, never followed: it is an entry of its own
            entries = filenames + [d for d in dirnames if os.path.islink(os.path.join(dirpath, d))]
            for name in entries:
                rel = os.path.relpath(os.path.join(dirpath, name), wt).replace(os.sep, "/")
                if rel == EXEMPT_SPEC_FILE:
                    continue
                if rel not in tracked:
                    return True
        return None if errors else False

    def roots_problems(self, nodes):
        """(every-seat reason or None, spec-seat reason or None, Ownership or None when no worktree
        is dirty) over every root and worktree."""
        spec_only = None
        dirty, mains, unlisted = [], [], []
        for index, root in enumerate(self.roots):
            code, top = self.git(root, "rev-parse", "--show-toplevel")
            if code != 0 or not top.strip():
                return "unknown: %s" % root, None, None
            listed = self.worktrees(root)
            if listed is None or not listed[0]:
                return "unknown: %s" % root, None, None
            wts, main = listed
            mains.append(main if main in wts else None)
            if main is None:
                unlisted.append(root)
            for wt in wts:
                if not os.path.isdir(wt):
                    return "unknown: %s" % wt, None, None
                code, out = self.git(wt, "status", "--porcelain=v1", "--untracked-files=all")
                if code != 0:
                    return "unknown: %s" % wt, None, None
                if out.strip():
                    dirty.append((index, wt, wt == main))
                spec = self.untracked_spec_active(wt)
                if spec is None:
                    return "unknown: %s" % wt, None, None
                if spec and spec_only is None:
                    spec_only = "spec/active work in %s (spec seats only)" % wt
        if not dirty:
            return None, spec_only, None
        if unlisted:
            blocked = unknown_owner("worktree list unreadable: %s" % unlisted[0])
            return None, spec_only, Ownership(blocked)
        return None, spec_only, self.ownership(nodes, dirty, mains)

    def dirty_paths(self, wt):
        """The worktree's dirty paths, or None when they cannot be read."""
        try:
            code, out = self.git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        except UnicodeError:
            return None
        return porcelain_z_paths(out) if code == 0 else None

    def ownership(self, nodes, dirty, mains):
        """The Ownership of a dirty tree: the paths, each seat's live rows and their slices."""
        found = []
        for index, wt, is_main in dirty:
            paths = self.dirty_paths(wt)
            if paths is None:
                return Ownership(unknown_owner("git status unreadable: %s" % wt))
            found.append((index, wt, is_main, paths))
        rows = []
        sessions = [n.get("canonicalSessionName") for n in nodes]
        for session in dict.fromkeys(s for s in sessions if isinstance(s, str) and s):
            got = self.rig_json("queue", "list", "-A", "--destination", session,
                                "--state", ",".join(ACTIVE_STATES),
                                "--limit", str(OWNERSHIP_LIMIT), "--json")
            if not isinstance(got, list) or not all(isinstance(r, dict) for r in got):
                return Ownership(unknown_owner("queue read failed: %s" % clean_text(session)))
            if len(got) >= OWNERSHIP_LIMIT:
                return Ownership(unknown_owner("queue read truncated: %s" % clean_text(session)))
            rows += [r for r in got
                     if r.get("state") in ACTIVE_STATES and r.get("destinationSession") == session]
        sourceless = [r.get("qitemId") for r in rows if r.get("handedOffFrom")
                      and not (isinstance(r.get("sourceSession"), str) and r["sourceSession"])]
        if sourceless:
            return Ownership(unknown_owner("%s: no source" % capped(sourceless, 2)))
        ids = set(row_slice(r) for r in rows) - {None}
        return Ownership(None, found, rows, resolve_slices(mains, ids))

    @staticmethod
    def root_reason(node, problems):
        """(the roots' reason this seat may not restart or None, the restart reason's addition)."""
        every, spec_only, owner = problems
        if every is not None:
            return every, ""
        added = ""
        if owner is not None:
            reason, added = owner.judge(node.get("canonicalSessionName"))
            if reason is not None:
                return reason, ""
        logical = node.get("logicalId")
        if spec_only is not None and isinstance(logical, str) and logical.startswith(SPEC_PREFIX):
            return spec_only, ""
        return None, added

    # --- one tick ---------------------------------------------------------------------------
    # --- checkpoint watchdogs ---------------------------------------------------------------
    def arm_checkpoints(self, nodes, lead_session):
        """Ensure one active context-usage-threshold job per checkpoint seat; 1 when a register
        failed, else 0. Never updates or restarts anything; stops a job only in rearm_checkpoint."""
        seats = []
        for node in nodes:
            profile = node.get("profile")
            entry = self.caps.get(profile) if isinstance(profile, str) else None
            session = node.get("canonicalSessionName")
            if entry is None or entry["behaviour"] not in CHECKPOINT_BEHAVIOURS:
                continue
            if node.get("lifecycleState") != "running" or not isinstance(session, str) or not session:
                continue
            seats.append((node, session, entry))
        if not seats:
            return 0
        jobs = self.rig_json("watchdog", "list", "--json")
        if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
            self.log(None, None, "skip", "unknown: watchdog list unreadable")
            return 0
        rc = 0
        for node, session, entry in seats:
            cap = entry["cap_tokens"]
            tokens = self.tokens_of(node)
            ids = [str(j.get("jobId")) for j in jobs
                   if j.get("policy") == WATCHDOG_POLICY and j.get("targetSession") == session
                   and j.get("state") == "active"]
            if len(ids) == 1:
                if entry.get("rearm_after_compaction") is True:
                    job = next(j for j in jobs if str(j.get("jobId")) == ids[0])
                    if self.rearm_checkpoint(session, tokens, entry, job, lead_session):
                        rc = 1
                    continue
                self.log(session, tokens, "skip", "checkpoint armed %s" % ids[0], cap)
                continue
            if len(ids) > 1:
                self.log(session, tokens, "skip", "duplicate checkpoint jobs %s" % ",".join(ids), cap)
                continue
            if not self.apply:
                self.log(session, tokens, "would-arm", "no active checkpoint job; would register at %d"
                         % cap, cap)
                continue
            code, _ = self.run(self.register_argv(session, entry, lead_session))
            if code != 0:
                self.log(session, tokens, "failed", "watchdog register exited %s" % code, cap)
                rc = 1
            else:
                self.log(session, tokens, "arm", "registered at %d" % cap, cap)
        return rc

    @staticmethod
    def register_argv(session, entry, lead_session):
        """The `rig watchdog register` call that arms a seat's checkpoint at its role's cap."""
        cap = entry["cap_tokens"]
        return ["rig", "watchdog", "register", "--policy", WATCHDOG_POLICY,
                "--target-session", session, "--threshold-tokens", str(cap),
                "--interval-seconds", str(WATCHDOG_INTERVAL),
                "--registered-by", lead_session,
                "--message", CHECKPOINT_MESSAGES[entry["behaviour"]] % cap,
                "--json"]

    def rearm_checkpoint(self, session, tokens, entry, job, lead_session):
        """A role with rearm_after_compaction and one active job: once the job has fired and the
        seat's context has fallen below half its cap (a compaction), replace it with a new job at
        the cap, because a job fires once per occupant. This is the only place the guard stops a
        watchdog job. 1 when the stop or register failed, else 0."""
        cap = entry["cap_tokens"]
        job_id = str(job.get("jobId"))
        fired = job.get("lastFireAt")
        if not fired or tokens is None or tokens * 2 >= cap:
            self.log(session, tokens, "skip", "checkpoint armed %s" % job_id, cap)
            return 0
        half = cap // 2 if cap % 2 == 0 else cap / 2
        reason = "fired at %s; tokens %d below %s" % (fired, tokens, half)
        if not self.apply:
            self.log(session, tokens, "would-rearm", reason, cap)
            return 0
        code, _ = self.run(["rig", "watchdog", "stop", job_id, "--reason",
                            "context-guard re-arm after compaction", "--json"])
        if code != 0:
            self.log(session, tokens, "failed", "watchdog stop exited %s" % code, cap)
            return 1
        code, _ = self.run(self.register_argv(session, entry, lead_session))
        if code != 0:
            self.log(session, tokens, "failed", "watchdog register exited %s" % code, cap)
            return 1
        self.log(session, tokens, "rearm", reason, cap)
        return 0

    def send_alert(self, summary, body, marker, label):
        """Create the durable alert (rows to orch-lead and operator-agent), then the marker."""
        marker_dir = os.path.dirname(marker)
        os.makedirs(marker_dir, mode=0o700, exist_ok=True)
        fd, body_path = tempfile.mkstemp(prefix="alert-", suffix=".md", dir=self.state_dir)
        with os.fdopen(fd, "w") as f:
            f.write(body)
        try:
            ok = True
            for dest in ("orch-lead@%s" % self.rig, "operator-agent@kernel"):
                code, _ = self.run(["rig", "queue", "create", "--source", "context-guard@%s" % self.rig,
                                    "--destination", dest, "--summary", summary,
                                    "--body-file", body_path])
                if code != 0:
                    self.write("note=alert to %s failed (queue create exited %s); retrying next tick"
                               % (dest, code))
                    ok = False
            if ok:
                fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                os.close(fd)
                self.write("note=alert raised for %s" % label)
        finally:
            os.unlink(body_path)

    def alert_refusal(self):
        """Raise the durable alert for a refused seat config, once per distinct refusal text."""
        first = self.refusal.splitlines()[0]
        digest = hashlib.sha256(self.refusal.encode("utf-8")).hexdigest()
        marker = os.path.join(self.state_dir, "guard-alerts", digest)
        if os.path.exists(marker):
            return
        parts = first.split(": ", 2)
        where = "%s: %s" % (parts[0], parts[1]) if len(parts) == 3 else first
        summary = "context-guard: overrides.yml invalid (%s); running on HACF defaults" % where
        if not self.apply:
            self.write("note=would alert: %s" % summary)
            return
        body = ("The context guard refused the seat config and is running on HACF's defaults:\n\n"
                "%s\n\nFix: correct or remove the line; the guard keeps running on defaults "
                "until then.\n" % self.refusal)
        self.send_alert(summary, body, marker, digest[:12])

    def folder_samples(self, startup):
        """The names of the per-folder sidecars (<project root's basename>.json) sampled at or after
        the launch `startup`. Only sampled_at is read; a missing or bad file counts for nothing."""
        launch = parse_sampled_at(startup)
        if launch is None:
            return set()
        found = set()
        for root in self.roots:
            name = os.path.basename(os.path.normpath(root)) + ".json"
            try:
                with open(os.path.join(usage_dir(), name), encoding="utf-8") as f:
                    sampled = parse_sampled_at(json.load(f).get("sampled_at"))
            except Exception:  # unreadable, not JSON or not an object
                continue
            if sampled is not None and sampled >= launch:
                found.add(name)
        return found

    def no_sample_cause(self, seats, launches):
        """The alert's cause paragraphs for the seats with no sample since launch."""
        shared, missing, files = [], [], set()
        for seat in seats:
            names = self.folder_samples(launches.get(seat))
            (shared if names else missing).append(seat)
            files |= names
        paragraphs = []
        if missing:
            paragraphs.append((missing, (
                "No context sample since launch: OpenRig's context collector is not in these "
                "seats' status line. Under OpenRig 0.7.28 and later a custom user `statusLine` "
                "wins over the launch collector. Wrap it as OpenRig's "
                "`daemon/docs/reference/claude-status-line.md` shows (\"Feed both commands the "
                "same input\"), then check that `state/context-usage/<seat>.json` advances.")))
        if shared:
            paragraphs.append((shared, (
                "No context sample since launch: these seats' samples land in OpenRig's "
                "per-folder file %s, which carries one seat's session id, so the other seats in "
                "that folder look unsampled. This is OpenRig's shared-folder attribution "
                "(OpenRig issue #4459), not a missing collector; the status line works."
                % ", ".join("state/context-usage/" + n for n in sorted(files)))))
        mixed = len(paragraphs) > 1
        return "".join("%s%s\n\n" % ("seats: %s\n" % ", ".join(who) if mixed else "", text)
                       for who, text in paragraphs)

    def track_unknown(self, unknown, launches):
        """Record the first sight of each unknown seat; alert once per rig per UTC day when one has
        been unknown past unknown_alert_minutes. `unknown` maps a seat to why it is unknown;
        `launches` maps a seat with no sample since launch to its startupCompletedAt."""
        path = os.path.join(self.state_dir, "unknown-since.json")
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = {}
        if not isinstance(old, dict):
            old = {}
        now = datetime.datetime.now(datetime.timezone.utc)
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        state = {}
        for seat, reason in sorted(unknown.items()):
            prev = old.get(seat)
            since = prev.get("since") if isinstance(prev, dict) else None
            if parse_sampled_at(since) is None:
                since = stamp
            state[seat] = {"since": since, "reason": short_reason(reason)}
        fd, tmp = tempfile.mkstemp(prefix="unknown-since-", suffix=".tmp", dir=self.state_dir)
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
        limit = self.unknown_minutes * 60
        late = [(seat, rec) for seat, rec in state.items()
                if now.timestamp() - parse_sampled_at(rec["since"]) > limit]
        if not late:
            return
        day = now.strftime("%Y-%m-%d")
        marker = os.path.join(self.state_dir, "guard-alerts", "unknown-%s-%s" % (self.rig, day))
        if os.path.exists(marker):
            return
        if not self.apply:
            self.write("note=would alert unknown %s (%d seat(s) unknown for over %d min)"
                       % (self.rig, len(late), self.unknown_minutes))
            return
        summary = "context-guard: %d seat(s) of %s unknown for over %d min (cannot attribute a context sample)" % (
            len(late), self.rig, self.unknown_minutes)
        lines = ["- %s: %s (unknown since %s)" % (seat, rec["reason"], rec["since"]) for seat, rec in late]
        cause = self.no_sample_cause(
            [seat for seat, rec in late if rec["reason"] == NO_SAMPLE_REASON], launches)
        body = ("The context guard cannot attribute a current context sample to these seats:\n\n"
                "%s\n\nThe guard never restarts a seat it cannot attribute a sample to. A seat "
                "listed only for having no sample since its launch can still be restarted on an "
                "earlier sample that passes the stale-sample rule.\n\n%sCheck each seat's status "
                "line collector and `rig ps --nodes --full` (resumeToken vs "
                "contextUsage.sessionId). One alert per rig per UTC day.\n"
                % ("\n".join(lines), cause))
        self.send_alert(summary, body, marker, "unknown-%s-%s" % (self.rig, day))

    def tick(self):
        if "HACF_CTX_MAX" in os.environ:
            self.write("note=HACF_CTX_MAX ignored; caps come from --caps")
        if self.caps_source == "resolved":
            self.write("note=caps_source=resolved%s" % (
                " non-default: " + ",".join(self.changed) if self.changed else ""))
        elif self.caps_source == "defaults":
            self.write("note=caps_source=defaults (seat config refused: %s)"
                       % self.refusal.splitlines()[0])
            self.alert_refusal()
        nodes = self.read_ps()
        if nodes is None:
            self.log(None, None, "skip", "unknown: ps unreadable")
            return 0
        lead = next((n for n in nodes if n.get("logicalId") == LEAD_ID), None)
        lead_session = lead.get("canonicalSessionName") if lead else None
        if not isinstance(lead_session, str) or not lead_session:
            self.log(None, None, "skip", "no orch.lead")
            return 0
        armed = self.arm_checkpoints(nodes, lead_session) if self.arm else 0
        return self.restart_tick(nodes, lead_session) or armed

    def restart_tick(self, nodes, lead_session):
        candidates = []
        unknown = {}
        launches = {}
        for node in nodes:
            reason = self.why_not(node)
            seat = node.get("canonicalSessionName") or node.get("logicalId")
            if reason is None:
                candidates.append(node)
            else:
                self.log(seat if isinstance(seat, str) else None, self.tokens_of(node), "skip", reason,
                         self.cap_of(node))
                if isinstance(seat, str) and (reason.startswith("unknown") or
                                              reason.startswith("transcript unknown")):
                    unknown[seat] = reason
            # whatever why_not said (a busy seat included): in the unknown map only
            try:
                if (node.get("lifecycleState") == "running" and node.get("runtime") == "claude-code"
                        and isinstance(seat, str) and not self.has_sample_since_launch(node)):
                    unknown[seat] = NO_SAMPLE_REASON
                    launches[seat] = node.get("startupCompletedAt")
            except Exception as e:  # best effort; it never decides a restart
                self.write("note=no-sample check failed (%s: %s)" % (type(e).__name__, e))
        try:
            self.track_unknown(unknown, launches)
        except Exception as e:  # the alert is best effort; it never decides a restart
            self.write("note=unknown tracking failed (%s: %s)" % (type(e).__name__, e))
        if not candidates:
            return 0

        problems = self.roots_problems(nodes)
        kept = []
        for node in candidates:
            problem = self.root_reason(node, problems)[0]
            if problem is None:
                kept.append(node)
            else:
                self.log(node["canonicalSessionName"], self.tokens_of(node), "skip", problem,
                         self.cap_of(node))
        candidates = kept
        if not candidates:
            return 0

        candidates.sort(key=lambda n: (-self.tokens_of(n), n["canonicalSessionName"]))
        chosen, rest = candidates[0], candidates[1:]
        for node in rest:
            self.log(node["canonicalSessionName"], self.tokens_of(node), "skip", "one restart per tick",
                     self.cap_of(node))
        seat = chosen["canonicalSessionName"]
        cap = self.cap_of(chosen)

        # re-read everything right before the launch
        again = self.read_ps()
        node = next((n for n in again or [] if n.get("canonicalSessionName") == seat), None)
        if node is None:
            self.log(seat, self.tokens_of(chosen), "skip", "changed on re-read (seat not in ps)", cap)
            return 0
        reason, added = self.why_not(node), ""
        if reason is None:
            reason, added = self.root_reason(node, self.roots_problems(again))
        if reason is not None:
            self.log(seat, self.tokens_of(node), "skip", "changed on re-read (%s)" % reason,
                     self.cap_of(node))
            return 0
        tokens = self.tokens_of(node)
        cap = self.cap_of(node)
        # the preview mirrors the real launch: a live managed seat plans as launchable only with --stop
        plan = self.rig_json("seat", "launch", seat, "--fresh", "--stop", "--plan", "--json")
        if not isinstance(plan, dict) or plan.get("launchable") is not True:
            self.log(seat, tokens, "skip", "not launchable", cap)
            return 0

        why = "%d input tokens > %d, idle at a durable point%s%s" % (
            tokens, cap, self.notes.get(seat, ""), added)
        if not self.apply:
            self.log(seat, tokens, "would-restart", why, cap)
            return 0
        code, _ = self.run(["rig", "seat", "launch", seat, "--fresh", "--stop",
                            "--reason", "context-guard: " + why, "--json"])
        if code != 0:
            self.log(seat, tokens, "failed", "launch exited %s" % code, cap)
            return 1
        self.log(seat, tokens, "restart", why, cap)
        note = "context-guard: restarted %s (%d > %d) at a durable point; log %s" % (
            seat, tokens, cap, self.log_path)
        code, _ = self.run(["rig", "send", lead_session, note])
        if code != 0:
            self.log(seat, tokens, "failed", "note to %s exited %s" % (lead_session, code), cap)
            return 1
        return 0


def main(argv):
    args = parse_args(argv)
    try:
        caps = load_caps(args.caps)
    except CapsError as e:
        print("context-guard.sh: --caps %s: %s" % (args.caps, e), file=sys.stderr)
        return 2
    caps, caps_source, extra = resolve_seat_config(args.caps, caps)
    if caps_source == "defaults":
        g = Guard(args, caps, caps_source, refusal=extra)
    else:
        g = Guard(args, caps, caps_source, changed=extra or [])
    os.makedirs(g.state_dir, mode=0o700, exist_ok=True)
    log_dir = os.path.dirname(os.path.abspath(g.log_path))
    os.makedirs(log_dir, mode=0o700, exist_ok=True)

    lock_fd = os.open(g.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            g.log(None, None, "skip", "another guard run")
            return 0
        raise
    try:
        return g.tick()
    except Exception as e:  # fail closed: a bug in the guard never restarts anything
        g.log(None, None, "skip", "unknown: internal error (%s: %s)" % (type(e).__name__, e))
        return 0
    finally:
        os.close(lock_fd)


sys.exit(main(sys.argv[1:]))
PY
)

exec python3 -c "$PROG" "$@"
