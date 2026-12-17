#!/usr/bin/env python3
"""The one place HACF pushes (v0617 slices 06 and 07, OPR.99.0.32.6 and .7).

`push_branch` and `delete_branch` are the only code in HACF that runs `git push`, and they touch
exactly one kind of ref, `refs/heads/hacf/pr/<slug>`. The base branch, a tag, a refspec, a URL
and a flag are never legal arguments, and nothing here forces a push. A function says `pushed`
only when `git ls-remote` on the remote's push URL shows the local tip.

The command line (slice 07) is `hyper_pr.py open <branch>`, `status` and `abandon <branch>`:
`open` puts a branch up for a pull request, `status` says where each one stands, `abandon`
takes one away. `land` (slice 08) follows the remote's base after a merge, and `lore` and
`lore --decide` (slice 10, `hyper_pr_lore.py`) carry the landed lore, and the person's decisions
about it, in a pull request of their own. `check` (slice 11, `hyper_pr_check.py`) advises on a
branch before its pull request is merged, and `open` shows it first. Exit codes: 0 done; 1 done,
but something needs the person (or it is not known that a push arrived); 2 usage; 5 refused, and
nothing changed. `open`, `abandon`, `land` and `lore` are person verbs; `person_only` guards
against accidents only, like the `pre-push` hook, and is no defence against anyone who means to
get round it. `check` is open to seats: it changes no ref, and with `--refresh` only the branch
that is checked out.

Git's own text (the hook's too) reaches the terminal unchanged. No credential is read, stored
or printed, and no `GIT_*` variable or SSH option is set or cleared. The push URL can hold a
credential, so a message that names a URL leaves out any `user:password@`, and a git call that
needs the URL receives it as an argument.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple, TextIO

import _runtime
import hyper_changes
import hyper_data
import hyper_ledger
import hyper_openrig

L = hyper_ledger

PR_PREFIX = "hacf/pr/"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
TIMEOUT_S = 600.0
AT_MAIN = "already points at main's commit"
NOT_KNOWN = "it is not known that the push arrived; run the same command again"
PUSH_HINT = (
    "; a push that needs a typed passphrase or password cannot ask for it here: "
    "use an SSH agent or a stored credential"
)
REFRESH = (
    "refresh with: bash .agents/state/hacf/installer/HACF-install.sh; "
    "--mode=repair keeps existing hooks"
)
HOOK = "pre-push"
MAIN = "refs/heads/main"
PROTOCOL = ("-c", "protocol.version=2")
EXIT_DONE, EXIT_NEEDS, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 5
STATE_DIR = ".agents/state/pr"
# Every name under STATE_DIR other than a branch's own `<slug>.*`; `open` refuses a slug in it.
STATE_NAMES = ("checks", "lore", "lore-tree")
STATE_CHECKS, STATE_LORE, STATE_TREE = STATE_NAMES
RESERVED = ("swimlane/", "research/", "hacf/")
SLUG_MAX = 60
MIN_GIT = (2, 38)
LANDED_HOW = "squashed or rebased"
PERSON = "the person runs this, in their own terminal"
NEEDS_CHANGES = (
    "this project does not put branches up for pull requests (change files are off, or the "
    "project has no remote): merge the branch into the base yourself, then run: hyper_pr.py land"
)


class Refused(Exception):
    """The request is not one this module will run; nothing was pushed."""


class NeedsHostBranch(Refused):
    """The first push beside an accepted-published record: the host must make the branch."""


class MainMoved(Exception):
    """The push arrived, and the remote's main moved while it ran; nothing may call it a success."""


class NotKnown(Exception):
    """The push may or may not have arrived (a timeout, a refusal or a failed check)."""


def _run(
    top: Path,
    args: list[str],
    timeout: float,
    *,
    capture: bool,
    show_err: bool = False,
    hint: str = "",
) -> subprocess.CompletedProcess[str]:
    """Run one git command in its own process group, with a time limit.

    On a timeout (or Ctrl-C) the whole group ends. Nothing is retried. With `capture` off, git's
    output goes straight to the terminal; with `capture` on, only standard output is read, and
    standard error is read too unless `show_err` lets it reach the terminal (a call whose failure
    ends the command). Standard input is closed, so nothing asks for a secret.
    """
    try:
        proc = subprocess.Popen(
            ["git", *args],
            cwd=top,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture and not show_err else None,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except OSError as exc:
        raise NotKnown(f"git {args[0]} could not start; {NOT_KNOWN}{hint}") from exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _end(proc)
        raise NotKnown(f"git {args[0]} ran past {timeout:g} s; {NOT_KNOWN}{hint}") from None
    except BaseException:
        _end(proc)
        raise
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def _end(proc: subprocess.Popen[str]) -> None:
    """End the git process and everything it started, and reap it."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
    proc.communicate()


def _git(top: Path, *args: str, timeout: float, ok: tuple[int, ...] = (0,)) -> str:
    """One git call whose output is read; its failure ends the command, so git's text shows."""
    done = _run(top, list(args), timeout, capture=True, show_err=True)
    if done.returncode not in ok:
        raise Refused(f"git {args[0]} failed (exit {done.returncode})")
    return done.stdout


def _check_remote(top: Path, remote: str, timeout: float) -> str:
    """The remote's one push URL; `Refused` unless the name is a remote with exactly one."""
    if not isinstance(remote, str) or not remote or remote.startswith("-"):
        raise Refused("the remote must be the name of a configured remote")
    names = _git(top, "remote", timeout=timeout).split("\n")
    if remote not in names:
        raise Refused("the remote must be the name of a configured remote")
    urls = [
        u
        for u in _git(top, "remote", "get-url", "--push", "--all", remote, timeout=timeout).split(
            "\n"
        )
        if u
    ]
    if len(urls) != 1:
        raise Refused(f"remote '{remote}' must have exactly one push URL (it has {len(urls)})")
    return urls[0]


def _check_fetch_mapping(top: Path, remote: str, timeout: float) -> None:
    """`Refused` if a fetch setting of `remote` maps a branch onto a local ref (P392).

    `git push` (and a fetch) updates the tracking refs that `remote.<remote>.fetch` names, so a
    destination outside `refs/remotes/` lets one move or delete a local branch, with exit 0. A
    negative refspec (`^...`) and a value with no destination are fine. Runs before any other git
    call; it reads only the settings of the remote the call uses.
    """
    if not isinstance(remote, str) or not remote or remote.startswith("-"):
        raise Refused("the remote must be the name of a configured remote")
    done = _run(
        top,
        ["config", "-z", "--get-all", f"remote.{remote}.fetch"],
        timeout,
        capture=True,
        show_err=True,
    )
    if done.returncode == 1:
        return
    if done.returncode != 0:
        raise Refused(f"git config failed (exit {done.returncode})")
    for value in done.stdout.split("\0"):
        spec = value[1:] if value.startswith("+") else value
        if not spec or spec.startswith("^") or ":" not in spec:
            continue
        dest = spec.split(":", 1)[1]
        if dest and not dest.startswith("refs/remotes/"):
            shown = repr(value)[1:-1]  # control characters escaped, refspec characters kept
            raise Refused(
                f"the setting remote.{remote}.fetch = {shown} maps onto a local ref, and git "
                "would move a local ref here; map it under refs/remotes/ and run this again; "
                "nothing was run"
            )


def _check_branch(branch: str) -> str:
    """The legal ref for a branch name, or `Refused`; no git runs for a bad name."""
    if not isinstance(branch, str) or not branch.startswith(PR_PREFIX):
        raise Refused(f"only branches named {PR_PREFIX}<slug> may be pushed")
    if not SLUG.fullmatch(branch[len(PR_PREFIX) :]):
        raise Refused(f"the slug of {PR_PREFIX}<slug> must match [a-z0-9][a-z0-9-]{{0,62}}")
    return f"refs/heads/{branch}"


def _check_hook(top: Path, timeout: float) -> None:
    """The pre-push hook git would run must be executable and byte-equal to the kit's."""
    kit = top / ".agents" / "scripts" / HOOK
    path = _git(top, "rev-parse", "--git-path", f"hooks/{HOOK}", timeout=timeout).rstrip("\n")
    why = None
    try:
        want = kit.read_bytes()
    except OSError:
        why = f"the kit's .agents/scripts/{HOOK} is missing"
    else:
        hook = top / path
        try:
            if not hook.is_file() or not os.access(hook, os.X_OK):
                why = f"the {HOOK} hook git would run is absent or not executable"
            elif hook.read_bytes() != want:
                why = f"the {HOOK} hook git would run differs from .agents/scripts/{HOOK}"
        except OSError:
            why = f"the {HOOK} hook git would run cannot be read"
    if why:
        raise Refused(f"{why}; {REFRESH}")


def _tip(top: Path, ref: str, timeout: float) -> str | None:
    """The commit a local ref names, or None."""
    done = _run(
        top, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], timeout, capture=True
    )
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _hide(url: str) -> str:
    """The URL without any `user:password@` part, which can hold a credential."""
    return re.sub(r"^([A-Za-z][A-Za-z0-9+.-]*://)[^/@]*@", r"\1", url)


def _check_url(top: Path, url: str, timeout: float) -> None:
    """`Refused` if `git ls-remote` would ask somewhere other than the push URL.

    A `url.<x>.insteadOf` can rewrite the push URL again when `ls-remote` is given it; then the
    question would go to a place the push does not. Both URLs are named, without a credential.
    """
    done = _run(top, ["ls-remote", "--get-url", "--", url], timeout, capture=True, show_err=True)
    if done.returncode != 0:
        raise Refused(f"git ls-remote failed (exit {done.returncode})")
    asked = done.stdout.rstrip("\n")
    if asked != url:
        raise Refused(
            f"the push URL {_hide(url)} is rewritten to {_hide(asked)} when ls-remote asks, so "
            "the check would look somewhere the push does not go; nothing was pushed"
        )


def _remote_refs(
    top: Path, url: str, ref: str, timeout: float, *, refuse_symref: bool = False
) -> dict[str, str]:
    """What the push URL says `ref`, its `main` and its `HEAD` are (a name is absent if unknown).

    The question runs with protocol 2 whatever the user's setting, because only then does a
    server announce a symbolic ref for every ref asked about. With `refuse_symref`, a `ref` that
    is a symbolic ref on the remote (it would move the ref it names, perhaps `main`) raises
    `Refused`. A server that falls back to protocol 0 or 1 does not say; `push_branch` then
    compares tips instead.
    """
    done = _run(
        top,
        [*PROTOCOL, "ls-remote", "--symref", "--", url, ref, "HEAD", MAIN],
        timeout,
        capture=True,
        show_err=True,
    )
    if done.returncode != 0:
        raise NotKnown(f"git ls-remote failed (exit {done.returncode}); {NOT_KNOWN}")
    found: dict[str, str] = {}
    for line in done.stdout.split("\n"):
        head, _tab, name = line.partition("\t")
        if head.startswith("ref: "):
            if refuse_symref and name == ref:
                raise Refused(
                    f"the remote's {ref} is a symbolic ref to {head[5:]}, so a push to it would "
                    "move that ref; nothing was pushed"
                )
        elif name in (ref, "HEAD", MAIN):
            found[name] = head
    return found


def _remote_tip(
    top: Path, url: str, ref: str, timeout: float, *, refuse_symref: bool = False
) -> str | None:
    """What the push URL says `ref` is, or None if it has no such ref."""
    return _remote_refs(top, url, ref, timeout, refuse_symref=refuse_symref).get(ref)


def _is_ancestor(top: Path, old: str, new: str, timeout: float) -> bool | None:
    """True or False if `old` is or is not an ancestor of `new`; None if `old` is unknown here."""
    known = _run(
        top, ["rev-parse", "--verify", "--quiet", f"{old}^{{commit}}"], timeout, capture=True
    )
    if known.returncode != 0:
        return None
    done = _run(
        top, ["merge-base", "--is-ancestor", old, new], timeout, capture=True, show_err=True
    )
    if done.returncode not in (0, 1):
        raise Refused(f"git merge-base failed (exit {done.returncode})")
    return done.returncode == 0


def _base_name(top: Path, remote: str, timeout: float) -> str:
    """The name of the remote's base branch as far as this clone knows it, else `main`."""
    done = _run(
        top, ["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], timeout, capture=True
    )
    name = done.stdout.strip()
    return name.removeprefix(f"{remote}/") if done.returncode == 0 and name else "main"


def _published_here(top: Path, tip: str, url: str) -> bool:
    """True if SOURCES.yml at the tip has an accepted-published record that names this URL."""
    try:
        state = hyper_data._adoption(top, [f"{tip}:{hyper_data.SOURCES}"])[0]
        if state is None:
            raise Refused("SOURCES.yml at the tip cannot be read, so the push is refused")
        if not state:
            return False
        data = hyper_data._read_sources(top, tip, False)
    except (hyper_data.GitError, hyper_data.SourcesError, hyper_data.ConfigError) as exc:
        raise Refused("SOURCES.yml at the tip cannot be read, so the push is refused") from exc
    wanted = hyper_data._norm_url(url)
    for entry in hyper_data._entries(data):
        block = entry.get("accepted_published") if "published_path" in entry else None
        urls = block.get("urls") if isinstance(block, dict) else None
        if isinstance(urls, list) and any(
            isinstance(u, str) and hyper_data._norm_url(u) == wanted for u in urls
        ):
            return True
    return False


def push_branch(top: Path, remote: str, branch: str, *, timeout: float = TIMEOUT_S) -> str:
    """Push `hacf/pr/<slug>` to `remote`; return `equal` or `pushed`.

    `Refused` before anything is sent when the request is not legal, the hook is not the kit's,
    or the remote's branch is not an ancestor of the local one. `NotKnown` when the push may not
    have arrived. Never forces, never retries.
    """
    top = Path(top)
    ref = _check_branch(branch)
    _check_fetch_mapping(top, remote, timeout)
    url = _check_remote(top, remote, timeout)
    _check_hook(top, timeout)
    _check_url(top, url, timeout)
    local = _tip(top, ref, timeout)
    if local is None:
        raise Refused(f"there is no local branch {branch}")
    seen = _remote_refs(top, url, ref, timeout, refuse_symref=True)
    there = seen.get(ref)
    bases = {name: seen[name] for name in ("HEAD", MAIN) if name in seen}
    if there is not None and there in bases.values() and not _published_here(top, local, url):
        raise Refused(
            f"the remote branch {branch} {AT_MAIN}: delete it on the "
            "host, or check that it is not a link to main, or use a new slug; nothing was pushed"
        )
    if there == local:
        return "equal"
    if there is not None:
        if _is_ancestor(top, there, local, timeout) is not True:
            raise Refused(
                f"the remote's {branch} is at {there[:10]}, which is not an ancestor of the "
                "local branch (or is not known here); nothing was pushed, and nothing is forced"
            )
    elif _published_here(top, local, url):
        raise NeedsHostBranch(
            f"create the branch {branch} from {_base_name(top, remote, timeout)} on the host "
            "first, then run this again"
        )
    _run(
        top,
        [
            "push",
            "--no-follow-tags",
            "--recurse-submodules=no",
            remote,
            f"{ref}:{ref}",
        ],
        timeout,
        capture=False,
        hint=PUSH_HINT,
    )
    after = _remote_refs(top, url, ref, timeout)
    if any(after.get(name) != tip for name, tip in bases.items()):
        raise MainMoved(
            f"main moved during the push: the remote's main or HEAD is not where it was before "
            f"({branch} was sent; nothing here says pushed)"
        )
    if after.get(ref) != local:
        raise NotKnown(NOT_KNOWN + PUSH_HINT)
    return "pushed"


def delete_branch(
    top: Path, remote: str, branch: str, expected_sha: str, *, timeout: float = TIMEOUT_S
) -> str:
    """Delete `hacf/pr/<slug>` on `remote` only if it is at `expected_sha`; `deleted` or `absent`.

    The push carries `--force-with-lease=<ref>:<expected_sha>`, so a commit that arrived
    meanwhile is never deleted. This is the only lease in HACF.
    """
    top = Path(top)
    ref = _check_branch(branch)
    if not isinstance(expected_sha, str) or not OID.fullmatch(expected_sha):
        raise Refused("expected_sha must be a full lowercase commit id")
    _check_fetch_mapping(top, remote, timeout)
    url = _check_remote(top, remote, timeout)
    _check_hook(top, timeout)
    _check_url(top, url, timeout)
    seen = _remote_refs(top, url, ref, timeout, refuse_symref=True)
    there = seen.get(ref)
    if there is None:
        return "absent"
    if there in (seen.get(name) for name in ("HEAD", MAIN)):
        # On protocol 0 or 1 a link to main shows exactly main's tip, and the lease below cannot
        # tell it apart (its expected_sha is that tip), so a delete could remove main itself.
        raise Refused(
            f"HACF does not delete the remote branch {branch}: it points at main's commit (on "
            "some servers it could be a link to main); delete it on the host"
        )
    if there != expected_sha:
        raise Refused(
            f"the remote's {branch} is at {there[:10]}, not at the expected {expected_sha[:10]}; "
            "it was not deleted"
        )
    _run(
        top,
        [
            "push",
            "--no-follow-tags",
            "--recurse-submodules=no",
            f"--force-with-lease={ref}:{expected_sha}",
            remote,
            f":{ref}",
        ],
        timeout,
        capture=False,
        hint=PUSH_HINT,
    )
    if _remote_tip(top, url, ref, timeout) is not None:
        raise NotKnown(NOT_KNOWN + PUSH_HINT)
    return "deleted"


# ---------------------------------------------------------------------------
# Slice 07: open, status, abandon
# ---------------------------------------------------------------------------


class Plan(NamedTuple):
    """What the project says about its remote and its base branch."""

    remote: str
    base: str
    ledger: Path
    data: dict


def _read(top: Path, args: list[str], what: str) -> bytes:
    """One git call whose bytes are read; its failure refuses, with git's own words."""
    code, out, error = hyper_changes.git_bytes(args, top)
    if code != 0:
        raise Refused(f"git {args[0]} failed while {what}: {error}")
    return out


def _e(text: str) -> str:
    """A name from git or from the person, as it is printed."""
    return hyper_changes.escape(text)


def _text(text: str) -> str:
    """Free text from git (a subject, an intent) as it is printed: no control character gets by."""
    return "".join(c if c.isprintable() else hyper_changes.escape(c) for c in text)


def open_tty() -> TextIO:
    """Open the controlling terminal, the only source of the person's answer (never stdin)."""
    return open("/dev/tty", encoding="utf-8", errors="replace")


def person_only(verb: str, typed: str | None) -> None:
    """Refuse unless a person is at a terminal, then make them type `typed`.

    `Refused` when `HACF_AUTONOMOUS=1`, or `HACF_OUTBOX` or `OPENRIG_SESSION_NAME` is set, or
    `/dev/tty` cannot be opened, or the answer at the prompt is not `typed`. With `typed` None
    (a verb that changes only this clone, like `land`) there is no prompt: the terminal is
    needed, nothing is typed. This guards against accidents only, like the `pre-push` hook:
    whoever means to get round it can. Every person verb of `hyper_pr.py` calls it first.
    """
    why = None
    if os.getenv("HACF_AUTONOMOUS") == "1":
        why = "HACF_AUTONOMOUS=1 is set"
    for name in ("HACF_OUTBOX", "OPENRIG_SESSION_NAME"):
        if why is None and os.getenv(name):
            why = f"{name} is set"
    terminal = None
    if why is None:
        try:
            terminal = open_tty()
        except OSError:
            why = "no terminal (/dev/tty cannot be opened)"
    if terminal is None:
        raise Refused(f"{verb}: {PERSON} ({why}); nothing was changed")
    with terminal:
        if typed is None:
            return
        sys.stdout.write(f"type the branch name to {verb} it: ")
        sys.stdout.flush()
        if terminal.readline().strip() != typed:
            raise Refused(f"{verb}: the answer does not match the branch name; nothing was changed")


def _plan(top: Path) -> Plan:
    """The remote and the base of a change-files project that has a remote, else `Refused`."""
    ledger = top / L.LEDGER_REL
    try:
        if hyper_changes.mode(L, ledger) != "changes":
            raise Refused(NEEDS_CHANGES)
        data = L.load_ledger(ledger)[1]
    except L.LedgerError as exc:
        raise Refused(str(exc)) from None
    section = hyper_changes.section_of(data)
    remote, base = section.get("remote"), section.get("base")
    if not (isinstance(remote, str) and remote and isinstance(base, str) and base):
        raise Refused(NEEDS_CHANGES)
    return Plan(remote, base, ledger, data)


def slug_of(branch: str) -> str:
    """The branch name without a leading `feature/`, lower case, other runs as one `-`."""
    name = branch.removeprefix("feature/").lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")[:SLUG_MAX].strip("-")


def _state_path(top: Path, slug: str, suffix: str = "json") -> Path:
    return top / STATE_DIR / f"{slug}.{suffix}"


def _read_state(top: Path, slug: str) -> dict | None:
    """The state file as a hint; None when it is missing or broken (it is made again)."""
    try:
        state = json.loads(_state_path(top, slug).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) and isinstance(state.get("source"), str) else None


def _read_record(top: Path, slug: str) -> dict | None:
    """The state file as it is, whatever keys it holds; None when it is missing or broken."""
    try:
        state = json.loads(_state_path(top, slug).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def _overrides_recorded(top: Path, slug: str) -> list[dict]:
    """The override files `open` wrote for this branch here: `{"path": ..., "blob": ...}` each.

    An entry that is not a record of two strings is not one; no state file means an empty list.
    """
    found = (_read_record(top, slug) or {}).get("overrides")
    if not isinstance(found, list):
        return []
    return [
        {"path": e["path"], "blob": e["blob"]}
        for e in found
        if isinstance(e, dict) and isinstance(e.get("path"), str) and isinstance(e.get("blob"), str)
    ]


def _override_written(top: Path, slug: str, path: str, blob: str) -> None:
    """Add an override file `open` just wrote to the branch's state file; its other keys stay."""
    state = _read_record(top, slug) or {}
    kept = [*_overrides_recorded(top, slug), {"path": path, "blob": blob}]
    _write_file(_state_path(top, slug), json.dumps({**state, "overrides": kept}) + "\n")


def _landed_said(top: Path, slug: str, tip: str) -> bool:
    """True when this branch's state file says its landing at `tip` was already reported."""
    state = _read_state(top, slug)
    return state is not None and state.get("landed_said") == tip


def _landed_remember(top: Path, slug: str, tip: str) -> None:
    """Record in the branch's own state file that its landing at `tip` was reported.

    The record is a hint: with no readable state file nothing is written (the line is printed
    again next time), and a write that fails is not an error.
    """
    state = _read_state(top, slug)
    if state is None:
        return
    try:
        _write_file(_state_path(top, slug), json.dumps({**state, "landed_said": tip}) + "\n")
    except OSError:
        return


def _write_file(path: Path, text: str) -> None:
    """Write a file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _check_name(top: Path, branch: str, base: str, *, local: bool) -> str:
    """The slug for a source branch, or `Refused` for a name that may not be put up."""
    shown = _e(branch)
    code = hyper_changes.git_bytes(["check-ref-format", f"refs/heads/{branch}"], top)[0]
    if branch == base:
        raise Refused(f"{shown} is the base branch; a pull request is made from another branch")
    for prefix in RESERVED:
        if branch.startswith(prefix):
            raise Refused(f"{shown}: branches under {prefix} are not put up for a pull request")
    if not branch or branch.startswith("-") or code != 0:
        raise Refused(f"{shown} is not the name of a branch")
    if local and _tip(top, f"refs/heads/{branch}", TIMEOUT_S) is None:
        raise Refused(f"{shown} is not a local branch")
    slug = slug_of(branch)
    if not slug:
        raise Refused(f"no slug can be made from {shown}; rename the branch")
    if slug.startswith("lore-"):
        raise Refused(
            f"the slug {slug} starts with lore-, a prefix that belongs to lore branches; "
            "rename the branch"
        )
    if slug in STATE_NAMES:
        raise Refused(
            f"the slug {slug} is the name of a state file ({STATE_DIR}/{slug}\u2026); "
            "rename the branch"
        )
    state = _read_state(top, slug)
    if state is not None and state["source"] != branch:
        raise Refused(
            f"{PR_PREFIX}{slug} belongs to the branch {_e(state['source'])}; abandon that one "
            "first, or rename this branch"
        )
    return slug


def _worktrees(top: Path) -> list[tuple[Path, str]]:
    """Every work tree of the clone and the branch it has checked out ('' if none)."""
    out = _read(top, ["worktree", "list", "--porcelain", "-z"], "listing the work trees")
    found: list[tuple[Path, str]] = []
    for field in hyper_changes.git_names(out):
        if field.startswith("worktree "):
            found.append((Path(field[9:]), ""))
        elif field.startswith("branch ") and found:
            found[-1] = (found[-1][0], field[7:])
    return found


def _tracked_ledger(top: Path) -> None:
    """MR 4.2: refuse when git tracks the ledger (it is written after the merge)."""
    out = _read(top, ["ls-files", "-z", "--", L.LEDGER_REL], "asking about the ledger")
    if out:
        raise Refused(
            f"git tracks {L.LEDGER_REL}; the ledger is written after the merge, and a tracked "
            "one would need a commit on the base: run `git rm --cached` on it first"
        )


def _producers(top: Path, branch: str) -> list[str]:
    """Every producer name the branch has had."""
    args = ["config", "--local", "-z", "--get-all", f"branch.{branch}.hacf-producer"]
    code, out, _ = hyper_changes.git_bytes(args, top)
    names = hyper_changes.git_names(out) if code == 0 else []
    return [n for n in names if hyper_changes.PRODUCER_RE.fullmatch(n)]


def _uncommitted(top: Path, branch: str) -> None:
    """MR 4.3 (F10): refuse a change file of the branch's producers that is not committed.

    Looked for in every work tree of the clone, with the options that no setting can turn off.
    """
    producers = _producers(top, branch)
    if not producers:
        return
    specs = [f":(literal){hyper_changes.CHANGES_DIR}/{p}" for p in producers]
    problems = []
    for tree, _checked_out in _worktrees(top):
        if not tree.is_dir():
            continue
        args = ["status", "--porcelain", "-z", "--untracked-files=all", "--ignored"]
        code, out, error = hyper_changes.git_bytes([*args, "--no-renames", "--", *specs], tree)
        if code != 0:
            raise Refused(f"git status failed in {_e(str(tree))}: {error}")
        for record in hyper_changes.git_names(out):
            state, path = record[:2], record[3:]
            kinds = {"??": "untracked", "!!": "untracked (ignored by git)"}
            what = kinds.get(state) or ("deleted" if "D" in state else None)
            what = what or ("modified" if "M" in state[1] else "staged")
            problems.append(f"{_e(path)}: {what} in {_e(str(tree))}")
    if problems:
        raise Refused(
            "a change file of this branch is not committed as it is, so the pull request would "
            "lack it: commit it (or remove it) first:\n  " + "\n  ".join(sorted(problems))
        )


def _fetch(top: Path, remote: str, branch: str) -> None:
    """Fetch one branch of the remote into its remote-tracking ref; `Refused` if it fails."""
    refspec = f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}"
    try:
        done = _run(
            top,
            ["fetch", "--no-tags", "--no-recurse-submodules", "--refmap=", remote, refspec],
            TIMEOUT_S,
            capture=False,
        )
    except NotKnown as exc:
        raise Refused(f"the fetch of {branch} from {remote} did not finish ({exc})") from None
    if done.returncode != 0:
        raise Refused(f"the fetch of {branch} from {remote} failed (exit {done.returncode})")


def _need_git(top: Path) -> None:
    """The landed test needs `git merge-tree --write-tree` (git 2.38)."""
    text = _read(top, ["version"], "reading its version").decode("utf-8", "replace")
    found = re.search(r"(\d+)\.(\d+)", text)
    if found is None or (int(found.group(1)), int(found.group(2))) < MIN_GIT:
        raise Refused(
            "git older than 2.38 cannot tell whether a branch has landed (it has no "
            "merge-tree --write-tree); update git"
        )


def _tree_files(top: Path, rev: str) -> dict[str, str]:
    """{path: object id} of the change files in a commit's tree."""
    args = ["ls-tree", "-r", "-z", "--full-tree", rev, "--", hyper_changes.CHANGES_DIR]
    files: dict[str, str] = {}
    for field in _read(top, args, "listing change files").split(b"\0"):
        meta, _tab, name = field.partition(b"\t")
        parts = meta.split()
        if name and len(parts) == 3 and parts[1] == b"blob":
            files[os.fsdecode(name)] = parts[2].decode("ascii")
    return files


def landed(top: Path, tip: str, base_ref: str) -> str | None:
    """None if `tip` has not landed on `base_ref`; else `merged`, or `squashed or rebased` (F8).

    Three questions to git: is the tip an ancestor of the base; would merging it change nothing
    (`git merge-tree --write-tree` gives the base's own tree); are all the change files that the
    branch added in the base's tree, by name and object id.
    """
    _need_git(top)
    code = hyper_changes.git_bytes(["merge-base", "--is-ancestor", tip, base_ref], top)[0]
    if code == 0:
        return "merged"
    if code != 1:
        raise Refused("git merge-base failed while asking whether the branch has landed")
    code, out, _ = hyper_changes.git_bytes(
        ["merge-tree", "--write-tree", "--no-messages", base_ref, tip], top
    )
    if code == 0:
        base_tree = _read(top, ["rev-parse", f"{base_ref}^{{tree}}"], "reading the base")
        if out.split(b"\n", 1)[0].strip() == base_tree.strip():
            return LANDED_HOW
    code, out, _ = hyper_changes.git_bytes(["merge-base", tip, base_ref], top)
    old = _tree_files(top, out.decode("ascii").strip()) if code == 0 and out.strip() else {}
    added = {p: o for p, o in _tree_files(top, tip).items() if old.get(p) != o}
    there = _tree_files(top, base_ref)
    if added and all(there.get(p) == o for p, o in added.items()):
        return LANDED_HOW
    return None


def _blobs(top: Path, oids: list[str]) -> dict[str, bytes]:
    """The content of blobs, asked of git in one call."""
    wanted = sorted(set(oids))
    if not wanted:
        return {}
    done = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=top,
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
            raise Refused("git cat-file could not read a change file")
        size = int(head[2])
        found[head[0].decode("ascii")] = data[end + 1 : end + 1 + size]
        pos = end + 1 + size + 1
    return found


def _entries_at(top: Path, files: dict[str, str]) -> list:
    """The ledger's change files of a commit's tree, read from git, not from the work tree."""
    names = sorted(p for p in files if p.endswith(".json"))
    blobs = _blobs(top, [files[p] for p in names])
    entries = []
    for name in names:
        identifier = hyper_changes.entry_id(top, top / name)
        entry = hyper_changes.parse_entry(identifier, blobs[files[name]])
        if entry is not None:
            entries.append(entry)
    return entries


def _unsettled(top: Path, plan: Plan, base_ref: str, tip: str) -> list[str]:
    """MR 4.6: the conflicts that this branch brings and that no review of it settles.

    The base's change files are replayed on the ledger first, and then the branch's own; a
    conflict open after the second that was not open after the first is the branch's.
    """
    base_entries = _entries_at(top, _tree_files(top, base_ref))
    known = {entry.id: entry.sha for entry in base_entries}
    own = [e for e in _entries_at(top, _tree_files(top, tip)) if known.get(e.id) != e.sha]
    try:
        index = hyper_changes.landing_index(L, top, plan.data, base_entries)
        on_base = hyper_changes.replay(L, plan.data, base_entries, index, plan.ledger)
        after = hyper_changes.replay(L, on_base, own, {}, plan.ledger)
    except L.LedgerError as exc:
        raise Refused(str(exc)) from None
    standing = hyper_changes.open_items(on_base, "conflict")
    return [
        hyper_changes.conflict_line(identifier, item)
        for identifier, item in sorted(hyper_changes.open_items(after, "conflict").items())
        if identifier not in standing
    ]


def _log(top: Path, there: str, tip: str) -> list[str]:
    """One line for each commit of `there` that `tip` lacks."""
    args = ["-c", "core.quotePath=false", "log", "--no-show-signature", "--no-color"]
    out = _read(
        top,
        [*args, "-z", "--max-count=10", "--format=%h %s", there, f"^{tip}"],
        "listing commits",
    )
    return [_text(line) for line in hyper_changes.git_names(out)]


def _update_ref(top: Path, ref: str, new: str | None, old: str | None) -> None:
    """Move (or with `new` None, delete) one local ref, only if it is still at `old`."""
    zero = "0" * len(old or new or "0" * 40)
    args = ["update-ref", "-d", ref, old] if new is None else ["update-ref", ref, new, old or zero]
    done = _run(top, args, TIMEOUT_S, capture=True, show_err=True)
    if done.returncode != 0:
        raise Refused(f"git update-ref failed (exit {done.returncode}) for {ref}")


def _pr_text(top: Path, base_ref: str, tip: str, branch: str) -> str:
    """The title and body to paste into the pull request."""
    code, out, _ = hyper_changes.git_bytes(["merge-base", tip, base_ref], top)
    paths: list[str] = []
    if code == 0 and out.strip():
        args = ["diff", "--name-only", "-z", "--no-renames", "--no-ext-diff"]
        paths = hyper_changes.git_names(_read(top, [*args, out.decode().strip(), tip], "diffing"))
    missions = {p.split("/")[1] for p in paths if p.startswith("missions/") and p.count("/") >= 2}
    intent = ""
    if len(missions) == 1:
        spec = f"{tip}:missions/{missions.pop()}/SPEC.md"
        code, raw, _ = hyper_changes.git_bytes(["cat-file", "blob", spec], top)
        try:
            found = hyper_openrig.split_frontmatter(raw.decode("utf-8", "replace"))[2]
            intent = " ".join(str(found.get("intent") or "").split())
        except Exception:  # a hand-made file may be anything; the text goes without it
            intent = ""
    fmt = "%H%x1e%s%x1e%(trailers:key=HACF-Slice,valueonly,separator=%x1d)"
    args = ["-c", "trailer.separators=:", "log", "--no-show-signature", "--no-color", "-z"]
    log = _read(top, [*args, f"--format={fmt}", f"{base_ref}..{tip}"], "reading the commits")
    lines = []
    for record in hyper_changes.git_names(log):
        _sha, _, rest = record.partition("\x1e")
        subject, _, slices = rest.partition("\x1e")
        lines += [
            f"- {_text(s.strip())}: {_text(subject)}" for s in slices.split("\x1d") if s.strip()
        ]
    title = _text(intent[:100]) if intent else _e(branch)
    body = "\n\n".join(part for part in (_text(intent), "\n".join(lines)) if part)
    return f"Title: {title}\n\n{body}\n"


def _open(top: Path, branch: str) -> int:
    """`open`: show the check, refuse what would go wrong after the merge, then push the branch."""
    person_only("open", None)
    plan = _plan(top)
    remote, base = plan.remote, plan.base
    slug = _check_name(top, branch, base, local=True)
    check = _check_module()
    result = check.evaluate(top, branch)
    print(check.render(result))
    pr_branch = f"{PR_PREFIX}{slug}"
    url = _check_remote(top, remote, TIMEOUT_S)
    _check_fetch_mapping(top, remote, TIMEOUT_S)
    _tracked_ledger(top)
    _uncommitted(top, branch)
    _fetch(top, remote, base)
    base_ref = f"refs/remotes/{remote}/{base}"
    tip = _tip(top, f"refs/heads/{branch}", TIMEOUT_S)
    if _tip(top, base_ref, TIMEOUT_S) is None or tip is None:
        raise Refused(f"the base {remote}/{base} is not known here after the fetch")
    how = landed(top, tip, base_ref)
    if how is not None:
        said = "" if how == "merged" else f" ({how})"
        raise Refused(
            f"{_e(branch)} has already landed on {remote}/{base}{said}; run: hyper_pr.py land"
        )
    conflicts = _unsettled(top, plan, base_ref, tip)
    if conflicts:
        raise Refused(
            "this branch brings a conflict that no review of it settles:\n  "
            + "\n  ".join(conflicts)
            + f"\nmerge {base} into {_e(branch)}, run review-template, apply-review --settles, "
            "commit, then run open again"
        )
    ref = f"refs/heads/{pr_branch}"
    try:
        there = _remote_refs(top, url, ref, TIMEOUT_S, refuse_symref=True)
    except NotKnown as exc:
        raise Refused(f"the remote could not be asked ({exc}); nothing was pushed") from None
    remote_tip = there.get(ref)
    if remote_tip is not None and remote_tip not in (there.get("HEAD"), there.get(MAIN)):
        _fetch(top, remote, pr_branch)
        if _tip(top, remote_tip, TIMEOUT_S) is None:
            raise Refused(f"the remote's {pr_branch} could not be read here; nothing was pushed")
        extra = _log(top, remote_tip, tip)
        if extra:
            raise Refused(
                f"the remote's {pr_branch} has commits that {_e(branch)} lacks (the host's "
                f"'Update branch' button?): merge {remote}/{pr_branch} into {_e(branch)}, then "
                "run open again:\n  " + "\n  ".join(extra)
            )
    old = _tip(top, ref, TIMEOUT_S)
    if old != tip and old is not None and _is_ancestor(top, old, tip, TIMEOUT_S) is not True:
        raise Refused(
            f"the local {pr_branch} has commits that {_e(branch)} lacks; nothing was pushed"
        )
    # Every refusal that needs no override comes first: a refusal changes nothing (exit 5).
    why = check.ask_why(top, branch, result)
    person_only("open", branch)
    if why is not None:
        check.keep_why(top, branch, result, why)
        tip = _tip(top, f"refs/heads/{branch}", TIMEOUT_S)  # the override commit moved it
        if tip is None:
            raise Refused(f"{_e(branch)} could not be read after the override")
    if old != tip:
        _update_ref(top, ref, tip, old)
    try:
        result = push_branch(top, remote, pr_branch)
    except Refused as exc:
        _update_ref(top, ref, old, tip)
        if AT_MAIN in str(exc):
            raise Refused(
                f"{exc}. To use this name again: run hyper_pr.py abandon {_e(branch)}, then "
                f"delete {pr_branch} on the host; or use a new slug"
            ) from None
        raise
    state = {"source": branch, "pushed": tip}
    if overrides := _overrides_recorded(top, slug):
        state["overrides"] = overrides  # the record of what this machine wrote outlives a push
    _write_file(_state_path(top, slug), json.dumps(state) + "\n")
    text = _pr_text(top, base_ref, tip, branch)
    _write_file(_state_path(top, slug, "md"), text)
    if result == "pushed":
        print(f"pushed: {pr_branch} is on {remote} at {tip[:10]}")
    else:
        print(f"{pr_branch} is already on the remote, unchanged (at {tip[:10]})")
    print(
        f"Open a pull request from {pr_branch} into {base} on your host, merge it there, then "
        "run: hyper_pr.py land"
    )
    print(
        "A squash or rebase merge works, but it drops the slice commits and their trailers "
        "from the base."
    )
    print(f"Title and body to paste (also in {STATE_DIR}/{slug}.md):\n\n{text}", end="")
    return EXIT_DONE


def _status(top: Path) -> int:
    """`status`: one line for each local `hacf/pr/*`, from the last fetch; nothing changes."""
    plan = _plan(top)
    remote, base = plan.remote, plan.base
    base_ref = f"refs/remotes/{remote}/{base}"
    base_known = _tip(top, base_ref, TIMEOUT_S) is not None
    fetched = hyper_changes.common_dir(L, top) / "FETCH_HEAD"
    try:
        when = datetime.fromtimestamp(fetched.stat().st_mtime, timezone.utc)
        print(f"last fetch: {when.strftime('%Y-%m-%d %H:%M:%SZ')}")
    except OSError:
        print("last fetch: never, in this clone")
    out = _read(
        top,
        ["for-each-ref", "--format=%(objectname) %(refname)", f"refs/heads/{PR_PREFIX}"],
        "listing the pull-request branches",
    ).decode("utf-8", "replace")
    for line in sorted(out.splitlines()):
        tip, _, ref = line.partition(" ")
        branch = ref.removeprefix("refs/heads/")
        state = _read_state(top, branch.removeprefix(PR_PREFIX))
        source = _e(state["source"]) if state else "unknown"
        seen = _tip(top, f"refs/remotes/{remote}/{branch}", TIMEOUT_S)
        there = "not fetched" if seen is None else ("same tip" if seen == tip else "differs")
        try:
            how = landed(top, tip, base_ref) if base_known else "unknown"
        except Refused:
            how = "unknown"
        if how is None:
            said = "not landed"
        elif how == "unknown":
            said = "landed unknown"
        else:
            said = "landed" if how == "merged" else f"landed ({how})"
        print(f"{_e(branch)}: source {source}; remote {there}; {said}")
    return EXIT_DONE


def _clean_local(top: Path, slug: str, tip: str | None) -> None:
    """Remove the local `hacf/pr/<slug>`, its state and its text; nothing else."""
    if tip is not None:
        _update_ref(top, f"refs/heads/{PR_PREFIX}{slug}", None, tip)
    for suffix in ("json", "md"):
        _state_path(top, slug, suffix).unlink(missing_ok=True)


def _abandon(top: Path, name: str) -> int:
    """`abandon`: delete the remote branch (with the lease), then the local one and its files."""
    person_only("abandon", name)
    plan = _plan(top)
    remote, base = plan.remote, plan.base
    if name.startswith(PR_PREFIX):
        slug = name[len(PR_PREFIX) :]
        if not SLUG.fullmatch(slug) or slug.startswith("lore-") or slug in STATE_NAMES:
            raise Refused(f"{_e(name)} is not a pull-request branch this command handles")
        found = _read_state(top, slug)
        source = found["source"] if found else None
    else:
        slug, source = _check_name(top, name, base, local=False), name
    pr_branch, ref = f"{PR_PREFIX}{slug}", f"refs/heads/{PR_PREFIX}{slug}"
    for tree, checked_out in _worktrees(top):
        if checked_out == ref:
            raise Refused(
                f"{pr_branch} is checked out in {_e(str(tree))}; check out another branch"
            )
    url = _check_remote(top, remote, TIMEOUT_S)
    _check_fetch_mapping(top, remote, TIMEOUT_S)
    local = _tip(top, ref, TIMEOUT_S)
    mine = _tip(top, f"refs/heads/{source}", TIMEOUT_S) if source else None
    try:
        seen = _remote_refs(top, url, ref, TIMEOUT_S, refuse_symref=True)
    except NotKnown as exc:
        raise Refused(f"the remote could not be asked ({exc}); nothing was changed") from None
    there = seen.get(ref)
    if there is None:
        if local is None and not _state_path(top, slug).exists():
            raise Refused(f"there is no {pr_branch}, here or on the remote; nothing to abandon")
        _clean_local(top, slug, local)
        print(
            f"abandoned: {pr_branch} was not on the remote; the local branch and its files are gone"
        )
        return EXIT_DONE
    if there in (seen.get("HEAD"), seen.get(MAIN)):
        _clean_local(top, slug, local)
        print(
            f"abandoned here: the local {pr_branch}, its state and its text are gone.\n"
            f"delete {pr_branch} on the host: it is at the base's commit, which HACF never deletes."
        )
        return EXIT_NEEDS
    compare = mine or local
    if compare is None:
        raise Refused(f"neither {_e(source or '')} nor {pr_branch} exists here to compare with")
    _fetch(top, remote, pr_branch)
    if _tip(top, there, TIMEOUT_S) is None:
        raise Refused(f"the remote's {pr_branch} could not be read here; nothing was changed")
    extra = _log(top, there, compare)
    if extra:
        raise Refused(
            f"the remote's {pr_branch} has commits that {_e(source or pr_branch)} lacks, so it "
            "is not deleted:\n  " + "\n  ".join(extra)
        )
    done = delete_branch(top, remote, pr_branch, there)
    _clean_local(top, slug, local)
    print(
        f"abandoned: {pr_branch} is {done} on {remote}, and the local branch and its files are gone"
    )
    return EXIT_DONE


# ---------------------------------------------------------------------------
# Slice 08: land
# ---------------------------------------------------------------------------


class Landing(NamedTuple):
    """The change files of the remote's base, read from its tree."""

    entries: list  # the ledger's change files (hyper_changes.Entry)
    others: list  # (id, content sha256) of every other file: lore, `hyper_pr`, anything else
    lore: list  # the lore entries among them
    present: set  # every id the tree holds


def _land_plan(top: Path) -> tuple[str | None, str, Path, dict]:
    """(remote or None, base, ledger path, ledger data) of a change-files project, else Refused."""
    ledger = top / L.LEDGER_REL
    try:
        data = L.load_ledger(ledger)[1]
        if hyper_changes.mode(L, ledger) != "changes":
            raise Refused(
                "this project does not use change files (they are off); there is nothing to land"
            )
    except L.LedgerError as exc:
        raise Refused(str(exc)) from None
    section = hyper_changes.section_of(data)
    remote, base = section.get("remote"), section.get("base")
    if not (isinstance(base, str) and base):
        raise Refused("the ledger names no base branch; nothing can be landed")
    return (remote if isinstance(remote, str) and remote else None), base, ledger, data


def _read_landing(top: Path, rev: str) -> Landing:
    """The change files of a commit's tree, each blob read by its object id."""
    files = _tree_files(top, rev)
    names = sorted(p for p in files if p.endswith(".json"))
    blobs = _blobs(top, [files[p] for p in names])
    entries, others, lore, present = [], [], [], set()
    for name in names:
        identifier = hyper_changes.entry_id(top, top / name)
        raw = blobs[files[name]]
        present.add(identifier)
        entry = hyper_changes.parse_entry(identifier, raw)
        if entry is not None:
            entries.append(entry)
            continue
        others.append((identifier, hyper_changes.content_sha256(raw)))
        found = hyper_changes.parse_lore(identifier, raw)[0]
        if found is not None:
            lore.append(found)
    lore.sort(key=lambda e: (e.producer, e.seq, e.id))
    return Landing(entries, others, lore, present)


def _opened_producers(top: Path) -> set[str]:
    """The producers of every branch that a state file of this clone names."""
    found: set[str] = set()
    folder = top / STATE_DIR
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        state = _read_state(top, path.stem)
        if state is not None:
            found |= set(_producers(top, state["source"]))
    return found


def _touched(entry: object) -> list[str]:
    """The nodes a ledger change file names, or [] if its arguments do not say."""
    try:
        return list(L._touched(entry.op, hyper_changes._arguments(L, entry)))  # type: ignore[attr-defined]
    except Exception:  # a hand-made file may be anything
        return []


def _gone_nodes(top: Path, landing: dict[str, tuple[int, str, str]], identifier: str) -> list[str]:
    """The nodes of an applied change file that the base no longer holds, as far as git says."""
    found = landing.get(identifier)
    if found is None:
        return []
    spec = f"{found[1]}:{found[2]}"
    code, raw, _ = hyper_changes.git_bytes(["cat-file", "blob", spec], top)
    entry = hyper_changes.parse_entry(identifier, raw) if code == 0 else None
    return sorted(set(_touched(entry))) if entry is not None else []


def _unmoved(top: Path, remote: str | None, base: str, target: str) -> list[str]:
    """MR 4: move local `base` to `target`; the lines to print when it cannot move, else [].

    A line that starts with two spaces is a command, to be run as printed.
    """
    ref = f"refs/heads/{base}"
    local = _tip(top, ref, TIMEOUT_S)
    if remote is None or local is None or local == target:
        return []
    shown = _text(shlex.quote(f"{remote}/{base}"))
    name = _text(shlex.quote(base))
    head = f"the ledger is up to date; local {_e(base)} was not moved:"
    if _is_ancestor(top, local, target, TIMEOUT_S) is not True:
        kept = shlex.quote(f"feature/kept-{slug_of(base) or 'base'}-{local[:8]}")
        return [
            f"{head} it has commits of its own that {shown} lacks; run these two commands:",
            f"  git switch -c {kept} {name}",
            f"  git branch -f {name} {shown}",
        ]
    here = os.path.realpath(top)
    for tree, checked_out in _worktrees(top):
        if checked_out != ref:
            continue
        if os.path.realpath(tree) != here:
            where = _text(shlex.quote(str(tree)))
            return [
                f"{head} it is checked out in the work tree {_e(str(tree))}; run:",
                f"  git -C {where} merge --ff-only {shown}",
            ]
        args = ["merge", "--ff-only", "--no-autostash", "--no-verify-signatures", target]
        code, _, error = hyper_changes.git_bytes(args, top)
        if code == 0:
            return []
        why = " ".join(error.split()) or f"git merge failed (exit {code})"
        return [
            f"{head} git could not fast-forward it here ({_text(why)}); commit or move what is "
            "in the way, then run:",
            f"  git merge --ff-only {shown}",
        ]
    _update_ref(top, ref, target, local)
    return []


def _lore_lines(top: Path, tip: str, landing: Landing) -> list[str]:
    """MR 5: what lore waits on the remote's base, by slice 04's function, and the next command."""
    code, raw, _ = hyper_changes.git_bytes(
        ["cat-file", "blob", f"{tip}:{hyper_changes.LORE_APPLIED}"], top
    )
    applied = hyper_changes.parse_lore_applied(raw) if code == 0 else {}
    try:
        waiting = hyper_changes.lore_waiting(L, top, source=(landing.lore, applied))
    except L.LedgerError as exc:
        return [f"lore: it could not be told what waits ({_text(str(exc))})"]
    lines = []
    if waiting.proposals or waiting.marks:
        lines.append(
            f"lore waits: {len(waiting.proposals)} proposal(s) and {len(waiting.marks)} stale "
            "mark(s)"
        )
    if waiting.touched:
        names = ", ".join(_e(name) for name in sorted(waiting.touched))
        lines.append(f"records with a waiting stale mark: {names}")
    if lines:
        lines.append("run: hyper_pr.py lore")
    return lines


def _landed_lines(top: Path, remote: str | None, base: str, base_ref: str, tip: str) -> list[str]:
    """MR 5: each local `hacf/pr/*` that has landed, how, and the command that cleans it up."""
    lines = []
    out = _read(
        top,
        ["for-each-ref", "--format=%(objectname) %(refname)", f"refs/heads/{PR_PREFIX}"],
        "listing the pull-request branches",
    ).decode("utf-8", "replace")
    for line in sorted(out.splitlines()):
        branch_tip, _, ref = line.partition(" ")
        branch = ref.removeprefix("refs/heads/")
        slug = branch.removeprefix(PR_PREFIX)
        if slug.startswith("lore-"):
            continue
        how = landed(top, branch_tip, base_ref)
        if how is None or _landed_said(top, slug, branch_tip):
            continue
        state = _read_state(top, slug)
        name = state["source"] if state else branch
        said = "merged" if how == "merged" else how
        text = f"landed ({said}): {_e(branch)}; clean up with: hyper_pr.py abandon {_e(name)}"
        if remote is not None:
            try:
                url = _check_remote(top, remote, TIMEOUT_S)
                copy = _remote_tip(top, url, ref, TIMEOUT_S)
            except (Refused, NotKnown):
                copy = None
            if copy is not None and copy == tip:
                text += (
                    f"; its remote copy is at the tip of {_e(base)} (a fast-forward merge): "
                    "delete it on the host, abandon leaves it"
                )
        lines.append(text)
        _landed_remember(top, slug, branch_tip)
    return lines


def _land(top: Path) -> int:
    """`land`: fold the remote base's change files into the ledger, move local base, report."""
    person_only("land", None)
    lines, needs = land_report(top)
    print("\n".join(lines))
    return EXIT_NEEDS if needs else EXIT_DONE


def land_report(top: Path) -> tuple[list[str], bool]:
    """Do what `land` does and return (its report lines, whether something needs the person).

    The caller has made sure that a person runs this; `lore` calls it too. Raises `Refused` when
    the ledger cannot be changed or the fetch fails, and nothing is printed here.
    """
    remote, base, ledger, data = _land_plan(top)
    _tracked_ledger(top)
    _need_git(top)
    if remote is not None:
        _check_fetch_mapping(top, remote, TIMEOUT_S)
        _fetch(top, remote, base)
        base_ref = f"refs/remotes/{remote}/{base}"
    else:
        base_ref = f"refs/heads/{base}"
    tip = _tip(top, base_ref, TIMEOUT_S)
    if tip is None:
        raise Refused(f"the base {_e(base_ref)} is not known here after the fetch")
    first = _tip(top, f"refs/heads/{base}", TIMEOUT_S)
    landing = _read_landing(top, tip)
    commits = hyper_changes.landing_commits(L, top, base_ref)
    order = {identifier: found[0] for identifier, found in commits.items()}
    pending = hyper_changes._unapplied(data, landing.entries)
    try:
        done = hyper_changes.fold(L, ledger, landing.entries, landing.others, order, tip)
    except L.LedgerError as exc:
        raise Refused(f"the ledger was not changed: {exc}") from None
    after = done.after
    lines: list[str] = []
    # the producers folded now, each with the commit that brought it
    opened = _opened_producers(top)
    for producer in sorted({e.producer for e in pending}):
        mine = [e for e in pending if e.producer == producer]
        names = ", ".join(e.id.rpartition("/")[2] for e in mine)
        brought = sorted({commits[e.id][1][:10] for e in mine if e.id in commits})
        text = f"folded {producer}: {len(mine)} change file(s) ({names})"
        text += f" from {', '.join(brought)}" if brought else ""
        text += "" if producer in opened else " (not opened from this clone)"
        lines.append(text)
    lines += _check_module().override_lines(
        top, tip, hyper_changes.section_of(done.before).get("applied") or {}
    )
    # nodes whose files changed since the last landing, with no entry that names them
    old = hyper_changes.section_of(done.before).get("landed")
    old = old if isinstance(old, str) and OID.fullmatch(old) else first
    named = {node for entry in pending for node in _touched(entry)}
    if old and old != tip and _tip(top, old, TIMEOUT_S) is not None:
        prefix = f"{hyper_changes.CHANGES_DIR}/"
        by_node: dict[str, list[str]] = {}
        for path in L.changed_paths(f"{old}..{tip}", top):
            if not path.startswith(prefix):
                for node in L.map_paths(after, [path])[0]:
                    by_node.setdefault(node, []).append(path)
        for node, files in sorted(by_node.items()):
            if node not in named:
                shown = ", ".join(_e(p) for p in sorted(files))
                lines.append(f"changed without a ledger entry: {_text(node)} ({shown})")
    # applied change files that the base no longer holds
    applied = hyper_changes.section_of(after).get("applied")
    for identifier in sorted(i for i in (applied or {}) if i not in landing.present):
        nodes = _gone_nodes(top, commits, identifier)
        shown = f" (nodes: {', '.join(_e(n) for n in nodes)})" if nodes else ""
        lines.append(
            f"no longer on {_e(base_ref.removeprefix('refs/remotes/'))}: {identifier}{shown}; "
            "the ledger keeps its effect"
        )
    # each new open conflict, with its remedy
    standing = hyper_changes.open_items(done.before, "conflict")
    fresh = {
        i: item
        for i, item in hyper_changes.open_items(after, "conflict").items()
        if i not in standing
    }
    for identifier, item in sorted(fresh.items()):
        lines.append(hyper_changes.conflict_line(identifier, item))
        lines.append(
            f"  on a new branch from {_e(base)}: review-template, apply-review --settles "
            f"{identifier}, commit, then open"
        )
    unmoved = _unmoved(top, remote, base, tip)
    lines += unmoved
    lines += _lore_lines(top, tip, landing)
    lines += _landed_lines(top, remote, base, base_ref, tip)
    needs = bool(fresh or unmoved)
    lines.append("land: done, but see above" if needs else "land: done")
    return lines, needs


def _lore_module():
    """The module of the lore verbs, imported when one runs (it imports this one in turn)."""
    sys.modules.setdefault("hyper_pr", sys.modules[__name__])  # run as a script: one module
    import hyper_pr_lore

    return hyper_pr_lore


def _check_module():
    """The module of `check` (slice 11), imported when it runs (it imports this one in turn)."""
    sys.modules.setdefault("hyper_pr", sys.modules[__name__])  # run as a script: one module
    import hyper_pr_check

    return hyper_pr_check


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    _runtime.require_runtime()
    parser = argparse.ArgumentParser(
        prog="hyper_pr.py", description="Put a branch up for a pull request."
    )
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("open").add_argument("branch")
    giving_up = verbs.add_parser("abandon")
    giving_up.add_argument("branch")
    giving_up.add_argument("--drop-decisions", action="store_true")
    verbs.add_parser("status")
    verbs.add_parser("land")
    verbs.add_parser("lore").add_argument("--decide", action="store_true")
    checking = verbs.add_parser("check")
    checking.add_argument("branch", nargs="?")
    checking.add_argument("--refresh", action="store_true")
    checking.add_argument("--json", action="store_true")
    try:
        ns = parser.parse_args(argv)
    except SystemExit as exc:  # argparse: --help (0) or a usage error (2)
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    top = L.repo_toplevel(Path.cwd())
    try:
        if top is None:
            raise Refused("this is not inside a git work tree")
        if ns.verb == "status":
            return _status(top)
        if ns.verb == "land":
            return _land(top)
        if ns.verb == "check":
            return _check_module().run(top, ns.branch, do_refresh=ns.refresh, want_json=ns.json)
        if ns.verb == "lore":
            return _lore_module().lore(top, decide=ns.decide)
        if ns.verb == "abandon" and (
            ns.drop_decisions or hyper_changes.LORE_BRANCH_RE.fullmatch(ns.branch)
        ):
            return _lore_module().abandon(top, ns.branch, drop_decisions=ns.drop_decisions)
        return (_open if ns.verb == "open" else _abandon)(top, ns.branch)
    except (Refused, L.LedgerError) as exc:
        print(f"hyper_pr.py: refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except (NotKnown, MainMoved) as exc:
        print(f"hyper_pr.py: {exc}", file=sys.stderr)
        return EXIT_NEEDS


if __name__ == "__main__":
    sys.exit(main())
