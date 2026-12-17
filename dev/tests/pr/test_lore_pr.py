"""`hyper_pr.py lore`, `lore --decide` and `abandon <lore branch>` (v0617 slice 10: T1 to T13).

Every test runs the commands themselves, in a temporary project under `tmp_path` whose only remote
is a local bare repository that refuses its main (see conftest.py). The project tracks the lore
fixture on its main. A landing is made by `open` (or a plain push) and the host's merge; nothing
here pushes, folds or calls the fold by hand. The person's prompt is answered through a
pseudo-terminal with the seat variables removed in the child only. An assertion names a sentence
of the command's own, never a bare word that the tmp path or the pty echo can carry.
"""

from __future__ import annotations

import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml

from pr.test_land import land, open_and_merge
from pr.test_open import (
    FIXTURE,
    LEDGER,
    PERSON_SENTENCE,
    _clean_env,
    _take_terminal,
    heads,
    ledger,
    pr,
)

if TYPE_CHECKING:
    from conftest import World

REPO_ROOT = Path(__file__).resolve().parents[3]
KIT = REPO_ROOT / ".agents" / "scripts"
GRAPH = "lore_hypergraph.yml"
APPLIED = ".agents/ledger/lore-applied.txt"
TRAILER = "HACF-Slice: OPR.1.1.1"
PROVISIONAL = "provisional until this pull request is merged"
COMPARE = "compare this with what you decided"
NO_SEAT = "by typing the branch name you confirm that no seat is working in this clone"
DECIDE_NEXT = "decide with /hyper-lore-approve, then run: hyper_pr.py lore"
NOTHING = "lore: nothing to do"
BRANCH = re.compile(r"hacf/pr/lore-[0-9a-f]{8}")
HOWS = ("merge", "squash", "rebase")
ODD = pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd-git-settings"])


# ---- the project -----------------------------------------------------------------------------


def hyper_lore(
    world: World, *args: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """The lore script, run by a person in the project (or `cwd`)."""
    return subprocess.run(
        [sys.executable, str(KIT / "hyper_lore.py"), *args],
        cwd=cwd or world.top,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def lore_project(world: World, *, remote: bool = True) -> World:
    """A change-files project whose main tracks the lore fixture, with a ledger git ignores."""
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    for name in ("lore", "src"):
        shutil.copytree(FIXTURE / name, host / name, dirs_exist_ok=True)
    shutil.copyfile(FIXTURE / "graph.yml", host / GRAPH)
    done = hyper_lore(world, "index", cwd=host)
    assert done.returncode == 0, done.stdout + done.stderr
    world._git(host, "add", "-A")
    world._git(host, "commit", "-q", "-m", "the lore fixture")
    world._host_push_main()
    world.git("fetch", "-q", "origin")
    world.git("checkout", "-q", "-B", "main", "origin/main")
    (world.top / "spec" / "compiled").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE / "ledger.yml", world.top / LEDGER)
    exclude = world.top / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text(f"{LEDGER}\n.agents/state/\n.agents/scripts/\n.agents/config/\n")
    world.git("config", "--local", "user.name", "Lore Tester")
    world.git("config", "--local", "user.email", "lore@example.invalid")
    if not remote:
        world.git("remote", "remove", "origin")
    done = ledger(world, "change-files", "on")
    assert done.returncode == 0, done.stdout + done.stderr
    return world


def lore_branch(
    world: World,
    name: str,
    *,
    title: str = "Keep one writer",
    file: str = "src/x.py",
    stale: str | None = None,
    code: bool = True,
) -> str:
    """`name` from main: a code file, a lore proposal (or a stale mark) and their change files."""
    world.git("checkout", "-q", "-b", name, "main")
    paths = [".agents/ledger/changes"]
    if code:
        (world.top / file).parent.mkdir(parents=True, exist_ok=True)
        (world.top / file).write_text(f"# {title}\n", encoding="utf-8")
        paths.append(file)
    if stale:
        done = hyper_lore(world, "stale", "--files", stale, "--reason", "moved")
    else:
        body = world.tmp / f"body-{len(list(world.tmp.glob('body-*')))}.md"
        body.write_text(f"# {title}\n\nA rule.\n", encoding="utf-8")
        args = ["--type", "decision", "--title", title, "--body-file", str(body)]
        done = hyper_lore(world, "propose", *args, "--anchors-files", file)
    assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", *paths)
    world.git("commit", "-q", "-m", f"work\n\n{TRAILER}\n")
    tip = world.git("rev-parse", "HEAD").strip()
    world.git("checkout", "-q", "main")
    return tip


def lands(world: World, name: str, how: str = "merge", **kw) -> str:
    """A feature branch with a lore proposal goes through `open`, the host's merge and `land`."""
    lore_branch(world, name, **kw)
    sha = open_and_merge(world, name, how)
    code, out = land(world)
    assert code in (0, 1), out
    return sha


def host_moves(world: World, rel: str = "src/other.py", text: str = "# other\n") -> str:
    """The host puts a commit on the remote's main and the project clone is not told."""
    world._git(world.host_top, "fetch", "-q", "origin")
    world._git(world.host_top, "checkout", "-q", "-B", "main", "origin/main")
    world.commit(rel, text, "host moves main", cwd=world.host_top)
    return world._host_push_main()


# ---- the commands ------------------------------------------------------------------------------


def checkout_state(world: World) -> tuple[str, str]:
    """The branch the seats' checkout stands on, and its `git status`."""
    branch = world.git("symbolic-ref", "-q", "--short", "HEAD").strip()
    return branch, world.git("status", "--porcelain", "-z", "--untracked-files=all")


def lore(world: World, *args: str, same: bool = True, **kw) -> tuple[int, str]:
    """A person's `lore`; the seats' checkout has the same branch and status after it."""
    before = checkout_state(world)
    result = pr(world, "lore", *args, **kw)
    if same:
        assert checkout_state(world) == before, "lore changed the seats' checkout"
    return result


def decide(world: World, name: str, **kw) -> tuple[int, str]:
    """A person's `lore --decide`, typing the lore branch name."""
    return pr(world, "lore", "--decide", answer=name, **kw)


def lore_names(world: World) -> list[str]:
    """The local lore branches."""
    out = world.git("for-each-ref", "--format=%(refname:short)", "refs/heads/hacf/pr/")
    return [ln for ln in out.split() if BRANCH.fullmatch(ln)]


def the_branch(world: World) -> str:
    """The one local lore branch."""
    (name,) = lore_names(world)
    return name


def named_after(sha: str) -> str:
    """The name of a lore branch started at `sha`."""
    return f"hacf/pr/lore-{sha[:8]}"


def graph_at(world: World, ref: str) -> dict[str, dict]:
    """The records of the lore graph at a ref, by id."""
    text = world.git("show", f"{ref}:{GRAPH}")
    return {node["id"]: node for node in yaml.safe_load(text)["nodes"]}


def ids_at(world: World, ref: str) -> dict[str, str]:
    """{title: id} of the records at a ref."""
    return {node["title"]: i for i, node in graph_at(world, ref).items()}


def remote_tip(world: World, name: str) -> str | None:
    """Where the remote's copy of a branch is."""
    return world.remote_refs().get(f"refs/heads/{name}")


def local_tip(world: World, name: str) -> str | None:
    """Where the local branch is."""
    done = subprocess.run(
        ["git", "rev-parse", "--verify", "-q", f"refs/heads/{name}"],
        cwd=world.top,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.strip() or None


def main_tip(world: World) -> str:
    """Where the remote's main is."""
    return world.remote_refs()["refs/heads/main"]


def approve(world: World, record: str) -> None:
    """The person approves one record in the clone, the way `/hyper-lore-approve` does."""
    done = hyper_lore(world, "approval-request", record)
    assert done.returncode == 0, done.stdout + done.stderr
    nonce = re.search(r"nonce: ([0-9a-f]{32})", done.stdout).group(1)
    state = world.top / ".agents" / "state" / "lore" / "tickets"
    state.mkdir(parents=True, exist_ok=True)
    now = time.time()
    stamp = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))  # noqa: E731
    (state / f"approve-{record}-{nonce[:6]}.json").write_text(
        '{"schema": "hacf.lore-ticket/v1", "verb": "approve", "id": "%s", "nonce": "%s", '
        '"created_at": "%s", "expires_at": "%s"}' % (record, nonce, stamp(now), stamp(now + 100)),
        encoding="utf-8",
    )
    warrant = world.tmp / "warrant.md"
    warrant.write_text("The person said: this rule holds.\n", encoding="utf-8")
    done = hyper_lore(world, "approve", record, "--nonce", nonce, "--warrant-file", str(warrant))
    assert done.returncode == 0, done.stdout + done.stderr


def approve_at_terminal(world: World, record: str) -> str:
    """The person approves one record at a terminal: no ticket, they type the id (`tty-confirm`)."""
    done = hyper_lore(world, "approval-request", record)
    assert done.returncode == 0, done.stdout + done.stderr
    nonce = re.search(r"nonce: ([0-9a-f]{32})", done.stdout).group(1)
    warrant = world.tmp / "warrant.md"
    warrant.write_text("The person said: this rule holds.\n", encoding="utf-8")
    command = [
        sys.executable,
        str(KIT / "hyper_lore.py"),
        "approve",
        record,
        "--nonce",
        nonce,
        "--warrant-file",
        str(warrant),
    ]
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        command,
        cwd=world.top,
        env=_clean_env(),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
        preexec_fn=_take_terminal,
    )
    os.close(slave)
    seen = b""
    typed = False
    limit = time.monotonic() + 60
    try:
        while time.monotonic() < limit:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            seen += chunk
            if not typed and b"to confirm: " in seen:
                os.write(master, (record + "\n").encode())
                typed = True
        code = proc.wait(timeout=max(1.0, limit - time.monotonic()))
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        os.close(master)
    text = seen.decode(errors="replace")
    assert typed and code == 0, text
    return text


def validates(world: World, ref: str = "main") -> None:
    """`validate` passes on a checkout of `ref`, and no record or change id appears twice."""
    shown = graph_at(world, ref)
    assert len(shown) == len({n["id"] for n in shown.values()})
    if world.git("rev-parse", "--abbrev-ref", "HEAD").strip() == ref:
        done = hyper_lore(world, "validate")
        assert done.returncode == 0, done.stdout + done.stderr
    text = world.git("show", f"{ref}:{APPLIED}") if applied_exists(world, ref) else ""
    changes = [ln.split(" ")[0] for ln in text.splitlines() if ln]
    results = [ln.split(" ", 2)[2] for ln in text.splitlines() if ln]
    assert len(changes) == len(set(changes))
    records = [r for r in results if re.fullmatch(r"(ADR|STORY|CANON)-\d+", r)]
    assert len(records) == len(set(records))


def applied_exists(world: World, ref: str) -> bool:
    """Whether `ref` has a lore-applied.txt."""
    done = subprocess.run(
        ["git", "cat-file", "-e", f"{ref}:{APPLIED}"], cwd=world.top, capture_output=True
    )
    return done.returncode == 0


def settle(world: World, how: str = "merge") -> str:
    """The person merges the lore pull request on the host."""
    return world.host(the_branch(world), how)


def finish(world: World) -> None:
    """After the lore pull request is merged: `land`, then `lore` has nothing to do."""
    code, out = land(world)
    assert code == 0 and "land: done" in out, out
    code, out = lore(world)
    assert code == 0 and NOTHING in out, out
    assert lore_names(world) == []
    validates(world)


# ---- T1: the nine pairs ------------------------------------------------------------------------


@pytest.mark.parametrize("lore_how", HOWS)
@pytest.mark.parametrize("code_how", HOWS)
def test_t1_every_pair_of_merge_methods_ends_with_nothing_to_do(
    world: World, code_how: str, lore_how: str
) -> None:
    """T1: code and lore pull requests, each merged three ways; nothing is left, no id doubles."""
    lore_project(world)
    lands(world, "feature/x", code_how, title="Rule X")
    code, out = lore(world)
    assert code == 0, out
    assert PROVISIONAL in out and "Rule X" in out, out
    name = the_branch(world)
    assert f"Open a pull request from {name} into main on your host" in out
    assert remote_tip(world, name) == local_tip(world, name)
    settle(world, lore_how)
    finish(world)
    assert "Rule X" in ids_at(world, "origin/main")
    validates(world, "origin/main")


# ---- T2: lore always compares with the remote (G2) ---------------------------------------------


@ODD
def test_t2_lore_pushes_after_a_failed_push(world: World, odd: bool) -> None:
    """T2: a push that failed leaves the branch ready here; the next `lore` pushes it."""
    lore_project(world)
    if odd:
        world.odd_git_settings()
    lands(world, "feature/x", title="Rule X")
    code, out = lore(world, env={"PR_REFUSE": "1"})
    assert code == 1, out
    name = the_branch(world)
    assert remote_tip(world, name) is None
    code, out = lore(world)
    assert code == 0 and "pushed:" in out, out
    assert remote_tip(world, name) == local_tip(world, name)
    settle(world, "squash")
    finish(world)
    assert "Rule X" in ids_at(world, "origin/main")


@ODD
def test_t2_lore_pushes_a_decision_that_was_not_committed(world: World, odd: bool) -> None:
    """T2: a decision made on the lore branch, never committed: `lore` commits and pushes it."""
    lore_project(world)
    if odd:
        world.odd_git_settings()
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    code, out = decide(world, name)
    assert code == 0 and DECIDE_NEXT in out, out
    assert checkout_state(world)[0] == name
    record = ids_at(world, name)["Rule X"]
    approve(world, record)
    assert world.git("status", "--porcelain", "-z") != ""
    code, out = lore(world, same=False)
    assert code == 0, out
    assert checkout_state(world) == ("main", "")
    assert remote_tip(world, name) == local_tip(world, name)
    assert graph_at(world, name)[record]["status"] == "CANON"
    settle(world, "squash")
    finish(world)
    assert graph_at(world, "origin/main")[record]["status"] == "CANON"
    assert (world.top / "lore" / "canon" / f"{record}.md").is_file()


def test_t2_lore_pushes_a_decision_committed_by_hand(world: World) -> None:
    """T2: the person committed the decision themselves; `lore` pushes it all the same."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    record = ids_at(world, name)["Rule X"]
    approve(world, record)
    world.git("add", "--", "lore", GRAPH)
    world.git("commit", "-q", "-m", "my decision")
    code, out = lore(world, same=False)
    assert code == 0, out
    assert remote_tip(world, name) == local_tip(world, name)
    settle(world, "rebase")
    finish(world)
    assert graph_at(world, "origin/main")[record]["status"] == "CANON"


# ---- T3: slice 09's four sequences, with whole pull requests ----------------------------------


def test_t3_a_mark_that_landed_first_reaches_a_record_it_never_saw(world: World) -> None:
    """T3: Y's mark lands before X's proposal: X's record is stale in the lore pull request."""
    lore_project(world)
    lore_branch(world, "feature/y", stale="src/x.py", code=False)
    lore_branch(world, "feature/x", title="Rule X")
    for name in ("feature/y", "feature/x"):
        open_and_merge(world, name, "merge")
    assert land(world)[0] in (0, 1)
    code, out = lore(world)
    assert code == 0, out
    record = ids_at(world, the_branch(world))["Rule X"]
    assert graph_at(world, the_branch(world))[record]["stale"] is True
    settle(world, "merge")
    finish(world)
    assert graph_at(world, "origin/main")[record]["stale"] is True


def test_t3_a_mark_that_landed_last_reaches_an_older_record(world: World) -> None:
    """T3: X's record is on main; Y's mark lands after it and `lore` marks the record stale."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    settle(world, "merge")
    finish(world)
    record = ids_at(world, "origin/main")["Rule X"]
    assert graph_at(world, "origin/main")[record]["stale"] is False
    lands(world, "feature/y", stale="src/x.py", code=False)
    code, out = lore(world)
    assert code == 0 and "made stale" in out, out
    settle(world, "squash")
    finish(world)
    assert graph_at(world, "origin/main")[record]["stale"] is True


# ---- T4: ids after abandon (G7) ----------------------------------------------------------------


def test_t4_ids_after_abandon(world: World) -> None:
    """T4: X lands, `lore`, A lands, `abandon`, `lore`: X keeps its id."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    first = ids_at(world, name)["Rule X"]
    lands(world, "feature/a", title="Rule A", file="src/a.py")
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 0 and "abandoned:" in out, out
    assert lore_names(world) == [] and remote_tip(world, name) is None
    code, out = lore(world)
    assert code == 0, out
    again = ids_at(world, the_branch(world))
    assert again["Rule X"] == first and again["Rule A"] != first, again
    settle(world, "merge")
    finish(world)


# ---- T5: --decide, one real approval, and what it refuses (G4, G9) ----------------------------


def test_t5_decide_lists_the_decision_and_the_record_is_canon_after_a_squash(
    world: World,
) -> None:
    """T5: `--decide`, an approval, the second `lore`: listed, back on main, CANON on main."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    code, first = decide(world, name)
    assert code == 0 and DECIDE_NEXT in first, first
    assert checkout_state(world)[0] == name
    assert NO_SEAT in first, first
    record = ids_at(world, name)["Rule X"]
    asked = approve_at_terminal(world, record)
    assert f"Type the node id ({record}) to confirm: " in asked, asked
    code, second = lore(world, same=False)
    assert code == 0, second
    assert re.search(rf"{record} 'Rule X': approve by .+ \(tty-confirm\)", second), second
    assert graph_at(world, name)[record]["approval"]["method"] == "tty-confirm"
    assert second.rstrip().count(COMPARE) >= 1 and COMPARE in second
    assert PROVISIONAL in second
    assert checkout_state(world) == ("main", "")
    settle(world, "squash")
    finish(world)
    assert graph_at(world, "origin/main")[record]["status"] == "CANON"


def test_t5_a_dirty_tree_refuses_decide_and_changes_nothing(world: World) -> None:
    """T5: an untracked file (any other change too) refuses `--decide` and names the file."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    (world.top / "notes.txt").write_text("mine\n")
    before = (checkout_state(world), heads(world), world.remote_refs())
    code, out = decide(world, named_after(sha))
    assert code == 5 and "lore --decide needs a clean tree" in out and "notes.txt" in out, out
    assert (checkout_state(world), heads(world), world.remote_refs()) == before


def test_t5_a_feature_file_edited_on_the_lore_branch_is_refused(world: World) -> None:
    """T5: a change that is not lore, uncommitted or committed, stops `lore` and is named."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    (world.top / "src" / "alpha.py").write_text("# edited\n")
    code, out = lore(world, same=False)
    assert code == 5 and "holds changes that are not lore decisions" in out, out
    assert "src/alpha.py" in out and checkout_state(world)[0] == name
    world.git("add", "--", "src/alpha.py")
    world.git("commit", "-q", "-m", "a code edit on the lore branch")
    code, out = lore(world, same=False)
    assert code == 5 and "the branch changes paths that are not lore: src/alpha.py" in out, out
    assert remote_tip(world, name) is None


def test_t5_a_hand_edit_that_clears_stale_is_refused(world: World) -> None:
    """T5: `stale` cleared by hand, with no history entry that says who and how, is stopped."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    lands(world, "feature/y", stale="src/x.py", code=False)
    assert lore(world)[0] == 0
    record = ids_at(world, the_branch(world))["Rule X"]
    assert graph_at(world, the_branch(world))[record]["stale"] is True
    settle(world, "merge")
    finish(world)
    sha = main_tip(world)
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    path = world.top / GRAPH
    text = path.read_text(encoding="utf-8")
    block = text.index(f"- id: {record}")
    cleared = text[block:].replace("stale: true", "stale: false", 1)
    cleared = cleared.replace("stale_reason: moved", "stale_reason: null", 1)
    path.write_text(text[:block] + cleared, encoding="utf-8")
    code, out = lore(world, same=False)
    assert code == 5, out
    assert f"{record}: its status, approval or stale mark differs from the base" in out, out
    assert "no history entry says who changed it and how" in out
    assert remote_tip(world, name) is None


def test_t5_a_status_edited_by_hand_is_refused(world: World) -> None:
    """T5: a status changed by hand, with no history entry, is stopped before any push."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    record = ids_at(world, name)["Rule X"]
    path = world.top / GRAPH
    text = path.read_text(encoding="utf-8")
    block = text.index(f"- id: {record}")
    edited = text[block:].replace("status: PROPOSED", "status: CANON", 1)
    path.write_text(text[:block] + edited, encoding="utf-8")
    code, out = lore(world, same=False)
    assert code == 5 and "was not pushed" in out, out
    assert remote_tip(world, name) is None


# ---- T6: a code branch named lore-... is not the lore branch (G10) -----------------------------


def test_t6_a_code_branch_named_lore_is_not_the_lore_branch(world: World) -> None:
    """T6: `hacf/pr/lore-search-fix`, made by plain git, is never used, moved or deleted."""
    lore_project(world)
    world.git("checkout", "-q", "-b", "hacf/pr/lore-search-fix", "main")
    tip = world.commit("src/search.py", "# search\n", "a code fix")
    world.git("checkout", "-q", "main")
    code, out = lore(world)
    assert code == 0 and NOTHING in out, out
    assert lore_names(world) == [] and local_tip(world, "hacf/pr/lore-search-fix") == tip
    lands(world, "feature/x", title="Rule X")
    code, out = lore(world)
    assert code == 0, out
    assert BRANCH.fullmatch(the_branch(world))
    assert local_tip(world, "hacf/pr/lore-search-fix") == tip
    code, out = pr(world, "abandon", "hacf/pr/lore-search-fix", answer="hacf/pr/lore-search-fix")
    assert code == 5 and "is not a pull-request branch this command handles" in out, out
    assert local_tip(world, "hacf/pr/lore-search-fix") == tip


# ---- T7: a started lore branch is kept when main moves (G11) -----------------------------------


@ODD
def test_t7_a_started_lore_branch_is_kept_when_main_moves(world: World, odd: bool) -> None:
    """T7: `--decide`, main moves, a decision, `lore`: the same branch carries both."""
    lore_project(world)
    if odd:
        world.odd_git_settings()
    name = named_after(main_tip(world))
    code, out = decide(world, name)
    assert code == 0 and DECIDE_NEXT in out, out
    assert local_tip(world, name) == main_tip(world)
    moved = host_moves(world)
    approve(world, "CANON-0003")
    code, out = lore(world, same=False)
    assert code == 0 and "approve by" in out and COMPARE in out, out
    assert lore_names(world) == [name]
    assert remote_tip(world, name) == local_tip(world, name)
    merged = subprocess.run(
        ["git", "merge-base", "--is-ancestor", moved, name], cwd=world.top, check=False
    )
    assert merged.returncode == 0
    settle(world, "squash")
    finish(world)
    assert graph_at(world, "origin/main")["CANON-0003"]["status"] == "CANON"


@pytest.mark.parametrize("ff", ["default", "false"])
def test_t7_with_no_decision_the_branch_moves_up_and_is_not_pushed(world: World, ff: str) -> None:
    """T7: an empty lore branch follows main without a commit, and nothing is pushed."""
    lore_project(world)
    world.odd_git_settings()
    if ff == "false":
        world.git("config", "--local", "merge.ff", "false")
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    moved = host_moves(world)
    code, out = lore(world, same=False)
    assert code == 0 and NOTHING in out, out
    assert local_tip(world, name) == moved
    assert remote_tip(world, name) is None
    code, out = lore(world)
    assert code == 0 and NOTHING in out and remote_tip(world, name) is None, out


# ---- T8: the code was reverted (G12) -----------------------------------------------------------


def test_t8_lore_stops_when_the_code_was_reverted(world: World) -> None:
    """T8: the host reverts the code pull request; `lore` stops, and the printed remedy works."""
    lore_project(world)
    merged = lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    world._git(host, "revert", "--no-edit", "-m", "1", merged)
    world._host_push_main()
    code, out = lore(world)
    assert code == 5 and "its code was reverted" in out and name in out, out
    assert f"abandon {name}, then run lore, and decide again" in out
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 0, out
    code, out = lore(world)
    assert code == 0 and NOTHING in out, out
    assert "Rule X" not in ids_at(world, "origin/main")
    assert lore_names(world) == [] and remote_tip(world, name) is None


# ---- T9: abandon keeps a decision unless told otherwise (G6) -----------------------------------


def test_t9_abandon_with_a_decision_refuses_and_the_flag_keeps_the_tip(world: World) -> None:
    """T9: a decision on the branch: refused and listed; with the flag, kept under the kept refs."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    approve(world, "CANON-0003")
    assert lore(world, same=False)[0] == 0
    tip = local_tip(world, name)
    before = (heads(world), world.remote_refs())
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 5 and "holds decisions that the base lacks" in out, out
    assert "CANON-0003" in out and "approve by" in out
    assert (heads(world), world.remote_refs()) == before
    code, out = pr(world, "abandon", name, "--drop-decisions", answer=name)
    assert code == 0 and "kept " in out, out
    kept = world.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/hacf/kept/")
    assert f"{tip} refs/hacf/kept/lore-{name[-8:]}-{tip[:8]}" in kept
    assert local_tip(world, name) is None and remote_tip(world, name) is None


def test_t9_a_decision_added_after_the_pull_request_was_squashed_stops_with_the_branch_kept(
    world: World,
) -> None:
    """T9: squashed, then a decision added: `lore` stops (5), the branch stays, remedy works."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert lore(world)[0] == 0 and the_branch(world) == name
    assert decide(world, name)[0] == 0
    record = ids_at(world, name)["Rule X"]
    world.host(name, "squash")
    approve(world, record)
    code, out = lore(world, same=False)
    assert code == 5, out
    assert f"abandon {name} --drop-decisions, then run lore --decide, and decide again" in out
    tip = local_tip(world, name)
    assert tip != remote_tip(world, name) and checkout_state(world) == ("main", "")
    code, out = pr(world, "abandon", name, "--drop-decisions", answer=name)
    assert code == 0 and "kept " in out, out
    assert tip in world.git("for-each-ref", "--format=%(objectname)", "refs/hacf/kept/")
    assert land(world)[0] in (0, 1)
    code, out = decide(world, named_after(main_tip(world)))
    assert code == 0, out
    approve(world, record)
    code, out = lore(world, same=False)
    assert code == 0 and "approve by" in out, out
    settle(world, "squash")
    finish(world)
    assert graph_at(world, "origin/main")[record]["status"] == "CANON"


# ---- T10: more landings, kills, hand edits, other clones ---------------------------------------


def test_t10_a_second_landing_joins_the_open_branch_and_the_first_ids_stay(world: World) -> None:
    """T10: while the lore pull request is open, a second code pull request lands."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    first = ids_at(world, name)["Rule X"]
    lands(world, "feature/a", title="Rule A", file="src/a.py")
    code, out = lore(world)
    assert code == 0, out
    assert lore_names(world) == [name]
    shown = ids_at(world, name)
    assert shown["Rule X"] == first and shown["Rule A"] != first
    assert remote_tip(world, name) == local_tip(world, name)
    settle(world, "rebase")
    finish(world)


STALL = """#!/bin/sh
# Stalls (once) on the git verb in STALL_VERB, after writing STALL_FLAG; else runs git.
verb=""
skip=0
for a in "$@"; do
    if [ "$skip" = 1 ]; then skip=0; continue; fi
    case "$a" in
        -c|-C) skip=1 ;;
        -*) ;;
        *) verb="$a"; break ;;
    esac
done
if [ -n "$STALL_FLAG" ] && [ "$verb" = "$STALL_VERB" ] && [ ! -e "$STALL_FLAG" ]; then
    : > "$STALL_FLAG"
    sleep 120
fi
exec "$REAL_GIT" "$@"
"""


def killed_lore(world: World, verb: str) -> None:
    """Run `lore` at a pseudo-terminal, kill it while git is stalled on `verb`, and wait."""
    shim = world.tmp / "stall"
    shim.mkdir(exist_ok=True)
    wrapper = shim / "git"
    wrapper.write_text(STALL, encoding="utf-8")
    wrapper.chmod(0o755)
    flag = world.tmp / "stalled.flag"
    flag.unlink(missing_ok=True)
    env = {
        **_clean_env(),
        "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
        "REAL_GIT": shutil.which("git") or "git",
        "STALL_VERB": verb,
        "STALL_FLAG": str(flag),
    }
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        [sys.executable, str(world.top / ".agents/scripts/hyper_pr.py"), "lore"],
        cwd=world.top,
        env=env,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
        preexec_fn=_take_terminal,
    )
    os.close(slave)
    try:
        limit = time.monotonic() + 60
        while time.monotonic() < limit and not flag.exists() and proc.poll() is None:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    os.read(master, 4096)
                except OSError:
                    break
        assert flag.exists(), f"git {verb} was never reached"
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        os.close(master)


@pytest.mark.parametrize("verb", ["worktree", "commit", "update-ref", "push"])
def test_t10_a_killed_lore_leaves_nothing_and_the_next_one_finishes(
    world: World, verb: str
) -> None:
    """T10: a kill in step 4 to 8 loses nothing, and the next `lore` ends as an unkilled one."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    killed_lore(world, verb)
    assert remote_tip(world, f"hacf/pr/lore-{main_tip(world)[:8]}") is None
    code, out = lore(world)
    assert code == 0 and PROVISIONAL in out, out
    name = the_branch(world)
    assert remote_tip(world, name) == local_tip(world, name)
    assert not (world.top / ".agents/state/pr/lore-tree").exists()
    assert world.git("worktree", "list", "--porcelain").count("worktree ") == 1
    assert list(ids_at(world, name)).count("Rule X") == 1
    settle(world, "merge")
    finish(world)
    validates(world, "origin/main")


def test_t10_a_kill_while_main_is_merged_in_leaves_the_branch_as_it_was(world: World) -> None:
    """T10: the lore pull request needs a newer main: killed in that merge, then finished."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    pushed = remote_tip(world, name)
    host_moves(world)
    killed_lore(world, "merge")
    assert local_tip(world, name) == pushed and remote_tip(world, name) == pushed
    code, out = lore(world)
    assert code == 0, out
    assert remote_tip(world, name) == local_tip(world, name) != pushed
    settle(world, "merge")
    finish(world)


def test_t10_lore_edited_by_hand_on_main_is_carried_when_git_can_merge_it(world: World) -> None:
    """T10: a hand edit of another lore file on main does not stop `lore`."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    host_moves(world, "lore/proposed/CANON-0003.md", "# CANON-0003\n\nEdited by hand.\n")
    code, out = lore(world)
    assert code == 0, out
    assert remote_tip(world, name) == local_tip(world, name)
    settle(world, "squash")
    finish(world)


def test_t10_lore_edited_by_hand_on_main_that_conflicts_stops_and_the_remedy_works(
    world: World,
) -> None:
    """T10: a conflict stops `lore` (exit 5); the branch and clone stay; the remedy works."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    tip = local_tip(world, name)
    host_moves(world, APPLIED, "lines/000001-x.json 0 stale\n")
    code, out = lore(world)
    assert code == 5 and f"abandon {name}, then run lore, and decide again" in out, out
    assert local_tip(world, name) == tip and remote_tip(world, name) == tip
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == ""
    assert not (world.top / ".agents/state/pr/lore-tree").exists()
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 0, out


def test_t10_a_remote_lore_branch_that_this_clone_lacks_is_fetched_and_used(world: World) -> None:
    """T10: another clone pushed the lore branch: this one fetches it and makes no second one."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    tip = local_tip(world, name)
    world.git("branch", "-q", "-D", name)
    code, out = lore(world)
    assert code == 0, out
    assert lore_names(world) == [name] and local_tip(world, name) == tip


def test_t10_a_branch_that_the_hosts_button_updated_is_merged_in(world: World) -> None:
    """T10: the host's "Update branch" put main into the remote branch; `lore` takes it."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    host_moves(world)
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "button", f"origin/{name}")
    world._git(host, "merge", "-q", "--no-edit", "origin/main")
    updated = world._git(host, "rev-parse", "HEAD").strip()
    world._git(host, "push", "-q", "origin", f"button:{name}")
    code, out = lore(world)
    assert code == 0, out
    assert local_tip(world, name) == updated == remote_tip(world, name)
    settle(world, "merge")
    finish(world)


def test_t10_without_a_remote_lore_makes_the_branch_and_names_the_merge(world: World) -> None:
    """T10: no remote: no push; the person merges the branch into main themselves."""
    lore_project(world, remote=False)
    lore_branch(world, "feature/x", title="Rule X")
    world.git("merge", "-q", "--no-ff", "-m", "merge x", "feature/x")
    code, out = pr(world, "land")
    assert code == 0, out
    code, out = lore(world)
    assert code == 0 and PROVISIONAL in out, out
    name = the_branch(world)
    assert f"merge {name} into main yourself" in out and "pushed" not in out
    world.git("merge", "-q", "--no-ff", "-m", "merge lore", name)
    assert pr(world, "land")[0] == 0
    code, out = lore(world)
    assert code == 0 and NOTHING in out, out
    assert lore_names(world) == []
    validates(world)
    code, out = lore(world, "--decide")
    assert code == 5 and "lore --decide needs a remote" in out, out


def test_t10_more_than_one_lore_branch_stops_every_command_and_names_them(world: World) -> None:
    """T10: two live lore branches: `lore` stops (exit 5) and names both; nothing changes."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.git("checkout", "-q", "-b", "hacf/pr/lore-deadbeef", "main")
    world.commit("lore/proposed/extra.md", "# extra\n", "another one")
    world.git("checkout", "-q", "main")
    before = (heads(world), world.remote_refs())
    code, out = lore(world)
    assert code == 5 and "there is more than one lore branch" in out, out
    assert name in out and "hacf/pr/lore-deadbeef" in out
    assert (heads(world), world.remote_refs()) == before


def test_t10_a_landed_branch_at_the_tip_of_main_is_named_for_the_host_to_delete(
    world: World,
) -> None:
    """The remote branch of a fast-forward merge is named with `delete it on the host`, kept."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.host(name, "rebase")
    assert main_tip(world) == remote_tip(world, name)
    before = world.remote_refs()
    assert land(world)[0] == 0
    code, out = lore(world)
    assert code == 0 and NOTHING in out, out
    assert f"delete {name} on the host" in out, out
    assert world.remote_refs() == before and local_tip(world, name) is None


def test_t10_the_data_guard_asks_the_host_to_make_the_first_branch(world: World) -> None:
    """The first push beside a published record: `lore` says so, exits 1, and pushes later."""
    from test_accepted_published import record
    from test_commit_check import HACF_YML, SOURCES, blob
    from test_sources_schema import doc

    lore_project(world)
    url = f"file://{world.bare}"
    world.git("remote", "set-url", "origin", url)
    anchor = world.host_commit("data/a.xyz", blob(1), "data")
    oid = world.git("rev-parse", f"{anchor}:data/a.xyz").strip()
    world.host_commit(HACF_YML, yaml.safe_dump({"data": {"paths": ["data/**"]}}), "config")
    entry = record([oid], anchor, [url])
    world.host_commit(SOURCES, yaml.safe_dump(doc(entry), sort_keys=False), "sources")
    world.host_push("hacf/pr/x", main_tip(world))
    lands(world, "feature/x", title="Rule X")
    code, out = lore(world)
    name = the_branch(world)
    assert code == 1, out
    assert f"create the branch {name} from main on the host first, then run this again" in out
    assert f"{name} is ready here, and running lore again pushes it" in out
    assert remote_tip(world, name) is None
    world.host_push(name, main_tip(world))
    code, out = lore(world)
    assert code == 0 and "pushed:" in out, out
    assert remote_tip(world, name) == local_tip(world, name)


# ---- T11 and the person verbs ------------------------------------------------------------------


@pytest.mark.parametrize(
    "args", [("lore",), ("lore", "--decide"), ("abandon", "hacf/pr/lore-deadbeef")]
)
@pytest.mark.parametrize(
    ("var", "value"),
    [("OPENRIG_SESSION_NAME", "seat@rig"), ("HACF_AUTONOMOUS", "1"), ("HACF_OUTBOX", "/x")],
)
def test_the_lore_verbs_refuse_in_a_seat(
    world: World, args: tuple[str, ...], var: str, value: str
) -> None:
    """A seat's variable refuses `lore`, `lore --decide` and `abandon`, and nothing changes."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    before = (checkout_state(world), heads(world), world.remote_refs())
    code, out = pr(world, *args, env={var: value}, answer="hacf/pr/lore-deadbeef")
    assert code == 5 and PERSON_SENTENCE in out, out
    assert (checkout_state(world), heads(world), world.remote_refs()) == before


def test_lore_without_a_terminal_is_refused(world: World) -> None:
    """No /dev/tty, no run."""
    lore_project(world)
    code, out = pr(world, "lore", tty=False)
    assert code == 5 and "no terminal (/dev/tty cannot be opened)" in out, out


def test_decide_refuses_a_wrong_answer_and_does_not_switch(world: World) -> None:
    """The person must type the branch name; another answer leaves the clone where it is."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    code, out = pr(world, "lore", "--decide", answer="not-the-branch")
    assert code == 5 and "the answer does not match the branch name" in out, out
    assert checkout_state(world) == ("main", "")


# ---- T12: other git settings -------------------------------------------------------------------


def test_t12_decide_is_refused_while_an_untracked_file_is_there_under_odd_settings(
    world: World,
) -> None:
    """T12: `status.showUntrackedFiles=no` does not hide a new file from `--decide`."""
    lore_project(world)
    world.odd_git_settings()
    sha = lands(world, "feature/x", title="Rule X")
    (world.top / "new-file.txt").write_text("x\n")
    code, out = decide(world, named_after(sha))
    assert code == 5 and "new-file.txt" in out, out


def test_t12_a_code_file_moved_into_lore_stops_lore(world: World) -> None:
    """T12: a file moved into `lore/` is named by its old path."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    world.git("mv", "src/alpha.py", "lore/alpha.py")
    world.git("commit", "-q", "-m", "a code file moved into lore")
    code, out = lore(world, same=False)
    assert code == 5 and "src/alpha.py" in out and "not lore" in out, out
    assert remote_tip(world, name) is None


# ---- T13: a fetch setting that maps onto a local ref -------------------------------------------


@pytest.mark.parametrize(
    "args", [("lore",), ("lore", "--decide"), ("abandon", "hacf/pr/lore-deadbeef")]
)
def test_t13_a_fetch_mapping_onto_a_local_ref_stops_every_command(
    world: World, args: tuple[str, ...]
) -> None:
    """T13: `remote.origin.fetch = +refs/heads/*:refs/heads/*` stops each, exit 5, naming it."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    world.git("config", "--local", "--add", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    before = (checkout_state(world), heads(world), world.remote_refs())
    code, out = pr(world, *args, answer="hacf/pr/lore-deadbeef")
    assert code == 5 and "remote.origin.fetch = +refs/heads/*:refs/heads/*" in out, out
    assert "maps onto a local ref" in out
    assert (checkout_state(world), heads(world), world.remote_refs()) == before


def test_every_fetch_names_its_refspec_into_remotes_and_empties_the_refmap(world: World) -> None:
    """Each `git fetch` of a lore run carries `--refmap=` and a refspec under refs/remotes/."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    shim = world.shim()
    name = the_branch(world)
    world.git("branch", "-q", "-D", name)
    code, out = lore(world)
    assert code == 0, out
    fetches = shim.calls("fetch")
    assert fetches, "lore never fetched"
    for call in fetches:
        assert "--refmap=" in call.split(), call
        assert re.search(r"\+refs/heads/\S+:refs/remotes/origin/\S+", call), call


def test_t13_the_mapping_is_checked_before_the_decisions_are_committed(world: World) -> None:
    """T13: with a bad mapping, `lore` does not commit or switch: the decision stays uncommitted."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    approve(world, ids_at(world, name)["Rule X"])
    world.git("config", "--local", "--add", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    before = (checkout_state(world), heads(world), world.remote_refs())
    code, out = lore(world, same=False)
    assert code == 5 and "maps onto a local ref" in out, out
    assert (checkout_state(world), heads(world), world.remote_refs()) == before
    assert checkout_state(world)[0] == name and checkout_state(world)[1] != ""


# ---- the audit's round 1: a decision is never lost, and every refusal has its test -------------


def snapshot(world: World) -> tuple:
    """What a refusal must leave: the checkout, every branch, the remote and the kept refs."""
    kept = world.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/hacf/kept/")
    return (checkout_state(world), heads(world), world.remote_refs(), kept)


def decided(world: World) -> str:
    """Approve CANON-0003 on the lore branch of a fresh project and push it; return the branch."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    approve(world, "CANON-0003")
    assert lore(world, same=False)[0] == 0
    assert remote_tip(world, name) == local_tip(world, name) is not None
    return name


def test_g6_abandon_that_cannot_write_the_kept_ref_deletes_nothing(world: World) -> None:
    """A stale lock on the kept ref: exit 5, its own sentence, both branches and the tip stay."""
    name = decided(world)
    tip = local_tip(world, name)
    kept = f"refs/hacf/kept/lore-{name[-8:]}-{tip[:8]}"
    lock = world.top / ".git" / f"{kept}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("")
    before = snapshot(world)
    code, out = pr(world, "abandon", name, "--drop-decisions", answer=name)
    assert code == 5 and f"could not be kept as {kept}" in out and "nothing was deleted" in out, out
    assert "abandoned:" not in out and f"kept {tip[:10]}" not in out, out
    assert snapshot(world) == before
    assert local_tip(world, name) == tip == remote_tip(world, name)
    lock.unlink()
    code, out = pr(world, "abandon", name, "--drop-decisions", answer=name)
    assert code == 0 and f"kept {tip[:10]} as {kept}" in out, out
    assert world.git("rev-parse", kept).strip() == tip


@pytest.mark.parametrize("victim", ["CANON-0002", "STORY-0001"])
def test_mr6_a_record_deleted_by_hand_is_refused_and_not_pushed(world: World, victim: str) -> None:
    """A base record the lore branch lacks (node and file gone, index rebuilt) stops `lore`."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    path = world.top / GRAPH
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    pointer = next(n for n in data["nodes"] if n["id"] == victim)["pointer"]["path"]
    data["nodes"] = [n for n in data["nodes"] if n["id"] != victim]
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    (world.top / pointer).unlink()
    assert hyper_lore(world, "index").returncode == 0
    before = (heads(world), world.remote_refs())
    code, out = lore(world, same=False)
    assert code == 5 and "was not pushed, and stays as it is" in out, out
    assert f"{victim}: the base has this record and the branch does not" in out, out
    assert "pushed:" not in out and "Title and body to paste" not in out, out
    assert remote_tip(world, name) is None and world.remote_refs() == before[1]
    assert victim in graph_at(world, "origin/main")


def test_mr5_decide_says_what_the_typed_name_confirms_before_it_asks(world: World) -> None:
    """The sentence comes before the prompt, and a wrong answer after it changes nothing."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    before = (checkout_state(world), world.remote_refs())
    code, out = pr(world, "lore", "--decide", answer="not-the-branch")
    assert code == 5 and NO_SEAT in out, out
    assert out.index(NO_SEAT) < out.index("type the branch name to lore --decide it: "), out
    assert (checkout_state(world), world.remote_refs()) == before


def test_decide_is_refused_while_a_merge_is_in_progress(world: World) -> None:
    """A merge half-done with a clean `git status`: `--decide` names it and changes nothing."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    world.git("checkout", "-q", "-b", "c1", "main")
    world.commit("src/alpha.py", "# one\n", "one")
    world.git("checkout", "-q", "-b", "c2", "main")
    world.commit("src/alpha.py", "# two\n", "two")
    subprocess.run(["git", "merge", "-q", "--no-edit", "c1"], cwd=world.top, capture_output=True)
    (world.top / "src" / "alpha.py").write_text("# two\n")
    world.git("add", "src/alpha.py")
    assert (world.top / ".git" / "MERGE_HEAD").exists()
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == ""
    before = snapshot(world)
    code, out = decide(world, named_after(main_tip(world)))
    assert code == 5 and "a MERGE_HEAD is in progress in this clone" in out, out
    assert "finish or abort it first" in out and "needs a clean tree" not in out, out
    assert snapshot(world) == before and (world.top / ".git" / "MERGE_HEAD").exists()


def test_lore_commits_no_decision_while_a_merge_is_in_progress(world: World) -> None:
    """On the lore branch with a half-done merge: named, nothing committed, nothing pushed."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    approve(world, "CANON-0003")
    (world.top / ".git" / "MERGE_HEAD").write_text(world.git("rev-parse", "main").strip() + "\n")
    before = snapshot(world)
    code, out = lore(world, same=False)
    assert code == 5 and "a MERGE_HEAD is in progress in this clone" in out, out
    assert "finish or abort it first" in out and "committed the decisions" not in out, out
    assert snapshot(world) == before and remote_tip(world, name) is None


def test_abandon_refuses_a_branch_that_is_checked_out_and_says_what_is_uncommitted(
    world: World,
) -> None:
    """The clone stands on the branch with a decision not yet committed: refused, kept refs none."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    approve(world, "CANON-0003")
    before = snapshot(world)
    code, out = pr(world, "abandon", name, "--drop-decisions", answer=name)
    assert code == 5 and f"{name} is checked out in " in out, out
    assert "run hyper_pr.py lore to commit the decisions" in out, out
    assert "uncommitted: " in out and "kept " not in out, out
    assert snapshot(world) == before


def test_abandon_counts_the_decisions_that_only_the_remote_holds(world: World) -> None:
    """The local branch is gone, the remote's copy holds the decision: refused, nothing deleted."""
    name = decided(world)
    world.git("switch", "-q", "main")
    world.git("branch", "-q", "-D", name)
    before = snapshot(world)
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 5 and f"{name} holds decisions that the base lacks" in out, out
    assert "CANON-0003" in out and "approve by" in out, out
    assert snapshot(world) == before and remote_tip(world, name) is not None


def test_a_history_that_was_rewritten_on_the_branch_is_refused(world: World) -> None:
    """A base record whose history lost an entry on the lore branch: refused with its sentence."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    path = world.top / GRAPH
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    node = next(n for n in data["nodes"] if n["id"] == "CANON-0003")
    node["history"] = node["history"][:-1] + [{**node["history"][-1], "by": "someone else"}]
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert hyper_lore(world, "index").returncode == 0
    code, out = lore(world, same=False)
    assert code == 5 and "was not pushed, and stays as it is" in out, out
    assert "CANON-0003: its history was rewritten" in out, out
    assert remote_tip(world, name) is None


def test_a_lore_branch_that_fails_validate_is_not_pushed(world: World) -> None:
    """A canon file removed by hand with its record left in the graph: `validate` stops `lore`."""
    lore_project(world)
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    (world.top / "lore" / "canon" / "CANON-0002.md").unlink()
    code, out = lore(world, same=False)
    assert code == 5 and "was not pushed, and stays as it is" in out, out
    assert "canon_file_missing" in out, out
    assert remote_tip(world, name) is None


def test_decide_is_refused_while_a_branch_state_record_sits_in_the_lore_file(
    world: World,
) -> None:
    """A branch's record in lore.json (`open` no longer makes one, v0618) stops `--decide`."""
    lore_project(world)
    state = world.top / ".agents" / "state" / "pr" / "lore.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text('{"source": "feature/lore", "pushed": null}\n', encoding="utf-8")
    kept = state.read_bytes()
    lands(world, "feature/x", title="Rule X", file="src/q.py")
    before = (checkout_state(world), world.remote_refs())
    code, out = decide(world, named_after(main_tip(world)))
    assert code == 5 and "lore.json belongs to the pull-request branch feature/lore" in out, out
    assert "abandon it first, or rename it" in out, out
    assert (checkout_state(world), world.remote_refs()) == before and state.read_bytes() == kept
    assert checkout_state(world)[0] == "main"


def test_lore_stops_when_the_branch_the_clone_left_is_gone(world: World) -> None:
    """The decisions are committed, the clone stays on the lore branch, and the text says why."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    world.git("switch", "-q", "-c", "feature/wip", "main")
    name = named_after(main_tip(world))
    assert decide(world, name)[0] == 0
    approve(world, "CANON-0003")
    world.git("branch", "-q", "-D", "feature/wip")
    code, out = lore(world, same=False)
    assert code == 5 and "feature/wip, which the clone left for" in out, out
    assert "is gone; switch to another branch yourself (the decisions are committed)" in out, out
    assert checkout_state(world) == (name, "")
    assert remote_tip(world, name) is None


def test_a_landed_branch_that_another_work_tree_has_checked_out_is_kept(world: World) -> None:
    """`lore` deletes a landed branch here, but never one that a work tree stands on."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.host(name, "merge")
    other = world.tmp / "other-tree"
    world.git("worktree", "add", "-q", str(other), name)
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" in out, out
    assert "the local branch is gone" not in out, out
    assert local_tip(world, name) is not None
    assert world.git("symbolic-ref", "-q", "--short", "HEAD", cwd=other).strip() == name


def test_a_remote_lore_branch_that_is_a_symbolic_ref_is_refused(world: World) -> None:
    """The host's `hacf/pr/lore-*` points at main: a push would move main, so `lore` stops."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    world._git(world.bare, "symbolic-ref", "refs/heads/hacf/pr/lore-deadbeef", "refs/heads/main")
    before = snapshot(world)
    code, out = lore(world)
    assert code == 5 and "hacf/pr/lore-deadbeef is a symbolic ref to refs/heads/main" in out, out
    assert "so a push to it would move that ref; nothing was changed" in out, out
    assert snapshot(world) == before


# ---- the audit's round 2: a git failure reading the graph refuses; a missing file is absent ----


def _graph_object(world: World, rev: str) -> Path:
    """The loose object of the graph at `rev`; the project is small, so it is never packed."""
    sha = world.git("rev-parse", f"{rev}:{GRAPH}").strip()
    obj = world.top / ".git" / "objects" / sha[:2] / sha[2:]
    assert obj.is_file(), f"{sha} is not a loose object"
    return obj


@pytest.mark.parametrize("flag", [[], ["--drop-decisions"]], ids=["plain", "drop"])
def test_g6_abandon_with_an_unreadable_tip_graph_refuses_and_changes_nothing(
    world: World, flag: list[str]
) -> None:
    """The tip's graph cannot be read: the decision cannot be counted, so nothing is deleted."""
    name = decided(world)
    obj = _graph_object(world, name)
    before = snapshot(world)
    obj.chmod(0)
    try:
        code, out = pr(world, "abandon", name, *flag, answer=name)
    finally:
        obj.chmod(0o444)
    assert code == 5 and "reading lore_hypergraph.yml" in out, out
    assert "abandoned:" not in out and "kept " not in out, out
    assert snapshot(world) == before
    assert local_tip(world, name) == remote_tip(world, name) is not None
    code, out = pr(world, "abandon", name, answer=name)
    assert code == 5 and "abandoned:" not in out, "the decision is still counted once readable"


def test_blob_a_file_missing_at_a_revision_reads_as_absent(world: World) -> None:
    """A revision without the graph (the first commit) or without the path is empty, not refused."""
    sys.path.insert(0, str(KIT))
    import hyper_pr_lore as M

    lore_project(world)
    root = world.git("rev-list", "--max-parents=0", "main").split()[0]
    assert world.git("ls-tree", "-z", root, "--", GRAPH) == ""
    assert M._blob(world.top, root, GRAPH) == b""
    assert M._graph_at(world.top, root) == {}
    assert M._blob(world.top, "main", "no/such/file.yml") == b""
    assert M._blob(world.top, "main", GRAPH) != b""
