#!/usr/bin/env python3
"""The lore fold (v0617 slice 09, OPR.99.0.32.9): landed lore entries become records.

`fold(folder, base_ref)` is the one function. `folder` is a private checkout that the caller
made and that stands on the commit to build on; `base_ref` is the remote's base (the local base
branch without a remote). The fold reads every lore change file in `base_ref`'s tree and the
`lore-applied.txt` of `folder`, turns the proposals that wait into records through
`hyper_lore.do_propose`, in landing order, and marks stale every record that a stale mark had
not been seen by. It writes only in `folder` and makes one commit there, or none. It has no
command of its own: `hyper_pr.py lore` (slice 10) calls it. It contacts no remote.

The order of the ids is mission section 5.2's: a producer's own sequence, what the writer had
seen (`after`), the order in which the files reached the base (`landing_commits`, read under
every git setting), then the producer's name. The fold asks `landing_commits` itself, and
never `landing_index`: that one reads git only while two producers have unapplied files in the
ledger, and after `land` it holds all of them.

A stale mark reaches a record unless the record's own proposal had `seen` it. A record made in
this fold is checked against every mark on the base, whenever it landed; a record that was there
before is checked against the waiting marks only, so an answered mark never comes back.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import hyper_changes
import hyper_ledger
import hyper_lore

L: ModuleType = hyper_ledger
C: ModuleType = hyper_changes
K: ModuleType = hyper_lore

PATHS = ("lore", K.GRAPH_REL, C.LORE_APPLIED)  # what the fold's one commit may hold
LINK_KEYS = ("relates_to", "supersedes")
REASON_MAX = 200
TIMEOUT_S = 300


class Record(NamedTuple):
    """A record this fold made."""

    id: str  # the record id that propose gave
    change: str  # the change id of the proposal
    title: str


class Fold(NamedTuple):
    """What a fold did; slice 10 prints it."""

    outcome: str  # `nothing` or `folded`
    commit: str | None  # the sha of the one commit, None when nothing was committed
    records: list  # [Record], in fold order
    stale: list  # [(record id, [change:<id> of each mark that made it stale])]
    dropped: list  # a line for each link or anchor that was dropped
    refused: list  # a line for each proposal that was refused: `<change id>: <reason>`
    changed: list  # an applied entry whose bytes on the base differ from its line
    unreadable: list  # a lore change file on the base that cannot be read as one
    lines: list  # the lines appended to lore-applied.txt

    def subject(self) -> str:
        """Return the commit's subject, or `nothing`."""
        if self.outcome == "nothing":
            return "nothing"
        return f"lore: {len(self.records)} record(s), {len(self.stale)} made stale"


NOTHING = Fold("nothing", None, [], [], [], [], [], [], [])


def _text(value: object) -> str:
    """Return one printable ASCII line for any text."""
    return " ".join(C._printable(str(value)).split())


# ---------------------------------------------------------------------------
# What the base holds
# ---------------------------------------------------------------------------


def _commit_of(folder: Path, ref: str) -> str:
    code, out, error = C.git_bytes(["rev-parse", "--verify", "-q", f"{ref}^{{commit}}"], folder)
    if code != 0 or not out.strip():
        raise L.Refused(f"refused: {_text(ref)} is not a commit here {_text(error)}".rstrip())
    return out.decode("ascii").strip()


def _blobs(folder: Path, oids: list[str]) -> dict[str, bytes]:
    """Return the content of blobs, asked of git in one call."""
    wanted = sorted(set(oids))
    if not wanted:
        return {}
    done = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=str(folder),
        input="".join(f"{oid}\n" for oid in wanted).encode("ascii"),
        capture_output=True,
        check=False,
        timeout=TIMEOUT_S,
    )
    data, pos, found = done.stdout, 0, {}
    while pos < len(data):
        end = data.index(b"\n", pos)
        head = data[pos:end].split()
        if done.returncode != 0 or len(head) != 3 or head[1] != b"blob":
            raise L.Refused("refused: git cat-file could not read a lore change file")
        size = int(head[2])
        found[head[0].decode("ascii")] = data[end + 1 : end + 1 + size]
        pos = end + 1 + size + 1
    if len(found) != len(wanted):
        raise L.Refused("refused: git cat-file could not read a lore change file")
    return found


def lore_on_base(folder: Path, commit: str) -> tuple[list, list[str]]:
    """Return (the lore entries in a commit's tree, a line for each lore file that is not one).

    Names are read with `-z` as bytes and every file by its object id, never from the checkout.
    """
    args = ["ls-tree", "-r", "-z", "--full-tree", commit, "--", C.CHANGES_DIR]
    code, out, error = C.git_bytes(args, folder)
    if code != 0:
        raise L.Refused(f"refused: git ls-tree failed: {error}")
    files: dict[str, str] = {}
    for field in out.split(b"\0"):
        meta, _tab, name = field.partition(b"\t")
        parts = meta.split()
        if name and len(parts) == 3 and parts[1] == b"blob":
            path = os.fsdecode(name)
            if path.startswith(f"{C.CHANGES_DIR}/") and path.endswith(".json"):
                files[path] = parts[2].decode("ascii")
    blobs = _blobs(folder, list(files.values()))
    entries, problems = [], []
    for path in sorted(files):
        identifier = C._make_id(path[len(C.CHANGES_DIR) + 1 :])
        entry, problem = C.parse_lore(identifier, blobs[files[path]])
        if entry is not None:
            entries.append(entry)
        elif problem:
            problems.append(f"{identifier}: {_text(problem)}")
    return sorted(entries, key=lambda e: (e.producer, e.seq, e.id)), problems


def _applied_lines(raw: bytes) -> dict[str, tuple[str, str]]:
    """Return {change id: (sha256, result)} for each line of lore-applied.txt that parses."""
    found: dict[str, tuple[str, str]] = {}
    for line in raw.split(b"\n"):
        fields = line.removesuffix(b"\r").decode("utf-8", "replace").split(" ", 2)
        if (
            len(fields) == 3
            and fields[0]
            and C.SHA256_RE.fullmatch(fields[1])
            and C.LORE_RESULT_RE.fullmatch(fields[2])
        ):
            found[fields[0]] = (fields[1], fields[2])
    return found


def _refuse_duplicates(raw: bytes, where: str) -> None:
    """Refuse a lore-applied.txt that names one change id twice, or one record id twice (G16)."""
    changes: set[str] = set()
    records: set[str] = set()
    twice: list[str] = []
    for line in raw.split(b"\n"):
        fields = line.removesuffix(b"\r").decode("utf-8", "replace").split(" ", 2)
        if len(fields) != 3 or not C.SHA256_RE.fullmatch(fields[1]):
            continue
        if not C.LORE_RESULT_RE.fullmatch(fields[2]):
            continue
        if fields[0] in changes:
            twice.append(f"change id {_text(fields[0])}")
        changes.add(fields[0])
        if K.ID_RE.fullmatch(fields[2]):
            if fields[2] in records:
                twice.append(f"record id {fields[2]}")
            records.add(fields[2])
    if twice:
        raise L.Refused(
            f"refused: {where} names {len(twice)} id(s) twice; nothing was written",
            [f"twice: {name}" for name in twice],
        )


# ---------------------------------------------------------------------------
# The ledger a fold checks anchors against
# ---------------------------------------------------------------------------


def _clone_top(folder: Path) -> Path | None:
    """Return the work tree that `folder` is a linked checkout of, else None."""
    common = C.common_dir(L, folder)
    top = Path(os.path.abspath(common)).parent
    return top if common.name == ".git" and top.is_dir() else None


def _copy_ledger(folder: Path, ledger: Path | None) -> None:
    """Put the clone's ledger at its usual path in `folder`; the commit never holds it.

    With it there, anchors are checked as in direct mode.
    """
    if ledger is None:
        top = _clone_top(folder)
        ledger = top / L.LEDGER_REL if top is not None else None
    if ledger is None or not ledger.is_file():
        return
    target = folder / L.LEDGER_REL
    if target.exists() and os.path.samefile(ledger, target):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ledger, target)


# ---------------------------------------------------------------------------
# One proposal
# ---------------------------------------------------------------------------


def _links(
    entry, known: dict[str, str], on_base: dict, refused: set[str], args: dict, dropped: list[str]
) -> None:
    """Replace each `change:<id>` link of args by the record id, or drop it and say so."""
    for key in LINK_KEYS:
        items = args.get(key)
        if not isinstance(items, list):
            continue  # the normalizer refuses what is not a list
        kept = []
        for item in items:
            if not isinstance(item, str) or not item.startswith("change:"):
                kept.append(item)
                continue
            target = item[len("change:") :]
            if target in known:
                kept.append(known[target])
                continue
            if target not in on_base:
                why = "that entry is not on the base"
            elif target in refused:
                why = "that entry was refused"
            else:
                why = "that entry has no record yet"
            dropped.append(f"{entry.id}: {key} {_text(item)} dropped: {why}")
        args[key] = kept


def _anchors(entry, known_ids: set[str] | None, removed: set[str], args: dict, dropped: list[str]):
    """Drop each component anchor that the ledger does not know, and say so."""
    if known_ids is None:
        return
    items = args.get("anchors_components")
    if not isinstance(items, list):
        return
    kept = []
    for item in items:
        if isinstance(item, str) and item.strip() and item.strip() not in known_ids | removed:
            dropped.append(f"{entry.id}: anchors_components {_text(item)} dropped: unknown")
        else:
            kept.append(item)
    args["anchors_components"] = kept


def _propose(folder: Path, entry, args: dict) -> tuple[str | None, str]:
    """Return (record id, title) of a proposal, or (None, why it is refused)."""
    try:
        normalized = K.normalize_propose({**args, "created_at": entry.at})
    except K.UsageError as exc:
        reason = _text(str(exc)) or "bad arguments"
        return None, f"refused: {reason[:REASON_MAX]}"
    try:
        written = K.do_propose(folder, normalized)
    except K.LoreError as exc:  # a clash, a lock, a graph that will not take it: stop, never refuse
        error = L.Refused(f"refused: the fold stopped at {_text(entry.id)}: {_text(exc)}")
        error.code = getattr(exc, "code", error.code)
        raise error from None
    return str(written.data["nodes"][-1]["id"]), normalized["title"]


# ---------------------------------------------------------------------------
# The fold
# ---------------------------------------------------------------------------


def _reason(mark) -> str:
    return mark.args["reason"] or f"stale mark change:{mark.id}"


def fold(folder: Path | str, base_ref: str, *, ledger: Path | str | None = None) -> Fold:
    """Fold the lore that has landed on `base_ref` into records in `folder`; see the module text.

    `ledger` is the clone's ledger; by default the one of the work tree that `folder` was made
    from. Raises `hyper_ledger.Refused` (nothing committed) when it cannot go on; `folder` is
    then in an unknown state, and the caller throws it away.
    """
    folder = Path(os.path.abspath(folder))
    commit = _commit_of(folder, base_ref)
    entries, unreadable = lore_on_base(folder, commit)
    try:
        raw = (folder / C.LORE_APPLIED).read_bytes()
    except FileNotFoundError:
        raw = b""
    _refuse_duplicates(raw, C.LORE_APPLIED)
    applied = C.parse_lore_applied(raw)
    shas = _applied_lines(raw)
    changed = [
        f"{entry.id}: its bytes on the base differ from its line in {C.LORE_APPLIED}; left alone"
        for entry in entries
        if entry.id in shas and shas[entry.id][0] != entry.sha
    ]
    _copy_ledger(folder, Path(ledger) if ledger is not None else None)
    graph = K.read_graph(folder)[1]
    waiting = C.lore_waiting(L, folder, graph, source=(entries, applied))
    if not waiting.proposals and not waiting.touched:
        return NOTHING._replace(changed=changed, unreadable=unreadable)

    landed = {i: found[0] for i, found in C.landing_commits(L, folder, commit).items()}
    todo = C._ordered([*waiting.proposals, *waiting.marks], landed)
    by_id = {entry.id: entry for entry in entries}
    refused_ids = {i for i, result in applied.items() if result.startswith("refused")}
    known = {i: r for i, r in applied.items() if K.ID_RE.fullmatch(r)}
    view = K.read_ledger_view(folder)
    dropped: list[str] = []
    refused: list[str] = []
    made: list[Record] = []
    results: list[tuple] = []  # (entry, result) in fold order
    for entry in todo:
        if entry.op != "propose":
            results.append((entry, "stale"))
            continue
        args = {key: (list(v) if isinstance(v, list) else v) for key, v in entry.args.items()}
        _links(entry, known, by_id, refused_ids, args, dropped)
        _anchors(entry, view.ids, view.removed, args, dropped)
        record, title = _propose(folder, entry, args)
        if record is None:
            refused.append(f"{entry.id}: {title}")
            refused_ids.add(entry.id)
            results.append((entry, title))
            continue
        known[entry.id] = record
        made.append(Record(record, entry.id, title))
        results.append((entry, record))

    # the marks (G1 b): a new record meets every mark on the base, an older one the waiting marks
    own_proposal = {record: by_id.get(change) for change, record in known.items()}
    new_ids = {record.id for record in made}
    every = C._ordered([e for e in entries if e.op == "stale"], landed)
    waiting_marks = {e.id for e in waiting.marks}
    older = [e for e in every if e.id in waiting_marks]
    reached: dict[str, list[str]] = {}

    def select(node: dict) -> str | None:
        identifier = str(node.get("id"))
        proposal = own_proposal.get(identifier)
        seen = proposal.seen if proposal is not None else {}
        hits = [
            mark
            for mark in (every if identifier in new_ids else older)
            if seen.get(mark.producer, 0) < mark.seq
            and K._stale_selector(mark.args)(node) is not None
        ]
        if not hits:
            return None
        reached[identifier] = [f"change:{mark.id}" for mark in hits]
        return _reason(hits[0])

    marked: list[str] = []

    def mutate(data: dict, _txn: object) -> str:
        marked.extend(K._mark_stale(data, select))
        return f"stale: marked {', '.join(marked)}" if marked else "stale: no change"

    if K.read_graph(folder)[1] is not None:
        K.write_graph(folder, mutate)
    stale = [(record, reached[record]) for record in marked]

    # lore-applied.txt: one line for each entry that waited, appended
    lines = [f"{entry.id} {entry.sha} {result}" for entry, result in results]
    new_raw = raw
    if new_raw and not new_raw.endswith(b"\n"):
        new_raw += b"\n"
    new_raw += "".join(f"{line}\n" for line in lines).encode("utf-8")
    _refuse_duplicates(new_raw, C.LORE_APPLIED)
    target = folder / C.LORE_APPLIED
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(new_raw)

    _validate(folder)
    result = Fold("folded", None, made, stale, dropped, refused, changed, unreadable, lines)
    return result._replace(commit=_commit(folder, result))


def _validate(folder: Path) -> None:
    """Run `hyper_lore.py validate` in `folder`; anything but exit 0 stops the fold."""
    script = Path(K.__file__).resolve()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run(
        [sys.executable, str(script), "validate"],
        cwd=str(folder),
        env=env,
        capture_output=True,
        check=False,
        timeout=TIMEOUT_S,
    )
    if done.returncode != 0:
        said = done.stdout.decode("utf-8", "replace").splitlines()[-6:]
        raise L.Refused(
            f"refused: hyper_lore.py validate exits {done.returncode} after the fold; "
            "nothing was committed",
            [_text(line) for line in said],
        )


def _message(result: Fold) -> list[str]:
    """Return the commit message's paragraphs: the subject, then what the fold did."""
    body = [f"{r.id} <- change:{_text(r.change)}: {_text(r.title)}" for r in result.records]
    body += [f"made stale: {record} by {', '.join(marks)}" for record, marks in result.stale]
    body += [f"dropped: {line}" for line in result.dropped]
    body += [f"refused: {line}" for line in result.refused]
    return [result.subject(), "\n".join(body)] if body else [result.subject()]


def _commit(folder: Path, result: Fold) -> str:
    """Make the one commit, by explicit path, and return its sha."""
    paths = [path for path in PATHS if (folder / path).exists()]
    code, _, error = C.git_bytes(["add", "--", *paths], folder)
    if code != 0:
        raise L.Refused(f"refused: git add failed: {error}")
    args = ["commit", "-q", "--cleanup=verbatim"]
    for paragraph in _message(result):
        args += ["-m", paragraph]
    code, _, error = C.git_bytes([*args, "--", *paths], folder)
    if code != 0:
        raise L.Refused(f"refused: git commit failed: {error}")
    code, out, error = C.git_bytes(["rev-parse", "--verify", "HEAD"], folder)
    if code != 0:
        raise L.Refused(f"refused: git rev-parse failed: {error}")
    return out.decode("ascii").strip()


__all__ = ["Fold", "Record", "fold", "lore_on_base"]
