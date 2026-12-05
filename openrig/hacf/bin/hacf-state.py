#!/usr/bin/env python3
"""The state tool: which files of a rig's working state a snapshot takes (hacf.state/v1).

usage: hacf-state.py plan --rig <rig> [--rules-hash]
       hacf-state.py scan --rig <rig>
       hacf-state.py init --rig <rig>
       hacf-state.py sync --rig <rig> --boundary {handoff,slice-close,mission-close,phase,manual}
       hacf-state.py push --rig <rig> [--check]
       hacf-state.py restore --rig <rig> --from <url|path> --identity <file> [--commit <sha>]
                             [--overwrite] [--drill --drill-root <dir>] [--take-lease]
       hacf-state.py restore --rig <rig> --from <url|path> --identity <file> [--commit <sha>]
                             --show-state
       hacf-state.py verify --rig <rig> --identity <file> [--commit <sha>] [--live]

`plan` resolves the rig's four roots, applies the shipped rules (state-allow.yml) and the person's
`state:` block of host.yml, and prints what a snapshot would hold:

  project   host.yml `projects.<rig>`
  hacf      $HOME/.hacf/<rig>
  rigspec   the dir of the rig's live spec, as hacf-host.py finds it; absent when there is none
  topology  <`rig config get topology.root`>/rigs/<rig>

The `rig` binary is HACF_STATE_RIG, else HACF_HOST_RIG, else `rig` on PATH.

Deny always wins and ignores case; allow is case-sensitive. Symlinks below a root are never
followed. A file's bytes are read only after it passed allow, deny and the size cap. The only file
`plan` writes is the full listing, ~/.hacf/<rig>/state-plan.txt, which also records the rules that
were hashed, so a later run can say what changed since the approved set. `last sync:` is the age of
the newest snapshot commit.

`plan --rules-hash` prints the rules hash, the difference from the approved set and whether the
hash is approved.

`scan` reads the files `plan` selects and no other, and looks for credentials with the built-in
rules (SCAN_RULES). It prints one `<root>/<path>:<line>:<rule-id>` per finding, sorted, and never
the text that matched. A line that holds `hacf-state: allow <rule-id>` suppresses that one rule on
that line; the suppression is listed with ` (allowed)` and does not count. A line may match more
than one rule, and each needs its own comment. `scan` writes no file.
Finding nothing does not prove a file holds no secret.

`init` creates the local state checkout ~/.hacf/<rig>/state-repo/ with its fixed files and hooks.
Run again on an existing checkout it changes nothing.

`sync` copies what `plan` selects into a private staging dir, adds the rig's open queue rows and
their bodies (not those whose other end is a metadata-only rig), scans all of it, and commits one
tar.gz of it, encrypted with `age` to `state.age_recipients` only, on the local `boundaries` branch.
It reads no identity, uses no network and pushes nothing. An unchanged snapshot prints `unchanged`
and makes no commit. It warns when the last fetched `LEASE` of the remote names another host.

`push` makes one commit on `main` from the newest `boundaries` tree and fetches the remote's `main`.
It refuses (exit 5, never merging) a `LEASE` that names another host, a `main` it cannot
fast-forward and a rejected push, and (exit 3 or 7) any outgoing commit that fails the history
check. Local `main` moves only after every check passed. The only ref pushed is `main`, to
`state.rigs.<rig>.remote` only, and ssh uses `deploy_key` alone: no agent identity, no user config.
`push --check` fetches and runs the history check over every commit of the remote's and the local
`main`, and pushes nothing. A commit already on the remote may carry an earlier approved rules
hash and recipient count; one that is not yet there may not.

`restore` first requires that this host's rules are approved (as `sync` does). It then clones
`--from` into ~/.hacf/<rig>/state-repo/ (or fetches it, when that checkout has the same origin) and
takes the snapshot of origin/main, or of `--commit`. It decrypts into a private
temp dir with the `--identity` file, which it only hands to `age`. Before it writes anything it
requires that the manifest is this rig's, that each root resolves here to the recorded absolute
path, that the project is at the recorded HEAD, that `rig ps` shows no running rig of that name,
that every archive member is a regular file the manifest vouches for or a known companion name,
that this host's approved rules would select every file it writes to a root (the manifest's `rules`
are not read), that none of them has a `.git` path segment, and that no existing file differs
(unless `--overwrite`). It then writes the files, runs `verify --live`, prints RESTORE.md
and OPEN-WORK.md and copies the queue files to ~/.hacf/<rig>/restored-queue/. It activates no row.
`--drill --drill-root <dir>` writes under <dir>/{project,hacf,rigspec,topology} instead, and skips
the running-rig check only.
`restore --take-lease` first runs those checks, then pushes a commit that names this host in
`LEASE`, and writes only if that push succeeded; `--from` must be `remote`. It leaves the checkout
ready for `sync` and `push` on this host.
`restore --show-state` needs no approval and writes to no root. It prints the snapshot's `state:`
block, its rules hash against this host's shipped rules, and a warning to read the block before
copying it into host.yml.

`verify` checks a snapshot of the local checkout against its manifest, and with `--live` the files
at the roots the manifest records. It prints `verify: <n> files, <m> mismatches`.

Exit codes:
  0  done
  2  usage, an unmapped rig, a host.yml or shipped-rules problem, or a step that failed
  3  `scan` or `sync` found something that is not allowed
  4  `sync`, `push` or `restore`: the rules are not approved, or `state.deny` is missing; `sync`:
     or `state.age_recipients` is missing or empty
  5  `push` or `restore --take-lease`: another host's lease, not a fast-forward, or a rejected push
  6  `restore` or `verify`: a snapshot member or a live file does not match the manifest;
     `restore`: a member the local rules would not select; `--show-state`: no readable block
  7  a `state.key_paths` path lies inside a root, or a staged file or a commit holds key material
  75 another run holds this rig's lock
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zlib
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import yaml


def _load_host() -> ModuleType:
    """The host tool beside this file, as a module; no bytecode is written beside it."""
    path = Path(__file__).resolve().parent / "hacf-host.py"
    spec = importlib.util.spec_from_file_location("hacf_host", path)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


host = _load_host()

RULES_SCHEMA = "hacf.state/v1"
RULES_FILE = Path(__file__).resolve().parent.parent / "state-allow.yml"
ROOTS = ("project", "hacf", "rigspec", "topology")
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_FINDING = 3
EXIT_NOT_APPROVED = 4
EXIT_REFUSED = 5
EXIT_MISMATCH = 6
EXIT_KEY = 7
EXIT_BUSY = 75
LISTING = "state-plan.txt"
LAST_FILES = "state-last-files.txt"
RULES_LINE = "rules-json: "
APPROVED_LINE = "approved-rules-json: "
# The one ledger file that is taken only while git does not track it: a tracked one comes with git.
LEDGER = ("project", "spec/compiled/architecture.yml")
# The only deny patterns an `allow_exact` entry lifts, and only for its own path.
RECORDS_DENIES = frozenset({"*record*", "**/*record*", "*records*", "**/*records*"})
GIT_TIMEOUT_S = 30.0
RIG_TIMEOUT_S = 60.0
STATE_KEYS = (
    "host_label",
    "deny",
    "age_recipients",
    "key_paths",
    "metadata_only_rigs",
    "rigs",
)
RIG_KEYS = ("allow", "allow_exact", "approved_rules_sha256", "remote", "deploy_key")
RECIPIENT_RE = re.compile(r"age1[0-9a-z]+")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
UNKNOWN_DIFF = "added/removed unknown: the approved rule set is not recorded on this machine"
NOT_APPROVED = "NOT APPROVED (sync and push would exit 4)"
NO_DENY = "state.deny missing (sync and push would exit 4)"

BOUNDARIES = ("handoff", "slice-close", "mission-close", "phase", "manual")
MANIFEST_SCHEMA = "hacf.state.manifest/v2"
CHECKOUT = "state-repo"
STAGING = ".state-staging"
LOCK = ".state.lock"
BRANCH = "boundaries"
CIPHER = "state.tar.age"
README = (
    b"Encrypted HACF rig state. Restore with `hacf-state.py restore`. "
    b"This repository holds ciphertext only.\n"
)
ATTRIBUTES = b"*.age binary\n"
AGE_TIMEOUT_S = 120.0
CLONE_TIMEOUT_S = 600.0
AGE_HEADER = b"age-encryption.org/v1\n"
STATE_TREE = ("LEASE", "README.md", ".gitattributes", CIPHER)
LEASE_KEYS = {"host", "rig", "since"}
ORIGIN_MAIN = "refs/remotes/origin/main"
REPO_WARN_BYTES = 500 * 1024 * 1024
SNAPSHOT = "snapshot.tar.gz"
QUEUE_COPY = "restored-queue"
ABSENT = "absent"
COMMIT_RE = re.compile(r"[0-9a-f]{4,64}")
# The companion members of a snapshot, besides one `queue/rows/<qitemId>.md` per row.
COMPANIONS = ("MANIFEST.json", "RESTORE.md", "OPEN-WORK.md", "queue/native-archive")
ROW_PREFIX = "queue/rows/"
STATE_HEADING = "## The `state:` block of host.yml"
SHOW_WARNING = (
    "This block comes from the snapshot, which anyone holding the public recipient can make. "
    "Read it before you copy it into host.yml, above all allow and allow_exact. "
    "A .git path is refused whatever it says."
)
# Without --all-rigs `rig queue list` is scoped to the caller's rig, so a run from another rig's
# seat would drop this rig's rows. The rows are filtered here instead.
QUEUE_LIST = (
    "queue",
    "list",
    "--state",
    "pending,in-progress,blocked",
    "--full",
    "--json",
    "--limit",
    "1000",
    "--all-rigs",
)
TRUNCATED = "more rows match"
QITEM_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
ROW_HEADER = (
    "qitemId",
    "sourceSession",
    "destinationSession",
    "state",
    "priority",
    "tags",
    "summary",
    "blockedOn",
    "handedOffFrom",
    "chainOfRecord",
    "humanQuestions",
    "humanAnswers",
    "tsCreated",
    "tsUpdated",
)


class Stop(Exception):
    """Lines that end the run with the exit code `code`."""

    def __init__(self, code: int, *lines: str) -> None:
        """Keep the code and each line to print."""
        super().__init__(*lines)
        self.code = code
        self.lines = lines


class Usage(Stop):
    """Lines that end the run with exit 2."""

    def __init__(self, *lines: str) -> None:
        """Keep each line to print."""
        super().__init__(EXIT_USAGE, *lines)


class Rule(NamedTuple):
    """One allow entry: a root, and a glob or (when `exact`) one path inside it."""

    root: str
    pattern: str
    exact: bool = False

    @property
    def label(self) -> str:
        """The rule as the output names it."""
        return f"{self.root}: {self.pattern}" + (" (allow_exact)" if self.exact else "")


class Entry(NamedTuple):
    """One candidate: included (`reason` is "") or excluded for `reason` under `rule`."""

    root: str
    rel: str
    reason: str
    rule: str
    path: Path
    data: bytes = b""

    @property
    def name(self) -> str:
        """`<root>/<rel>`, kept on one line."""
        return host._one_line(f"{self.root}/{self.rel}")


# ------------------------------------------------------------------------------------ patterns


def _expand(pattern: str) -> list[str]:
    """`pattern` with each `{a,b}` written out."""
    found = re.search(r"\{([^{}]*,[^{}]*)\}", pattern)
    if not found:
        return [pattern]
    head, tail = pattern[: found.start()], pattern[found.end() :]
    return [out for part in found.group(1).split(",") for out in _expand(head + part + tail)]


def _segment_regex(segment: str) -> str:
    """One path segment of a glob: `*` and `?` never cross a `/`."""
    wild = {"*": "[^/]*", "?": "[^/]"}
    return "".join(wild.get(char, re.escape(char)) for char in re.sub(r"\*+", "*", segment))


def _glob_regex(glob: str) -> str:
    """One brace-free glob as a regex over a whole `/`-separated path."""
    parts = glob.split("/")
    out = []
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == "**":
            out.append(".*" if last else "(?:[^/]*/)*")
        else:
            out.append(_segment_regex(part) + ("" if last else "/"))
    return "".join(out)


def matches(pattern: str, path: str, *, ignore_case: bool = False) -> bool:
    """Whether the glob `pattern` matches the whole of `path`."""
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return any(re.fullmatch(_glob_regex(glob), path, flags) for glob in _expand(pattern))


def _reaches(pattern: str, parts: Sequence[str]) -> bool:
    """Whether `pattern` could match something below the dir whose segments are `parts`."""
    for glob in _expand(pattern):
        wanted = glob.split("/")
        for index, name in enumerate(parts):
            if index >= len(wanted):
                break
            if wanted[index] == "**":
                return True
            if not re.fullmatch(_segment_regex(wanted[index]), name, re.DOTALL):
                break
        else:
            if len(wanted) > len(parts):
                return True
    return False


# ------------------------------------------------------------------------------- rules and host


def _inside_path(value: str) -> bool:
    """Whether `value` is a relative path that cannot leave its root."""
    return bool(value) and not value.startswith(("/", "~")) and ".." not in value.split("/")


def _rooted(items: object, key: str, problems: list[str]) -> list[tuple[str, str]]:
    """A list of `<root>: <path or glob>` entries; each bad one is reported."""
    if not isinstance(items, list):
        problems.append(f"{key}: expected a list")
        return []
    found = []
    for index, item in enumerate(items):
        where = f"{key}[{index}]"
        if not (isinstance(item, dict) and len(item) == 1):
            problems.append(f"{where}: expected <root>: <path>")
            continue
        ((root, value),) = item.items()
        if root not in ROOTS:
            problems.append(f"{where}: unknown root (one of {', '.join(ROOTS)})")
        elif not (isinstance(value, str) and _inside_path(value)):
            problems.append(f"{where}: not a path inside the root")
        else:
            found.append((root, value))
    return found


def _strings(value: object, key: str, problems: list[str]) -> list[str]:
    """A list of non-empty strings; each bad item is reported."""
    if not isinstance(value, list):
        problems.append(f"{key}: expected a list")
        return []
    for index, item in enumerate(value):
        if not (isinstance(item, str) and item):
            problems.append(f"{key}[{index}]: expected a string")
    return [item for item in value if isinstance(item, str) and item]


def check_state(state: Mapping) -> list[str]:
    """Each malformed `state.*` key as `host.yml: state.<key>: <reason>`; no value is echoed."""
    problems: list[str] = []
    for key, value in state.items():
        if key not in STATE_KEYS:
            problems.append(f"{key}: unknown key")
        elif key == "host_label":
            if not (isinstance(value, str) and value):
                problems.append("host_label: expected a string")
        elif key == "rigs":
            _check_rigs(value, problems)
        else:
            before = len(problems)
            items = _strings(value, key, problems)
            if len(problems) > before:
                continue
            for index, item in enumerate(items):
                if key == "age_recipients" and not RECIPIENT_RE.fullmatch(item):
                    problems.append(f"{key}[{index}]: not an age recipient (age1...)")
                if key == "key_paths" and not os.path.isabs(os.path.expanduser(item)):
                    problems.append(f"{key}[{index}]: not an absolute path (after ~ expansion)")
    return [host._one_line(f"host.yml: state.{problem}") for problem in problems]


def _check_rigs(value: object, problems: list[str]) -> None:
    """The `state.rigs` mapping."""
    if not isinstance(value, dict):
        problems.append("rigs: expected a mapping")
        return
    for name, entry in value.items():
        where = f"rigs.{name}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: expected a mapping")
            continue
        for key, item in entry.items():
            path = f"{where}.{key}"
            if key not in RIG_KEYS:
                problems.append(f"{path}: unknown key")
            elif key in ("allow", "allow_exact"):
                _rooted(item, path, problems)
            elif key == "approved_rules_sha256":
                if not (isinstance(item, str) and SHA256_RE.fullmatch(item)):
                    problems.append(f"{path}: expected 64 lowercase hex characters")
            elif not (isinstance(item, str) and item):
                problems.append(f"{path}: expected a string")


def load_shipped() -> dict:
    """The shipped rules of state-allow.yml."""
    try:
        data = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        raise Usage(f"{RULES_FILE.name}: cannot be read as YAML") from None
    if not (isinstance(data, dict) and data.get("schema") == RULES_SCHEMA):
        raise Usage(f"{RULES_FILE.name}: expected schema {RULES_SCHEMA}")
    return data


def load_host(rig_name: str) -> tuple[str, dict]:
    """The rig's project root and the checked `state:` block of host.yml."""
    if not host.RIG_NAME_RE.fullmatch(rig_name):
        raise Usage(f"not a rig name: {host._one_line(rig_name)}")
    config, problems = host.load_config()
    # A rule that cannot be read must not be dropped: it may be a deny.
    fatal = [p for p in problems if p.startswith(("host.yml: (top level)", "host.yml: state"))]
    state = config.get("state") or {}
    fatal += check_state(state)
    if fatal:
        raise Usage(*fatal)
    project = config["projects"].get(rig_name)
    if not project or not os.path.isabs(project):
        raise Usage(f"host.yml: projects.{rig_name}: the rig is not mapped to a project root")
    return project, state


def effective_rules(shipped: Mapping, state: Mapping, rig_name: str) -> dict:
    """The rule set the person approves, each list sorted so order never changes the hash."""
    entry = (state.get("rigs") or {}).get(rig_name) or {}

    def pairs(items: Sequence) -> list[str]:
        return sorted({f"{root}: {value}" for item in items for root, value in item.items()})

    def unique(items: Sequence) -> list[str]:
        return sorted(set(items))

    metadata = state.get("metadata_only_rigs")
    if metadata is None:
        metadata = shipped["metadata_only_rigs"]
    return {
        "allow": pairs(shipped["allow"]),
        "deny": unique(shipped["deny"]),
        "limits": dict(shipped["limits"]),
        "state_deny": unique(state["deny"]) if "deny" in state else None,
        "rig_allow": pairs(entry.get("allow", [])),
        "rig_allow_exact": pairs(entry.get("allow_exact", [])),
        "age_recipients": unique(state.get("age_recipients", [])),
        "metadata_only_rigs": unique(metadata),
    }


def canonical(rules: Mapping) -> str:
    """The bytes that are hashed."""
    return json.dumps(rules, sort_keys=True, separators=(",", ":"))


def rules_hash(rules: Mapping) -> str:
    """The rules hash (R261)."""
    return hashlib.sha256(canonical(rules).encode()).hexdigest()


def rule_changes(old: Mapping, new: Mapping) -> list[str]:
    """Each item added to and removed from the rule set `old` to make `new`."""

    def items(value: object) -> set[str]:
        if isinstance(value, dict):
            return {f"{key}={json.dumps(item)}" for key, item in value.items()}
        return set() if value is None else set(value)

    lines = []
    for section in new:
        before, after = items(old.get(section)), items(new[section])
        lines += [f"removed {section}: {host._one_line(item)}" for item in sorted(before - after)]
        lines += [f"added {section}: {host._one_line(item)}" for item in sorted(after - before)]
    return lines


# ------------------------------------------------------------------------------------ roots


@contextlib.contextmanager
def _state_rig() -> Iterator[None]:
    """Point the host tool's `rig` adapter at HACF_STATE_RIG, when it is set."""
    binary = os.environ.get("HACF_STATE_RIG")
    before = os.environ.get("HACF_HOST_RIG")
    if binary:
        os.environ["HACF_HOST_RIG"] = binary
    try:
        yield
    finally:
        if binary and before is None:
            del os.environ["HACF_HOST_RIG"]
        elif binary:
            os.environ["HACF_HOST_RIG"] = before


def resolve_roots(rig_name: str, project: str) -> tuple[dict[str, Path], dict[str, str]]:
    """The roots that resolve, and for each other root why it is absent."""
    roots = {
        "project": Path(project),
        "hacf": host._home(os.environ) / ".hacf" / rig_name,
    }
    absent = {}
    with _state_rig():
        spec, why, _ = host._live_spec_dir(rig_name)
        rc, out, _err = host.rig("config", "get", "topology.root", timeout=RIG_TIMEOUT_S)
    if spec is None:
        absent["rigspec"] = why
    else:
        roots["rigspec"] = spec
    topology = out.strip()
    if rc == 0 and os.path.isabs(topology):
        roots["topology"] = Path(topology) / "rigs" / rig_name
    else:
        absent["topology"] = f"rig config get topology.root gave no path (exit {rc})"
    return {name: roots[name] for name in ROOTS if name in roots}, absent


def key_paths_inside(key_paths: Sequence[str], roots: Mapping[str, Path]) -> list[str]:
    """The roots that hold a key path, by its name or by what it resolves to (T-K2)."""
    keys = []
    for raw in key_paths:
        path = os.path.expanduser(raw)
        keys += [Path(os.path.normpath(path)), Path(os.path.realpath(path))]
    inside = []
    for name, root in roots.items():
        spellings = (Path(os.path.normpath(root)), Path(os.path.realpath(root)))
        if any(key.is_relative_to(base) for key in keys for base in spellings):
            inside.append(name)
    return inside


# ------------------------------------------------------------------------------------ selection


def _walk(root: Path, rules: Sequence[Rule]) -> Iterator[tuple[str, str]]:
    """Every entry under `root` an allow rule could name: (rel, "file" | "symlink" | reason).

    Only dirs a rule reaches are listed, and no link below the root is followed.
    """
    pending: list[tuple[str, ...]] = [()]
    while pending:
        parts = pending.pop()
        try:
            with os.scandir(root.joinpath(*parts)) as listing:
                entries = sorted(listing, key=lambda e: e.name)
        except OSError:
            if parts:
                yield "/".join(parts), "unreadable"
            continue
        for entry in entries:
            child = (*parts, entry.name)
            rel = "/".join(child)
            named = any(rel == r.pattern if r.exact else matches(r.pattern, rel) for r in rules)
            reached = any(
                r.pattern.startswith(f"{rel}/") if r.exact else _reaches(r.pattern, child)
                for r in rules
            )
            if entry.is_symlink():
                if named or reached:  # its target is never looked at
                    yield rel, "symlink"
            elif entry.is_dir(follow_symlinks=False):
                if reached:
                    pending.append(child)
            elif named:
                yield rel, "file" if entry.is_file(follow_symlinks=False) else "not-regular"


def _denied_by(root: Path, rel: str, deny: Sequence[str], host_deny: Sequence[str]) -> list[str]:
    """The deny patterns that match, ignoring case."""
    found = [p for p in deny if matches(p, rel, ignore_case=True)]
    absolute = {os.path.normpath(root / rel), os.path.join(os.path.realpath(root), rel)}
    for pattern in host_deny:
        expanded = os.path.expanduser(pattern)
        if os.path.isabs(expanded):
            hit = any(matches(expanded, path, ignore_case=True) for path in absolute)
        else:
            hit = matches(pattern, rel, ignore_case=True)
        if hit:
            found.append(pattern)
    return found


def _git_env() -> dict[str, str]:
    """The environment of every git call: nothing inherited can redirect it to another repo."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return {**env, "GIT_OPTIONAL_LOCKS": "0"}


def _tracked(project: Path, rel: str) -> bool:
    """Whether git tracks `rel` in the project."""
    try:
        done = subprocess.run(
            ["git", "-C", str(project), "ls-files", "--error-unmatch", "--", rel],
            capture_output=True,
            env=_git_env(),
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def _no_follow(path: str, flags: int) -> int:
    """An opener that refuses a link, and never blocks on a pipe."""
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


def _bytes_refusal(data: bytes, limits: Mapping) -> tuple[str, str] | None:
    """(reason, rule) when a file's bytes break the size cap or `text_only`."""
    if len(data) > limits["max_file_kb"] * 1024:
        return "over-cap", f"max_file_kb {limits['max_file_kb']}"
    if limits["text_only"]:
        try:
            if b"\0" in data:
                raise UnicodeError
            data.decode("utf-8")
        except UnicodeError:
            return "not-text", "text_only"
    return None


def _judge(root_name: str, root: Path, rel: str, limits: Mapping) -> Entry:
    """A file that passed allow and deny: apply the caps, reading its bytes only within them."""
    path = root / rel
    cap = limits["max_file_kb"] * 1024
    over = Entry(root_name, rel, "over-cap", f"max_file_kb {limits['max_file_kb']}", path)
    try:
        if path.lstat().st_size > cap:
            return over
        with open(path, "rb", opener=_no_follow) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return Entry(root_name, rel, "not-regular", "", path)
            data = stream.read(cap + 1)
    except OSError:
        return Entry(root_name, rel, "unreadable", "", path)
    refusal = _bytes_refusal(data, limits)
    if refusal:
        return Entry(root_name, rel, *refusal, path)
    return Entry(root_name, rel, "", "", path, data)


def _allow_rules(rules: Mapping) -> list[Rule]:
    """The allow rules of an effective rule set, in order."""
    allow = []
    for section, exact in (("allow", False), ("rig_allow", False), ("rig_allow_exact", True)):
        for item in rules[section]:
            root, pattern = item.split(": ", 1)
            allow.append(Rule(root, pattern, exact))
    return allow


def _hits(allow: Sequence[Rule], root_name: str, rel: str) -> list[Rule]:
    """The allow rules of `root_name` that name `rel`."""
    return [
        r
        for r in allow
        if r.root == root_name and (rel == r.pattern if r.exact else matches(r.pattern, rel))
    ]


def _name_refusal(
    root_name: str,
    root: Path,
    rel: str,
    hits: Sequence[Rule],
    rules: Mapping,
    tracked: Callable[[], bool],
) -> tuple[str, str] | None:
    """(reason, rule) when an allowed file is refused before its bytes are looked at.

    `tracked` is asked only for the ledger.
    """
    denied = _denied_by(root, rel, rules["deny"], rules["state_deny"] or [])
    if any(r.exact for r in hits):
        denied = [p for p in denied if p.lower() not in RECORDS_DENIES]
    if denied:
        return "denied", denied[0]
    if (root_name, rel) == LEDGER and tracked():
        return "tracked", "git tracks it"
    return None


def select(roots: Mapping[str, Path], rules: Mapping) -> tuple[list[Entry], list[Rule]]:
    """Every candidate under every root, included or excluded, and the allow rules in order."""
    allow = _allow_rules(rules)
    entries = []
    for root_name, root in roots.items():
        mine = [r for r in allow if r.root == root_name]
        if not mine or not root.is_dir():
            continue
        for rel, kind in _walk(root, mine):
            hits = _hits(mine, root_name, rel)
            label = hits[0].label if hits else ""
            path = root / rel
            if kind != "file":
                entries.append(Entry(root_name, rel, kind, label, path))
                continue
            tracked = functools.partial(_tracked, root, rel)
            refusal = _name_refusal(root_name, root, rel, hits, rules, tracked)
            if refusal:
                entries.append(Entry(root_name, rel, *refusal, path))
            else:
                entry = _judge(root_name, root, rel, rules["limits"])
                entries.append(entry if entry.reason else entry._replace(rule=label))
    return sorted(entries, key=lambda e: (ROOTS.index(e.root), e.rel)), allow


def env_keys(data: bytes) -> list[str] | None:
    """The key names of every non-empty `env:` mapping in a YAML file; None when unparsed."""
    try:
        documents = list(yaml.safe_load_all(data.decode("utf-8")))
    except Exception:  # PyYAML raises more than YAMLError, and its message quotes the file
        return None
    names: set[str] = set()
    seen: set[int] = set()
    pending: list[object] = documents
    while pending:
        node = pending.pop()
        if not isinstance(node, (dict, list)) or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, list):
            pending.extend(node)
            continue
        for key, value in node.items():
            if key == "env" and isinstance(value, dict):
                names.update(str(name) for name in value)
            pending.append(value)
    return sorted(names)


# ------------------------------------------------------------------------------------ scan

# The rules are joined from fragments, so this file holds nothing a scanner would take for a key.
_DASHES = "-" * 5
_PLACEHOLDER = re.compile(r"\*+|[xX]+")


def _pattern(*parts: str) -> re.Pattern[str]:
    """One rule's regex from its fragments."""
    return re.compile("".join(parts))


# (rule-id, its patterns). A `value` group is what the rule's own check looks at.
SCAN_RULES: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "private-key-block",
        (_pattern(_DASHES, "BEGIN ", "[A-Z0-9 ]*PRIVATE", " KEY(?: BLOCK)?", _DASHES),),
    ),
    ("age-secret-key", (_pattern("AGE-SECRET", "-KEY-1", "[0-9A-Z]{58}"),)),
    ("aws-access-key-id", (_pattern(r"\b(?:AK", "IA|AS", r"IA)[0-9A-Z]{16}\b"),)),
    (
        "github-token",
        (
            _pattern(r"\bgh", r"[pousr]_[A-Za-z0-9]{36,}\b"),
            _pattern(r"\bgithub", r"_pat_[A-Za-z0-9_]{22,}\b"),
        ),
    ),
    ("gitlab-token", (_pattern(r"\bgl", r"pat-[A-Za-z0-9_-]{20,}\b"),)),
    ("slack-token", (_pattern(r"\bxo", r"x[abprs]-[A-Za-z0-9-]{10,}\b"),)),
    ("anthropic-key", (_pattern(r"\bsk-", "ant-", "[A-Za-z0-9_-]{20,}"),)),
    ("openai-key", (_pattern(r"\bsk-", "(?!ant-)(?:proj-)?", "[A-Za-z0-9_-]{20,}"),)),
    ("google-api-key", (_pattern(r"\bAI", r"za[0-9A-Za-z_-]{35}\b"),)),
    ("bearer", (_pattern(r"(?i)authorization:\s*", r"bearer\s+[A-Za-z0-9._~+/=-]{16,}"),)),
    (
        "url-credentials",  # bounded: an unbounded scheme is quadratic on a long line
        (_pattern(r"\b[a-z][a-z0-9+.-]{0,31}://", r"[^/\s:@]{1,256}:[^/\s@]{1,256}@"),),
    ),
    (
        "secret-assignment",
        (
            _pattern(
                r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b",
                r"""\s*[:=]\s*['"]?(?P<value>[^\s'"<>{}$]{8,})""",
            ),
        ),
    ),
    ("high-entropy", (_pattern(r"(?P<token>[A-Za-z0-9+/=_-]{32,})"),)),
)
_ENTROPY_CONTEXT = re.compile("key|secret|token|password", re.IGNORECASE)
_ENTROPY_BITS = 4.0
_ENTROPY_CHARS = 32
# One part of a joined name: a word in one case or capitalised, or a number.
_WORD = re.compile("[a-z]{1,20}|[A-Z][a-z]{0,19}|[A-Z]{1,20}|[0-9]{1,20}")
# Also words in a name: a time stamp and a version tag.
_STAMP_OR_TAG = re.compile("[0-9]{8}T[0-9]{4,6}Z|v[0-9]{1,6}")
# A short id inside a name; one at most, so a UUID or a longer hex run stays judged.
_HEX_PART = re.compile("[0-9a-f]{4,16}")
# Where a joined name splits. An `=` splits only before another character, so base64 padding stays.
_PART_BREAK = re.compile(r"[_-]|=(?=[^=])")
# The values of `token` that name a term, not a secret.
_LOWER_WORD = re.compile("[a-z]+")
# The one member `sync` scans value by value: the queue export is one JSON line.
_ARCHIVE = "queue/native-archive"


# What no snapshot may hold in any form, joined from fragments like the rules above.
KEY_MARKERS = tuple(
    "".join(parts).encode() for parts in (("AGE-SECRET", "-KEY-1"), ("PRIVATE ", "KEY", _DASHES))
)


class Finding(NamedTuple):
    """Where a rule matched. The matched text is deliberately not part of it."""

    path: str
    line: int
    rule: str
    allowed: bool


def _entropy(token: str) -> float:
    """Shannon entropy of `token`, in bits per character."""
    size = len(token)
    return -sum(n / size * math.log2(n / size) for n in Counter(token).values())


def _identifier_shaped(token: str) -> bool:
    """Whether `token` is a joined name: 3 or more words, of which one may be a short hex id."""
    parts = _PART_BREAK.split(token)
    # A part that is a word is never counted as hex, though digits and `cafe` are both.
    rest = [p for p in parts if not (_WORD.fullmatch(p) or _STAMP_OR_TAG.fullmatch(p))]
    return len(parts) >= 3 and len(rest) <= 1 and all(_HEX_PART.fullmatch(p) for p in rest)


def _random_looking(token: str) -> bool:
    """Whether `token` is long and mixed enough, and is not a joined name."""
    if _identifier_shaped(token):
        return False
    return len(token) >= _ENTROPY_CHARS and _entropy(token) >= _ENTROPY_BITS


def _high_entropy(token: str) -> bool:
    """Whether high-entropy reports `token`; a file path is also judged segment by segment."""
    if not _random_looking(token):
        return False
    # A path has `/` and `_` or `-`, and neither `+` nor `=`: standard base64 has no `_` or `-`,
    # and URL-safe base64 has no `/`. The token regex leaves its segments nothing else to hold.
    if "/" in token and set("_-") & set(token) and not set("=+") & set(token):
        return any(_random_looking(segment) for segment in token.split("/"))
    return True


def _not_a_value(match: re.Match[str]) -> bool:
    """Whether a secret-assignment match holds no secret: a placeholder, or `token: <word>`."""
    value = match["value"]
    if _PLACEHOLDER.fullmatch(value):
        return True
    # The match starts at its keyword.
    return match[0].lower().startswith("token") and _LOWER_WORD.fullmatch(value) is not None


def _fires(rule: str, patterns: Sequence[re.Pattern[str]], line: str) -> bool:
    """Whether `rule` matches `line`."""
    if rule == "high-entropy" and not _ENTROPY_CONTEXT.search(line):
        return False
    for pattern in patterns:
        for match in pattern.finditer(line):
            if rule == "secret-assignment" and _not_a_value(match):
                continue
            if rule == "high-entropy" and not _high_entropy(match["token"]):
                continue
            return True
    return False


def _allowed(rule: str, line: str) -> bool:
    """Whether the line carries the allow-comment for exactly this rule."""
    return re.search(rf"hacf-state: allow {re.escape(rule)}(?![\w-])", line) is not None


def _scan_text(name: str, text: str) -> list[Finding]:
    """Every finding of one text, line by line."""
    return [
        Finding(name, number, rule, _allowed(rule, line))
        for number, line in enumerate(text.split("\n"), 1)
        for rule, patterns in SCAN_RULES
        if _fires(rule, patterns, line)
    ]


def scan_paths(paths: Sequence[tuple[str, bytes]]) -> list[Finding]:
    """Every finding in a list of (display path, bytes), sorted by path, line and rule."""
    return sorted(
        finding
        for name, data in paths
        for finding in _scan_text(name, data.decode("utf-8", errors="replace"))
    )


class _Pairs(list):
    """A JSON object as its (key, value) pairs, so a repeated key hides no value."""


def _json_strings(data: bytes) -> list[tuple[str, str]]:
    """(RFC 6901 pointer, value) of every string value, in document order.

    Empty when `data` is not UTF-8 JSON or holds no string value; the caller then scans it raw.
    """
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_Pairs)
    except (ValueError, RecursionError):
        return []
    found = []
    pending: list[tuple[str, object]] = [("", document)]  # a stack, so depth costs no recursion
    while pending:
        pointer, node = pending.pop()
        if isinstance(node, str):
            found.append((pointer, node))
            continue
        if isinstance(node, _Pairs):
            items = [(key.replace("~", "~0").replace("/", "~1"), value) for key, value in node]
        elif isinstance(node, list):
            items = list(enumerate(node))
        else:
            continue
        pending += [(f"{pointer}/{key}", value) for key, value in reversed(items)]
    return found


def _member_findings(members: Mapping[str, bytes]) -> list[Finding]:
    """The findings of `sync`'s members, the native archive judged one JSON string at a time."""
    found, plain = [], []
    for name, data in members.items():
        values = _json_strings(data) if name == _ARCHIVE else []
        if not values:
            plain.append((host._one_line(name), data))
        for pointer, value in values:
            found += _scan_text(host._one_line(f"{name}#{pointer}"), value)
    return sorted(found + scan_paths(plain))


# ------------------------------------------------------------------------------------ listing


def _read_plain(path: Path) -> str:
    """A small file of ours, or "" when it is absent, a link or unreadable."""
    try:
        with open(path, "rb", opener=_no_follow) as stream:
            return stream.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def recorded_rules(listing: Path, digest: str) -> dict | None:
    """The rule set an earlier listing recorded that hashes to `digest`, else None.

    The hash is checked here, so an edited or stale record is never used.
    """
    for line in _read_plain(listing).split("\n"):
        if not line:
            break  # the header ends at the first blank line
        for prefix in (RULES_LINE, APPROVED_LINE):
            if line.startswith(prefix):
                try:
                    rules = json.loads(line[len(prefix) :])
                except (ValueError, RecursionError):
                    continue
                if isinstance(rules, dict) and rules_hash(rules) == digest:
                    return rules
    return None


def write_listing(path: Path, rules: Mapping, approved: Mapping | None, entries: list) -> None:
    """Write the full listing in place of the old one, never through a link."""
    lines = [
        "# hacf-state plan listing: local, never committed",
        f"rules-sha256: {rules_hash(rules)}",
        f"{RULES_LINE}{canonical(rules)}",
    ]
    if approved is not None:
        lines.append(f"{APPROVED_LINE}{canonical(approved)}")
    lines.append("")
    for entry in entries:
        kind = f"excluded {entry.reason}" if entry.reason else "included"
        lines.append(f"{kind} {entry.name}  [{host._one_line(entry.rule)}]")
    _write_atomic(path, "\n".join(lines) + "\n")


def _write_atomic(path: Path, text: str) -> None:
    """Replace `path` with `text`, never through a link."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="backslashreplace") as stream:
            stream.write(text)
        os.replace(temp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)


# ------------------------------------------------------------------------------------ plan


def _summary(entries: list[Entry], allow: list[Rule], rules: Mapping, last: set[str]) -> list[str]:
    """The counts-first lines, up to the rules status."""
    included = [e for e in entries if not e.reason]
    counts: dict[str, int] = {}
    for entry in included:
        counts[entry.rule] = counts.get(entry.rule, 0) + 1
    lines = [f"{host._one_line(rule.label)}  {counts.get(rule.label, 0)}" for rule in allow]
    excluded: dict[str, int] = {}
    for entry in entries:
        if entry.reason:
            excluded[entry.reason] = excluded.get(entry.reason, 0) + 1
    lines += [f"excluded {reason}  {count}" for reason, count in sorted(excluded.items())]
    total = sum(len(e.data) for e in included)
    lines.append(f"set: {len(included)} files, {total} bytes")
    if total > rules["limits"]["max_total_mb"] * 1024 * 1024:
        lines.append("TOTAL OVER CAP")
    lines += [f"NEW {e.name}" for e in included if e.name not in last]
    lines += [f"DENIED-BY-NAME {e.name}" for e in entries if e.reason == "denied"]
    lines += [f"OVER-CAP {e.name}" for e in entries if e.reason == "over-cap"]
    for entry in included:
        if entry.root == "rigspec" and entry.rel.endswith((".yml", ".yaml")):
            names = env_keys(entry.data)
            if names is None:
                lines.append(f"ENV {entry.name}: not parsed as YAML; env keys unknown")
            elif names:
                lines.append(f"ENV {entry.name}: {host._one_line(', '.join(names))}")
    return lines


def _prepare(
    rig_name: str, check: Callable[[dict, dict], None] | None = None
) -> tuple[dict, dict[str, Path], dict] | None:
    """The `state:` block, the roots and the effective rules; None when a key is inside a root.

    `check` judges the block and the rules before any root is resolved.
    """
    project, state = load_host(rig_name)
    shipped = load_shipped()
    rules = effective_rules(shipped, state, rig_name)
    if check:
        check(state, rules)
    roots, absent = resolve_roots(rig_name, project)
    inside = key_paths_inside(state.get("key_paths", []), roots)
    if inside:
        for name in inside:
            print(f"KEY PATH INSIDE ROOT: {name}")
        return None
    for name, why in absent.items():
        print(f"{name}: absent ({host._one_line(why)}); skipped", file=sys.stderr)
    for name, root in roots.items():
        if not root.is_dir():
            print(f"{name}: missing dir {host._one_line(root)}; skipped", file=sys.stderr)
    return state, roots, rules


def plan(rig_name: str, *, only_rules: bool) -> int:
    """Run `plan` (and `plan --rules-hash`)."""
    prepared = _prepare(rig_name)
    if prepared is None:
        return EXIT_KEY
    state, roots, rules = prepared
    digest = rules_hash(rules)
    wanted = ((state.get("rigs") or {}).get(rig_name) or {}).get("approved_rules_sha256")
    hacf = host._home(os.environ) / ".hacf" / rig_name
    listing = hacf / LISTING
    approved = recorded_rules(listing, wanted) if wanted else None
    if wanted == digest:
        approved = rules
    last = set(_read_plain(hacf / LAST_FILES).split("\n"))
    entries, allow = select(roots, rules)
    write_listing(listing, rules, approved, entries)
    status = NO_DENY if "deny" not in state else "approved" if wanted == digest else NOT_APPROVED
    if only_rules:
        lines = [f"rules hash: {digest}"]
        lines += [UNKNOWN_DIFF] if approved is None else rule_changes(approved, rules)
    else:
        lines = [*_summary(entries, allow, rules, last), f"rules hash: {digest}"]
    lines.append(status)
    if not only_rules:
        lines.append(f"last sync: {last_sync(hacf)}")
    print("\n".join(lines))
    return EXIT_OK


def scan(rig_name: str) -> int:
    """Run `scan` over the files `plan` includes."""
    prepared = _prepare(rig_name)
    if prepared is None:
        return EXIT_KEY
    _state, roots, rules = prepared
    entries, _allow = select(roots, rules)
    findings = scan_paths([(e.name, e.data) for e in entries if not e.reason])
    _print_findings(findings)
    return EXIT_OK if all(f.allowed for f in findings) else EXIT_FINDING


def _print_findings(findings: Sequence[Finding]) -> None:
    """One `path:line:rule-id` per finding; never what matched."""
    for finding in findings:
        mark = " (allowed)" if finding.allowed else ""
        print(f"{finding.path}:{finding.line}:{finding.rule}{mark}")


# ------------------------------------------------------------------------------------ checkout

# The hooks are written into the checkout, and stand alone: the kit may move after `init`.
PRE_COMMIT = """\
#!/usr/bin/env python3
# Installed by `hacf-state.py init`. Only ciphertext and the three fixed files are committed here.
import subprocess
import sys

TREE = ("LEASE", "README.md", ".gitattributes", "state.tar.age")
MARKERS = (b"AGE-SECRET" + b"-KEY-1", b"PRIVATE " + b"KEY" + b"-" * 5)


def git(*argv):
    return subprocess.run(["git", *argv], capture_output=True, check=True).stdout


def refuse(reason):
    sys.exit("hacf-state pre-commit: refused: " + reason)


for raw in git("diff", "--cached", "--name-only", "--no-renames", "-z").split(b"\\0"):
    name = raw.decode("utf-8", "backslashreplace")
    if not name:
        continue
    if name not in TREE:
        refuse("not a state repository path: " + repr(name))
    if not git("ls-files", "-s", "--", name):
        continue  # a deletion
    data = git("cat-file", "blob", ":" + name)
    # `state.tar.age` too: an age header does not make the rest of the file ciphertext.
    if any(marker in data for marker in MARKERS):
        refuse(name + " holds a key marker")
    if name == "state.tar.age" and not data.startswith(b"age-encryption.org/v1"):
        refuse(name + " is not an age file")
"""

PRE_PUSH = """\
#!/usr/bin/env python3
# Installed by `hacf-state.py init`. Only `main` goes out, and only to the configured remote.
import os
import sys

import yaml

RIG = "@RIG@"


def refuse(reason):
    sys.exit("hacf-state pre-push: refused: " + reason)


base = os.environ.get("XDG_CONFIG_HOME", "")
if not os.path.isabs(base):
    base = os.path.join(os.path.expanduser("~"), ".config")
try:
    with open(os.path.join(base, "hacf", "host.yml"), encoding="utf-8") as stream:
        remote = yaml.safe_load(stream)["state"]["rigs"][RIG]["remote"]
except Exception:  # an unreadable or partial config configures no remote
    remote = None
if not remote or sys.argv[2:3] != [remote]:
    refuse("the URL is not state.rigs." + RIG + ".remote of host.yml")
for line in sys.stdin:
    fields = line.split()
    if fields and (fields[0] != "refs/heads/main" or fields[2] != "refs/heads/main"):
        refuse("only refs/heads/main may be pushed")
"""


def utc_now() -> str:
    """The time as the snapshot records it."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hacf_dir(rig_name: str) -> Path:
    """~/.hacf/<rig>."""
    return host._home(os.environ) / ".hacf" / rig_name


def _run_git(
    repo: Path,
    *argv: str,
    data: bytes | None = None,
    timeout: float = GIT_TIMEOUT_S,
    ssh: str | None = None,
) -> subprocess.CompletedProcess:
    """One git command in `repo`; the caller judges the exit code.

    `ssh` is the GIT_SSH_COMMAND of a command that talks to the remote.
    """
    env = _git_env()
    if ssh:
        env |= {"GIT_SSH_COMMAND": ssh, "GIT_TERMINAL_PROMPT": "0"}
    verb = next(part for part in argv if not part.startswith("-"))
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *argv],
            input=data,
            capture_output=True,
            env=env,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Usage(f"git {verb}: {type(error).__name__}") from None


def _git_bytes(
    repo: Path,
    *argv: str,
    data: bytes | None = None,
    timeout: float = GIT_TIMEOUT_S,
    ssh: str | None = None,
) -> bytes:
    """The raw stdout of one git command in `repo`; a failure ends the run."""
    done = _run_git(repo, *argv, data=data, timeout=timeout, ssh=ssh)
    if done.returncode != 0:
        verb = next(part for part in argv if not part.startswith("-"))
        # With the deploy key in play, git's or ssh's text may name its path: it is not shown.
        why = "" if ssh else f": {host._one_line(done.stderr.decode(errors='replace').strip())}"
        raise Usage(f"git {verb} failed (exit {done.returncode}){why}")
    return done.stdout


def _git(
    repo: Path,
    *argv: str,
    data: bytes | None = None,
    timeout: float = GIT_TIMEOUT_S,
    ssh: str | None = None,
) -> str:
    """The stdout of one git command in `repo`, as stripped text."""
    out = _git_bytes(repo, *argv, data=data, timeout=timeout, ssh=ssh)
    return out.decode("utf-8", errors="replace").strip()


def _resolve(repo: Path, ref: str) -> str | None:
    """The object `ref` names, or None."""
    done = _run_git(repo, "--no-replace-objects", "rev-parse", "--verify", "-q", ref)
    return done.stdout.decode().strip() if done.returncode == 0 else None


def _is_ancestor(repo: Path, older: str, newer: str) -> bool:
    """Whether `newer` is `older` or comes after it."""
    done = _run_git(repo, "--no-replace-objects", "merge-base", "--is-ancestor", older, newer)
    if done.returncode > 1:
        raise Usage(f"git merge-base failed (exit {done.returncode})")
    return done.returncode == 0


@contextlib.contextmanager
def _rig_lock(hacf: Path) -> Iterator[None]:
    """Hold the rig's lock, or end the run with exit 75."""
    hacf.mkdir(parents=True, exist_ok=True)
    handle = os.open(hacf / LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop(EXIT_BUSY, "busy: another hacf-state run holds this rig's lock") from None
        yield
    finally:
        os.close(handle)


def init(rig_name: str) -> int:
    """Run `init`."""
    _project, state = load_host(rig_name)
    remote = ((state.get("rigs") or {}).get(rig_name) or {}).get("remote")
    hacf = _hacf_dir(rig_name)
    with _rig_lock(hacf):
        checkout = hacf / CHECKOUT
        if os.path.lexists(checkout):
            # Without its own .git, git would answer for a repository above it.
            if not (checkout / ".git").is_dir():
                raise Usage(f"{CHECKOUT}: exists and is not a state checkout")
            _git(checkout, "rev-parse", "--verify", "-q", f"refs/heads/{BRANCH}")
            print("already initialised")
            return EXIT_OK
        # Built beside its place and renamed into it, so a checkout that exists is a complete one.
        temp = Path(tempfile.mkdtemp(prefix=f"{CHECKOUT}.new.", dir=hacf))
        try:
            _fill_checkout(temp, rig_name, state.get("host_label"), remote)
            os.rename(temp, checkout)
        finally:
            if temp.exists():
                shutil.rmtree(temp)
    print("initialised")
    return EXIT_OK


def _write_hooks(repo: Path, rig_name: str) -> None:
    """The checkout's pre-commit and pre-push hooks."""
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    for name, text in (("pre-commit", PRE_COMMIT), ("pre-push", PRE_PUSH)):
        _write_atomic(hooks / name, text.replace("@RIG@", rig_name))
        (hooks / name).chmod(0o755)


def _fill_checkout(repo: Path, rig_name: str, label: str | None, remote: str | None) -> None:
    """The repository, its hooks, the one commit on `main`, `boundaries` and `origin`."""
    _git(repo, "init", "-q", "-b", "main")
    _write_hooks(repo, rig_name)
    files = {"README.md": README, ".gitattributes": ATTRIBUTES}
    if label:
        lease = {"host": label, "rig": rig_name, "since": utc_now()}
        files["LEASE"] = yaml.safe_dump(lease, sort_keys=False).encode()
    for name, data in files.items():
        (repo / name).write_bytes(data)
    _git(repo, "add", "--", *files)
    _git(repo, "commit", "-q", "-m", f"state: init {utc_now()}")
    _git(repo, "branch", BRANCH)
    if remote:
        _git(repo, "remote", "add", "origin", remote)


def last_sync(hacf: Path) -> str:
    """The age of the newest snapshot commit, or "never"."""
    checkout = hacf / CHECKOUT
    if not (checkout / ".git").is_dir():
        return "never"
    form = "--format=%ct %(trailers:key=State-Manifest,valueonly)"
    try:
        found = _git(checkout, "log", "-1", form, BRANCH).split()
    except Usage:
        return "never"
    if len(found) < 2:  # the commit `init` made holds no snapshot
        return "never"
    age = max(0, int(time.time()) - int(found[0]))
    for unit, size in (("d", 86400), ("h", 3600), ("min", 60)):
        if age >= size:
            return f"{age // size} {unit} ago"
    return f"{age} s ago"


# ------------------------------------------------------------------------------------ open work


def open_rows(rig_name: str) -> list[dict]:
    """The open queue rows with this rig on either end, by id (R263)."""
    with _state_rig():
        code, out, err = host.rig(*QUEUE_LIST, timeout=RIG_TIMEOUT_S)
    if code != 0:
        raise Usage(f"rig queue list failed (exit {code}); nothing committed")
    if TRUNCATED in err:
        raise Usage("rig queue list: the page was cut at its --limit; nothing committed")
    try:
        rows = json.loads(out)
    except (ValueError, RecursionError):
        rows = None
    if not (
        isinstance(rows, list)
        and all(isinstance(r, dict) and QITEM_RE.fullmatch(str(r.get("qitemId"))) for r in rows)
    ):
        raise Usage("rig queue list: not a list of rows; nothing committed")
    mine = [r for r in rows if any(end.endswith(f"@{rig_name}") for end in _ends(r))]
    return sorted(mine, key=lambda r: r["qitemId"])


def _ends(row: Mapping) -> tuple[str, str]:
    """The source and destination sessions of a row."""
    return str(row.get("sourceSession") or ""), str(row.get("destinationSession") or "")


def _row_file(row: Mapping) -> bytes:
    """A YAML header of the row's chain fields, then its body verbatim."""
    header = {key: row.get(key) for key in ROW_HEADER}
    text = yaml.safe_dump(header, sort_keys=False, allow_unicode=True, width=1 << 30)
    return f"---\n{text}---\n{row.get('body') or ''}".encode("utf-8", errors="replace")


def _cell(value: object) -> str:
    """One table cell."""
    return host._one_line("" if value is None else value).replace("|", "\\|")


def stage_queue(staging: Path, rig_name: str, metadata: Sequence[str]) -> tuple[dict, list[str]]:
    """Write the open work into `staging`.

    Returns:
        (the manifest's `queue` entry, the names of the files written).
    """
    records, names, body_ids = [], [], []
    table = [
        "# Open work",
        "",
        "| id | from | to | state | priority | summary | blocked on | body | new id |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in open_rows(rig_name):
        source, destination = _ends(row)
        others = {end.rpartition("@")[2] for end in (source, destination)} - {rig_name}
        record = {"id": row["qitemId"], "from": source, "to": destination}
        record |= {"state": row.get("state"), "body": None, "sha256": None}
        if not others & set(metadata):
            data = _row_file(row)
            record["body"] = f"queue/rows/{row['qitemId']}.md"
            record["sha256"] = hashlib.sha256(data).hexdigest()
            _stage(staging, record["body"], data)
            names.append(record["body"])
            body_ids.append(row["qitemId"])
        records.append(record)
        cells = [row["qitemId"], source, destination, row.get("state"), row.get("priority")]
        cells += [row.get("summary"), row.get("blockedOn"), record["body"] or "metadata only", ""]
        table.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    data = ("\n".join(table) + "\n").encode("utf-8", errors="replace")
    _stage(staging, "OPEN-WORK.md", data)
    names.append("OPEN-WORK.md")
    queue = {"native": False, "rows": records, "open_work_sha256": hashlib.sha256(data).hexdigest()}
    if body_ids:
        archive = staging / "queue" / "native-archive"
        with _state_rig():
            code, _out, _err = host.rig(
                "queue", "export", "--qitems", *body_ids, "--out", str(archive),
                timeout=RIG_TIMEOUT_S,
            )  # fmt: skip
        if code == 0 and archive.is_file() and not archive.is_symlink():
            queue["native"] = True
            names.append("queue/native-archive")
        else:  # the exit code only: its text may quote a row
            queue["export_exit"] = code
            archive.unlink(missing_ok=True)
    return queue, names


# ------------------------------------------------------------------------------------ sync


def _stage(staging: Path, name: str, data: bytes) -> None:
    """Write one new private file under `staging`."""
    path = staging / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "wb") as stream:
        stream.write(data)


@contextlib.contextmanager
def _staging(rig_name: str, hacf: Path) -> Iterator[Path]:
    """A 0700 staging dir, removed on every way out, a SIGTERM or SIGHUP included."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")

    def leave(number: int, _frame: object) -> None:
        raise SystemExit(128 + number)

    before = {number: signal.signal(number, leave) for number in (signal.SIGTERM, signal.SIGHUP)}
    path = None
    try:
        if os.path.isabs(runtime) and os.path.isdir(runtime):
            path = Path(tempfile.mkdtemp(prefix=f"hacf-state-{rig_name}-", dir=runtime))
        else:
            stale = hacf / STAGING  # left by a killed run; the rig lock is held
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
            stale.mkdir(mode=0o700)
            path = stale
        yield path
    finally:
        if path is not None:
            shutil.rmtree(path)
        for number, handler in before.items():
            signal.signal(number, handler)


def restore_text(rules: Mapping, rig_name: str, *, native: bool) -> str:
    """RESTORE.md: the reading order, the `state:` block to write and the queue steps."""

    def pairs(items: Sequence[str]) -> list[dict[str, str]]:
        return [dict([item.split(": ", 1)]) for item in items]

    entry = {
        "allow": pairs(rules["rig_allow"]),
        "allow_exact": pairs(rules["rig_allow_exact"]),
        "approved_rules_sha256": rules_hash(rules),
    }
    state = {
        "deny": rules["state_deny"],
        "age_recipients": rules["age_recipients"],
        "metadata_only_rigs": rules["metadata_only_rigs"],
        "rigs": {rig_name: entry},
    }
    block = yaml.safe_dump({"state": state}, sort_keys=False, width=1 << 30)
    if native:
        steps = [
            "Run `rig queue import --dry-run <restored-queue>/native-archive` and read its report.",
            "The rows are also in `queue/rows/`, if the import is not wanted.",
        ]
    else:
        steps = [
            "Re-create each row from `queue/rows/<id>.md` with `rig queue create --body-file`.",
            "Write each new id in the `new id` column of `OPEN-WORK.md`.",
        ]
    lines = [
        f"# Restore: {rig_name}",
        "",
        "## Read in this order",
        "",
        f"1. On the new machine, run `hacf-state.py restore --show-state --rig {rig_name} "
        "--from <url|path> --identity <file>`.",
        f"2. Read the `state:` block it prints before you copy it. {SHOW_WARNING}",
        "3. Write that block into `~/.config/hacf/host.yml`.",
        f"4. Run `hacf-state.py plan --rules-hash --rig {rig_name}` and check that it equals the "
        "hash shown.",
        f"5. Run `hacf-state.py restore --rig {rig_name} --from <url|path> --identity <file>`.",
        "6. This file, `RESTORE.md`.",
        "7. `OPEN-WORK.md`.",
        "8. `hacf/current-run.md`.",
        "9. The newest `hacf/loops/*.md`.",
        "",
        STATE_HEADING,
        "",
        "Write this into `~/.config/hacf/host.yml`, and add this machine's `host_label`,",
        "`key_paths`, `remote` and `deploy_key`.",
        "",
        "```yaml",
        block.rstrip("\n"),
        "```",
        "",
        "## Open queue rows",
        "",
        *steps,
    ]
    return "\n".join(lines) + "\n"


def build_tar(members: Mapping[str, bytes]) -> bytes:
    """A tar.gz whose bytes depend on the names and contents only."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(members):
            info = tarfile.TarInfo(name)
            info.size = len(members[name])
            info.mode = 0o644
            info.mtime = info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(members[name]))
    return gzip.compress(buffer.getvalue(), mtime=0)


def _encrypt(data: bytes, recipients: Sequence[str], out: Path) -> None:
    """`data` encrypted by `age` to the recipients only; no identity is named or read."""
    argv = ["age", *(part for r in recipients for part in ("-r", r)), "-o", str(out)]
    try:
        done = subprocess.run(
            argv, input=data, capture_output=True, timeout=AGE_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Usage(f"age: {type(error).__name__}; nothing committed") from None
    if done.returncode != 0:
        raise Usage(f"age failed (exit {done.returncode}); nothing committed")


def _approved(rig_name: str) -> Callable[[dict, dict], None]:
    """The exit 4 check of the rules hash and `state.deny` (R261)."""

    def check(state: dict, rules: dict) -> None:
        if "deny" not in state:
            raise Stop(EXIT_NOT_APPROVED, "state.deny missing in host.yml")
        entry = (state.get("rigs") or {}).get(rig_name) or {}
        if entry.get("approved_rules_sha256") != rules_hash(rules):
            raise Stop(EXIT_NOT_APPROVED, "rules not approved: see `plan --rules-hash`")

    return check


def sync(rig_name: str, boundary: str) -> int:
    """Run `sync`: stage, scan, and commit one encrypted snapshot on `boundaries`."""
    load_host(rig_name)  # a bad name or an unmapped rig makes no dir
    hacf = _hacf_dir(rig_name)
    with _rig_lock(hacf):
        prepared = _prepare(rig_name, _approved(rig_name))
        if prepared is None:
            return EXIT_KEY
        state, roots, rules = prepared
        if not rules["age_recipients"]:
            raise Stop(EXIT_NOT_APPROVED, "state.age_recipients is empty in host.yml")
        checkout = hacf / CHECKOUT
        if not (checkout / ".git").is_dir():
            raise Usage(f"{CHECKOUT}: not there; run `hacf-state.py init --rig {rig_name}` first")
        holder = _lease_holder(checkout, ORIGIN_MAIN, state.get("host_label"))
        if holder:
            print(f"warning: remote LEASE held by {holder}")
        with _staging(rig_name, hacf) as staging:
            return _snapshot(rig_name, boundary, state, roots, rules, checkout, staging)


def _snapshot(
    rig_name: str,
    boundary: str,
    state: Mapping,
    roots: Mapping[str, Path],
    rules: Mapping,
    checkout: Path,
    staging: Path,
) -> int:
    """Steps 5 to 13 of `sync`, inside the staging dir."""
    project_head = _git(roots["project"], "rev-parse", "--verify", "HEAD")
    entries = [e for e in select(roots, rules)[0] if not e.reason]
    for entry in entries:
        _stage(staging, f"{entry.root}/{entry.rel}", entry.data)
    queue, names = stage_queue(staging, rig_name, rules["metadata_only_rigs"])
    names += [f"{e.root}/{e.rel}" for e in entries]
    # Read back, so what is scanned is what is packed.
    members = {name: (staging / name).read_bytes() for name in names}
    cap = rules["limits"]["max_total_mb"]
    if sum(len(data) for data in members.values()) > cap * 1024 * 1024:
        raise Usage(f"the set with its row bodies is over max_total_mb {cap}; nothing committed")
    findings = _member_findings(members)
    if not all(f.allowed for f in findings):
        _print_findings(findings)
        return EXIT_FINDING
    if any(marker in data for data in members.values() for marker in KEY_MARKERS):
        return EXIT_KEY  # silently: nothing about key material is printed

    label = state.get("host_label")
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "rig": rig_name,
        "project_head": project_head,
        "synced_at": utc_now(),
        "host_label": label,
        "roots": {name: str(roots[name]) if name in roots else "absent" for name in ROOTS},
        "rules": rules,
        "rules_sha256": rules_hash(rules),
        "files": [
            {
                "path": e.rel,
                "root": e.root,
                "sha256": hashlib.sha256(e.data).hexdigest(),
                "size": len(e.data),
            }
            for e in entries
        ],
        "queue": queue,
    }
    # The native archive's bytes stay out: an export stamps its own time.
    content = {key: value for key, value in manifest.items() if key != "synced_at"}
    manifest["content_sha256"] = hashlib.sha256(canonical(content).encode()).hexdigest()
    members["MANIFEST.json"] = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    members["RESTORE.md"] = restore_text(rules, rig_name, native=queue["native"]).encode()
    for name in ("MANIFEST.json", "RESTORE.md"):
        _stage(staging, name, members[name])

    trailer = "--format=%(trailers:key=State-Manifest,valueonly)"
    if _git(checkout, "log", "-1", trailer, BRANCH) == manifest["content_sha256"]:
        print("unchanged")
        return EXIT_OK
    # HEAD and the index move to `boundaries`; no file of the tree is touched.
    _git(checkout, "symbolic-ref", "HEAD", f"refs/heads/{BRANCH}")
    _git(checkout, "reset", "-q")
    _encrypt(build_tar(members), rules["age_recipients"], checkout / CIPHER)
    _git(checkout, "add", "--", CIPHER)
    message = (
        f"state: {boundary} {manifest['synced_at']}\n\n"
        f"State-Rules: {manifest['rules_sha256']}\n"
        f"State-Manifest: {manifest['content_sha256']}\n"
        f"State-Host: {host._one_line(label or '(none)')}\n"
    )
    _git(checkout, "commit", "-q", "-F", "-", data=message.encode())
    taken = "".join(f"{e.name}\n" for e in entries)
    _write_atomic(_hacf_dir(rig_name) / LAST_FILES, taken)
    commit = _git(checkout, "rev-parse", "--short=12", BRANCH)
    print(f"synced: {len(entries)} files, {len(queue['rows'])} rows, commit {commit}")
    return EXIT_OK


# ------------------------------------------------------------------------------------ push

# The remote is the only compare-and-swap (R264): a fetch, a lease check, and a push of `main` that
# the remote accepts only as a fast-forward. Nothing here overrides it, joins histories or moves a
# branch backwards.


class Remote(NamedTuple):
    """The push settings of host.yml."""

    label: str
    url: str
    ssh: str


def _remote_settings(rig_name: str, state: Mapping) -> Remote:
    """The push settings, or exit 2 naming each missing key (never its value)."""
    entry = (state.get("rigs") or {}).get(rig_name) or {}
    wanted = {
        "state.host_label": state.get("host_label"),
        f"state.rigs.{rig_name}.remote": entry.get("remote"),
        f"state.rigs.{rig_name}.deploy_key": entry.get("deploy_key"),
    }
    missing = [f"host.yml: {key}: not set" for key, value in wanted.items() if not value]
    if missing:
        raise Usage(*missing)
    label, url, key = wanted.values()
    # The deploy key and nothing else: no agent identity, no user ssh config (R265).
    key = shlex.quote(os.path.expanduser(key))
    return Remote(label, url, f"ssh -i {key} -o IdentitiesOnly=yes -F /dev/null")


def _check_origin(checkout: Path, remote: Remote) -> None:
    """Exit 2 unless git would fetch from and push to exactly `remote`, rewrites applied."""
    for side in ((), ("--push",)):
        done = _run_git(checkout, "remote", "get-url", "--all", *side, "origin")
        if done.returncode != 0 or done.stdout.decode(errors="replace") != f"{remote.url}\n":
            raise Usage(f"{CHECKOUT}: the origin URL is not state.rigs.<rig>.remote of host.yml")


def _fetch_main(checkout: Path, remote: Remote) -> str | None:
    """Fetch the remote's `main`; its commit, or None when the remote has none yet."""
    done = _run_git(
        checkout,
        "fetch",
        "-q",
        "--no-tags",
        "origin",
        "main",
        timeout=CLONE_TIMEOUT_S,
        ssh=remote.ssh,
    )
    if done.returncode == 0:
        return _git(checkout, "rev-parse", "--verify", "FETCH_HEAD")
    listed = _run_git(
        checkout, "ls-remote", "origin", "refs/heads/main", timeout=CLONE_TIMEOUT_S, ssh=remote.ssh
    )
    if listed.returncode == 0 and not listed.stdout.strip():
        return None
    raise Usage(f"git fetch failed (exit {done.returncode}); nothing pushed")


def _parse_lease(data: bytes) -> dict | None:
    """A `LEASE` file's three strings, or None."""
    try:
        lease = yaml.load(data.decode("utf-8"), Loader=yaml.BaseLoader)
    except Exception:  # PyYAML raises more than YAMLError
        return None
    if not (isinstance(lease, dict) and set(lease) == LEASE_KEYS):
        return None
    return lease if all(isinstance(v, str) and v for v in lease.values()) else None


def _lease_of(repo: Path, rev: str) -> tuple[bool, str | None]:
    """(whether `rev` holds a LEASE, the host it names when it parses)."""
    done = _run_git(repo, "--no-replace-objects", "cat-file", "blob", f"{rev}:LEASE")
    if done.returncode != 0:
        return False, None
    lease = _parse_lease(done.stdout)
    return True, lease["host"] if lease else None


def _lease_holder(repo: Path, rev: str, label: str | None) -> str | None:
    """The other host `rev:LEASE` names, printable; None when the lease is ours or there is none."""
    held, name = _lease_of(repo, rev)
    if not held or (name is not None and name == label):
        return None
    return "(an unreadable LEASE)" if name is None else host._one_line(name)


def _age_stanzas(data: bytes) -> list[bytes] | None:
    """The recipient stanza types of an age file's header; None when it is not one."""
    if not data.startswith(AGE_HEADER):
        return None
    found = []
    for line in data[len(AGE_HEADER) :].split(b"\n"):
        if line.startswith(b"---"):
            return found
        if line.startswith(b"-> "):
            found.append(line.split(b" ")[1])
    return None


class Problem(NamedTuple):
    """One thing wrong with one commit; `key` when it is key material."""

    commit: str
    reason: str
    key: bool = False


def _marked(data: bytes) -> bool:
    """Whether `data` holds a key marker."""
    return any(marker in data for marker in KEY_MARKERS)


def _commit_problems(
    checkout: Path, commit: str, *, digest: str | None, recipients: int
) -> list[Problem]:
    """What is wrong with one commit (R262).

    `digest` is the rules hash an outgoing commit must carry, with one stanza per approved
    recipient. For a commit the remote already has it is None: any approval that was once current
    left a well-formed trailer and at least one recipient.
    """

    def read(*argv: str) -> bytes:
        return _git_bytes(checkout, "--no-replace-objects", *argv)

    found: list[Problem] = []

    def bad(reason: str, *, key: bool = False) -> None:
        found.append(Problem(commit, reason, key))

    raw = read("cat-file", "commit", commit)
    if _marked(raw):
        bad("key material in the commit message or header", key=True)
    header = raw.split(b"\n\n", 1)[0].split(b"\n")
    parents = [line.split()[1].decode() for line in header if line.startswith(b"parent ")]
    if len(parents) > 1:
        bad("a merge commit")
    before = _resolve(checkout, f"{parents[0]}:{CIPHER}") if parents else None
    for entry in read("ls-tree", "-r", "-t", "-z", "--full-tree", commit).split(b"\0"):
        if not entry:
            continue
        meta, raw_name = entry.split(b"\t", 1)
        mode, kind, sha = meta.decode().split()
        name = raw_name.decode("utf-8", errors="backslashreplace")
        if name not in STATE_TREE or mode != "100644":
            bad("a path that is not a state repository file")
        if kind != "blob":
            continue
        data = read("cat-file", "blob", sha)
        # Every blob, an age-headed one included: only the payload of a genuine file is ciphertext.
        marked = _marked(data)
        if marked:
            bad("key material in a file", key=True)
        if name == CIPHER and data.startswith(AGE_HEADER):
            if sha != before:  # a snapshot this commit brings
                found += _snapshot_problems(checkout, commit, data, digest, recipients)
            continue
        # Everything else is plaintext, a `state.tar.age` that is not an age file included.
        if name == CIPHER and not marked:
            bad(f"{CIPHER} is not an age file")
        if name == "README.md" and data != README:
            bad("README.md is not the fixed text")
        if name == ".gitattributes" and data != ATTRIBUTES:
            bad(".gitattributes is not the fixed text")
        if name == "LEASE" and _parse_lease(data) is None:
            bad("LEASE does not parse")
    return found


def _snapshot_problems(
    checkout: Path, commit: str, cipher: bytes, digest: str | None, recipients: int
) -> list[Problem]:
    """The checks of a commit that brings a new `state.tar.age`: its header and its trailer."""
    found = []
    stanzas = _age_stanzas(cipher)
    counted = len(stanzas or []) == recipients if digest else bool(stanzas)
    if not (counted and all(kind == b"X25519" for kind in stanzas)):
        reason = "the age header's stanzas are not one X25519 per approved recipient"
        found.append(Problem(commit, reason))
    form = "--format=%(trailers:key=State-Rules,valueonly)"
    trailer = _git(checkout, "--no-replace-objects", "log", "-1", form, commit)
    if not (trailer == digest if digest else SHA256_RE.fullmatch(trailer)):
        found.append(Problem(commit, "the State-Rules trailer is not the approved rules hash"))
    return found


def _commits(checkout: Path, *revs: str) -> list[str]:
    """The commits `revs` selects, oldest first."""
    return _git(
        checkout, "--no-replace-objects", "rev-list", "--topo-order", "--reverse", *revs, "--"
    ).split()


def _history_problems(
    checkout: Path, commits: Sequence[str], outgoing: set[str], rules: Mapping
) -> list[Problem]:
    """The history check over `commits`; those in `outgoing` need today's approval exactly."""
    digest, recipients = rules_hash(rules), len(rules["age_recipients"])
    return [
        problem
        for commit in commits
        for problem in _commit_problems(
            checkout,
            commit,
            digest=digest if commit in outgoing else None,
            recipients=recipients,
        )
    ]


def _problem_code(problems: Sequence[Problem]) -> int:
    """Print one line per problem, and return 7 for key material, else 3."""
    for problem in problems:
        print(f"{problem.commit[:12]}: {problem.reason}", file=sys.stderr)
    return EXIT_KEY if any(p.key for p in problems) else EXIT_FINDING


def _candidate(checkout: Path) -> tuple[str, str]:
    """(`main`, the commit `main` would become); no ref moves (R266)."""
    main = _resolve(checkout, "refs/heads/main")
    boundary = _resolve(checkout, f"refs/heads/{BRANCH}")
    if not (main and boundary):
        raise Usage(f"{CHECKOUT}: no main or {BRANCH} branch; run `init` first")
    tree = _git(checkout, "rev-parse", f"{boundary}^{{tree}}")
    if _git(checkout, "rev-parse", f"{main}^{{tree}}") == tree:
        return main, main
    message = _git_bytes(checkout, "cat-file", "commit", boundary).split(b"\n\n", 1)[-1]
    return main, _git(checkout, "commit-tree", tree, "-p", main, "-F", "-", data=message)


def _warn_size(checkout: Path) -> None:
    """Say so when the repository has grown past the limit."""
    total = 0
    for base, _dirs, names in os.walk(checkout / ".git"):
        for name in names:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(base, name)).st_size
    if total > REPO_WARN_BYTES:
        print(f"warning: the state repository is over {REPO_WARN_BYTES // (1024 * 1024)} MB")


def _push_main(repo: Path, remote: Remote) -> int:
    """Push `main` to `main`, and nothing else; the exit code of git."""
    return _run_git(
        repo,
        "push",
        "-q",
        "--no-follow-tags",
        "origin",
        "main:main",
        timeout=CLONE_TIMEOUT_S,
        ssh=remote.ssh,
    ).returncode


def push(rig_name: str, *, check: bool) -> int:
    """Run `push` (and `push --check`)."""
    load_host(rig_name)  # a bad name or an unmapped rig makes no dir
    hacf = _hacf_dir(rig_name)
    settings: list[Remote] = []

    def gate(state: dict, rules: dict) -> None:
        _approved(rig_name)(state, rules)
        settings.append(_remote_settings(rig_name, state))

    with _rig_lock(hacf):
        prepared = _prepare(rig_name, gate)
        if prepared is None:
            return EXIT_KEY
        rules, remote = prepared[2], settings[0]
        checkout = hacf / CHECKOUT
        if not (checkout / ".git").is_dir():
            raise Usage(f"{CHECKOUT}: not there; run `hacf-state.py init --rig {rig_name}` first")
        _check_origin(checkout, remote)
        if check:
            return _audit(checkout, remote, rules)
        return _publish(checkout, remote, rules)


def _audit(checkout: Path, remote: Remote, rules: Mapping) -> int:
    """`push --check`: the history check over every commit of both `main`s (T-K3)."""
    theirs = _fetch_main(checkout, remote)
    published = [theirs] if theirs else []
    commits = _commits(checkout, "refs/heads/main", *published)
    outgoing = set(_commits(checkout, "refs/heads/main", *(f"^{sha}" for sha in published)))
    problems = _history_problems(checkout, commits, outgoing, rules)
    code = _problem_code(problems) if problems else EXIT_OK
    print(f"check: {len(commits)} commits, {len(problems)} problems")
    return code


def _publish(checkout: Path, remote: Remote, rules: Mapping) -> int:
    """`push`, steps 5 to 11."""
    main, tip = _candidate(checkout)
    theirs = _fetch_main(checkout, remote)
    if theirs:
        holder = _lease_holder(checkout, theirs, remote.label)
        if holder:
            raise Stop(EXIT_REFUSED, f"LEASE HELD BY {holder}")
        if not _is_ancestor(checkout, theirs, tip):
            raise Stop(EXIT_REFUSED, "NOT A FAST-FORWARD")
    # A tree without our lease would take the remote's lease away.
    if _lease_of(checkout, tip) != (True, remote.label):
        raise Usage(f"the {BRANCH} tree has no LEASE naming state.host_label; nothing pushed")
    outgoing = _commits(checkout, tip, *([f"^{theirs}"] if theirs else []))
    problems = _history_problems(checkout, outgoing, set(outgoing), rules)
    if problems:
        return _problem_code(problems)
    if not outgoing:
        print("push: nothing to push")
    else:
        if tip != main:
            _git(checkout, "update-ref", "refs/heads/main", tip, main)
        code = _push_main(checkout, remote)
        if code == 1:
            raise Stop(EXIT_REFUSED, "PUSH REJECTED (the remote or a hook refused main)")
        if code != 0:
            raise Usage(f"git push failed (exit {code})")
        print(f"pushed: {len(outgoing)} commits, main {tip[:12]}")
    _warn_size(checkout)
    return EXIT_OK


# ------------------------------------------------------------------------------------ take-lease


def _lease_commit(checkout: Path, base: str, rig_name: str, label: str) -> str:
    """A commit on `base` that changes `LEASE` only; no ref moves."""
    lease = {"host": label, "rig": rig_name, "since": utc_now()}
    data = yaml.safe_dump(lease, sort_keys=False).encode()
    blob = _git(checkout, "hash-object", "-w", "--stdin", data=data)
    entries = _git_bytes(checkout, "ls-tree", "-z", base).split(b"\0")
    kept = [entry for entry in entries if entry and not entry.endswith(b"\tLEASE")]
    kept.append(f"100644 blob {blob}\tLEASE".encode())
    tree = _git(checkout, "mktree", "-z", data=b"".join(entry + b"\0" for entry in kept))
    message = f"state: lease {lease['since']}\n\nState-Host: {host._one_line(label)}\n"
    return _git(checkout, "commit-tree", tree, "-p", base, "-F", "-", data=message.encode())


def _take_lease(checkout: Path, base: str, rig_name: str, remote: Remote, scratch: Path) -> str:
    """Push a lease commit on `base`, the commit being restored from; exit 5 if the remote moved.

    The push goes out of a throwaway repository that borrows the checkout's objects, so a rejected
    push leaves no branch of the checkout to put back.
    """
    commit = _lease_commit(checkout, base, rig_name, remote.label)
    scratch.mkdir(mode=0o700)
    _git(scratch, "init", "-q", "--bare", "--template=", "-b", "main")
    objects = checkout / ".git" / "objects"
    (scratch / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (scratch / "objects" / "info" / "alternates").write_text(f"{objects}\n", encoding="utf-8")
    _git(scratch, "update-ref", "refs/heads/main", commit)
    _git(scratch, "remote", "add", "origin", remote.url)
    _check_origin(scratch, remote)
    code = _push_main(scratch, remote)
    if code != 0:
        why = "rejected" if code == 1 else f"failed (git exit {code})"
        raise Stop(EXIT_REFUSED, f"nothing written; the lease push was {why}")
    return commit


def _adopt_lease(checkout: Path, rig_name: str, commit: str) -> None:
    """Make the checkout ready for this host to `sync` and `push` from the lease commit.

    Branches only move forwards: `main` is fast-forwarded, and `boundaries` gains a commit.
    """
    _write_hooks(checkout, rig_name)
    _git(checkout, "update-ref", ORIGIN_MAIN, commit)
    main = _resolve(checkout, "refs/heads/main")
    if main is None or _is_ancestor(checkout, main, commit):
        _git(checkout, "update-ref", "refs/heads/main", commit)
    else:
        print(
            f"warning: local main holds a commit the remote does not have; move {CHECKOUT} aside "
            "and restore again before the next push",
            file=sys.stderr,
        )
    boundary = _resolve(checkout, f"refs/heads/{BRANCH}")
    if boundary:
        tree = f"{commit}^{{tree}}"
        message = f"state: lease {utc_now()}\n".encode()
        commit = _git(checkout, "commit-tree", tree, "-p", boundary, "-F", "-", data=message)
    _git(checkout, "update-ref", f"refs/heads/{BRANCH}", commit)


# ------------------------------------------------------------------------------------ restore

# A snapshot is judged as a whole before anything is written. The member checks are made here, by
# hand, so they do not depend on the Python version's tarfile extraction filter; nothing is ever
# extracted by tarfile.


def _fetch_source(hacf: Path, source: str, ssh: str | None = None) -> Path:
    """The local checkout of `source`: cloned into place, or fetched when it already has it."""
    if os.path.isdir(source):
        source = os.path.abspath(source)
    checkout = hacf / CHECKOUT
    if os.path.lexists(checkout):
        if not (checkout / ".git").is_dir():
            raise Usage(f"{CHECKOUT}: exists and is not a state checkout")
        try:
            origin = _git(checkout, "config", "--get", "remote.origin.url")
        except Usage:
            origin = None
        if origin != source:
            raise Usage(f"{CHECKOUT}: its origin is not --from; nothing fetched")
        _git(checkout, "fetch", "-q", "origin", timeout=CLONE_TIMEOUT_S, ssh=ssh)
        return checkout
    temp = Path(tempfile.mkdtemp(prefix=f"{CHECKOUT}.new.", dir=hacf))
    try:
        _git(hacf, "clone", "-q", "--", source, str(temp), timeout=CLONE_TIMEOUT_S, ssh=ssh)
        os.rename(temp, checkout)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return checkout


def _ciphertext(checkout: Path, commit: str | None) -> bytes:
    """`state.tar.age` of origin/main, or of the commit named."""
    if commit is not None and not COMMIT_RE.fullmatch(commit):
        raise Usage("--commit: not a commit sha")
    ref = commit or "refs/remotes/origin/main"
    try:
        found = _git(checkout, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
        return _git_bytes(checkout, "cat-file", "blob", f"{found}:{CIPHER}")
    except Usage:
        what = "--commit" if commit else "origin/main"
        raise Usage(f"{what}: no snapshot ({CIPHER}) there in {CHECKOUT}") from None


def _safe_name(name: str) -> bool:
    """Whether `name` is a relative path spelled one way, that cannot leave where it is put."""
    return "\0" not in name and all(part not in ("", ".", "..") for part in name.split("/"))


def _members(archive: Path) -> tuple[dict[str, bytes], list[tuple[str, str]]]:
    """The regular files of the tar.gz, and every (name, reason) that may not be extracted."""
    members: dict[str, bytes] = {}
    problems = []
    try:
        with tarfile.open(archive, mode="r:gz") as tar:
            for info in tar:
                if not _safe_name(info.name):
                    problems.append((info.name, "unsafe name"))
                elif info.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or info.sparse:
                    problems.append((info.name, "not a regular file"))
                elif info.name in members:
                    problems.append((info.name, "duplicate member"))
                else:
                    members[info.name] = tar.extractfile(info).read()
    except (tarfile.TarError, OSError, EOFError, ValueError, zlib.error):
        problems.append((SNAPSHOT, "not a readable tar.gz"))
    return members, problems


def _open_snapshot(
    cipher: bytes, identity: str, staging: Path
) -> tuple[dict, dict[str, bytes], list[tuple[str, str]]]:
    """Decrypt into `staging` and read it: the manifest, the members and the member problems.

    The identity path is only handed to `age`; its output is never shown, as it may name the path.
    """
    archive = staging / SNAPSHOT
    argv = ["age", "-d", "-i", identity, "-o", str(archive)]
    try:
        done = subprocess.run(
            argv, input=cipher, capture_output=True, timeout=AGE_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Usage(f"age: {type(error).__name__}; nothing written") from None
    if done.returncode != 0:
        raise Usage(f"age failed (exit {done.returncode}); nothing written")
    members, problems = _members(archive)
    try:
        manifest = json.loads(members["MANIFEST.json"])
    except (KeyError, ValueError, RecursionError):
        manifest = None
    if not isinstance(manifest, dict):
        problems.append(("MANIFEST.json", "missing or not readable"))
        raise Stop(EXIT_MISMATCH, *_problem_lines(problems))
    return manifest, members, problems


def _problem_lines(problems: Sequence[tuple[str, str]]) -> list[str]:
    """One `<reason>: <name>` line per problem."""
    return [f"{reason}: {host._one_line(name)}" for name, reason in problems]


def _check_manifest(manifest: Mapping, rig_name: str) -> None:
    """Exit 2 for a manifest of another schema or another rig."""
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise Usage(f"manifest: schema is not {MANIFEST_SCHEMA}")
    if manifest.get("rig") != rig_name:
        raise Usage("manifest: rig is not --rig")


def _listed(manifest: Mapping) -> tuple[list[tuple[str, str, str]], dict[str, object]]:
    """The manifest's files as (root, path, sha256), and the sha256 of every member it hashes."""
    try:
        files = [(f["root"], f["path"], f["sha256"]) for f in manifest["files"]]
        queue = manifest["queue"]
        hashed = {r["body"]: r["sha256"] for r in queue["rows"] if r["body"]}
        if queue.get("open_work_sha256"):
            hashed["OPEN-WORK.md"] = queue["open_work_sha256"]
        hashed.update({f"{root}/{path}": digest for root, path, digest in files})
        if not all(isinstance(part, str) for entry in files for part in entry):
            raise TypeError
    except (KeyError, TypeError, AttributeError):
        line = "MANIFEST.json: its file or queue list is malformed"
        raise Stop(EXIT_MISMATCH, line) from None
    return files, hashed


def _companion(name: str) -> bool:
    """Whether `name` is a member that is not a root file, spelled as `sync` writes it."""
    if name in COMPANIONS:
        return True
    row = name.removeprefix(ROW_PREFIX).removesuffix(".md")
    return name == f"{ROW_PREFIX}{row}.md" and QITEM_RE.fullmatch(row) is not None


def _check_members(manifest: Mapping, members: Mapping[str, bytes]) -> list[tuple[str, str]]:
    """Every (name, reason) for which the manifest does not vouch for what the tar holds."""
    files, hashed = _listed(manifest)
    roots = _recorded_roots(manifest)
    problems = []
    for root, path, _digest in files:
        name = f"{root}/{path}"
        if root not in ROOTS or not _safe_name(path) or roots.get(root) in (None, ABSENT):
            problems.append((name, "not a path inside a recorded root"))
    listed = {f"{root}/{path}" for root, path, _digest in files}
    for name, data in members.items():
        if name in hashed and hashlib.sha256(data).hexdigest() != hashed[name]:
            problems.append((name, "sha256 differs"))
        if name not in listed and not _companion(name):
            why = "not a companion name" if name in hashed else "not in the manifest"
            problems.append((name, why))
    problems += [(name, "missing from the snapshot") for name in hashed if name not in members]
    for name in members:
        parts = name.split("/")
        if any("/".join(parts[:end]) in members for end in range(1, len(parts))):
            problems.append((name, "below another file"))
    return problems


def _in_commit(repo: Path, commit: str, rel: str) -> bool:
    """Whether the tree of `commit` holds `rel`; a git failure ends the run."""
    return bool(_git(repo, "ls-tree", "--name-only", commit, "--", rel))


def _member_refusal(
    root_name: str,
    root: Path,
    rel: str,
    data: bytes,
    rules: Mapping,
    allow: Sequence[Rule],
    head: str,
) -> str:
    """Why this host would not take `root_name/rel` into a snapshot, or "".

    `root` is where the file would go. The `.git` refusal comes first and no rule lifts it. The
    ledger counts as tracked when the index or `head` holds it.
    """
    if any(part.lower() == ".git" for part in rel.split("/")):
        return "a .git path segment"
    hits = _hits(allow, root_name, rel)
    if not hits:
        return "no allow rule names it"

    def tracked() -> bool:
        return _tracked(root, rel) or _in_commit(root, head, rel)

    refusal = _name_refusal(root_name, root, rel, hits, rules, tracked)
    refusal = refusal or _bytes_refusal(data, rules["limits"])
    return refusal[0] if refusal else ""


def _guard(
    files: Mapping[str, tuple[str, str]],
    members: Mapping[str, bytes],
    roots: Mapping[str, Path],
    rules: Mapping,
    head: str,
) -> list[tuple[str, str]]:
    """Every (name, reason) for which a file bound for a root is refused by the local rules."""
    allow = _allow_rules(rules)
    over = sum(len(members[name]) for name in files) > rules["limits"]["max_total_mb"] * 1024 * 1024
    refused = []
    for name, (root, rel) in files.items():
        why = _member_refusal(root, roots[root], rel, members[name], rules, allow, head)
        if why or over:
            refused.append((name, why or "over-cap"))
    return refused


def _check_target(
    manifest: Mapping, rig_name: str, project: str, drill_root: Path | None
) -> dict[str, Path]:
    """The roots to write to, once this host is the one the snapshot may be restored on."""
    _check_manifest(manifest, rig_name)
    if drill_root:
        roots = {name: drill_root / name for name in ROOTS}
    else:
        roots, _absent = resolve_roots(rig_name, project)
        recorded = _recorded_roots(manifest)
        for name in ROOTS:
            wanted = recorded.get(name)
            if name == "rigspec" and wanted == ABSENT:
                continue
            if name not in roots or str(roots[name]) != wanted:
                raise Usage(f"root {name}: does not resolve here to the path the manifest records")
    try:
        head = _git(roots["project"], "rev-parse", "--verify", "HEAD")
    except Usage:
        raise Usage("project_head: the project's HEAD cannot be read") from None
    if head != manifest.get("project_head"):
        raise Usage("project_head: the project is not at the commit the snapshot records")
    if not drill_root:
        with _state_rig():
            running, why = host.running_rigs()
        if running is None:
            raise Usage(f"rig ps: cannot tell whether the rig is running: {host._one_line(why)}")
        if rig_name in running:
            raise Usage(f"the rig {rig_name} is running; nothing written")
    return roots


def _blocked(base: Path, rel: str) -> bool:
    """Whether `base/rel` goes through a link or holds anything but a regular file."""
    if os.path.lexists(base) and not base.is_dir():
        return True
    path = base
    parts = rel.split("/")
    for index, part in enumerate(parts):
        path /= part
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            return False
        except OSError:
            return True
        if not (stat.S_ISREG(mode) if index == len(parts) - 1 else stat.S_ISDIR(mode)):
            return True
    return False


def _current(path: Path) -> bytes | None:
    """The bytes at `path`, None when nothing is there or it cannot be read."""
    try:
        with open(path, "rb", opener=_no_follow) as stream:
            return stream.read()
    except OSError:
        return None


def _make_dirs(path: Path) -> None:
    """`path` and its missing parents, each new one 0700."""
    missing = []
    while not path.is_dir():
        missing.append(path)
        path = path.parent
    for new in reversed(missing):
        new.mkdir(mode=0o700)
        new.chmod(0o700)


def _put(path: Path, data: bytes) -> None:
    """Replace `path` with `data` atomically; the new file is private."""
    _make_dirs(path.parent)
    handle, temp = tempfile.mkstemp(prefix=".hacf-restore.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)


def _put_named(base: Path, rel: str, name: str, data: bytes) -> None:
    """`_put`, with a failure ending the run by the snapshot's name for the file."""
    try:
        _put(base / rel, data)
    except OSError as error:
        why = type(error).__name__
        raise Usage(f"write failed ({why}) at {name}; the restore is incomplete") from None


def _to_write(
    files: Sequence[tuple[Path, str, str, bytes]],
    queue: Sequence[tuple[Path, str, str, bytes]],
    *,
    overwrite: bool,
) -> list[tuple[Path, str, str, bytes]]:
    """Judge every destination; the files still to be written, each (base, rel, name, data).

    The queue copies are judged here with the files, and written by the caller: they are this
    tool's own scratch, so an older copy there is replaced.
    """
    unsafe = [name for base, rel, name, _data in (*files, *queue) if _blocked(base, rel)]
    if unsafe:
        raise Usage("nothing written; a link or a non-file is in the way of:", *unsafe)
    todo, differing = [], []
    for base, rel, name, data in files:
        if os.path.lexists(base / rel):
            if _current(base / rel) == data:
                continue
            differing.append(name)
        todo.append((base, rel, name, data))
    if differing and not overwrite:
        raise Usage("nothing written; these files differ (--overwrite replaces them):", *differing)
    return todo


def _recorded_roots(manifest: Mapping) -> Mapping:
    """The manifest's `roots` mapping; empty when it has none."""
    roots = manifest.get("roots")
    return roots if isinstance(roots, dict) else {}


def _live(manifest: Mapping, roots: Mapping[str, object]) -> list[tuple[str, str]]:
    """Every manifest file that is not at its root with the recorded sha256."""
    problems = []
    for root, rel, digest in _listed(manifest)[0]:
        name = f"{root}/{rel}"
        base = str(roots.get(root) or "")
        data = None
        if os.path.isabs(base) and _safe_name(rel) and not _blocked(Path(base), rel):
            data = _current(Path(base) / rel)
        if data is None:
            problems.append((name, "no readable file at its root"))
        elif hashlib.sha256(data).hexdigest() != digest:
            problems.append((name, "live file differs"))
    return problems


def _report(manifest: Mapping, problems: Sequence[tuple[str, str]]) -> int:
    """The `verify:` line, each problem on stderr, and the exit code."""
    for line in _problem_lines(problems):
        print(line, file=sys.stderr)
    wrong = len({name for name, _reason in problems})
    print(f"verify: {len(_listed(manifest)[0])} files, {wrong} mismatches")
    return EXIT_MISMATCH if wrong else EXIT_OK


def restore(
    rig_name: str,
    source: str,
    identity: str,
    *,
    commit: str | None,
    overwrite: bool,
    drill_root: Path | None,
    take_lease: bool = False,
) -> int:
    """Run `restore`."""
    project, state = load_host(rig_name)  # a bad name or an unmapped rig makes no dir
    remote = None
    if take_lease:
        if drill_root:
            raise Usage("--take-lease cannot go with --drill: a drill leaves the lease alone")
        remote = _remote_settings(rig_name, state)
        if source != remote.url:
            raise Usage("--take-lease: --from is not state.rigs.<rig>.remote of host.yml")
    # The local approved rules judge every member: without them nothing is fetched.
    rules = effective_rules(load_shipped(), state, rig_name)
    _approved(rig_name)(state, rules)
    hacf = _hacf_dir(rig_name)
    with _rig_lock(hacf):
        checkout = _fetch_source(hacf, source, remote.ssh if remote else None)
        base = None
        if remote:
            _check_origin(checkout, remote)
            # The lease is a compare-and-swap against the commit that is read here.
            base = _git(checkout, "rev-parse", "--verify", ORIGIN_MAIN)
        cipher = _ciphertext(checkout, commit)
        with _staging(rig_name, hacf) as staging:
            manifest, members, problems = _open_snapshot(cipher, identity, staging)
            roots = _check_target(manifest, rig_name, project, drill_root)
            problems += _check_members(manifest, members)
            if problems:
                raise Stop(EXIT_MISMATCH, "nothing written", *_problem_lines(problems))
            bound = {f"{root}/{rel}": (root, rel) for root, rel, _digest in _listed(manifest)[0]}
            refused = _guard(bound, members, roots, rules, manifest["project_head"])
            if refused:
                raise Stop(EXIT_MISMATCH, "nothing written", *_problem_lines(refused))
            files = [
                (roots[root], rel, f"{root}/{rel}", members[f"{root}/{rel}"])
                for root, rel, _digest in _listed(manifest)[0]
            ]
            # The queue copies live in the hacf root, so a drill puts them in the drill's.
            kept = roots["hacf"] if drill_root else hacf
            queue = [
                (kept, f"{QUEUE_COPY}/{name.removeprefix('queue/')}", name, data)
                for name, data in members.items()
                if name.startswith("queue/")
            ]
            todo = _to_write(files, queue, overwrite=overwrite)
            if remote:
                scratch = staging / "lease.git"
                taken = _take_lease(checkout, base, rig_name, remote, scratch)
                _adopt_lease(checkout, rig_name, taken)
            for entry in todo:
                _put_named(*entry)
            code = _report(manifest, _live(manifest, roots))
            for name in ("RESTORE.md", "OPEN-WORK.md"):
                print(members.get(name, b"").decode("utf-8", errors="replace"))
            for entry in queue:
                _put_named(*entry)
    return code


def _state_block(data: bytes | None, rig_name: str) -> tuple[str, str]:
    """RESTORE.md's `state:` block as written, and its rules hash on this host; else exit 6.

    Only printable ASCII is shown, which is all `sync` writes: a block cannot hide or reorder a
    line on the terminal where it is read before it is approved.
    """
    shipped = load_shipped()
    try:
        lines = data.decode("utf-8").split("\n")
        start = lines.index("```yaml", lines.index(STATE_HEADING)) + 1
        block = "\n".join(lines[start : lines.index("```", start)])
        if not all(char == "\n" or " " <= char <= "~" for char in block):
            raise ValueError
        document = yaml.safe_load(block)
        if set(document) != {"state"} or check_state(document["state"]):
            raise ValueError
        digest = rules_hash(effective_rules(shipped, document["state"], rig_name))
    except Exception:  # the text is anyone's, and no error text may quote it
        why = "state block: RESTORE.md holds none that can be read; nothing shown"
        raise Stop(EXIT_MISMATCH, why) from None
    return block, digest


def show_state(rig_name: str, source: str, identity: str, *, commit: str | None) -> int:
    """Run `restore --show-state`: print the snapshot's `state:` block, and write to no root."""
    load_host(rig_name)
    hacf = _hacf_dir(rig_name)
    with _rig_lock(hacf):
        cipher = _ciphertext(_fetch_source(hacf, source), commit)
        with _staging(rig_name, hacf) as staging:
            _manifest, members, problems = _open_snapshot(cipher, identity, staging)
            if problems:
                why = "state block: not shown; the snapshot has members that may not be extracted"
                raise Stop(EXIT_MISMATCH, why)
            block, digest = _state_block(members.get("RESTORE.md"), rig_name)
    print(f"{block}\nlocal rules hash: {digest}\n{SHOW_WARNING}")
    return EXIT_OK


def verify(rig_name: str, identity: str, *, commit: str | None, live: bool) -> int:
    """Run `verify` on a snapshot of the local checkout."""
    load_host(rig_name)
    hacf = _hacf_dir(rig_name)
    with _rig_lock(hacf):
        checkout = hacf / CHECKOUT
        if not (checkout / ".git").is_dir():
            raise Usage(f"{CHECKOUT}: not there; `restore` or `init` makes it")
        cipher = _ciphertext(checkout, commit)
        with _staging(rig_name, hacf) as staging:
            manifest, members, problems = _open_snapshot(cipher, identity, staging)
            _check_manifest(manifest, rig_name)
            problems += _check_members(manifest, members)
            if live:
                problems += _live(manifest, _recorded_roots(manifest))
            return _report(manifest, problems)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run the verb."""
    parser = argparse.ArgumentParser(
        prog="hacf-state.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    verbs = parser.add_subparsers(dest="verb", required=True)
    planner = verbs.add_parser("plan", help="the dry run: what a snapshot would hold")
    planner.add_argument("--rig", required=True)
    planner.add_argument("--rules-hash", action="store_true", help="only the rules hash status")
    scanner = verbs.add_parser("scan", help="look for credentials in what plan selects")
    scanner.add_argument("--rig", required=True)
    maker = verbs.add_parser("init", help="create the local state checkout and its hooks")
    maker.add_argument("--rig", required=True)
    syncer = verbs.add_parser("sync", help="commit an encrypted snapshot on the local branch")
    syncer.add_argument("--rig", required=True)
    syncer.add_argument("--boundary", required=True, choices=BOUNDARIES)
    pusher = verbs.add_parser("push", help="push one snapshot commit to the remote's main")
    pusher.add_argument("--rig", required=True)
    pusher.add_argument("--check", action="store_true", help="only check the history")
    restorer = verbs.add_parser("restore", help="write a snapshot back to its roots")
    restorer.add_argument("--rig", required=True)
    restorer.add_argument("--from", dest="source", required=True, help="a git URL or a path")
    restorer.add_argument("--identity", required=True, help="the age identity file")
    restorer.add_argument("--commit", help="a snapshot commit instead of origin/main")
    restorer.add_argument("--overwrite", action="store_true", help="replace differing files")
    restorer.add_argument("--drill", action="store_true", help="restore under --drill-root")
    restorer.add_argument("--drill-root", help="with --drill: where the four roots go")
    restorer.add_argument("--take-lease", action="store_true", help="take the remote lease first")
    restorer.add_argument(
        "--show-state", action="store_true", help="only print the snapshot's state: block"
    )
    checker = verbs.add_parser("verify", help="check a snapshot, and with --live the files")
    checker.add_argument("--rig", required=True)
    checker.add_argument("--identity", required=True, help="the age identity file")
    checker.add_argument("--commit", help="a snapshot commit instead of origin/main")
    checker.add_argument("--live", action="store_true", help="also check the files at the roots")
    args = parser.parse_args(argv)
    try:
        if args.verb == "verify":
            return verify(args.rig, args.identity, commit=args.commit, live=args.live)
        if args.verb == "restore":
            if args.show_state:
                if args.overwrite or args.take_lease or args.drill or args.drill_root is not None:
                    raise Usage(
                        "--show-state writes nothing: it cannot go with --overwrite, "
                        "--take-lease, --drill or --drill-root"
                    )
                return show_state(args.rig, args.source, args.identity, commit=args.commit)
            if args.drill != bool(args.drill_root):
                raise Usage("--drill and --drill-root <dir> go together")
            return restore(
                args.rig,
                args.source,
                args.identity,
                commit=args.commit,
                overwrite=args.overwrite,
                drill_root=Path(os.path.abspath(args.drill_root)) if args.drill else None,
                take_lease=args.take_lease,
            )
        if args.verb == "push":
            return push(args.rig, check=args.check)
        if args.verb == "scan":
            return scan(args.rig)
        if args.verb == "init":
            return init(args.rig)
        if args.verb == "sync":
            return sync(args.rig, args.boundary)
        return plan(args.rig, only_rules=args.rules_hash)
    except Stop as stop:
        for line in stop.lines:
            print(line, file=sys.stderr)
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
