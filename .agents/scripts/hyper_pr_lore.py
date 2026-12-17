#!/usr/bin/env python3
"""Lore by pull request (v0617 slice 10, OPR.99.0.32.10): `lore`, `lore --decide` and `abandon`.

`hyper_pr.py lore` carries the lore that has landed on the remote's base, and the person's
decisions about it, to the base in a pull request of its own. There is at most one **lore
branch** in a clone, `hacf/pr/lore-<8 hex digits>`. Running `lore` again always finishes the work
or says what stops it:

1. a clone that stands on the lore branch gets the person's decisions committed, and is switched
   back to the branch it left;
2. `land`'s own function runs, and its report is printed;
3. the lore branch is found (or made, when the fold has something to do);
4. in a private folder, a detached work tree, the remote's copy of the branch and the base are
   merged in, and the fold of `hyper_lore_fold` runs; the seats' checkout is never touched;
5. a merge conflict stops the command, and the branch stays as it was;
6. the checks run, and the decisions of the branch are listed;
7. the branch moves to the folder's commit, and the folder goes;
8. the branch is compared with the remote and pushed if they differ, also when steps 3 to 7 had
   nothing to do.

This module pushes only through `hyper_pr.push_branch` and deletes only through
`hyper_pr.delete_branch`. Every fetch names its refspec into `refs/remotes/` and passes
`--refmap=`, after the shared fetch-mapping check. It runs no approval verb and writes no
approval: `--decide` only moves the person to the branch, where they decide with
`/hyper-lore-approve`. `lore`, `lore --decide` and `abandon` are person verbs.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import NamedTuple

import hyper_changes
import hyper_ledger
import hyper_lore
import hyper_lore_fold
import hyper_pr as P

L = hyper_ledger
C = hyper_changes
K = hyper_lore

BRANCH = C.LORE_BRANCH_RE  # use fullmatch
GRAPH = K.GRAPH_REL
APPLIED = C.LORE_APPLIED
TREE = f"{P.STATE_DIR}/{P.STATE_TREE}"
STATE = f"{P.STATE_DIR}/{P.STATE_LORE}.json"
SAID_MAX = 50
KEPT = "refs/hacf/kept"
TIMEOUT = P.TIMEOUT_S
EXIT_DONE, EXIT_NEEDS = P.EXIT_DONE, P.EXIT_NEEDS
PROVISIONAL = "provisional until this pull request is merged"
COMPARE = "compare this with what you decided"
ABANDON_THEN = "abandon {name}, then run lore, and decide again"
NO_SEAT = "by typing the branch name you confirm that no seat is working in this clone"
DECIDE_NEXT = "decide with /hyper-lore-approve, then run: hyper_pr.py lore"
ID_IN_NAME = re.compile(r"(?:ADR|STORY|CANON)-[0-9]{4,}")
OPERATIONS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Branch(NamedTuple):
    """One lore branch, local, remote or both, and where it stands against the base."""

    name: str
    local: str | None
    remote: str | None
    state: str  # `live` (holds something the base lacks), `empty` or `landed`
    how: str  # for `landed`: `merged`, or what `hyper_pr.landed` says


class Decision(NamedTuple):
    """One decision that a branch holds and its base lacks."""

    id: str
    title: str
    verb: str
    by: str
    method: str
    at: str

    def line(self) -> str:
        """The line `lore` prints for it."""
        who = _printable(self.by) or "unknown"
        return (
            f"{self.id} {_printable(self.title)!r}: {self.verb} by {who}"
            f" ({_printable(self.method) or 'unknown method'})"
        )


class Report(NamedTuple):
    """The decisions of a branch, and what is wrong with the records' own history."""

    decisions: list  # [Decision], in graph order
    problems: list  # a line for each change that no history entry accounts for


def _printable(value: object) -> str:
    """One printable ASCII line for any text."""
    return " ".join(C._printable(str(value)).split())


def _read(cwd: Path, args: list[str], what: str) -> bytes:
    return P._read(cwd, args, what)


# ---------------------------------------------------------------------------
# What the clone and the remote hold
# ---------------------------------------------------------------------------


def _local_branches(top: Path) -> dict[str, str]:
    """{name: tip} of every local lore branch; a name must match the pattern in full."""
    out = _read(
        top,
        ["for-each-ref", "--format=%(objectname) %(refname)%00", f"refs/heads/{P.PR_PREFIX}"],
        "listing the lore branches",
    )
    found: dict[str, str] = {}
    for field in out.split(b"\0"):
        tip, _space, ref = os.fsdecode(field).strip("\n").partition(" ")
        name = ref.removeprefix("refs/heads/")
        if tip and BRANCH.fullmatch(name):
            found[name] = tip
    return found


def _remote_branches(top: Path, remote: str) -> dict[str, str]:
    """{name: tip} of the lore branches the remote's push URL holds."""
    url = P._check_remote(top, remote, TIMEOUT)
    P._check_url(top, url, TIMEOUT)
    args = [*P.PROTOCOL, "ls-remote", "--symref", "--", url, f"refs/heads/{P.PR_PREFIX}lore-*"]
    try:
        done = P._run(top, args, TIMEOUT, capture=True, show_err=True)
    except P.NotKnown as exc:
        raise P.Refused(f"the remote could not be asked ({exc}); nothing was changed") from None
    if done.returncode != 0:
        raise P.Refused(f"git ls-remote failed (exit {done.returncode}); nothing was changed")
    found: dict[str, str] = {}
    for line in done.stdout.split("\n"):
        head, _tab, ref = line.partition("\t")
        name = ref.removeprefix("refs/heads/")
        if not BRANCH.fullmatch(name):
            continue
        if head.startswith("ref: "):
            raise P.Refused(
                f"the remote's {name} is a symbolic ref to {_printable(head[5:])}, so a push to "
                "it would move that ref; nothing was changed"
            )
        found[name] = head
    return found


def _first_parent(top: Path, base_ref: str) -> set[str]:
    """Every commit on the first-parent history of `base_ref`."""
    out = _read(top, ["rev-list", "--first-parent", base_ref], "reading the base's history")
    return set(out.decode("ascii", "replace").split())


def _classify(
    top: Path,
    name: str,
    local: str | None,
    remote: str | None,
    base_ref: str,
    first: set[str],
) -> Branch:
    """Say whether a branch is live, empty or landed against `base_ref`.

    A tip on the base's history has landed, except a local-only one on its first-parent history:
    HACF never pushes a branch that holds nothing, so that one was only started, and it is empty.
    A tip that is not on the base's history has landed if merging it would change nothing.
    """
    how = "merged"
    on_history = True
    for tip in (t for t in (local, remote) if t):
        if P._is_ancestor(top, tip, base_ref, TIMEOUT) is True:
            continue
        on_history = False
        said = P.landed(top, tip, base_ref)
        if said is None:
            return Branch(name, local, remote, "live", "")
        how = said
    if on_history and remote is None and local in first:
        return Branch(name, local, remote, "empty", "")
    return Branch(name, local, remote, "landed", how)


def survey(top: Path, remote: str | None, base_ref: str) -> list[Branch]:
    """Every lore branch of the clone and the remote, each fetched and classified."""
    local = _local_branches(top)
    there = _remote_branches(top, remote) if remote else {}
    first = _first_parent(top, base_ref)
    found = []
    for name in sorted(set(local) | set(there)):
        copy = None
        if name in there and remote:
            P._fetch(top, remote, name)
            copy = P._tip(top, f"refs/remotes/{remote}/{name}", TIMEOUT)
            if copy is None:
                raise P.Refused(f"the remote's {name} could not be read here; nothing was changed")
        found.append(_classify(top, name, local.get(name), copy, base_ref, first))
    return found


def _worktree_of(top: Path, ref: str) -> Path | None:
    """The work tree of the clone that has `ref` checked out, if any."""
    for tree, checked_out in P._worktrees(top):
        if checked_out == ref:
            return tree
    return None


# ---------------------------------------------------------------------------
# The decisions of a branch
# ---------------------------------------------------------------------------


def _graph_at(top: Path, rev: str) -> dict[str, dict]:
    """{id: node} of the lore graph at a revision; empty when it holds none."""
    out = _blob(top, rev, GRAPH)
    if not out:
        return {}
    try:
        data = K.parse_graph(out.decode("utf-8", "replace"))
    except Exception as exc:  # a hand-made graph may be anything
        raise P.Refused(f"{GRAPH} at {rev[:10]} cannot be read ({_printable(exc)})") from None
    return {str(n.get("id")): n for n in K.nodes_of(data) if isinstance(n, dict)}


def _verb(old: object, new: object) -> str:
    """The gated verb that makes the transition, else the transition itself."""
    for verb, (needs, result) in K.TRANSITIONS.items():
        if old in needs and new == result:
            return verb
    return f"{old} -> {new}"


def _says_who_and_how(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    by = entry.get("by")
    how = (entry.get("ref"), entry.get("warrant"), entry.get("review"), entry.get("channel"))
    return isinstance(by, str) and bool(by.strip()) and any(how)


def decisions(top: Path, base: str, tip: str) -> Report:
    """The decisions that `tip` holds and `base` lacks, and the changes no history entry explains.

    A decision is a history entry that moves a record from one status to another (a review is
    one too) and that `base` does not have. A record that is new on the branch starts with its
    own creation entry, which is not a decision. A record whose status or approval changed, or
    whose `stale` mark was cleared, with no new entry that says who and how, is a problem. So is a
    record that `base` has and `tip` lacks (the checks run on a tip that has taken in the base).
    The fold's own `stale: true` is neither. Slice 11 reads the same function.
    """
    old, new = _graph_at(top, base), _graph_at(top, tip)
    found: list[Decision] = []
    problems: list[str] = []
    problems += [
        f"{identifier}: the base has this record and the branch does not, so it was removed"
        for identifier in old
        if identifier not in new
    ]
    for identifier, node in new.items():
        before = old.get(identifier)
        history = node.get("history") if isinstance(node.get("history"), list) else []
        kept = before.get("history") if before and isinstance(before.get("history"), list) else []
        if before is not None and history[: len(kept)] != kept:
            problems.append(f"{identifier}: its history was rewritten")
            continue
        if before is None:
            fresh = history[1:] if history and history[0].get("from") is None else history
        else:
            fresh = history[len(kept) :]
        steps = [e for e in fresh if isinstance(e, dict) and e.get("from") is not None]
        approval = node.get("approval") if isinstance(node.get("approval"), dict) else {}
        for entry in steps:
            found.append(
                Decision(
                    identifier,
                    str(node.get("title", "")),
                    _verb(entry.get("from"), entry.get("to")),
                    str(entry.get("by") or ""),
                    str(approval.get("method") or entry.get("ref") or ""),
                    str(entry.get("at") or ""),
                )
            )
        changed = (
            (before is None and node.get("status") != "PROPOSED")
            or (before is not None and node.get("status") != before.get("status"))
            or (before is not None and node.get("approval") != before.get("approval"))
            or (
                before is not None and before.get("stale") is True and node.get("stale") is not True
            )
        )
        if changed and not any(_says_who_and_how(e) for e in steps):
            problems.append(
                f"{identifier}: its status, approval or stale mark differs from the base, "
                "and no history entry says who changed it and how"
            )
    return Report(found, problems)


# ---------------------------------------------------------------------------
# The clone: status, the person's decisions, and the way back
# ---------------------------------------------------------------------------


def _status(top: Path) -> list[str]:
    """The paths that `git status` shows, with the options that no setting can turn off."""
    args = ["status", "--porcelain", "-z", "--untracked-files=all", "--no-renames"]
    return [field[3:] for field in C.git_names(_read(top, args, "reading the status"))]


def _in_progress(top: Path) -> list[str]:
    """The operations (merge, rebase, cherry-pick, revert) that this clone is in the middle of."""
    found = []
    for name in OPERATIONS:
        path = _read(top, ["rev-parse", "--git-path", name], "locating git's state").decode()
        if (top / path.strip("\n")).exists():
            found.append(name)
    return found


def _allowed(path: str) -> bool:
    return path.startswith("lore/") or path in (GRAPH, APPLIED)


def _head_branch(top: Path) -> str:
    return C.head_branch(top)


def _read_state(top: Path) -> dict | None:
    try:
        state = json.loads((top / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def _landed_said(state: dict | None) -> list[dict[str, str]]:
    """The landings already reported, from the state record; empty if it is missing or odd."""
    said = state.get("landed_said") if state else None
    if not isinstance(said, list):
        return []
    return [
        e
        for e in said
        if isinstance(e, dict)
        and isinstance(e.get("branch"), str)
        and isinstance(e.get("tip"), str)
    ]


def _remember_landed(top: Path, branch: str, tip: str) -> None:
    """Record that the landing of `branch` at `tip` was reported; never an error."""
    state = _read_state(top)
    kept = [e for e in _landed_said(state) if e["branch"] != branch]
    kept.append({"branch": branch, "tip": tip})
    try:
        P._write_file(
            top / STATE,
            json.dumps({**(state or {}), "landed_said": kept[-SAID_MAX:]}) + "\n",
        )
    except OSError:
        return


def _commit_decisions(top: Path, name: str) -> list[str]:
    """Commit what the person changed under `lore/` and in the graph, by path; return its lines.

    Anything else in the tree stops the command (exit 5) and is named.
    """
    running = _in_progress(top)
    if running:
        raise P.Refused(
            f"a {', '.join(running)} is in progress in this clone; finish or abort it first"
        )
    paths = sorted(set(_status(top)))
    stray = [p for p in paths if not _allowed(p)]
    if stray:
        raise P.Refused(
            f"the clone stands on {name} and holds changes that are not lore decisions, so "
            "nothing was committed or switched:\n  "
            + "\n  ".join(P._e(p) for p in stray)
            + "\ncommit or undo them, then run this again"
        )
    if not paths:
        return []
    ids = sorted({m.group(0) for p in paths for m in [ID_IN_NAME.search(Path(p).name)] if m})
    subject = f"lore: decisions on {', '.join(ids)}" if ids else "lore: decisions"
    _read(top, ["--literal-pathspecs", "add", "--", *paths], "staging the decisions")
    _read(
        top,
        ["--literal-pathspecs", "commit", "-q", "--cleanup=verbatim", "-m", subject, "--", *paths],
        "committing the decisions",
    )
    return [f"committed the decisions made on {name}: {subject}"]


def _leave_the_branch(top: Path) -> list[str]:
    """Step 1: if the clone stands on a lore branch, commit the decisions and go back."""
    name = _head_branch(top)
    if not BRANCH.fullmatch(name):
        return []
    lines = _commit_decisions(top, name)
    state = _read_state(top)
    left = state.get("left") if state else None
    tip = state.get("tip") if state else None
    if not isinstance(left, str) or not isinstance(tip, str):
        raise P.Refused(
            f"the clone stands on {name} and nothing says where it came from; switch to another "
            "branch yourself (the decisions are committed), then run this again"
        )
    if left:
        if P._tip(top, f"refs/heads/{left}", TIMEOUT) is None:
            raise P.Refused(
                f"the branch {P._e(left)}, which the clone left for {name}, is gone; switch to "
                "another branch yourself (the decisions are committed), then run this again"
            )
        _read(top, ["switch", "--no-guess", "--quiet", left], "switching back")
        shown = P._e(left)
    else:
        _read(top, ["switch", "--detach", "--quiet", tip], "switching back")
        shown = f"the commit {tip[:10]}"
    said = _landed_said(state)
    if said:
        P._write_file(top / STATE, json.dumps({"landed_said": said}) + "\n")
    else:
        (top / STATE).unlink(missing_ok=True)
    return [*lines, f"switched back to {shown}"]


def _require_clean(top: Path) -> None:
    """Refuse `--decide` unless the tree is clean and no operation is in progress."""
    running = _in_progress(top)
    if running:
        raise P.Refused(
            f"a {', '.join(running)} is in progress in this clone; finish or abort it first"
        )
    dirty = _status(top)
    if dirty:
        raise P.Refused(
            "lore --decide needs a clean tree, and git status shows:\n  "
            + "\n  ".join(P._e(p) for p in sorted(dirty))
            + "\ncommit or undo them first; nothing was changed"
        )


# ---------------------------------------------------------------------------
# The private folder
# ---------------------------------------------------------------------------


def _remove_tree(top: Path) -> None:
    """Remove the private folder, and the work-tree record that git keeps for it."""
    tree = top / TREE
    if tree.is_symlink():
        tree.unlink()
    elif tree.exists():
        C.git_bytes(["worktree", "remove", "--force", "--force", str(tree)], top)
        inside = os.path.realpath(tree).startswith(os.path.realpath(top) + os.sep)
        if tree.exists() and inside:
            shutil.rmtree(tree, ignore_errors=True)
    C.git_bytes(["worktree", "prune"], top)


def _make_tree(top: Path, start: str) -> Path:
    """A detached work tree at `start` in the private folder; a folder left by a kill goes first."""
    _remove_tree(top)
    tree = top / TREE
    tree.parent.mkdir(parents=True, exist_ok=True)
    _read(top, ["worktree", "add", "--detach", "--quiet", str(tree), start], "making the folder")
    return tree


def _merge(tree: Path, ref: str, name: str, remedy: str) -> None:
    """Merge `ref` into the folder's HEAD (`--ff` stated: no setting changes what it means)."""
    code, _, error = C.git_bytes(["merge", "--ff", "--no-edit", "--quiet", ref], tree)
    if code == 0:
        return
    unmerged = C.git_bytes(["ls-files", "-u", "-z"], tree)[1]
    if unmerged:
        raise P.Refused(
            f"merging {P._e(ref.removeprefix('refs/remotes/'))} into {name} conflicts, so the "
            f"branch was left as it was: {remedy}"
        )
    raise P.Refused(f"git merge of {P._e(ref)} into {name} failed (exit {code}): {error}")


def _head(tree: Path) -> str:
    return _read(tree, ["rev-parse", "--verify", "HEAD"], "reading the folder").decode().strip()


# ---------------------------------------------------------------------------
# The checks before a push
# ---------------------------------------------------------------------------


def _blob(top: Path, rev: str, path: str) -> bytes:
    """The file at a revision; empty when the revision has none, `Refused` when git fails."""
    listed = _read(top, ["ls-tree", "-z", rev, "--", path], f"looking for {path}")
    if not listed:
        return b""
    return _read(top, ["cat-file", "blob", f"{rev}:{path}"], f"reading {path}")


def _check(top: Path, tree: Path, base_ref: str, tip: str, name: str) -> list[str]:
    """The checks before every push; `Refused` names what they found. Returns the decision lines."""
    found: list[str] = []
    base = _read(top, ["rev-parse", "--verify", f"{base_ref}^{{commit}}"], "reading the base")
    base_sha = base.decode().strip()
    code, mb, _ = C.git_bytes(["merge-base", base_sha, tip], top)
    if code != 0 or not mb.strip():
        raise P.Refused(f"{name} and the base share no history; {ABANDON_THEN.format(name=name)}")
    fork = mb.decode().strip()
    stray = [p for p in L.changed_paths(f"{fork}..{tip}", top) if not _allowed(p)]
    if stray:
        found.append(
            "the branch changes paths that are not lore: "
            + ", ".join(P._e(p) for p in stray)
            + f"; {ABANDON_THEN.format(name=name)}"
        )
    try:
        hyper_lore_fold._validate(tree)
        hyper_lore_fold._refuse_duplicates(_blob(top, tip, APPLIED), APPLIED)
    except L.Refused as exc:
        found.append(_printable(f"{exc} {' '.join(exc.details)}"))
    on_base = {e.id for e in hyper_lore_fold.lore_on_base(top, base_sha)[0]}
    now = C.parse_lore_applied(_blob(top, tip, APPLIED))
    before = C.parse_lore_applied(_blob(top, base_sha, APPLIED))
    gone = sorted(i for i in now if i not in before and i not in on_base)
    if gone:
        found.append(
            "the branch holds an entry whose change file the base no longer has (its code was "
            f"reverted): {', '.join(_printable(i) for i in gone)}; "
            f"{ABANDON_THEN.format(name=name)}"
        )
    report = decisions(top, base_sha, tip)
    found += report.problems
    if found:
        raise P.Refused(f"{name} was not pushed, and stays as it is:\n  " + "\n  ".join(found))
    return [d.line() for d in report.decisions]


# ---------------------------------------------------------------------------
# What it prints
# ---------------------------------------------------------------------------


def _summary(top: Path, base_ref: str, tip: str) -> tuple[list[str], list[str]]:
    """(records and marks, dropped and refused lines) of the branch against the base."""
    base = _read(top, ["rev-parse", "--verify", f"{base_ref}^{{commit}}"], "reading the base")
    old, new = _graph_at(top, base.decode().strip()), _graph_at(top, tip)
    before = C.parse_lore_applied(_blob(top, base.decode().strip(), APPLIED))
    now = C.parse_lore_applied(_blob(top, tip, APPLIED))
    origin = {result: change for change, result in now.items() if change not in before}
    records, marks = [], []
    for identifier, node in new.items():
        if identifier not in old:
            came = f" <- change:{_printable(origin[identifier])}" if identifier in origin else ""
            records.append(f"{identifier}{came}: {_printable(node.get('title', ''))}")
        elif node.get("stale") is True and old[identifier].get("stale") is not True:
            reason = _printable(node.get("stale_reason") or "")
            marks.append(f"made stale: {identifier} ({reason})")
    args = ["-c", "core.quotePath=false", "log", "--no-show-signature", "--no-color", "-z"]
    out = _read(
        top, [*args, "--format=%B", f"{base_ref}..{tip}"], "reading the branch's commit messages"
    )
    notes = []
    for message in C.git_names(out):
        for line in message.split("\n"):
            if line.startswith(("dropped: ", "refused: ")):
                notes.append(_printable(line))
    return [*records, *marks], notes


def _report(top: Path, base_ref: str, tip: str, listed: list[str]) -> list[str]:
    """The lists of MR 4: records, what the fold dropped or refused, the decisions."""
    lines, notes = _summary(top, base_ref, tip)
    out = []
    if lines:
        out.append(f"records and marks ({PROVISIONAL}):")
        out += [f"  {line}" for line in lines]
    if notes:
        out.append("the fold left out:")
        out += [f"  {line}" for line in notes]
    if listed:
        out.append("decisions in this branch:")
        out += [f"  {line}" for line in listed]
        out.append(COMPARE)
    return out


def _paste(base_ref: str, tip: str, top: Path, listed: list[str]) -> str:
    lines, notes = _summary(top, base_ref, tip)
    made = sum(1 for line in lines if not line.startswith("made stale: "))
    marked = len(lines) - made
    title = f"Title: lore: {made} record(s), {marked} made stale"
    body = [f"- {line}" for line in lines] + [f"- {line}" for line in notes]
    body += [f"- decision: {line}" for line in listed]
    return title + "\n\n" + "\n".join(body) + "\n"


# ---------------------------------------------------------------------------
# lore
# ---------------------------------------------------------------------------


def _mine(top: Path, base_ref: str, branches: list[Branch], remote: str | None) -> list[str]:
    """Delete each landed lore branch here, and name its remote copy; return the lines."""
    lines = []
    tip = P._tip(top, base_ref, TIMEOUT)
    for found in branches:
        if found.state != "landed":
            continue
        tip_said = found.local or found.remote or ""
        heard = {(e["branch"], e["tip"]) for e in _landed_said(_read_state(top))}
        again = (found.name, tip_said) not in heard
        said = "" if found.how == "merged" else f" ({found.how})"
        text = f"landed{said}: {found.name}"
        ref = f"refs/heads/{found.name}"
        if found.local and _worktree_of(top, ref) is None:
            P._update_ref(top, ref, None, found.local)
            text += "; the local branch is gone"
            again = True
        if found.remote:
            if found.remote == tip:
                text += (
                    f"; its remote copy is at the tip of the base (a fast-forward merge): "
                    f"delete {found.name} on the host, abandon leaves it"
                )
            else:
                text += f"; clean up the remote copy with: hyper_pr.py abandon {found.name}"
        if again:
            lines.append(text)
            if tip_said:
                _remember_landed(top, found.name, tip_said)
    return lines


def lore(top: Path, *, decide: bool = False) -> int:
    """`lore` and `lore --decide`; see the module text."""
    P.person_only("lore", None)
    remote, base, _ledger, _data = P._land_plan(top)
    if decide and remote is None:
        raise P.Refused(
            f"lore --decide needs a remote: without one, decisions are made on {P._e(base)}"
        )
    P._tracked_ledger(top)
    P._need_git(top)
    if remote:
        P._check_fetch_mapping(top, remote, TIMEOUT)
    out = _leave_the_branch(top)
    if decide:
        _require_clean(top)
    if out:
        print("\n".join(out))
    lines, needs = P.land_report(top)
    print("\n".join(line for line in lines if line != "run: hyper_pr.py lore"))
    base_ref = f"refs/remotes/{remote}/{base}" if remote else f"refs/heads/{base}"
    base_tip = P._tip(top, base_ref, TIMEOUT)
    if base_tip is None:
        raise P.Refused(f"the base {P._e(base_ref)} is not known here after the fetch")
    branches = survey(top, remote, base_ref)
    gone = _mine(top, base_ref, branches, remote)
    if gone:
        print("\n".join(gone))
    held = [b for b in branches if b.state != "landed"]
    if len(held) > 1:
        raise P.Refused(
            "there is more than one lore branch: "
            + ", ".join(b.name for b in held)
            + "; keep one, and abandon the others with: hyper_pr.py abandon <branch>"
        )
    current = held[0] if held else None
    name = current.name if current else f"{P.PR_PREFIX}lore-{base_tip[:8]}"
    tip, folded = _fold_in_folder(top, remote, base_ref, base_tip, current, name, decide)
    if tip is None:
        print("lore: nothing to do")
        return EXIT_NEEDS if needs else EXIT_DONE
    ahead = P._is_ancestor(top, tip, base_ref, TIMEOUT) is not True
    listed = _decisions_of(top, base_ref, tip) if ahead else []
    report = _report(top, base_ref, tip, listed) if ahead else []
    if report:
        print("\n".join([f"lore branch: {name}", *report]))
    if decide:
        return _decide(top, name, needs)
    if not ahead:
        print(f"lore: nothing to do ({name} holds nothing that the base lacks)")
        return EXIT_NEEDS if needs else EXIT_DONE
    if not remote:
        print(f"merge {name} into {P._e(base)} yourself")
        print(f"Title and body to paste:\n\n{_paste(base_ref, tip, top, listed)}", end="")
        return EXIT_NEEDS if needs else EXIT_DONE
    try:
        result = P.push_branch(top, remote, name)
    except P.NeedsHostBranch as exc:
        print(f"{exc}\n{name} is ready here, and running lore again pushes it")
        return EXIT_NEEDS
    if result == "pushed":
        print(f"pushed: {name} is on {remote} at {tip[:10]}")
    else:
        print(f"{name} is already on the remote, unchanged (at {tip[:10]})")
    print(
        f"Open a pull request from {name} into {P._e(base)} on your host, merge it there, then "
        "run: hyper_pr.py land"
    )
    print(f"Title and body to paste:\n\n{_paste(base_ref, tip, top, listed)}", end="")
    return EXIT_NEEDS if needs else EXIT_DONE


def _decisions_of(top: Path, base_ref: str, tip: str) -> list[str]:
    """The lines of the decisions that the branch holds against the base."""
    return [d.line() for d in decisions(top, base_ref, tip).decisions]


def _fold_in_folder(
    top: Path,
    remote: str | None,
    base_ref: str,
    base_tip: str,
    current: Branch | None,
    name: str,
    decide: bool,
) -> tuple[str | None, bool]:
    """Steps 3 to 7: returns (the branch's tip, whether the fold committed), None for nothing."""
    ref = f"refs/heads/{name}"
    start = (current.local or current.remote) if current else base_tip
    assert start is not None  # noqa: S101  a Branch has a local or a remote tip (type narrowing)
    remedy = ABANDON_THEN.format(name=name)
    held = (
        [
            d
            for tip in {current.local, current.remote} - {None}
            if current
            for d in decisions(top, base_ref, tip).decisions
        ]
        if current
        else []
    )
    if held:
        remedy = (
            f"abandon {name} --drop-decisions, then run lore --decide, and decide again "
            "(the tip is kept under refs/hacf/kept/)"
        )
    tree = _make_tree(top, start)
    try:
        if current and current.local and current.remote and current.local != current.remote:
            _merge(tree, f"refs/remotes/{remote}/{name}", name, remedy)
        if P._is_ancestor(top, base_tip, _head(tree), TIMEOUT) is not True:
            _merge(tree, base_ref, name, remedy)
        folded = hyper_lore_fold.fold(tree, base_ref, ledger=top / L.LEDGER_REL)
        final = _head(tree)
        if P._is_ancestor(top, final, base_ref, TIMEOUT) is not True:
            _check(top, tree, base_ref, final, name)
    finally:
        _remove_tree(top)
    old = current.local if current else None
    if current is None and folded.outcome == "nothing" and not decide:
        return None, False
    if old != final:
        holder = _worktree_of(top, ref)
        if holder is not None:
            raise P.Refused(
                f"{name} is checked out in {P._e(str(holder))}; check out another branch"
            )
        P._update_ref(top, ref, final, old)
    return final, folded.outcome == "folded"


def _decide(top: Path, name: str, needs: bool) -> int:
    """The end of `lore --decide`: confirm, remember where the clone was, switch."""
    state = _read_state(top)
    if state is not None and "source" in state:
        raise P.Refused(
            f"{STATE} belongs to the pull-request branch {P._e(str(state['source']))}; "
            "abandon it first, or rename it"
        )
    print(NO_SEAT)
    P.person_only("lore --decide", name)
    left = _head_branch(top)
    tip = _read(top, ["rev-parse", "--verify", "HEAD"], "reading HEAD").decode().strip()
    kept = _landed_said(state)
    record = {"left": left, "tip": tip, **({"landed_said": kept} if kept else {})}
    P._write_file(top / STATE, json.dumps(record) + "\n")
    try:
        _read(top, ["switch", "--no-guess", "--quiet", name], f"switching to {name}")
    except P.Refused:
        (top / STATE).unlink(missing_ok=True)
        raise
    print(f"the clone is on {name}")
    print(DECIDE_NEXT)
    return EXIT_NEEDS if needs else EXIT_DONE


# ---------------------------------------------------------------------------
# abandon
# ---------------------------------------------------------------------------


def _keep(top: Path, kept: str, tip: str) -> None:
    """Write the kept ref and read it back; a ref that does not hold `tip` stops the command.

    Nothing is deleted before every kept ref is checked, so a decision is never left nowhere.
    """
    done = P._run(top, ["update-ref", kept, tip], TIMEOUT, capture=True, show_err=True)
    if done.returncode != 0:
        raise P.Refused(
            f"the tip {tip[:10]} could not be kept as {kept} (git update-ref exit "
            f"{done.returncode}), so nothing was deleted"
        )
    if P._tip(top, kept, TIMEOUT) != tip:
        raise P.Refused(f"{kept} does not hold {tip[:10]} once written; nothing was deleted")
    print(f"kept {tip[:10]} as {kept}")


def abandon(top: Path, name: str, *, drop_decisions: bool = False) -> int:
    """`abandon <lore branch>`: refuse while a decision would be lost; else slice 07's rule."""
    if not BRANCH.fullmatch(name):
        raise P.Refused("--drop-decisions belongs to a lore branch (hacf/pr/lore-<8 hex digits>)")
    P.person_only("abandon", name)
    remote, base, _ledger, _data = P._land_plan(top)
    ref = f"refs/heads/{name}"
    if remote:
        P._check_fetch_mapping(top, remote, TIMEOUT)
        P._fetch(top, remote, base)
    base_ref = f"refs/remotes/{remote}/{base}" if remote else f"refs/heads/{base}"
    if P._tip(top, base_ref, TIMEOUT) is None:
        raise P.Refused(f"the base {P._e(base_ref)} is not known here after the fetch")
    local = P._tip(top, ref, TIMEOUT)
    there, at_base = None, False
    if remote:
        url = P._check_remote(top, remote, TIMEOUT)
        P._check_url(top, url, TIMEOUT)
        try:
            seen = P._remote_refs(top, url, ref, TIMEOUT, refuse_symref=True)
        except P.NotKnown as exc:
            raise P.Refused(f"the remote could not be asked ({exc}); nothing was changed") from None
        found = seen.get(ref)
        if found is not None and found in (seen.get("HEAD"), seen.get(P.MAIN)):
            at_base = True
        elif found is not None:
            P._fetch(top, remote, name)
            if P._tip(top, found, TIMEOUT) is None:
                raise P.Refused(f"the remote's {name} could not be read here; nothing was changed")
            there = found
    if local is None and there is None and not at_base:
        raise P.Refused(f"there is no {name}, here or on the remote; nothing to abandon")
    holder = _worktree_of(top, ref)
    if holder is not None:
        edits = [p for p in _status(holder) if _allowed(p)] if holder.exists() else []
        shown = "".join(f"\n  uncommitted: {P._e(p)}" for p in sorted(edits))
        raise P.Refused(
            f"{name} is checked out in {P._e(str(holder))}; run hyper_pr.py lore to commit the "
            f"decisions and switch back, or check out another branch{shown}"
        )
    tips = sorted({t for t in (local, there) if t})
    held = []
    for tip in tips:
        held += [f"{d.line()} (on {tip[:10]})" for d in decisions(top, base_ref, tip).decisions]
    if held and not drop_decisions:
        raise P.Refused(
            f"{name} holds decisions that the base lacks, and abandoning it would lose them:\n  "
            + "\n  ".join(held)
            + f"\nto drop them, run: hyper_pr.py abandon {name} --drop-decisions "
            "(the tip is kept under refs/hacf/kept/)"
        )
    if drop_decisions:
        for tip in tips:
            _keep(top, f"{KEPT}/{name.removeprefix(P.PR_PREFIX)}-{tip[:8]}", tip)
    needs = False
    done = "absent"
    if remote and there is not None:
        done = P.delete_branch(top, remote, name, there)
    elif at_base:
        print(f"delete {name} on the host: it is at the base's commit, which HACF never deletes")
        needs = True
    if local is not None:
        P._update_ref(top, ref, None, local)
    print(f"abandoned: {name} is {done} on the remote, and the local branch is gone")
    return EXIT_NEEDS if needs else EXIT_DONE
