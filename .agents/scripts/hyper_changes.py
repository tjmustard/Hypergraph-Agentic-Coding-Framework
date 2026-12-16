#!/usr/bin/env python3
"""hyper_changes.py — change files: a branch's ledger writes as small tracked files.

In a project that turned change files on (`hyper_ledger.py change-files on`, which puts a
`changes` key into the ledger), the five node writes of hyper_ledger.py no longer write
`spec/compiled/architecture.yml`. Each one creates a file
`.agents/ledger/changes/<producer>/<six digits>-<op>.json` instead, so a dropped branch leaves
the ledger as it was. `replay` turns a ledger and any set of such files into a ledger, in
memory. Nothing here writes that result back; landing it is a later command. Every reader
of the ledger gets that result, the branch's view, from `load_view`.

The replay rule, in short: a file that cannot be applied becomes an *open conflict* in
`changes.open`; nothing is fatal and nothing is dropped in silence. A node marked dirty or
needs_review, or a new node, opens a *flag*. A node with an open item is never `clean`.
Order: a producer's own sequence, then what the writer had seen (`after`), then the order in
which the files reached the base branch, then the producer's name. No clock takes part.

hyper_lore.py's `propose` and `stale` write their change files here too, in the same folders
and number sequence, with `"tool": "hyper_lore"`. The replay leaves them out: `lore_waiting`
says what still waits and which lore records a waiting stale mark touches.

hyper_ledger.py hands itself in as `L` to every function: run as a script it is `__main__`,
and a second imported copy would raise exception classes its `main` does not catch.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import re
import secrets
import string
import subprocess
import unicodedata
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, NamedTuple

import _runtime

CHANGES_DIR = ".agents/ledger/changes"
CHANGES_GLOB = f"{CHANGES_DIR}/**"
NOTE_NAME = "change-files-on"
SCHEMA = "hacf.change/v1"
TOOL = "hyper_ledger"
OPS = ("ensure-node", "set-edges", "apply-review", "mark", "remove-node")
NAME_RE = re.compile(rf"([0-9]{{6}})-({'|'.join(OPS)})\.json")  # use fullmatch
LORE_TOOL = "hyper_lore"
LORE_OPS = ("propose", "stale")
LORE_TYPES = ("decision", "story", "canon")
FILE_RE = re.compile(rf"([0-9]{{6}})-({'|'.join(OPS + LORE_OPS)})\.json")  # every tool; fullmatch
LORE_BRANCH_RE = re.compile(r"hacf/pr/lore-[0-9a-f]{8}")  # use fullmatch
LORE_APPLIED = ".agents/ledger/lore-applied.txt"
LORE_RESULT_RE = re.compile(r"(ADR|STORY|CANON)-[0-9]{4,}|stale|refused: .+")  # use fullmatch
SHA256_RE = re.compile(r"[0-9a-f]{64}")  # use fullmatch
PRODUCER_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")  # use fullmatch
LAST_NUMBER = 999_999
ID_SAFE = frozenset(string.ascii_letters + string.digits + "._-/")
SLUG_MAX = 40
UNLANDED = 10**12  # the landing index of a file the base branch does not have
STRUCTURE_SKIP = ("status", "review", "provenance")
LORE_WAITS_NEXT = "lore still waits; land it first, then turn change files off"
BROKEN_NEXT = (
    "move each file that is not a valid change file out of .agents/ledger/changes/, "
    "then turn change files off"
)
STALE_LEDGER = (
    "this project uses change files, but this ledger does not know it; copy "
    "spec/compiled/architecture.yml from the clone that lands"
)
_TEXT_ARGS = ("id", "dimension", "parent", "associated_file", "description", "status", "reason")
_LIST_ARGS = (
    "ids",
    "member_of",
    "depends_on",
    "files",
    "add_files",
    "spec_refs",
    "add_depends_on",
    "remove_depends_on",
    "set_member_of",
    "set_implements",
)


class Entry(NamedTuple):
    """One change file as read: `problem` says why it cannot be applied, else it is ''."""

    id: str  # <producer>/<file name without .json>
    producer: str
    seq: int
    sha: str  # content_sha256 of the file's bytes
    problem: str
    op: str
    args: dict
    at: str
    slice: str | None
    base: dict
    after: dict
    saw: list
    settles: list
    commit: str | None


# ---------------------------------------------------------------------------
# Paths from git, and printing them
# ---------------------------------------------------------------------------


def _printable(text: str) -> str:
    r"""Return text with each character outside printable ASCII written as \uXXXX."""
    return "".join(c if " " <= c <= "~" else f"\\u{ord(c):04x}" for c in text)


def escape(text: str) -> str:
    r"""Return a path as an id writes it: A-Z a-z 0-9 . _ - / stay, all else is escaped."""
    return "".join(
        c if c in ID_SAFE else f"\\u{ord(c):04x}" if ord(c) <= 0xFFFF else f"\\U{ord(c):08x}"
        for c in text
    )


def _error_text(raw: bytes) -> str:
    r"""Return git's error text with only what is not printable escaped.

    Letters and spaces of any language stay, and so do the line breaks and tabs that git
    lays a message out with: a translated message reads as git wrote it.
    """
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").strip()
    return "".join(
        c if c in "\n\t" or c.isprintable() or unicodedata.category(c) == "Zs" else escape(c)
        for c in text
    )


def git_bytes(args: list[str], cwd: Path) -> tuple[int, bytes, str]:
    """Run git and return (exit code, stdout as bytes, stderr safe to print).

    The one way a path is read from git: the command has -z, its output is split at NUL and
    each name goes through os.fsdecode, which gives the same text as Path. Nothing here
    decodes strictly, so no name can stop a command.
    """
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, check=False)
    return proc.returncode, proc.stdout, _error_text(proc.stderr)


def git_names(stdout: bytes) -> list[str]:
    """Return the fields of -z output as text."""
    return [os.fsdecode(field) for field in stdout.split(b"\0") if field]


def content_sha256(raw: bytes) -> str:
    """Return the sha256 of a change file's content, each CRLF read as LF (slice 08 MR 3).

    The one digest of a change file: `applied` records it, the view compares with it and
    `change-files check` compares with it. A blob and a checked-out copy that differ only in line
    endings (`core.autocrlf`, an `eol` attribute) give one answer. JSON holds no raw line break
    inside a string, so nothing else is hidden.
    """
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


# ---------------------------------------------------------------------------
# The mode
# ---------------------------------------------------------------------------


def common_dir(L: ModuleType, top: Path) -> Path:
    """Return the git common directory, which every linked worktree shares."""
    out = git_bytes(["rev-parse", "--git-common-dir"], top)[1]
    common = Path(os.fsdecode(out.removesuffix(b"\n")) or ".git")
    return common if common.is_absolute() else top / common


def note_file(L: ModuleType, top: Path) -> Path:
    """Return the file that says this clone turned change files on."""
    return common_dir(L, top) / "hacf" / NOTE_NAME


def repository_top(L: ModuleType, ledger: Path) -> Path | None:
    """Return the work-tree top when ledger is that repository's ledger, else None."""
    ledger = Path(os.path.abspath(ledger))
    top = L.repo_toplevel(ledger.parent)
    if top is None or os.path.realpath(ledger) != os.path.realpath(top / L.LEDGER_REL):
        return None
    return top


def change_paths(top: Path) -> list[Path]:
    """Return every `*.json` under the change-files folder of this checkout, sorted."""
    folder = top / CHANGES_DIR
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.rglob("*.json") if path.is_file())


def section_of(data: dict) -> dict:
    """Return the ledger's `changes` mapping ({} when absent or not a mapping)."""
    section = data.get("changes")
    return section if isinstance(section, dict) else {}


def mode(L: ModuleType, ledger: Path) -> str:
    """Return "changes" or "direct" for the ledger at path; Refused when it cannot be known.

    Only a repository's own ledger is ever in changes mode. A ledger that does not say so,
    while this checkout holds unapplied change files or this clone has the note `on` wrote,
    is refused: a direct write there would put unlanded work into the ledger.
    """
    top = repository_top(L, ledger)
    if top is None:
        return "direct"
    path = top / L.LEDGER_REL
    if not os.path.exists(path):
        if change_paths(top):
            raise L.Refused(STALE_LEDGER)
        return "direct"
    try:
        _, data = L.load_ledger(path)
    except L.LedgerError:
        return "direct"  # the write itself reports the unreadable ledger, and writes nothing
    return _mode_of(L, top, data)


def _mode_of(L: ModuleType, top: Path, data: dict) -> str:
    """Return the mode of the repository ledger whose content is data, or refuse it."""
    section = section_of(data)
    if section.get("enabled") is True:
        return "changes"
    applied = section.get("applied") if isinstance(section.get("applied"), dict) else {}
    unapplied = any(entry_id(top, path) not in applied for path in change_paths(top))
    if unapplied or note_file(L, top).exists():
        raise L.Refused(STALE_LEDGER)
    return "direct"


# ---------------------------------------------------------------------------
# Reading change files
# ---------------------------------------------------------------------------


def _make_id(name: str) -> str:
    """Return the id for a change file's path below the folder; it can always be recorded."""
    return escape(name.removesuffix(".json"))


def entry_id(top: Path, path: Path) -> str:
    """Return `<producer>/<file name without .json>` for a change file."""
    return _make_id(path.relative_to(top / CHANGES_DIR).as_posix())


def _is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _shape_problem(document: Any) -> str:
    """Return why a parsed change file does not have the schema's shape, or ''."""
    if not isinstance(document, dict):
        return "not a JSON object"
    if document.get("schema") != SCHEMA:
        return "unknown schema"
    if document.get("op") not in OPS:
        return "unknown operation"
    args, base, after = document.get("args"), document.get("base"), document.get("after")
    if not isinstance(args, dict) or not isinstance(base, dict) or not isinstance(after, dict):
        return "args, base and after must be objects"
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in after.values()):
        return "after must hold numbers"
    if not _is_text_list(document.get("saw")) or not _is_text_list(document.get("settles")):
        return "saw and settles must be lists of ids"
    if not isinstance(document.get("at"), str) or not document["at"]:
        return "at must be a non-empty string"  # else a replay would have to read the clock
    for key in ("slice", "commit"):
        if document.get(key) is not None and not isinstance(document[key], str):
            return f"{key} must be a string or null"
    for key in _TEXT_ARGS:
        if args.get(key) is not None and not isinstance(args[key], str):
            return f"bad arguments: {key} must be a string"
    for key in _LIST_ARGS:
        if args.get(key) is not None and not _is_text_list(args[key]):
            return f"bad arguments: {key} must be a list of strings"
    return ""


def parse_entry(identifier: str, raw: bytes) -> Entry | None:
    """Read one change file's bytes; None for an entry of another tool. Never raises."""
    producer, _, name = identifier.rpartition("/")
    digits = re.match(r"[0-9]{1,12}", name)
    blank = Entry(
        identifier, producer, int(digits.group()) if digits else 0,
        content_sha256(raw), "", "", {}, "", None, {}, {}, [], [], None,
    )  # fmt: skip
    try:
        document = json.loads(raw.decode("utf-8"))
        if isinstance(document, dict) and document.get("tool") == LORE_TOOL:
            return None
        json.dumps(document, ensure_ascii=False).encode("utf-8")  # no lone surrogates
        if isinstance(document, dict) and document.get("tool") not in (TOOL, None):
            return None
        problem = _shape_problem(document)
        if not problem and not NAME_RE.fullmatch(f"{name}.json"):
            problem = "not a change-file name"
    except Exception as exc:  # any content at all must become a conflict, never a failure
        problem = type(exc).__name__
    if problem:
        return blank._replace(problem=f"unreadable: {problem}")
    return blank._replace(
        op=document["op"],
        args=document["args"],
        at=document["at"],
        slice=document.get("slice"),
        base=document["base"],
        after=document["after"],
        saw=document["saw"],
        settles=document["settles"],
        commit=document.get("commit"),
    )


def read_entries(top: Path) -> list[Entry]:
    """Return this checkout's hyper_ledger change files (another tool's are left out)."""
    entries = []
    for path in change_paths(top):
        try:
            raw = path.read_bytes()
        except OSError:
            raw = b""
        entry = parse_entry(entry_id(top, path), raw)
        if entry is not None:
            entries.append(entry)
    return entries


def _foreign(top: Path) -> list[Entry]:
    """Return the files of other tools as far as numbering needs them: number and `after`."""
    found = []
    for path in change_paths(top):
        try:
            document = json.loads(path.read_bytes().decode("utf-8"))
            tool = document.get("tool")
            after = document.get("after")
        except Exception:  # not JSON, or not an object: read_entries has it
            continue
        if tool in (TOOL, None):
            continue
        after = after if isinstance(after, dict) else {}
        identifier = entry_id(top, path)
        producer, _, name = identifier.rpartition("/")
        digits = re.match(r"[0-9]{1,12}", name)
        found.append(
            Entry(
                identifier,
                producer,
                int(digits.group()) if digits else 0,
                "",
                "",
                "",
                {},
                "",
                None,
                {},
                {k: v for k, v in after.items() if type(v) is int},
                [],
                [],
                None,
            )  # fmt: skip
        )
    return found


# ---------------------------------------------------------------------------
# Lore change files
# ---------------------------------------------------------------------------


class LoreEntry(NamedTuple):
    """One lore change file that reads as one."""

    id: str
    producer: str
    seq: int
    sha: str
    op: str
    args: dict
    at: str
    slice: str | None
    after: dict
    seen: dict  # propose: {producer folder: highest change-file number its checkout had}


def _is_numbers(value: Any) -> bool:
    return isinstance(value, dict) and all(type(number) is int for number in value.values())


def _lore_problem(document: dict, name: str) -> str:
    """Return why a `hyper_lore` change file does not have the schema's shape, or ''."""
    op, args = document.get("op"), document.get("args")
    match = FILE_RE.fullmatch(f"{name}.json")
    if document.get("schema") != SCHEMA or op not in LORE_OPS:
        return "unknown schema or operation"
    if not match or match.group(2) != op:
        return "not a change-file name"
    if not isinstance(args, dict) or not isinstance(document.get("at"), str) or not document["at"]:
        return "args and at are needed"
    if not _is_numbers(document.get("after")):
        return "after must hold numbers"
    if document.get("slice") is not None and not isinstance(document["slice"], str):
        return "slice must be a string or null"
    if op == "stale":
        texts, lists = ("reason",), ("nodes", "files")
    else:
        texts, lists = ("type", "title", "body"), ("anchors_components", "anchors_files")
        if not _is_numbers(document.get("seen")):
            return "seen must hold numbers"
        if args.get("source") is not None and not isinstance(args["source"], str):
            return "bad arguments: source must be a string"
        if args.get("type") not in LORE_TYPES:
            return "bad arguments: unknown type"
    if not all(isinstance(args.get(key), str) for key in texts):
        return f"bad arguments: {', '.join(texts)} must be strings"
    if not all(_is_text_list(args.get(key)) for key in lists):
        return f"bad arguments: {', '.join(lists)} must be lists of strings"
    return ""


def parse_lore(identifier: str, raw: bytes) -> tuple[LoreEntry | None, str]:
    """Return (entry, ''), (None, why) for a lore file that cannot be read as one, or (None, '').

    The last is a file that does not name `hyper_lore` as its tool: the replay reports it.
    """
    producer, _, name = identifier.rpartition("/")
    try:
        document = json.loads(raw.decode("utf-8"))
        if not isinstance(document, dict) or document.get("tool") != LORE_TOOL:
            return None, ""
        problem = _lore_problem(document, name)
        if not problem and "/" in producer:
            problem = "not in a producer folder"
        if problem:
            return None, problem
        # a file's path may hold bytes that are no UTF-8; any other lone surrogate is refused
        json.dumps(document, ensure_ascii=False).encode("utf-8", "surrogateescape")
        entry = LoreEntry(
            identifier, producer, int(name[:6]), content_sha256(raw),
            document["op"], document["args"], document["at"], document.get("slice"),
            document["after"], document.get("seen", {}) if document["op"] == "propose" else {},
        )  # fmt: skip
    except Exception as exc:  # any content at all
        return None, type(exc).__name__
    return entry, ""


def read_lore(top: Path) -> tuple[list[LoreEntry], list[str]]:
    """Return this checkout's lore entries, and a line for each lore file that is not one."""
    entries, problems = [], []
    for path in change_paths(top):
        identifier = entry_id(top, path)
        try:
            raw = path.read_bytes()
        except OSError:
            continue  # the replay reports it
        entry, problem = parse_lore(identifier, raw)
        if entry is not None:
            entries.append(entry)
        elif problem:
            problems.append(f"{identifier}: {_printable(problem)}")
    return sorted(entries, key=lambda e: (e.producer, e.seq, e.id)), problems


def is_proposal(top: Path, reference: str) -> bool:
    """Return True when `change:<producer>/<name>` names a proposal in this checkout."""
    identifier = reference.removeprefix("change:")
    return any(e.id == identifier and e.op == "propose" for e in read_lore(top)[0])


def lore_applied(top: Path) -> dict[str, str]:
    """Return {change id: record id, `stale` or `refused: …`} from lore-applied.txt.

    A line that does not parse counts for nothing and is named on stderr.
    """
    import sys

    try:
        raw = (top / LORE_APPLIED).read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        print(f"warning: {LORE_APPLIED} cannot be read: {type(exc).__name__}", file=sys.stderr)
        return {}
    return parse_lore_applied(raw)


def parse_lore_applied(raw: bytes) -> dict[str, str]:
    """Return what the bytes of a lore-applied.txt say; a line that does not parse is named."""
    import sys

    applied: dict[str, str] = {}
    for number, line in enumerate(raw.split(b"\n"), 1):
        fields = line.removesuffix(b"\r").decode("utf-8", "replace").split(" ", 2)
        if fields == [""]:
            continue
        if (
            len(fields) == 3
            and fields[0]
            and SHA256_RE.fullmatch(fields[1])
            and LORE_RESULT_RE.fullmatch(fields[2])
        ):
            applied[fields[0]] = fields[2]
        else:
            print(
                f"warning: {LORE_APPLIED}:{number} does not parse and counts for nothing",
                file=sys.stderr,
            )
    return applied


class LoreWaiting(NamedTuple):
    """What a checkout's lore entries still ask for."""

    proposals: list  # the waiting LoreEntry of each `propose`
    marks: list  # the waiting LoreEntry of each `stale`
    touched: dict  # {record id: ["change:<id>", …]}: the waiting marks that touch it
    proposal_touched: dict  # {change id: ["change:<id>", …]}: the same for waiting proposals


_READ_GRAPH: Any = object()


def lore_waiting(
    L: ModuleType, top: Path, graph: Any = _READ_GRAPH, source: tuple | None = None
) -> LoreWaiting:
    """Return what waits in this checkout; graph is the lore graph's data, else it is read.

    source is (lore entries, {change id: result}) read from somewhere else, a commit's tree:
    `land` asks what waits on the remote's main, whatever this checkout holds.

    An entry waits until lore-applied.txt names its id; the ledger's `applied` list is never
    asked. A mark touches a PROPOSED or CANON record, or a waiting proposal, whose anchors meet
    its nodes or files, unless that record's own proposal had seen the mark.
    """
    import sys

    if source is None:
        entries, problems = read_lore(top)
        for line in problems:
            print(f"warning: not a readable lore change file, ignored: {line}", file=sys.stderr)
        applied = lore_applied(top)
    else:
        entries, applied = source
    waiting = [entry for entry in entries if entry.id not in applied]
    proposals = [entry for entry in waiting if entry.op == "propose"]
    marks = [entry for entry in waiting if entry.op == "stale"]
    found = LoreWaiting(proposals, marks, {}, {})
    if not waiting:
        return found
    by_id = {entry.id: entry for entry in entries}
    own = {result: identifier for identifier, result in applied.items()}
    try:
        import hyper_lore  # only here: it needs the whole kit, this file may stand alone

        if graph is _READ_GRAPH:
            graph = hyper_lore.read_graph(top)[1]

        def touching(node: dict, seen: dict) -> list[str]:
            return [
                f"change:{mark.id}"
                for mark in marks
                if seen.get(mark.producer, 0) < mark.seq
                and hyper_lore._stale_selector(mark.args)(node) is not None
            ]

        for node in hyper_lore.nodes_of(graph):
            if node.get("status") not in hyper_lore.LIVE:
                continue
            identifier = str(node.get("id"))
            proposal = by_id.get(own.get(identifier, ""))
            if reached := touching(node, proposal.seen if proposal else {}):
                found.touched[identifier] = reached
        for entry in proposals:
            anchors = {
                "components": entry.args["anchors_components"],
                "files": entry.args["anchors_files"],
            }
            if reached := touching({"anchors": anchors}, entry.seen):
                found.proposal_touched[entry.id] = reached
    except Exception as exc:
        why = " ".join(_printable(str(exc) or type(exc).__name__).split())
        raise L.ParseError(f"refused: cannot tell what lore waits: {why}") from None  # exit 4
    return found


def touching_marks(waiting: LoreWaiting) -> list[LoreEntry]:
    """Return the waiting stale marks that touch a record or a waiting proposal (slice 09 MR 8).

    The other marks need nothing from anyone: they go on waiting, and a later proposal that
    one touches will meet it.
    """
    reached = {
        ref
        for refs in [*waiting.touched.values(), *waiting.proposal_touched.values()]
        for ref in refs
    }
    return [mark for mark in waiting.marks if f"change:{mark.id}" in reached]


def _unapplied(data: dict, entries: list[Entry]) -> list[Entry]:
    applied = section_of(data).get("applied")
    applied = applied if isinstance(applied, dict) else {}
    return [entry for entry in entries if applied.get(entry.id) != entry.sha]


# ---------------------------------------------------------------------------
# Landing order
# ---------------------------------------------------------------------------


def _base_ref(L: ModuleType, top: Path, data: dict) -> str | None:
    """Return `<remote>/<base>` when it exists, else the local base branch, else None."""
    section = section_of(data)
    base, remote = section.get("base"), section.get("remote")
    if not isinstance(base, str) or not base:
        return None
    refs = [f"refs/heads/{base}"]
    if isinstance(remote, str) and remote:
        refs.insert(0, f"refs/remotes/{remote}/{base}")
    for ref in refs:
        if L._git(["rev-parse", "--verify", "-q", f"{ref}^{{commit}}"], top).returncode == 0:
            return ref
    return None


def landing_index(L: ModuleType, top: Path, data: dict, entries: list[Entry]) -> dict[str, int]:
    """Return {id: position of the base-branch commit that added it}.

    Git is read only when two or more producers have unapplied files; otherwise the order
    between producers cannot matter. Every setting that changes what `git log` lists is
    stated here, and a log that fails is Refused, never taken as empty.
    """
    if len({entry.producer for entry in _unapplied(data, entries)}) < 2:
        return {}
    ref = _base_ref(L, top, data)
    if ref is None:
        return {}
    return {identifier: found[0] for identifier, found in landing_commits(L, top, ref).items()}


def landing_commits(L: ModuleType, top: Path, ref: str) -> dict[str, tuple[int, str, str]]:
    """Return {id: (position, commit, path)} for the first-parent commit of `ref` that added a file.

    The one reading of the landing order, under every git setting. A squash or a rebase gives
    the commit that the host made.
    """
    code, out, error = git_bytes(
        [
            "-c",
            "core.quotePath=false",
            "-c",
            "log.showRoot=true",
            "log",
            "-z",
            "--no-show-signature",
            "--first-parent",
            "--diff-merges=first-parent",
            "--no-renames",
            "--diff-filter=A",
            "--reverse",
            "--name-only",
            "--format=commit:%H",
            ref,
            "--",
            CHANGES_DIR,
        ],  # fmt: skip
        top,
    )
    if code != 0:
        why = " ".join(error.split())
        raise L.Refused(f"refused: cannot read the landing order, git log failed: {why}")
    found: dict[str, tuple[int, str, str]] = {}
    position, commit = 0, ""
    for field in out.split(b"\0"):
        if field.startswith(b"commit:"):
            position += 1
            commit = field[len(b"commit:") :].decode("ascii", "replace").strip()
            continue
        name = os.fsdecode(field.removeprefix(b"\n"))  # git starts a commit's names with one
        if name.startswith(f"{CHANGES_DIR}/") and name.endswith(".json"):
            found.setdefault(_make_id(name[len(CHANGES_DIR) + 1 :]), (position, commit, name))
    return found


# ---------------------------------------------------------------------------
# The replay
# ---------------------------------------------------------------------------


def structure_digest(L: ModuleType, data: dict, node_id: str) -> str | None:
    """Return sha256 of a node's structure (no status, review or provenance); None if absent."""
    node = L.node_index(data).get(node_id)
    if node is None:
        return None
    structure = {key: value for key, value in node.items() if key not in STRUCTURE_SKIP}
    text = json.dumps(structure, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def open_items(data: dict, kind: str | None = None, nodes: Any = None) -> dict[str, dict]:
    """Return the open items, optionally of one kind and touching any of nodes."""
    items = section_of(data).get("open")
    wanted = None if nodes is None else set(nodes)
    return {
        identifier: item
        for identifier, item in (items.items() if isinstance(items, dict) else [])
        if isinstance(item, dict)
        and (kind is None or item.get("kind") == kind)
        and (wanted is None or wanted & set(item.get("nodes") or []))
    }


def _ordered(entries: list[Entry], landed: dict[str, int]) -> list[Entry]:
    """Own sequence first, then what the writer had seen, then landing order, then producer."""
    queues: dict[str, list[Entry]] = {}
    for entry in sorted(entries, key=lambda e: (e.seq, e.id)):
        queues.setdefault(entry.producer, []).append(entry)

    def ready(producer: str) -> bool:
        return not any(
            other != producer and other in queues and queues[other][0].seq <= number
            for other, number in queues[producer][0].after.items()
        )

    out: list[Entry] = []
    while queues:
        heads = [p for p in queues if ready(p)] or list(queues)  # a forged cycle still ends
        producer = min(heads, key=lambda p: (landed.get(queues[p][0].id, UNLANDED), p))
        out.append(queues[producer].pop(0))
        if not queues[producer]:
            del queues[producer]
    return out


def _open(data: dict, identifier: str, kind: str, nodes: list[str], reason: str) -> None:
    data["changes"]["open"][identifier] = {
        "kind": kind,
        "nodes": sorted(_printable(node) for node in nodes),  # a missing node's name is a
        "reason": _printable(reason),  # file's text, and so is what an error quotes
    }


def _close_flags(data: dict, identifiers: list[str], nodes: list[str]) -> None:
    """Take nodes out of the named flags; a flag left without nodes is gone."""
    items = data["changes"]["open"]
    printed = {_printable(node) for node in nodes}  # as an item names them
    for identifier in identifiers:
        item = items.get(identifier)
        if isinstance(item, dict) and item.get("kind") == "flag":
            item["nodes"] = [n for n in item.get("nodes") or [] if n not in printed]
            if not item["nodes"]:
                del items[identifier]


def _never_clean(L: ModuleType, data: dict) -> None:
    busy = {node for item in open_items(data).values() for node in item.get("nodes") or []}
    for node in L.node_list(data):
        if not isinstance(node, dict) or node.get("status") != "clean":
            continue
        if _printable(str(node.get("id"))) in busy:
            node["status"] = "needs_review"


def _last_slice(L: ModuleType, data: dict, nodes: list[str], slice_id: str) -> None:
    index = L.node_index(data)
    for node_id in nodes:
        provenance = index[node_id].setdefault("provenance", {})
        if isinstance(provenance, dict):
            provenance["last_slice"] = slice_id


def _arguments(L: ModuleType, entry: Entry) -> dict:
    """Return the operation's checked arguments, with what a replay takes from the file."""
    args = L.normalize_args(entry.op, copy.deepcopy(entry.args))
    args["at"] = entry.at
    args["commit"] = entry.commit
    return args


def _apply_entry(L: ModuleType, data: dict, entry: Entry, path: Path) -> dict:
    """Apply one entry to data (which may be replaced by a new copy) and return it."""
    applied = data["changes"]["applied"]
    identifier = entry.id
    if identifier in applied:  # its bytes changed; the old effect stays
        applied[identifier] = entry.sha
        nodes: list[str] = []
        with contextlib.suppress(Exception):
            nodes = L._touched(entry.op, _arguments(L, entry))
        _open(data, f"{identifier}+changed", "conflict", nodes, "an applied file changed")
        return data
    applied[identifier] = entry.sha
    if entry.problem:
        _open(data, identifier, "conflict", [], entry.problem)
        return data
    try:
        args = _arguments(L, entry)
        touched = L._touched(entry.op, args)
    except Exception as exc:  # bad arguments, whatever their shape
        _open(data, identifier, "conflict", [], f"bad arguments: {type(exc).__name__}")
        return data
    index = L.node_index(data)
    missing = [node_id for node_id in touched if node_id not in index]
    clears = entry.op == "apply-review" or (entry.op == "mark" and args["status"] == "clean")
    if entry.op == "mark" and not clears:  # lowering trust never needs a matching base
        here = [node_id for node_id in touched if node_id in index]
        if here:
            L.APPLY["mark"](data, {"status": args["status"], "ids": here}, path)
            if entry.slice:
                _last_slice(L, data, here, entry.slice)
            _open(data, identifier, "flag", here, args["status"])
        if missing:
            _open(data, f"{identifier}!", "conflict", missing, "node gone")
        return data
    if entry.op == "remove-node" and touched[0] in L.removed_ids(data):
        _close_flags(data, list(open_items(data, "flag")), touched)
        return data
    stale = [n for n in touched if structure_digest(L, data, n) != entry.base.get(n)]
    if stale:
        what = "node gone" if set(stale) & set(missing) else "changed on the base branch"
        _open(data, identifier, "conflict", touched, f"{what}: {', '.join(stale)}")
        return data
    trial = copy.deepcopy(data)
    try:
        L.APPLY[entry.op](trial, args, path)
        added = L.check_non_regression(data, trial)[0]
        if added:
            _open(data, identifier, "conflict", touched, f"adds an error: {added[0].line()}")
            return data
        if entry.op == "mark" and entry.slice:
            _last_slice(L, trial, touched, entry.slice)
    except Exception as exc:  # the operation refuses, or the content breaks it
        reason = str(exc) if isinstance(exc, L.LedgerError) else type(exc).__name__
        _open(data, identifier, "conflict", touched, f"refused: {reason}")
        return data
    if entry.op == "ensure-node" and entry.base.get(args["id"]) is None:
        _open(trial, identifier, "flag", [args["id"]], "new")
    if entry.op == "remove-node":
        _close_flags(trial, list(open_items(trial, "flag")), touched)
    if clears:
        for settled in entry.settles:
            if settled in open_items(trial, "conflict"):
                del trial["changes"]["open"][settled]
        _close_flags(trial, entry.saw, touched)
    return trial


def _changed(before: dict, after: dict) -> dict:
    """Return the part of after that before does not have: nodes, rows and open items."""
    part: dict = {}
    for key, value in after.items():
        old = before.get(key)
        if value == old:
            continue
        if isinstance(value, list):
            part[key] = [item for item in value if item not in (old or [])]
        elif key == "changes":
            part[key] = {
                name: {k: v for k, v in value[name].items() if old[name].get(k) != v}
                for name in ("applied", "open")
            }
        else:
            part[key] = value
    return part


def _loads_back(L: ModuleType, part: dict) -> bool:
    """Return True when part, dumped as the ledger is, loads back to the same data."""
    try:
        return L.parse_ledger(L.dump_ledger(part), "<dump>") == part
    except Exception:  # whatever the text does to the dumper or the parser
        return False


def _not_saved(L: ModuleType, data: dict, entry: Entry) -> dict:
    """Return data with entry as a conflict on its nodes and nothing else of it."""
    data = copy.deepcopy(data)
    nodes: list[str] = []
    with contextlib.suppress(Exception):
        nodes = L._touched(entry.op, _arguments(L, entry))
    data["changes"]["applied"][entry.id] = entry.sha
    _open(data, entry.id, "conflict", nodes, "the result does not load back")
    _never_clean(L, data)
    return data


def replay(
    L: ModuleType,
    data: dict,
    entries: list[Entry],
    landed: dict[str, int] | None = None,
    path: Path = Path(),
) -> dict:
    """Return data with every entry it has not applied; a pure function of its arguments.

    landed maps an entry id to its landing index. It never raises for any content of a
    change file.
    """
    data = copy.deepcopy(data)
    section = dict(section_of(data))
    for key in ("applied", "open"):
        section[key] = dict(section[key]) if isinstance(section.get(key), dict) else {}
    data["changes"] = section
    quiet = io.StringIO()  # ensure-node's ownership notes belong to the write, not to a replay
    with contextlib.redirect_stderr(quiet):
        for entry in _ordered(_unapplied(data, entries), landed or {}):
            after = _apply_entry(L, copy.deepcopy(data), entry, path)
            _never_clean(L, after)
            # checked entry by entry: once at the end, the result would depend on the folds
            saved = _loads_back(L, _changed(data, after))
            data = after if saved else _not_saved(L, data, entry)
    return data


def view(L: ModuleType, top: Path, data: dict, entries: list[Entry] | None = None) -> dict:
    """Return the ledger as this checkout sees it: data with its change files replayed."""
    entries = read_entries(top) if entries is None else entries
    landed = landing_index(L, top, data, entries)
    return replay(L, data, entries, landed, top / L.LEDGER_REL)


class Folded(NamedTuple):
    """What `fold` did to the ledger."""

    before: dict  # the ledger as it was loaded
    after: dict  # the ledger as it is now
    wrote: bool  # False when nothing was new and the file's bytes stayed


def fold(
    L: ModuleType,
    ledger: Path,
    entries: list[Entry],
    others: list[tuple[str, str]],
    landed: dict[str, int],
    sha: str,
) -> Folded:
    """Fold change files that a commit holds into the ledger, in one locked, atomic write.

    entries are the commit's ledger change files, read from its tree, and landed is their
    landing order. others are (id, content sha256) of the files of other tools (lore, `hyper_pr`):
    recorded as applied, they change no node. sha is the commit folded up to, written as
    `changes.landed`. Nothing new, nothing written.
    """
    ledger = Path(os.path.abspath(ledger))
    with L.ledger_lock(ledger):
        if mode(L, ledger) != "changes":
            raise L.Refused("refused: change files are not on")
        _, before = L.load_ledger(ledger)
        after = replay(L, before, entries, landed, ledger)
        applied = after["changes"]["applied"]
        for identifier, digest in others:
            applied.setdefault(identifier, digest)
        after["changes"]["landed"] = sha
        result = L._commit(ledger, before, after, "land")
    return Folded(before, after, result.changed)


# ---------------------------------------------------------------------------
# Reading the branch's view
# ---------------------------------------------------------------------------


class Loaded(NamedTuple):
    """The ledger as a reader sees it."""

    text: str  # the file's own text
    data: dict  # in changes mode, the text's data with this checkout's change files replayed
    unapplied: int | None  # the files the ledger has not applied; None in direct mode
    entries: list  # this checkout's entries ([] in direct mode)


def load_state(L: ModuleType, ledger: Path) -> Loaded:
    """Read the ledger for a reader. Nothing is written and no lock is taken.

    In direct mode data is exactly L.load_ledger's. A ledger that mode() refuses for a write is
    refused here too: a reader never falls back to the bare ledger.
    """
    top = repository_top(L, ledger)
    if top is None or not os.path.exists(top / L.LEDGER_REL):
        if top is not None:
            mode(L, ledger)
        text, data = L.load_ledger(ledger)
        return Loaded(text, data, None, [])
    text, data = L.load_ledger(ledger)
    if _mode_of(L, top, data) == "direct":
        return Loaded(text, data, None, [])
    entries = read_entries(top)
    waiting = len(_unapplied(data, entries))
    return Loaded(text, view(L, top, data, entries), waiting, entries)


def load_view(L: ModuleType, ledger: Path) -> tuple[str, dict]:
    """Return L.load_ledger's (text, data), with data the branch's view in changes mode."""
    state = load_state(L, ledger)
    return state.text, state.data


def conflict_line(identifier: str, item: dict) -> str:
    """Return the line that show and review-template print for an open conflict."""
    nodes = ", ".join(_printable(str(node)) for node in item.get("nodes") or [])
    reason = _printable(str(item.get("reason")))
    return f"conflict {_printable(identifier)} ({nodes or 'no node'}): {reason}"


def _printed_args(args: dict) -> dict | None:
    """Return args, or None when a hand-made file nests them too deep to be printed."""
    probe: Any = args
    for _ in range(50):  # room for the document around them and the caller's own stack
        probe = [probe]
    try:
        json.dumps(probe, indent=2)
    except (RecursionError, ValueError):
        return None
    return args


def conflict_report(state: Loaded) -> list[dict]:
    """Return the view's open conflicts, each with the edit that was dropped."""
    if state.unapplied is None:
        return []
    by_id = {entry.id: entry for entry in state.entries}
    report = []
    for identifier, item in sorted(open_items(state.data, "conflict").items()):
        # an escaped id has no "!" and no "+", so the suffixes are only the replay's own
        entry = by_id.get(identifier.removesuffix("!").removesuffix("+changed"))
        known = entry is not None and bool(entry.op)
        report.append(
            {
                "id": identifier,
                "nodes": list(item.get("nodes") or []),
                "reason": item.get("reason"),
                "op": entry.op if known else None,
                "slice": entry.slice if known else None,
                "dropped": _printed_args(entry.args) if known else None,
            }
        )
    return report


# ---------------------------------------------------------------------------
# A routed write
# ---------------------------------------------------------------------------


def _slug(branch: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", branch.lower()).strip("-")
    return slug[:SLUG_MAX].strip("-") or "branch"


def current_branch(L: ModuleType, top: Path) -> str:
    """Return the checked-out branch; Refused on a detached HEAD."""
    proc = L._git(["symbolic-ref", "-q", "--short", "HEAD"], top)
    branch = proc.stdout.strip()
    if proc.returncode != 0 or not branch:
        raise L.Refused("refused: HEAD is detached; change files belong to a branch")
    return branch


def _producer_key(L: ModuleType, top: Path) -> str:
    return f"branch.{current_branch(L, top)}.hacf-producer"


def producer_of(L: ModuleType, top: Path) -> str | None:
    """Return the branch's newest producer name, or None when it has none."""
    value = L._git(["config", "--local", "--get", _producer_key(L, top)], top).stdout.strip()
    return value if PRODUCER_RE.fullmatch(value) else None


def new_producer(L: ModuleType, top: Path) -> str:
    """Return a new producer name for this branch; record_producer keeps it."""
    return f"{_slug(current_branch(L, top))}-{secrets.token_hex(3)}"


def record_producer(L: ModuleType, top: Path, name: str) -> None:
    """Add name to the branch's producers; the ones it already had stay."""
    args = ["config", "--local", "--add", _producer_key(L, top), name]
    code, _, error = git_bytes(args, top)
    if code != 0:
        raise L.Refused(f"refused: cannot record the producer: {error}")


def check_write(
    L: ModuleType, seen: dict, op: str, args: dict, path: Path, settles: tuple = ()
) -> None:
    """Run the checks of a write on the writer's view; raise what a direct write would raise.

    apply-review and mark --clean are also refused on a node with an open conflict that
    settles does not name. settles must name open conflicts, and the patch must list every
    node of theirs that still exists.
    """
    if settles:
        _check_settles(L, seen, L._touched(op, args), settles)
    after = copy.deepcopy(seen)
    label = L.APPLY[op](after, copy.deepcopy(args), path)
    if after != seen:
        L.checked_text(seen, after, label)
    if op != "apply-review" and not (op == "mark" and args["status"] == "clean"):
        return
    touched = [_printable(node) for node in L._touched(op, args)]  # as an item names them
    conflicts = open_items(seen, "conflict", touched)
    unnamed = sorted(set(conflicts) - set(settles))
    if unnamed:
        raise L.Refused(
            f"refused: {len(unnamed)} open conflict(s) on these nodes are not settled; name "
            "them with --settles after you have compared them (review-template --json shows "
            "the dropped edits)",
            [
                f"{i}: {', '.join(conflicts[i].get('nodes') or [])}: {conflicts[i].get('reason')}"
                for i in unnamed
            ],
        )


def _check_settles(L: ModuleType, seen: dict, touched: list[str], settles: tuple) -> None:
    conflicts = open_items(seen, "conflict")
    unknown = [identifier for identifier in settles if identifier not in conflicts]
    if unknown:
        raise L.UsageError(
            f"--settles: {', '.join(map(_printable, unknown))} is not an open conflict"
        )
    present = {_printable(str(node)) for node in L.node_index(seen)}
    listed = {_printable(node) for node in touched}
    named = {node for i in settles for node in conflicts[i].get("nodes") or []}
    missing = sorted((named & present) - listed)
    if missing:
        raise L.Refused(
            "refused: the patch must list every node of each conflict it settles; missing: "
            f"{', '.join(missing)}"
        )


def _check_closes(L: ModuleType, after: dict, settles: tuple) -> None:
    """Refuse a review whose view, with its file in it, still has a named conflict open."""
    still = open_items(after, "conflict")
    left = [_printable(identifier) for identifier in settles if identifier in still]
    if left:
        raise L.Refused(
            f"refused: this review would not close {', '.join(left)}; a change file made by hand "
            "may be in the way: delete it and commit that, then run this again"
        )


def document(
    L: ModuleType,
    data: dict,
    seen: dict,
    entries: list[Entry],
    producer: str,
    op: str,
    args: dict,
    *,
    slice_id: str | None = None,
    commit: str | None = None,
    settles: tuple = (),
) -> dict:
    """Return the change file of one write: data is the ledger, seen the writer's view."""
    touched = L._touched(op, args)
    after: dict[str, int] = {}
    for entry in _unapplied(data, entries):
        if entry.producer != producer:
            after[entry.producer] = max(after.get(entry.producer, 0), entry.seq)
    clears = op == "apply-review" or (op == "mark" and args["status"] == "clean")
    return {
        "schema": SCHEMA,
        "tool": TOOL,
        "op": op,
        "args": args,
        "at": _runtime.utc_now_iso(),
        "slice": slice_id,
        "base": {node: structure_digest(L, seen, node) for node in touched},
        "after": after,
        "saw": sorted(open_items(seen, "flag", map(_printable, touched))) if clears else [],
        "settles": list(settles),
        "commit": commit,
    }


def next_number(entries: list[Entry], producer: str) -> int:
    """Return the number of a producer's next file; only change-file names count."""
    numbers = [
        entry.seq
        for entry in entries
        if entry.producer == producer and FILE_RE.fullmatch(f"{entry.id.rpartition('/')[2]}.json")
    ]
    return max(numbers, default=0) + 1


def _first_number(entries: list[Entry], producer: str, settles: tuple) -> int:
    """Return the number of a write's first file.

    It is above the producer's own files and above every number that a file waits for in this
    producer's folder, so the two never wait for each other. A settling review is also above
    the files it settles there: a producer's files replay by number, and a stray file may
    carry any number.
    """
    named = {identifier.removesuffix("!").removesuffix("+changed") for identifier in settles}
    taken = [next_number(entries, producer) - 1]
    taken += [entry.after[producer] for entry in entries if producer in entry.after]
    taken += [entry.seq for entry in entries if entry.producer == producer and entry.id in named]
    return max(taken) + 1


def serialized(payload: dict) -> str:
    """Return a change file's text: sorted keys, two-space indent, a final newline."""
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _write_new(L: ModuleType, folder: Path, seq: int, op: str, payload: str) -> Path:
    """Create the next numbered file in folder, complete or not at all."""
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f".{op}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    try:
        with open(temporary, "x", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        while True:
            if seq > LAST_NUMBER:
                raise L.Refused(f"refused: no change-file number is left after {LAST_NUMBER}")
            target = folder / f"{seq:06d}-{op}.json"
            try:
                os.link(temporary, target)
                return target
            except FileExistsError:
                seq += 1
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()


def _claim(
    L: ModuleType, top: Path, entries: list[Entry], count: int, settles: tuple
) -> tuple[str, int, bool]:
    """Return (producer, first number, whether its name is new) for count files."""
    producer = producer_of(L, top)
    first = 1 if producer is None else _first_number(entries, producer, settles)
    fresh = producer is None or first + count - 1 > LAST_NUMBER
    if fresh:  # no name yet, or no number left in its folder: nothing is renamed or moved
        producer, first = new_producer(L, top), 1
    return producer, first, fresh


def _check_ignored(L: ModuleType, top: Path, producer: str, op: str) -> None:
    target = f"{CHANGES_DIR}/{producer}/000001-{op}.json"
    if L._git(["check-ignore", "-q", "--", target], top).returncode == 0:
        raise L.Refused(f"refused: git ignores {CHANGES_DIR}/; its files must be tracked")


def refuse_unroutable(L: ModuleType, ledger: Path) -> None:
    """Refuse a routed write (a ledger write, `propose`, `stale`) where it could not travel.

    Slice 08 MR 6, in the one function every routed write passes before its file exists: on the
    base branch when the project has a remote (main moves only by pull request), and on a lore
    branch (it holds only lore that has landed). Without a remote the base takes writes as before.
    """
    top = repository_top(L, ledger)
    if top is None:
        return
    _, data = L.load_ledger(ledger)
    section = section_of(data)
    branch = head_branch(top)
    if branch and LORE_BRANCH_RE.fullmatch(branch):
        raise L.Refused(
            "refused: a lore branch holds only lore that has landed; make a feature branch"
        )
    base = section.get("base")
    if branch and section.get("remote") and isinstance(base, str) and branch == base:
        raise L.Refused(
            f"refused: changes reach {escape(base)} only by a pull request; make a branch first"
        )


def record(
    L: ModuleType,
    ledger: Path,
    plan: Callable[[dict], list[tuple[str, dict, str | None]]],
    settles: tuple = (),
) -> list[Path]:
    """Write the change files of one routed write; return them (relative to the top).

    plan gets the writer's view and returns (op, normalized args, slice) for each entry.
    The caller holds the ledger lock and read the mode under it. An entry that a direct write
    would refuse on the view raises the same error, and then no file is written. settles
    names the open conflicts a review closes.
    """
    ledger = Path(os.path.abspath(ledger))
    refuse_unroutable(L, ledger)
    top = repository_top(L, ledger)
    _, data = L.load_ledger(ledger)
    entries = read_entries(top)
    seen = view(L, top, data, entries)
    planned = plan(copy.deepcopy(seen))
    for op, args, _ in planned:
        check_write(L, seen, op, args, ledger, settles)
    everyone = [*entries, *_foreign(top)]
    producer, first, fresh = _claim(L, top, everyone, len(planned), settles)
    folder = top / CHANGES_DIR / producer
    _check_ignored(L, top, producer, planned[0][0])
    # every read and check for all entries comes before the first file
    ready: list[tuple[int, str, str]] = []
    for number, (op, args, slice_id) in enumerate(planned, first):
        if ready:  # the writer's view now holds the entry before this one
            seen = view(L, top, data, entries)
        commit = L._head_commit(ledger) if op == "remove-node" else None
        made = document(
            L, data, seen, entries, producer, op, args,
            slice_id=slice_id, commit=commit, settles=settles,
        )  # fmt: skip
        payload = serialized(made)
        ready.append((number, op, payload))
        identifier = _make_id(f"{producer}/{number:06d}-{op}.json")
        entries = [*entries, parse_entry(identifier, payload.encode("utf-8"))]
    if settles:
        _check_closes(L, view(L, top, data, entries), settles)
    if fresh:
        record_producer(L, top, producer)
    written: list[Path] = []
    try:
        for number, op, payload in ready:
            written.append(_write_new(L, folder, number, op, payload))
            L._fsync_dir(folder)
    except BaseException:  # all of a command's files or none
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return [path.relative_to(top) for path in written]


def record_lore(
    L: ModuleType, ledger: Path, op: str, args: dict, *, slice_id: str | None, at: str
) -> Path:
    """Write one `propose` or `stale` change file; return it (relative to the top).

    args have passed hyper_lore's normalizers or come from its hook. The caller holds the
    ledger lock and read the mode under it.
    """
    ledger = Path(os.path.abspath(ledger))
    refuse_unroutable(L, ledger)
    top = repository_top(L, ledger)
    _, data = L.load_ledger(ledger)
    entries, lore = read_entries(top), read_lore(top)[0]
    producer, number, fresh = _claim(L, top, [*entries, *_foreign(top)], 1, ())
    after: dict[str, int] = {}
    applied = section_of(data).get("applied")
    applied = applied if isinstance(applied, dict) else {}
    for entry in [*entries, *lore]:
        if entry.producer != producer and applied.get(entry.id) != entry.sha:
            after[entry.producer] = max(after.get(entry.producer, 0), entry.seq)
    document = {
        "schema": SCHEMA, "tool": LORE_TOOL, "op": op, "args": args, "at": at,
        "slice": slice_id, "base": {}, "after": after, "saw": [], "settles": [],
    }  # fmt: skip
    if op == "propose":
        seen: dict[str, int] = {}
        readable = [e for e in entries if not e.problem] + lore
        for entry in readable:
            seen[entry.producer] = max(seen.get(entry.producer, 0), entry.seq)
        document["seen"] = seen
    payload = serialized(document)
    identifier = _make_id(f"{producer}/{number:06d}-{op}.json")
    if parse_lore(identifier, payload.encode("utf-8"))[0] is None:
        raise L.Refused(f"refused: this {op} cannot be written as a change file that reads back")
    _check_ignored(L, top, producer, op)
    if fresh:
        record_producer(L, top, producer)
    folder = top / CHANGES_DIR / producer
    path = _write_new(L, folder, number, op, payload)
    L._fsync_dir(folder)
    return path.relative_to(top)


# ---------------------------------------------------------------------------
# Lore: the mode and the places of a decision
# ---------------------------------------------------------------------------


def lore_mode(L: ModuleType, ledger: Path) -> bool:
    """Return True when lore writes are change files here; Refused when it cannot be known.

    As mode(), and also refused when the ledger does not load while this clone shows that
    change files were in use. A project that never turned them on gets False, never an error.
    """
    top = repository_top(L, ledger)
    if top is None:
        return False
    path = top / L.LEDGER_REL
    if not os.path.exists(path):
        if change_paths(top):
            raise L.Refused(STALE_LEDGER)
        return False
    try:
        _, data = L.load_ledger(path)
    except Exception:  # unreadable in any way
        if change_paths(top) or note_file(L, top).exists():
            why = "refused: change files are in use, and the ledger does not load"
            raise L.Refused(why) from None
        return False
    return _mode_of(L, top, data) == "changes"


def lore_reading(L: ModuleType, ledger: Path) -> bool:
    """Return True when a reader of lore must show what waits: also when the mode is unknown."""
    try:
        return lore_mode(L, ledger)
    except L.LedgerError:
        return True


def head_branch(top: Path) -> str:
    """Return the checked-out branch, or '' on a detached HEAD."""
    code, out, _ = git_bytes(["symbolic-ref", "-q", "HEAD"], top)
    ref = os.fsdecode(out.removesuffix(b"\n"))  # not --short: a tag of the same name changes it
    return ref.removeprefix("refs/heads/") if code == 0 else ""


def lore_refusal(L: ModuleType, ledger: Path) -> str:
    """Return why a lore decision waits here, or '' where it may be made; the mode is on."""
    top = repository_top(L, ledger)
    _, data = L.load_ledger(ledger)
    section = section_of(data)
    branch = head_branch(top)
    if section.get("remote"):
        allowed = LORE_BRANCH_RE.fullmatch(branch) is not None
        where = "a lore branch (hacf/pr/lore-<8 hex digits>)"
    else:
        allowed = bool(branch) and branch == section.get("base")
        where = escape(str(section.get("base")))
    if allowed:
        return ""
    return f"lore decisions wait until this branch has landed; they are made on {where}"


def branch_producers(top: Path) -> set[str]:
    """Return every producer name the checked-out branch has had."""
    branch = head_branch(top)
    if not branch:
        return set()
    args = ["config", "--local", "-z", "--get-all", f"branch.{branch}.hacf-producer"]
    code, out, _ = git_bytes(args, top)
    return set(git_names(out)) if code == 0 else set()


def recorded_line(op: str, path: Path) -> str:
    """Return the one line a routed write prints."""
    return (
        f"{op}: recorded as change file {path.as_posix()} (change files are on; the ledger "
        "is written when the branch lands)"
    )


def refuse_rewrite(L: ModuleType, ledger: Path, command: str) -> None:
    """Refuse a command that rewrites the ledger while change files are on."""
    if mode(L, ledger) == "changes":
        raise L.Refused(
            f"refused: {command} rewrites the ledger, and change files are on (the ledger is "
            "written when the branch lands)"
        )


# ---------------------------------------------------------------------------
# change-files on | off | status | check
# ---------------------------------------------------------------------------


def _person_only(L: ModuleType) -> None:
    for name, blocks in (
        (L.OUTBOX_ENV, bool(os.environ.get(L.OUTBOX_ENV))),
        ("HACF_AUTONOMOUS=1", os.environ.get("HACF_AUTONOMOUS") == "1"),
        ("OPENRIG_SESSION_NAME", bool(os.environ.get("OPENRIG_SESSION_NAME"))),
    ):
        if blocks:
            raise L.Refused(f"refused: {name} is set; a person runs change-files on and off")


def _loaded_v2(L: ModuleType, ledger: Path) -> dict:
    _, data = L.load_ledger(ledger)
    if not L.is_v2(data):
        raise L.Refused("refused: change files need a hacf.ledger/v2 ledger (run migrate-v2)")
    errors = [f for f in L.validate_data(data) if f.severity == "error"]
    if errors:
        raise L.Refused(
            f"refused: the ledger has {len(errors)} validation error(s)",
            [finding.line() for finding in errors],
        )
    return data


def slices_lacking_glob(L: ModuleType, top: Path) -> list[str]:
    """Return the SPEC.md of each active slice whose hacf_touches list lacks the glob."""
    import hyper_openrig

    try:
        missions = Path(hyper_openrig.missions_root(top))
    except hyper_openrig.OpenRigError:
        return []
    found = []
    for spec in sorted(missions.glob("*/slices/*/SPEC.md")):
        try:
            front = hyper_openrig.read_frontmatter(spec)
        except (hyper_openrig.OpenRigError, OSError):
            continue
        touches = front.get("hacf_touches")
        if (
            front.get("status") == "active"
            and isinstance(touches, list)
            and CHANGES_GLOB not in touches
        ):
            found.append(Path(os.path.relpath(spec, top)).as_posix())
    return found


def _glob_lines(L: ModuleType, top: Path) -> list[str]:
    lacking = slices_lacking_glob(L, top)
    return [f"{escape(spec)}: hacf_touches lacks {CHANGES_GLOB}" for spec in lacking]


def turn_on(L: ModuleType, ledger: Path) -> list[str]:
    """Turn change files on; the current branch is the base."""
    _person_only(L)
    top = repository_top(L, ledger)
    with L.ledger_lock(ledger):
        branch = current_branch(L, top)
        mode(L, ledger)  # refuses an older copy: on here would start a second, separate state
        before = _loaded_v2(L, ledger)
        section = section_of(before)
        if section.get("enabled") is True:
            raise L.Refused("refused: change files are already on")
        remote = "origin" if git_bytes(["remote", "get-url", "origin"], top)[0] == 0 else None
        after = copy.deepcopy(before)
        after["changes"] = {
            "enabled": True,
            "remote": remote,
            "base": branch,
            "applied": dict(section.get("applied") or {}),
            "open": {},
        }
        L._commit(ledger, before, after, "change-files on")
        note = note_file(L, top)
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("change files are on in this clone\n", encoding="utf-8")
    lines = [f"change files: on (base {branch}, remote {remote or 'none'})"]
    unmerged = L._git(
        [
            "for-each-ref",
            f"--no-merged=refs/heads/{branch}",
            "--format=%(refname:short)",
            "refs/heads",
        ],  # fmt: skip
        top,
    ).stdout.split()
    lines += [f"branch not merged into {branch}: {name}" for name in unmerged]
    return lines + _glob_lines(L, top)


def _off_blockers(L: ModuleType, top: Path, data: dict) -> tuple[list[str], list[str], list[str]]:
    """Return the ids that keep off refused: lore entries, broken files, ledger entries.

    Lore waits until lore-applied.txt names its id (slice 04's rule, as `lore_waiting`): the
    ledger's `applied` list never says so, and `land` writes lore ids there (P393). Of the lore
    that waits, `off` is refused for each proposal and each stale mark that touches a record or a
    waiting proposal (slice 09 MR 8); a mark that touches nothing needs no record, but it still
    refuses `off` unless the ledger's `applied` names it (P394). A file that is
    not a valid change file refuses `off` whatever `applied` says. `applied` keeps its meaning
    for the ledger's own entries: one it names does not refuse. Any unapplied file does: left
    behind, it makes _mode_of refuse every later write.
    """
    entries = read_entries(top)
    applied = section_of(data).get("applied")
    applied = applied if isinstance(applied, dict) else {}
    lore: list[LoreEntry] = []
    broken = {entry.id for entry in entries if not entry.op}
    for path in change_paths(top):
        identifier = entry_id(top, path)
        try:
            found, problem = parse_lore(identifier, path.read_bytes())
        except OSError:
            continue  # unreadable: the unapplied rule below names it
        if found is not None:
            lore.append(found)
        elif problem:
            broken.add(identifier)
    waiting = [entry.id for entry in _unapplied(data, entries) if entry.op]
    readable = {entry.id for entry in [*entries, *lore] if entry.op}
    broken |= {
        i for i in (entry_id(top, path) for path in change_paths(top))
        if i not in applied and i not in readable
    }  # fmt: skip
    # the entries read above: lore_waiting would name the broken files on stderr a second time
    asks = lore_waiting(L, top, source=(lore, lore_applied(top)))
    touching = touching_marks(asks)
    # SPEC 02 MR 2 still holds for lore (P394): a mark that touches nothing needs no record, but
    # a file the ledger's `applied` does not name would make _mode_of refuse every later write
    idle = [m for m in asks.marks if m not in touching and m.id not in applied]
    blocking = [*asks.proposals, *touching, *idle]
    blocking.sort(key=lambda e: (e.producer, e.seq, e.id))
    return [e.id for e in blocking], sorted(broken), waiting


def turn_off(L: ModuleType, ledger: Path) -> list[str]:
    """Turn change files off once every file is applied and no conflict is open.

    The open flags are dropped: their nodes' stored status already says they are not clean.
    """
    _person_only(L)
    top = repository_top(L, ledger)
    with L.ledger_lock(ledger):
        current_branch(L, top)
        before = _loaded_v2(L, ledger)
        section = section_of(before)
        if section.get("enabled") is not True:
            raise L.Refused("refused: change files are not on")
        lore, broken, waiting = _off_blockers(L, top, before)
        conflicts = sorted(open_items(before, "conflict"))
        if lore or broken or waiting or conflicts:
            count = len(waiting) + len(lore) + len(broken)
            raise L.Refused(
                f"refused: {count} change file(s) are not applied and {len(conflicts)} "
                "conflict(s) are open",
                [
                    *(f"not applied: {i}" for i in [*waiting, *lore]),
                    *([LORE_WAITS_NEXT] if lore else []),
                    *(f"not a valid change file: {i}" for i in broken),
                    *([BROKEN_NEXT] if broken else []),
                    *(f"conflict: {i}" for i in conflicts),
                ],
            )
        after = copy.deepcopy(before)
        after["changes"]["enabled"] = False
        after["changes"]["open"] = {}
        L._commit(ledger, before, after, "change-files off")
        note_file(L, top).unlink(missing_ok=True)
    return ["change files: off"]


def status(L: ModuleType, ledger: Path) -> list[str]:
    """Return the mode, and in changes mode the base and the counts."""
    if mode(L, ledger) == "direct":
        return ["change files: off"]
    top = repository_top(L, ledger)
    _, data = L.load_ledger(ledger)
    section = section_of(data)
    applied = section.get("applied")
    lore = lore_waiting(L, top)
    marks = touching_marks(lore)
    return [
        "change files: on",
        f"base: {section.get('base')}",
        f"applied: {len(applied) if isinstance(applied, dict) else 0}",
        f"unapplied: {len(_unapplied(data, read_entries(top)))}",
        f"open: {len(open_items(data))}",
        f"lore: {len(lore.proposals)} proposal(s) and {len(marks)} stale mark(s) wait",
    ]


def check(L: ModuleType, ledger: Path) -> tuple[list[str], bool]:
    """Return (lines, ok): every change file that is not committed as it is, and every slice."""
    if mode(L, ledger) == "direct":
        return ["change files: off"], True
    top = repository_top(L, ledger)
    _, data = L.load_ledger(ledger)
    applied = section_of(data).get("applied")
    applied = applied if isinstance(applied, dict) else {}
    code, out, error = git_bytes(
        [
            "status",
            "--porcelain",
            "-z",
            "--untracked-files=all",
            "--ignored",
            "--no-renames",
            "--",
            CHANGES_DIR,
        ],  # fmt: skip
        top,
    )
    if code != 0:
        raise L.Refused(f"refused: git status failed: {error}")
    problems: dict[str, str] = {}
    for record_ in git_names(out):
        state, path = record_[:2], record_[3:]
        kinds = {"??": "untracked", "!!": "untracked (ignored by git)"}
        what = kinds.get(state) or ("deleted" if "D" in state else None)
        what = what or ("modified" if "M" in state[1] else "staged")
        problems[path] = what
    for path in sorted((top / CHANGES_DIR).rglob("*")) if (top / CHANGES_DIR).is_dir() else []:
        if path.is_dir():
            continue
        rel = path.relative_to(top).as_posix()
        parts = path.relative_to(top / CHANGES_DIR).parts
        if len(parts) != 2 or not FILE_RE.fullmatch(parts[1]):
            problems.setdefault(rel, "not a change-file name")
            continue
        if not PRODUCER_RE.fullmatch(parts[0]):
            problems.setdefault(rel, "folder is not a producer name")
            continue
        sha = applied.get(entry_id(top, path))
        if sha is not None and sha != content_sha256(path.read_bytes()):
            problems.setdefault(rel, "differs from what was applied")
    lines = [f"{escape(path)}: {what}" for path, what in sorted(problems.items())]
    lines += _glob_lines(L, top)
    return (lines, False) if lines else (["change files: check ok"], True)
