#!/usr/bin/env python3
"""`hyper_pr.py check`: advice before a pull request is merged (v0617 slice 11, OPR.99.0.32.11).

`check [<branch>] [--refresh] [--json]` says `recommend`, `ask` or `stop` about a branch, with one
line for each reason, from evidence git and the ledger give. It merges nothing, pushes nothing,
comments nowhere and blocks nobody: the person decides. The default is `ask`; `recommend` has to
be earned, and a fact that could not be read is an `ask`, never a `recommend`.

The branch that is judged is hostile input. The rules that judge it come from the merge base: the
config is read from git at the merge base into a folder of its own, and the only commands this
module runs are the ones that config names under `oracle.default` (with `--refresh`). Nothing
read from the branch is ever run. Every git call whose output is read states its own options, so
a user's settings cannot change the answer, and every path from git is read with `-z`.

`open` runs the check first and shows it. A `stop` that the person goes ahead with keeps its
reason in a tracked change file, `<producer>/<number>-override.json`, so a squash or a rebase
carries it to the base with the code it excuses; `land` prints it.

This module is imported only by `hyper_pr.py`; it imports `hyper_engine` (the config and the
credential shapes) when a check runs.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

import _runtime
import hyper_changes
import hyper_ledger
import hyper_openrig
import hyper_pr as P
import hyper_scans

L = hyper_ledger
C = hyper_changes

TIMEOUT = P.TIMEOUT_S
CHECKS = f"{P.STATE_DIR}/{P.STATE_CHECKS}.json"
NO_RECORD = (
    "no record of the overrides open wrote here; every override on this branch is unbound: "
    "run open again to re-record"
)
OVERRIDE_RE = re.compile(re.escape(C.CHANGES_DIR) + r"/([^/]+)/([0-9]{6})-override\.json")
PROOF_RE = re.compile(r"missions/[^/]+/slices/[^/]+/proof/[^/]+\.md")
BOOKKEEPING = ("missions/", f"{C.CHANGES_DIR}/")  # a commit that touches only these is not code
EXCUSED = ("missions/", "spec/", f"{C.CHANGES_DIR}/")  # a slice commit may differ from its proof
LORE_ROOT, LORE_DIR = "lore_hypergraph.yml", "lore/"
ADVICE = "advice only: the person decides"
MOVED = "main may have moved"
LEVELS = {"recommend": 0, "ask": 1, "stop": 2}
REASON_PROMPT = "why do you go ahead anyway? one line: "
REFRESH_CONFLICT = "the team resolves it and audits again what it touches"


class Row(NamedTuple):
    """One reason: `stop` or `ask`, its line, and whether a person may override it."""

    level: str
    line: str
    fixed: bool = False


class Overridden(NamedTuple):
    """A `stop` line that an override file on the branch already carries."""

    line: str
    why: str
    by: str


class Result(NamedTuple):
    """What the check found."""

    verdict: str
    rows: list  # [Row] that count
    overridden: list  # [Overridden]
    checks: str  # `checks: passed here, <time>`, or ''
    head: str
    base: str
    kind: str  # `branch` or `lore`
    name: str
    unbound: tuple = ()  # override files `open` did not write here, by path


def _engine():
    """The engine module, imported when a check runs (it is the one place the config is read)."""
    import hyper_engine

    return hyper_engine


def _read(top: Path, args: list[str], what: str) -> bytes:
    return P._read(top, args, what)


# ---------------------------------------------------------------------------
# Which branch
# ---------------------------------------------------------------------------


def _head_branch(top: Path) -> str:
    """The checked-out branch, else `Refused`."""
    code, out, _ = C.git_bytes(["symbolic-ref", "-q", "--short", "HEAD"], top)
    name = out.decode("utf-8", "replace").strip()
    if code != 0 or not name:
        raise P.Refused("no branch is checked out here; name the branch to check")
    return name


def _resolve(top: Path, name: str | None, base: str) -> tuple[str, str, str]:
    """(the branch to judge, its tip, `branch` or `lore`) for the name the person gave.

    A source branch, its `hacf/pr/` copy (judged as the source it was opened from) or a lore
    branch; no name means the checked-out branch.
    """
    name = _head_branch(top) if name is None else name
    shown = P._e(name)
    code = C.git_bytes(["check-ref-format", f"refs/heads/{name}"], top)[0]
    if not name or name.startswith("-") or code != 0:
        raise P.Refused(f"{shown} is not the name of a branch")
    if name == base:
        raise P.Refused(f"{shown} is the base branch; a pull request is made from another branch")
    kind = "branch"
    if C.LORE_BRANCH_RE.fullmatch(name):
        kind = "lore"
    elif name.startswith(P.PR_PREFIX):
        state = P._read_state(top, name.removeprefix(P.PR_PREFIX))
        if state is not None and P._tip(top, f"refs/heads/{state['source']}", TIMEOUT):
            name = state["source"]
    tip = P._tip(top, f"refs/heads/{name}", TIMEOUT)
    if tip is None:
        raise P.Refused(f"{P._e(name)} is not a local branch")
    return name, tip, kind


# ---------------------------------------------------------------------------
# Facts from git
# ---------------------------------------------------------------------------


def _paths(top: Path, mb: str, head: str) -> list[str]:
    """The paths the branch changed, a moved file at its old path too (`--no-renames`)."""
    return L.changed_paths(f"{mb}..{head}", top)


def _tracked(top: Path, rev: str, path: str) -> bool:
    out = _read(top, ["ls-tree", "-z", rev, "--", f":(literal){path}"], f"looking for {path}")
    return bool(out)


def _credentials(top: Path, mb: str, head: str, secrets: str = "core") -> list[str]:
    """`<file>:<line>: <shape>` for each credential shape on an added line; never the value.

    The options are the engine's own for scanning (`_stage_and_scope`), with both prefixes named;
    `--text` is added so that a `-diff` attribute cannot turn a file's lines into "Binary files
    differ". `secrets` is the base's `scans.secrets`: `wide` adds the wider shapes (slice 02).
    """
    args = [
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--text",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "-U0",
        mb,
        head,
        "--",
    ]
    text = _read(top, args, "scanning the branch for credentials").decode("utf-8", "replace")
    return hyper_scans.credential_hits(text, hyper_scans.SETS[secrets])


class Commit(NamedTuple):
    """One commit of the range."""

    sha: str
    parents: int
    slices: list
    subject: str
    files: list


def _commits(top: Path, mb: str, head: str) -> list[Commit]:
    """The commits of `mb..head`, newest first, with the files each one edited itself.

    A merge shows only what it changed against all of its parents (`dense-combined`), so a clean
    merge of the base has no files. The settings that change this output are stated here.
    """
    fmt = "%x1e%H%x1f%P%x1f%(trailers:key=HACF-Slice,valueonly,separator=%x1d)%x1f%s"
    args = ["-c", "trailer.separators=:", "-c", "core.quotePath=false", "log", "-z"]
    args += ["--no-show-signature", "--no-color", "--no-renames", "--diff-merges=dense-combined"]
    args += ["--name-only", f"--format={fmt}", f"{mb}..{head}", "--"]
    out = _read(top, args, "listing the commits of the branch")
    listed = _read(top, ["rev-list", "-z", f"{mb}..{head}"], "listing the commits")
    known = set(C.git_names(listed))
    commits: list[Commit] = []
    fields = [f.removeprefix(b"\n") for f in out.split(b"\0")]
    for field in fields:
        if field.startswith(b"\x1e"):
            parts = field[1:].decode("utf-8", "replace").split("\x1f")
            if len(parts) == 4 and parts[0] in known:
                slices = [s.strip() for s in parts[2].split("\x1d") if s.strip()]
                commits.append(Commit(parts[0], len(parts[1].split()), slices, parts[3], []))
                known.discard(parts[0])
                continue
        if field and commits:
            commits[-1].files.append(os.fsdecode(field))
    return commits


def _counted(commit: Commit) -> bool:
    """A commit with no `HACF-Slice` trailer counts unless it only moved bookkeeping."""
    if commit.slices:
        return False
    return any(not f.startswith(BOOKKEEPING) for f in commit.files)


def _proofs(top: Path, head: str) -> dict[str, list[tuple[tuple, str, dict]]]:
    """{slice id: [(order, path, header)]} of the proof files in the head's tree, oldest first."""
    files = P._read(top, ["ls-tree", "-r", "-z", "--full-tree", head, "--", "missions"], "proofs")
    wanted: dict[str, str] = {}
    for field in files.split(b"\0"):
        meta, _tab, name = field.partition(b"\t")
        parts = meta.split()
        path = os.fsdecode(name)
        if name and len(parts) == 3 and parts[1] == b"blob" and PROOF_RE.fullmatch(path):
            wanted[path] = parts[2].decode("ascii")
    blobs = P._blobs(top, list(wanted.values()))
    found: dict[str, list[tuple[tuple, str, dict]]] = {}
    for path in sorted(wanted):
        stem = path.rpartition("/")[2]
        digits = re.match(r"[0-9]+", stem)
        order = (int(digits.group()) if digits else -1, stem)
        try:
            text = blobs[wanted[path]].decode("utf-8")
            problems = hyper_openrig.c1_problems(text)
            header = hyper_openrig.split_frontmatter(text)[2]
        except Exception:  # a hand-made file may be anything
            found.setdefault("", []).append((order, path, {}))
            continue
        if problems or not isinstance(header.get("slice"), str):
            found.setdefault("", []).append((order, path, {}))
            continue
        found.setdefault(header["slice"], []).append((order, path, header))
    for items in found.values():
        items.sort(key=lambda item: item[0])
    return found


def _slice_rows(top: Path, head: str, commits: list[Commit], changed: list[str]) -> list[Row]:
    """MR 3: a slice commit has a PASS proof whose candidate is the commit's own code."""
    rows: list[Row] = []
    proofs = _proofs(top, head)
    for path in sorted(p for _o, p, _h in proofs.get("", []) if p in changed):
        rows.append(Row("ask", f"a proof file cannot be read as one: {P._e(path)}"))
    last: dict[str, Commit] = {}
    for commit in commits:  # newest first: the first seen is the slice's last commit
        for sid in commit.slices:
            last.setdefault(sid, commit)
    for sid, commit in sorted(last.items()):
        shown, at = P._text(sid), commit.sha[:10]
        newest = proofs.get(sid, [])[-1:]
        if not newest:
            rows.append(Row("ask", f"slice {shown} ({at}) has no proof"))
            continue
        _order, path, header = newest[0]
        if header.get("verdict") != "PASS":
            verdict = P._text(str(header.get("verdict")))
            rows.append(Row("ask", f"slice {shown}: its newest proof is {verdict}, not PASS"))
            continue
        candidate = header.get("candidate_sha")
        if not isinstance(candidate, str) or not P.OID.fullmatch(candidate):
            rows.append(Row("ask", f"slice {shown}: its proof names no commit as its candidate"))
        elif P._tip(top, candidate, TIMEOUT) is None:
            rows.append(
                Row("ask", f"slice {shown}: its proof's candidate {candidate[:10]} is not in here")
            )
        else:
            differs = [
                p for p in L.changed_paths(f"{candidate}..{commit.sha}", top)
                if not p.startswith(EXCUSED)
            ]  # fmt: skip
            if differs:
                names = ", ".join(P._e(p) for p in differs)
                rows.append(
                    Row(
                        "ask",
                        f"slice {shown}: commit {at} differs from its proof's candidate: {names}",
                    )
                )
    return rows


# ---------------------------------------------------------------------------
# The ledger's view of the branch
# ---------------------------------------------------------------------------


class Own(NamedTuple):
    """The change files of the branch, and the ledger with and without them."""

    entries: list  # the branch's own ledger change files (Entry), problems included
    on_base: dict
    after: dict
    files: dict  # {path: object id} of every change file in the head's tree


def _own(top: Path, plan: P.Plan, base_ref: str, head: str) -> Own:
    """Replay the base's change files, then the branch's own, as `_unsettled` does."""
    base_entries = P._entries_at(top, P._tree_files(top, base_ref))
    known = {entry.id: entry.sha for entry in base_entries}
    files = P._tree_files(top, head)
    own = [e for e in P._entries_at(top, files) if known.get(e.id) != e.sha]
    try:
        index = C.landing_index(L, top, plan.data, base_entries)
        on_base = C.replay(L, plan.data, base_entries, index, plan.ledger)
        after = C.replay(L, on_base, own, {}, plan.ledger)
    except L.LedgerError as exc:
        raise P.Refused(str(exc)) from None
    return Own(own, on_base, after, files)


def _flagged(entries: list) -> set[str]:
    """The nodes that a change file of the branch flagged: a mark below `clean`, or a new node."""
    nodes: set[str] = set()
    for entry in entries:
        if entry.problem:
            continue
        if entry.op == "mark" and entry.args.get("status") in ("dirty", "needs_review"):
            nodes |= set(P._touched(entry))
        elif entry.op == "ensure-node" and entry.base.get(entry.args.get("id")) is None:
            nodes |= set(P._touched(entry))
    return nodes


def _node_rows(top: Path, own: Own, paths: list[str]) -> list[Row]:
    """MR 3: every node whose files changed was flagged on the branch and is clean in its view."""
    rows: list[Row] = []
    code = [p for p in paths if not p.startswith(BOOKKEEPING)]
    nodes, unmapped = L.map_paths(own.after, code)
    flagged = _flagged(own.entries)
    index = L.node_index(own.after)
    for node in nodes:
        shown = P._text(node)
        if node not in flagged:
            rows.append(Row("ask", f"node {shown}: its files changed and nothing flagged it here"))
        elif index.get(node, {}).get("status") != "clean":
            status = P._text(str(index.get(node, {}).get("status")))
            rows.append(Row("ask", f"node {shown} is {status} in the branch's view, not clean"))
    if unmapped:
        rows.append(
            Row("ask", "changed, and no node covers: " + ", ".join(P._e(p) for p in unmapped))
        )
    return rows


def _unreadable(top: Path, own: Own, held: dict) -> list[Row]:
    """MR 3: a change file of the branch that cannot be read is an `ask`.

    A ledger file that does not parse is a problem of its entry. A lore file is read as lore is
    (`parse_lore`); a file that is neither names no tool of ours and is left alone.
    """
    rows = [
        Row("ask", f"change file {P._text(e.id)} cannot be read ({P._text(e.problem)})")
        for e in own.entries
        if e.problem
    ]
    seen = {e.id for e in own.entries}
    names = sorted(
        p
        for p, oid in own.files.items()
        if p.endswith(".json") and held.get(p) != oid and not OVERRIDE_RE.fullmatch(p)
    )
    blobs = P._blobs(top, [own.files[p] for p in names])
    for path in names:
        identifier = C._make_id(path[len(C.CHANGES_DIR) + 1 :])
        why = C.parse_lore(identifier, blobs[own.files[path]])[1]
        if why and identifier not in seen:
            rows.append(Row("ask", f"change file {P._text(identifier)} cannot be read ({why})"))
    return rows


# ---------------------------------------------------------------------------
# The config of the merge base, and the recorded checks
# ---------------------------------------------------------------------------


class Config(NamedTuple):
    """What the merge base's config says: the protected paths and the commands to run."""

    protected: list
    commands: list  # [[argv]]; empty when the base has no config or names none
    allowed: list
    secrets: object = "core"  # `scans.secrets` in the base's hacf.yml; a value to ask about if odd
    licences: object = "off"  # `scans.licences` likewise: `on` or `off`, else a value to ask about
    migrations: object = None  # `scans.migrations` as written; None when the base names none


def _config(top: Path, mb: str) -> Config:
    """The config as the merge base has it, from git, in a folder of its own.

    `commands` are the base's own `oracle.default`; the engine's built-in one is never run.
    """
    engine = _engine()
    named = False
    secrets: object = "core"
    licences: object = "off"
    migrations: object = None
    with tempfile.TemporaryDirectory(prefix="hacf-check-") as folder:
        for rel in (engine.CONFIG_REL, engine.LOCAL_REL):
            if not _tracked(top, mb, rel):
                continue
            raw = _read(top, ["cat-file", "blob", f"{mb}:{rel}"], f"reading {rel}")
            target = Path(folder) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            try:
                mapping = engine._yaml_mapping(target)
            except engine.EngineError:
                continue  # resolve_config below says what is wrong with it
            if rel == engine.LOCAL_REL:
                secrets = _secrets_setting(mapping)
                licences = _licences_setting(target)
                migrations = _migrations_setting(mapping)
                mapping = mapping.get("orchestration")
            section = mapping.get("oracle") if isinstance(mapping, dict) else None
            if isinstance(section, dict) and "default" in section:
                named = True  # the base's own file names it; the embedded default does not count
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                config, _ignored = engine.resolve_config(Path(folder))
        except engine.EngineError as exc:
            raise P.Refused(f"the base's config cannot be read ({P._text(str(exc))})") from None
    oracle = config.get("oracle") if isinstance(config.get("oracle"), dict) else {}
    commands = oracle.get("default") if named else []
    commands = commands if isinstance(commands, list) else []
    allowed = oracle.get("allowed_executables")
    return Config(
        [p for p in config.get("protected_paths", []) if isinstance(p, str)],
        commands,
        allowed if isinstance(allowed, list) else [],
        secrets,
        licences,
        migrations,
    )


def _secrets_setting(mapping: object) -> object:
    """`scans.secrets` of a hacf.yml mapping: `core` when it is not there, else the value as is.

    A missing file, key or `scans: {}` is `core`. Anything that is not `core` or `wide` comes back
    as it is, for `_branch_rows` to ask about (F13); it is never read as off.
    """
    scans = mapping.get("scans") if isinstance(mapping, dict) else None
    if scans is None or scans == {}:
        return "core"
    if not isinstance(scans, dict):
        return "(scans is not a mapping)"
    return scans.get("secrets", "core")


def _licences_setting(path: Path) -> object:
    """`scans.licences` of a hacf.yml: `off` when it is not there, else the value as written.

    PyYAML reads an unquoted `on`, `off` and `yes` as booleans, so `yes` would be `on`. This read
    keeps those words as text: only `on` and `off` are values, and any other is one `ask` (F13).
    """
    yaml = _engine().yaml

    class _Plain(yaml.SafeLoader):
        """A SafeLoader that reads yes, no, on, off, true and false as text."""

    _Plain.yaml_implicit_resolvers = {
        first: [(tag, rx) for tag, rx in rules if tag != "tag:yaml.org,2002:bool"]
        for first, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }
    try:
        loader = _Plain(path.read_text(encoding="utf-8"))
        try:
            data = loader.get_single_data()
        finally:
            loader.dispose()
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return "off"  # `_config` has already read the file; resolve_config names what is wrong
    scans = data.get("scans") if isinstance(data, dict) else None
    if not isinstance(scans, dict):
        return "off"  # a scans that is not a mapping is asked about once, under scans.secrets
    return scans.get("licences", "off")


def _migrations_setting(mapping: object) -> object:
    """`scans.migrations` of a hacf.yml mapping as written, or None when the base names none.

    A missing file, key or `scans: {}`, and `migrations:` or `migrations: {}`, are None (off). A
    `scans` that is not a mapping is asked about once, under `scans.secrets`.
    """
    scans = mapping.get("scans") if isinstance(mapping, dict) else None
    if not isinstance(scans, dict) or "migrations" not in scans:
        return None
    value = scans["migrations"]
    return None if value is None or value == {} else value


def _migration_globs(value: object) -> tuple[list[str], list[Row]]:
    """(the globs to scan, the `ask` rows) for the base's `scans.migrations` (F13).

    Only a mapping with a `paths` list of strings turns the check on. Anything else is one `ask`
    naming it, and never on or off: a value that is not a mapping, a key other than `paths`, or a
    `paths` that is not a list of strings.
    """
    if value is None:
        return [], []
    if not isinstance(value, dict):
        shown = P._text(str(value))[:80]
        return [], [Row("ask", f"scans.migrations is {shown}: use a mapping with paths")]
    rows = [
        Row("ask", f"scans.migrations.{P._text(str(key))[:80]} is not a key: use paths")
        for key in value
        if key != "paths"
    ]
    if "paths" not in value:
        return [], rows
    paths = value["paths"]
    if isinstance(paths, list) and all(isinstance(p, str) for p in paths):
        return paths, rows
    shown = P._text(str(paths))[:80]
    return [], rows + [Row("ask", f"scans.migrations.paths is {shown}: use a list of strings")]


def _migration_rows(top: Path, mb: str, head: str, globs: list[str]) -> list[Row]:
    """A `stop` for each destructive statement the branch adds in a named file, unless excused.

    `ask` for each file that cannot be told. The rows hold a file, a line and a rule's label,
    never the SQL.
    """
    hits, untold = hyper_scans.scan_migrations(top, [mb, head], globs, head)
    rows = [
        Row("stop", P._text(f"destructive migration: {h.file}:{h.line}: {h.label}"))
        for h in hits
        if h.excused is None
    ]
    rows += [
        Row("ask", P._text(f"migrations: cannot tell: {u.file}:{u.line}: {u.reason}"))
        for u in untold
    ]
    return rows


def _skip_override(path: str) -> bool:
    return OVERRIDE_RE.fullmatch(path) is not None


def tree_id(top: Path, rev: str, *, skip=_skip_override) -> str:
    """The git tree id of `rev` without the files `skip` names, computed here, written nowhere.

    With nothing skipped it is `git rev-parse <rev>^{tree}`; a test says so. The record of the
    project's checks is keyed on it, so an override file (a change file added later) does not
    undo a run.
    """
    raw = _read(top, ["ls-tree", "-r", "-z", "--full-tree", rev], "reading the tree")
    root: dict = {}
    width = 0
    for record in raw.split(b"\0"):
        meta, _tab, path = record.partition(b"\t")
        parts = meta.split(b" ")
        if not path or len(parts) != 3 or skip(os.fsdecode(path)):
            continue
        width = len(parts[2])
        node = root
        names = path.split(b"/")
        for name in names[:-1]:
            node = node.setdefault(name, {})
        node[names[-1]] = (parts[0], bytes.fromhex(parts[2].decode("ascii")))
    algorithm = "sha256" if width == 64 else "sha1"

    def build(node: dict) -> bytes:
        items = []
        for name, value in node.items():
            if isinstance(value, dict):
                items.append((name + b"/", b"40000", name, build(value)))
            else:
                items.append((name, value[0], name, value[1]))
        body = b"".join(
            m + b" " + n + b"\0" + o for _k, m, n, o in sorted(items, key=lambda i: i[0])
        )
        return hashlib.new(algorithm, b"tree %d\0" % len(body) + body).digest()

    return build(root).hex()


def _recorded(top: Path, key: str, commands: list) -> str | None:
    """The time of the recorded passing run of these commands on this content, else None."""
    try:
        data = json.loads((top / CHECKS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("tree") != key or data.get("commands") != commands:
        return None
    return data["at"] if isinstance(data.get("at"), str) and data["at"] else None


# ---------------------------------------------------------------------------
# Overrides
# ---------------------------------------------------------------------------


def _override_files(top: Path, rev: str) -> dict[str, str]:
    """{path: object id} of the override files in a tree."""
    return {p: o for p, o in P._tree_files(top, rev).items() if OVERRIDE_RE.fullmatch(p)}


def _parse_override(raw: bytes) -> tuple[list[str], str, str] | None:
    """(reasons, why, by) of an override file, or None when it is not a well-formed one."""
    try:
        document = json.loads(raw.decode("utf-8"))
        args = document["args"]
        reasons, why, by = args["reasons"], args["why"], args["by"]
        ok = (
            document.get("tool") == "hyper_pr"
            and document.get("op") == "override"
            and isinstance(reasons, list)
            and all(isinstance(r, str) for r in reasons)
            and isinstance(why, str)
            and isinstance(by, str)
        )
    except Exception:  # a hand-made file may be anything
        return None
    return (reasons, why, by) if ok else None


def _overrides_of(
    top: Path, mb: str, head: str, source: str
) -> tuple[dict[str, tuple[str, str]], list[Row], list[str]]:
    """{stop line: (why, by)} from the override files the branch added that `open` wrote here.

    An added file counts only when its path and object id are in the branch's state file; one that
    is not is a `stop` row and a path in the third item. Rows for unreadable files, too.
    """
    old = set(_override_files(top, mb))
    found = {p: o for p, o in _override_files(top, head).items() if p not in old}
    # the slug of a `hacf/pr/<slug>` name is the part after the prefix; `_resolve` leaves that
    # name when the state file has no source or the source branch is gone
    slug = source.removeprefix(P.PR_PREFIX) if source.startswith(P.PR_PREFIX) else P.slug_of(source)
    written = P._overrides_recorded(top, slug)
    where = P._state_path(top, slug).relative_to(top).as_posix()
    blobs = P._blobs(top, list(found.values()))
    lines: dict[str, tuple[str, str]] = {}
    rows: list[Row] = []
    unbound: list[str] = []
    for path in sorted(found):
        parsed = _parse_override(blobs[found[path]])
        if parsed is None:
            rows.append(Row("ask", f"override file {P._e(path)} cannot be read"))
            continue
        if {"path": path, "blob": found[path]} not in written:
            changed = any(e["path"] == path for e in written)
            why = "its content changed after open wrote it" if changed else f"no record in {where}"
            rows.append(Row("stop", f"override {P._e(path)} was not written by open here ({why})"))
            unbound.append(P._e(path))
            continue
        reasons, why, by = parsed
        for reason in reasons:
            lines.setdefault(reason, (why, by))
    if unbound and P._read_record(top, slug) is None:
        rows.insert(0, Row("ask", NO_RECORD))
    return lines, rows, unbound


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------


def _try(rows: list[Row], what: str, call, default=None):
    """Run one fact-finding call; a fact that cannot be read becomes an `ask`, never a pass."""
    try:
        return call()
    except (P.Refused, P.NotKnown, L.LedgerError, hyper_scans.CannotTell, OSError) as exc:
        rows.append(Row("ask", f"could not read {what}: {P._text(str(exc))}"))
        return default


LOCK_REL = "uv.lock"


def _licence_rows(top: Path, mb: str, head: str) -> list[Row]:
    """One `ask` per package the branch adds to `uv.lock` or whose version it changes, not safe.

    The licence is read from the METADATA already in the project's `.venv`, as `hyper_scans.py
    licences` does: nothing is installed to judge it, so a package that is not installed here is
    `not installed here` until its licence is read by hand. No `uv.lock` on the branch is one ask.
    """
    if not _tracked(top, head, LOCK_REL):
        return [Row("ask", "licences: cannot tell: no uv.lock")]
    new = _read(top, ["cat-file", "blob", f"{head}:{LOCK_REL}"], f"reading {LOCK_REL}")
    old = None
    if _tracked(top, mb, LOCK_REL):
        old = _read(top, ["cat-file", "blob", f"{mb}:{LOCK_REL}"], f"reading {LOCK_REL}")
    if old == new:
        return []
    added = hyper_scans.new_packages(
        old.decode("utf-8", "replace") if old is not None else None,
        new.decode("utf-8", "replace"),
    )
    judged = hyper_scans.judge_packages(added, top / ".venv")
    return [
        Row("ask", f"licence of {P._text(r.name)} {P._text(str(r.version))}: {r.verdict}")
        for r in judged
        if r.verdict != hyper_scans.VERDICT_SAFE
    ]


def _branch_rows(top: Path, plan: P.Plan, base_ref: str, mb: str, head: str, name: str) -> tuple:
    """(rows, the config) for a source branch."""
    rows: list[Row] = []
    paths = _try(rows, "the changed paths", lambda: _paths(top, mb, head), [])
    held = _try(rows, "the base's change files", lambda: P._tree_files(top, mb), {})
    for path in paths:
        if path in held:
            rows.append(
                Row(
                    "stop",
                    f"change file {P._e(path)} that the base has was edited, renamed or deleted",
                )
            )
    for path in paths:
        if path == LORE_ROOT or path.startswith(LORE_DIR) or path == C.LORE_APPLIED:
            rows.append(
                Row(
                    "stop",
                    f"lore changed on this branch: {P._e(path)}; lore lands with hyper_pr.py lore",
                )
            )
    tracked = _try(rows, "the ledger", lambda: _tracked(top, head, L.LEDGER_REL), False)
    if tracked:
        rows.append(Row("stop", f"{L.LEDGER_REL} is tracked on this branch", fixed=True))
    # The base's config is read first (its setting names the shapes); its failure row stays last.
    config_rows: list[Row] = []
    config = _try(config_rows, "the base's config", lambda: _config(top, mb))
    secrets = config.secrets if config is not None else "core"
    if not (isinstance(secrets, str) and secrets in hyper_scans.SETS):
        rows.append(Row("ask", f"scans.secrets is {P._text(str(secrets))[:80]}: use core or wide"))
        secrets = "core"
    hits = _try(
        rows, "the diff for credentials", lambda: _credentials(top, mb, head, str(secrets)), []
    )
    for hit in hits:
        rows.append(Row("stop", f"credential shape: {P._text(hit)}"))
    licences = config.licences if config is not None else "off"
    if not (isinstance(licences, str) and licences in ("on", "off")):
        rows.append(Row("ask", f"scans.licences is {P._text(str(licences))[:80]}: use on or off"))
    elif licences == "on":
        rows += _try(rows, "the licences", lambda: _licence_rows(top, mb, head), [])
    globs, odd = _migration_globs(config.migrations if config is not None else None)
    rows += odd
    if globs:
        rows += _try(rows, "the migrations", lambda: _migration_rows(top, mb, head, globs), [])
    conflicts = _try(rows, "the conflicts", lambda: P._unsettled(top, plan, base_ref, head), [])
    for line in conflicts:
        rows.append(Row("stop", f"unsettled {P._text(line)}", fixed=True))

    commits = _try(rows, "the commits", lambda: _commits(top, mb, head), [])
    for commit in commits:
        if _counted(commit):
            rows.append(
                Row(
                    "ask",
                    f"commit {commit.sha[:10]} has no HACF-Slice trailer: "
                    f"{P._text(commit.subject)}",
                )
            )
    rows += _try(rows, "the proofs", lambda: _slice_rows(top, head, commits, paths), [])

    own = _try(rows, "the branch's change files", lambda: _own(top, plan, base_ref, head))
    if own is not None:
        rows += _node_rows(top, own, paths)
        rows += _try(rows, "the change files", lambda: _unreadable(top, own, held), [])
    rows += config_rows
    if config is not None:
        for path in paths:
            if _engine()._matches(path, config.protected):
                rows.append(Row("ask", f"protected path changed: {P._e(path)}"))
    return rows, config


def _lore_rows(top: Path, base_ref: str, head: str, name: str) -> list[Row]:
    """MR 5: a lore branch is judged by slice 10's own checks, in a folder of its own."""
    rows: list[Row] = []
    lore = P._lore_module()
    tip = P._tip(top, base_ref, TIMEOUT)
    tree = None
    try:
        tree = lore._make_tree(top, head)
        if P._is_ancestor(top, tip, lore._head(tree), TIMEOUT) is not True:
            lore._merge(tree, base_ref, name, lore.ABANDON_THEN.format(name=name))
        listed = lore._check(top, tree, base_ref, lore._head(tree), name)
        rows += [Row("ask", f"decision: {P._text(line)}") for line in listed]
    except P.Refused as exc:
        parts = str(exc).split("\n  ")
        for line in parts[1:] or parts:
            rows.append(Row("stop", P._text(line)))
    finally:
        lore._remove_tree(top)
    return rows


def evaluate(top: Path, name: str | None) -> Result:
    """The verdict and its reasons for a branch; `Refused` when the question cannot be asked."""
    plan = P._plan(top)
    remote, base = plan.remote, plan.base
    P._check_remote(top, remote, TIMEOUT)
    P._check_fetch_mapping(top, remote, TIMEOUT)
    source, head, kind = _resolve(top, name, base)
    rows: list[Row] = []
    try:
        P._fetch(top, remote, base)
    except P.Refused as exc:
        rows.append(Row("ask", f"{MOVED}: {P._text(str(exc))}; this is the base as last fetched"))
    base_ref = f"refs/remotes/{remote}/{base}"
    base_tip = P._tip(top, base_ref, TIMEOUT)
    if base_tip is None:
        rows.append(Row("ask", f"{MOVED}: the base {P._e(remote)}/{P._e(base)} is not known here"))
        return _result(top, rows, {}, "", head, "", kind, source)
    code, out, _ = C.git_bytes(["merge-base", head, base_tip], top)
    mb = out.decode("ascii", "replace").strip()
    if code != 0 or not P.OID.fullmatch(mb):
        rows.append(Row("ask", f"{P._e(source)} and the base share no history"))
        return _result(top, rows, {}, "", head, base_tip, kind, source)
    config = None
    if kind == "lore":
        rows += _lore_rows(top, base_ref, head, source)
    else:
        more, config = _branch_rows(top, plan, base_ref, mb, head, source)
        rows += more
    if mb != base_tip:
        rows.append(
            Row(
                "ask",
                f"{MOVED}: {P._e(remote)}/{P._e(base)} has commits that {P._e(source)} lacks; "
                "run check --refresh",
            )
        )
    checks = ""
    if kind != "lore":
        checks = _checks_line(top, rows, head, config)
    found = _try(rows, "the overrides", lambda: _overrides_of(top, mb, head, source), ({}, [], []))
    overrides, bad, unbound = found
    rows += bad
    return _result(top, rows, overrides, checks, head, base_tip, kind, source, tuple(unbound))


def _checks_line(top: Path, rows: list[Row], head: str, config: Config | None) -> str:
    """`checks: passed here, <time>` when the project's checks are recorded for this content."""
    if config is None:
        return ""
    if not config.commands:
        rows.append(Row("ask", "the base's config names no check to run (oracle.default)"))
        return ""
    key = _try(rows, "the tree", lambda: tree_id(top, head))
    if key is None:
        return ""
    at = _recorded(top, key, config.commands)
    if at is None:
        rows.append(
            Row(
                "ask",
                "no passing run of the project's checks is recorded for this content; "
                "run check --refresh",
            )
        )
        return ""
    return f"checks: passed here, {P._text(at)}"


def _result(top, rows, overrides, checks, head, base, kind, name, unbound=()) -> Result:
    """Split the rows into those that count and the stops that an override already carries."""
    kept: list[Row] = []
    excused: list[Overridden] = []
    for row in rows:
        carried = overrides.get(row.line)
        if row.level == "stop" and not row.fixed and carried is not None:
            excused.append(Overridden(row.line, P._text(carried[0]), P._text(carried[1])))
        else:
            kept.append(row)
    verdict = max((r.level for r in kept), key=LEVELS.get, default="recommend")
    return Result(verdict, kept, excused, checks, head, base, kind, name, unbound)


def render(result: Result) -> str:
    """The text of a result: the verdict, one line per reason, and the advice line."""
    lines = [f"verdict: {result.verdict}"]
    lines += [f"  {row.level}: {row.line}" for row in result.rows]
    lines += [
        f"  overridden by {P._text(o.by)}: {P._text(o.why)} ({o.line})" for o in result.overridden
    ]
    if result.checks:
        lines.append(f"  {result.checks}")
    lines.append(ADVICE)
    return "\n".join(lines)


def as_json(result: Result) -> str:
    """The same, as JSON."""
    return json.dumps(
        {
            "verdict": result.verdict,
            "kind": result.kind,
            "branch": result.name,
            "head": result.head,
            "base": result.base,
            "reasons": [{"level": r.level, "line": r.line} for r in result.rows],
            "overridden": [{"line": o.line, "why": o.why, "by": o.by} for o in result.overridden],
            "unbound": list(result.unbound),
            "checks": result.checks or None,
            "advice": ADVICE,
        },
        indent=2,
        sort_keys=True,
    )


# ---------------------------------------------------------------------------
# --refresh
# ---------------------------------------------------------------------------


def _say(text: str, to_stderr: bool) -> None:
    print(text, file=sys.stderr if to_stderr else sys.stdout, flush=True)


def _clean_tree(top: Path) -> None:
    """`Refused` unless git status shows nothing, with options no setting can turn off."""
    args = ["status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"]
    out = _read(top, args, "reading the status")
    if out:
        shown = ", ".join(P._e(r[3:]) for r in C.git_names(out))
        raise P.Refused(f"--refresh needs a clean tree, and git status shows: {shown}")


def _merge_base_in(top: Path, branch: str, base_ref: str, remote: str, base: str) -> bool:
    """Merge the base in as an ordinary commit; undo a conflict. True when it merged."""
    before = P._tip(top, "HEAD", TIMEOUT)
    args = ["merge", "--no-ff", "--no-edit", "--no-verify-signatures", "--no-autostash", base_ref]
    code, _out, error = C.git_bytes(args, top)
    if code == 0:
        return True
    conflicted = C.git_names(
        C.git_bytes(["diff", "--name-only", "-z", "--diff-filter=U", "--no-renames"], top)[1]
    )
    C.git_bytes(["merge", "--abort"], top)
    if P._tip(top, "HEAD", TIMEOUT) != before or _read(
        top, ["status", "--porcelain", "-z", "--untracked-files=no"], "reading the status"
    ):
        raise P.Refused(
            f"merging {P._e(remote)}/{P._e(base)} into {P._e(branch)} failed, and the merge could "
            "not be undone; look at git status"
        )
    if conflicted:
        names = ", ".join(P._e(p) for p in conflicted)
        raise P.Refused(
            f"merging {P._e(remote)}/{P._e(base)} into {P._e(branch)} conflicts in {names}; the "
            f"merge was undone, so the branch is as it was: {REFRESH_CONFLICT}"
        )
    raise P.Refused(
        f"merging {P._e(remote)}/{P._e(base)} into {P._e(branch)} failed: {error}; "
        "the branch is as it was"
    )


def _run_commands(top: Path, config: Config, to_stderr: bool) -> int:
    """Run each command of the config in the checkout, output shown; the first failure's code."""
    for argv in config.commands:
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)):
            raise P.Refused("the base's config names a check that is not a command")
        if argv[0] not in config.allowed:
            raise P.Refused(
                f"the base's config names {P._text(argv[0])}, which is not in "
                "oracle.allowed_executables"
            )
    for argv in config.commands:
        shown = " ".join(P._text(a) for a in argv)
        _say(f"running: {shown}", to_stderr)
        try:
            done = subprocess.run(
                argv,
                cwd=top,
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr if to_stderr else None,
                check=False,
            )
        except OSError as exc:
            _say(f"checks: could not run {shown} ({P._text(str(exc))})", to_stderr)
            return 127
        if done.returncode != 0:
            _say(f"checks: failed, {shown} exited {done.returncode}", to_stderr)
            return done.returncode
    return 0


def refresh(top: Path, name: str | None, *, to_stderr: bool = False) -> None:
    """MR 4: merge the base in, run the base's checks, and record a pass for this content."""
    plan = P._plan(top)
    remote, base = plan.remote, plan.base
    P._check_remote(top, remote, TIMEOUT)
    P._check_fetch_mapping(top, remote, TIMEOUT)
    here = _head_branch(top)
    source, head, kind = _resolve(top, name, base)
    if source != here:
        raise P.Refused(f"--refresh needs {P._e(source)} checked out here (it is {P._e(here)})")
    if kind == "lore":
        raise P.Refused("a lore branch is brought up to date by hyper_pr.py lore")
    _clean_tree(top)
    P._fetch(top, remote, base)
    base_ref = f"refs/remotes/{remote}/{base}"
    base_tip = P._tip(top, base_ref, TIMEOUT)
    if base_tip is None:
        raise P.Refused(f"the base {P._e(remote)}/{P._e(base)} is not known here after the fetch")
    if P._is_ancestor(top, base_tip, head, TIMEOUT) is not True:
        _merge_base_in(top, source, base_ref, remote, base)
        _say(f"merged {P._e(remote)}/{P._e(base)} into {P._e(source)}", to_stderr)
    new = P._tip(top, "HEAD", TIMEOUT)
    code, out, _ = C.git_bytes(["merge-base", new or head, base_tip], top)
    config = _config(top, out.decode("ascii", "replace").strip())
    if not config.commands:
        raise P.Refused("the base's config names no check to run (oracle.default); nothing was run")
    key = tree_id(top, new or head)
    (top / CHECKS).unlink(missing_ok=True)
    if _run_commands(top, config, to_stderr) != 0:
        return
    stamp = _runtime.utc_now_iso()
    record = {"schema": "hacf.pr-checks/v1", "tree": key, "at": stamp, "commands": config.commands}
    P._write_file(top / CHECKS, json.dumps(record, indent=2, sort_keys=True) + "\n")
    _say(f"checks: passed here, {stamp}", to_stderr)


# ---------------------------------------------------------------------------
# The command, and the override
# ---------------------------------------------------------------------------


def run(top: Path, name: str | None, *, do_refresh: bool = False, want_json: bool = False) -> int:
    """`check`: print the verdict; exit 0 for any of them."""
    if do_refresh:
        refresh(top, name, to_stderr=want_json)
    result = evaluate(top, name)
    print(as_json(result) if want_json else render(result))
    return P.EXIT_DONE


def _identity(top: Path) -> str:
    """The git identity as `Name <email>`, without the time."""
    code, out, _ = C.git_bytes(["var", "GIT_AUTHOR_IDENT"], top)
    text = out.decode("utf-8", "replace").strip()
    found = re.fullmatch(r"(.*?)\s+[0-9]+\s+[+-][0-9]{4}", text)
    if code != 0 or not found or not found.group(1).strip():
        raise P.Refused("git has no identity here (user.name and user.email); nothing was changed")
    return found.group(1)


def ask_why(top: Path, branch: str, result: Result) -> str | None:
    """MR 7: for a `stop` the person may override, ask why; None when there is nothing to ask.

    The answer comes from the terminal, one line, not empty. The branch must be checked out with
    nothing staged, else this says so and stops; nothing is changed here.
    """
    stops = [r for r in result.rows if r.level == "stop"]
    if not stops or any(r.fixed for r in stops):
        return None
    if _head_branch(top) != branch:
        raise P.Refused(
            f"{P._e(branch)} has a stop to override, and it must be checked out for that; "
            "check it out and run open again"
        )
    if C.git_bytes(["diff", "--cached", "--quiet", "--no-ext-diff"], top)[0] != 0:
        raise P.Refused(
            "something is staged; commit or unstage it, so that the override stands alone"
        )
    print(REASON_PROMPT, end="", flush=True)
    with P.open_tty() as tty:
        why = tty.readline().strip()
    if not why or any(ord(c) < 32 or ord(c) == 127 for c in why):
        raise P.Refused("an override needs a reason of one line; nothing was changed")
    return why


def keep_why(top: Path, branch: str, result: Result, why: str) -> None:
    """Write the override file for the stops of `result` and commit that one file."""
    stops = [r.line for r in result.rows if r.level == "stop"]
    path = _write_override(top, branch, stops, why, result.head)
    done = C.git_bytes(["add", "--", str(path)], top)
    if done[0] == 0:
        done = C.git_bytes(["commit", "-q", "-m", f"override: {why}", "--", str(path)], top)
    if done[0] != 0:
        C.git_bytes(["rm", "-q", "--cached", "--ignore-unmatch", "--", str(path)], top)
        (top / path).unlink(missing_ok=True)
        raise P.Refused(f"the override could not be committed ({done[2]}); nothing was changed")
    # What `check` counts: this file, by path and object id, written by `open` on this machine.
    blob = _override_files(top, "HEAD")[path.as_posix()]
    P._override_written(top, P.slug_of(branch), path.as_posix(), blob)
    print(f"override recorded in {P._e(str(path))} and committed on {P._e(branch)}")


def _write_override(top: Path, branch: str, reasons: list[str], why: str, head: str) -> Path:
    """The next override file of the branch's producer, as slice 02 makes a change file."""
    ledger = top / L.LEDGER_REL
    with L.ledger_lock(ledger):
        entries = [*C.read_entries(top), *C._foreign(top)]
        producer, first, fresh = C._claim(L, top, entries, 1, ())
        folder = top / C.CHANGES_DIR / producer
        C._check_ignored(L, top, producer, "override")
        payload = {
            "schema": C.SCHEMA,
            "tool": "hyper_pr",
            "op": "override",
            "args": {"reasons": reasons, "why": why, "by": _identity(top), "head": head},
            "at": _runtime.utc_now_iso(),
            "slice": None,
            "base": {},
            "after": {},
            "saw": [],
            "settles": [],
            "commit": None,
        }
        if fresh:
            C.record_producer(L, top, producer)
        made = C._write_new(L, folder, first, "override", C.serialized(payload))
    return made.relative_to(top)


def override_lines(top: Path, rev: str, applied: dict) -> list[str]:
    """`override by <name>: <why>` for each override file of `rev` that is not applied yet."""
    files = _override_files(top, rev)
    wanted = {
        p: o for p, o in files.items() if C._make_id(p[len(C.CHANGES_DIR) + 1 :]) not in applied
    }
    blobs = P._blobs(top, list(wanted.values()))
    lines = []
    for path in sorted(wanted):
        parsed = _parse_override(blobs[wanted[path]])
        if parsed is not None:
            lines.append(f"override by {P._text(parsed[2])}: {P._text(parsed[1])}")
    return lines
