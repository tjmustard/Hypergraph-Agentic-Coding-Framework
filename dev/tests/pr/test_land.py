"""`hyper_pr.py land` (v0617 slice 08, OPR.99.0.32.8: T2 to T13).

Every test runs the command itself, in a temporary project under `tmp_path` whose only remote is a
local bare repository (see conftest.py). `land` is a person verb with no prompt: it runs at a
pseudo-terminal, with the three variables that mark a seat removed from the child only. After every
run the remote's refs are compared with the ones before it, because `land` pushes nothing. An
assertion names a sentence of the command's own, never a bare word that the tmp path (named after
the test) or the pty echo can carry.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import hyper_changes
import hyper_ledger
import hyper_pr
import pytest
import yaml

from pr.test_open import (
    LEDGER,
    PERSON_SENTENCE,
    PERSON_VARS,
    add_node,
    heads,
    ledger,
    make_branch,
    person_pr,
    pr,
    project,
)

if TYPE_CHECKING:
    from conftest import World

DONE = "land: done"
SEE_ABOVE = "land: done, but see above"
REAL_GIT = "git"
CHANGES = ".agents/ledger/changes"
LORE = "lore_hypergraph.yml"
ODD = pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd-git-settings"])


# ---- helpers ----------------------------------------------------------------------------------


def land(world: World, **kw) -> tuple[int, str]:
    """A person's `land`; the remote's refs are the same after it (it pushes nothing)."""
    before = world.remote_refs()
    result = pr(world, "land", **kw)
    assert world.remote_refs() == before, "land changed the remote"
    return result


def data(world: World) -> dict:
    """The ledger of the project, as it is on disk."""
    return hyper_ledger.load_ledger(world.top / LEDGER)[1]


def stamp(world: World) -> tuple[int, int, bytes]:
    """Inode, mtime and bytes of the ledger: equal before and after means nothing was written."""
    path = world.top / LEDGER
    info = path.stat()
    return info.st_ino, info.st_mtime_ns, path.read_bytes()


def put_up(world: World, branch: str, how: str = "merge") -> str:
    """The person pushes `branch` as `hacf/pr/<slug>` and merges it on the host; no `open` runs."""
    slug = hyper_pr.slug_of(branch)
    tip = world.git("rev-parse", f"refs/heads/{branch}").strip()
    world.host_push(f"hacf/pr/{slug}", tip)
    return world.host(f"hacf/pr/{slug}", how)


def open_and_merge(world: World, branch: str, how: str = "merge") -> str:
    """`open` as a person, then the merge on the host."""
    code, out = person_pr(world, "open", branch)
    assert code == 0, out
    return world.host(f"hacf/pr/{hyper_pr.slug_of(branch)}", how)


def fresh_view(world: World, ledger_bytes: bytes) -> dict:
    """The ledger as a fresh checkout of the remote's main shows it (the view), in a new clone."""
    fresh = world.tmp / f"fresh-{len(list(world.tmp.glob('fresh-*')))}"
    subprocess.run(
        [REAL_GIT, "clone", "-q", world.url, str(fresh)], check=True, capture_output=True
    )
    (fresh / LEDGER).parent.mkdir(parents=True, exist_ok=True)
    (fresh / LEDGER).write_bytes(ledger_bytes)
    return hyper_changes.load_view(hyper_ledger, fresh / LEDGER)[1]


def commands_after(out: str, head: str) -> list[str]:
    """The command lines (two leading spaces) that follow the line that contains `head`."""
    lines = out.split("\n")
    at = next(i for i, ln in enumerate(lines) if head in ln)
    found = []
    for line in lines[at + 1 :]:
        if not line.startswith("  "):
            break
        found.append(line.strip())
    return found


def run_printed(world: World, command: str, cwd: Path | None = None) -> None:
    """Run a command exactly as `land` printed it."""
    done = subprocess.run(
        shlex.split(command), cwd=cwd or world.top, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, f"{command}: {done.stderr}"


def folds(out: str) -> list[str]:
    """The `folded <producer>` lines of a report (a word the tmp path can carry is not one)."""
    return re.findall(r"^folded .*$", out, flags=re.M)


def conflict_ids(out: str) -> list[str]:
    """The ids of the conflicts a `land` report names."""
    return re.findall(r"^conflict (\S+) \(", out, flags=re.M)


def two_edits(world: World) -> None:
    """Two branches edit one node and both are opened before either merges (G5)."""
    make_branch(
        world,
        "feature/e1",
        "set-edges",
        "--id",
        "beta_store",
        "--add-depends-on",
        "orchestration_layer",
    )
    make_branch(
        world,
        "feature/e2",
        "set-edges",
        "--id",
        "beta_store",
        "--remove-depends-on",
        "alpha_engine",
    )
    for name in ("feature/e1", "feature/e2"):
        code, out = person_pr(world, "open", name)
        assert code == 0, out
    world.host("hacf/pr/e1", "merge")
    world.host("hacf/pr/e2", "merge")


# ---- the command's own refusals (MR 1, MR 2) ---------------------------------------------------


@pytest.mark.parametrize(
    ("var", "value"),
    [("OPENRIG_SESSION_NAME", "seat@rig"), ("HACF_AUTONOMOUS", "1"), ("HACF_OUTBOX", "/x")],
)
def test_land_refuses_in_a_seat(world: World, var: str, value: str) -> None:
    """MR 1: `land` is a person verb: a seat's variable refuses it, at a real terminal."""
    project(world)
    before = (stamp(world), heads(world))
    code, out = land(world, env={var: value})
    assert code == 5, out
    assert PERSON_SENTENCE in out
    assert (stamp(world), heads(world)) == before


def test_land_refuses_without_a_terminal(world: World) -> None:
    """MR 1: no /dev/tty, no run."""
    project(world)
    before = stamp(world)
    code, out = land(world, tty=False)
    assert code == 5 and "no terminal (/dev/tty cannot be opened)" in out, out
    assert stamp(world) == before


def test_the_guard_refuses_in_this_seat_too(world: World) -> None:
    """Whatever this run's own environment holds, a seat's variable is refused."""
    project(world)
    code, out = land(world, person=False)
    if any(os.environ.get(v) for v in PERSON_VARS):
        assert code == 5 and PERSON_SENTENCE in out
    else:
        assert code == 0 and DONE in out, out


def test_land_takes_no_argument_and_asks_nothing(world: World) -> None:
    """MR 1: no argument (usage, exit 2) and no prompt (the run needs no typed answer)."""
    project(world)
    assert pr(world, "land", "feature/x", tty=False)[0] == 2
    code, out = land(world)
    assert code == 0 and "type the branch name" not in out and DONE in out, out


def test_land_refuses_a_project_without_change_files(world: World) -> None:
    """MR 1: change files off."""
    project(world, on=False)
    before = (stamp(world), heads(world))
    code, out = land(world)
    assert code == 5 and "does not use change files" in out, out
    assert (stamp(world), heads(world)) == before


def test_land_refuses_a_tracked_ledger(world: World) -> None:
    """MR 1: git tracks the ledger."""
    project(world)
    world.git("add", "-f", "--", LEDGER)
    before = (stamp(world), heads(world))
    code, out = land(world)
    assert code == 5 and f"git tracks {LEDGER}" in out, out
    assert (stamp(world), heads(world)) == before


def test_land_refuses_a_ledger_that_does_not_load(world: World) -> None:
    """MR 1: a ledger that is not YAML."""
    project(world)
    (world.top / LEDGER).write_text("nodes: [unclosed\n", encoding="utf-8")
    before = (stamp(world), heads(world))
    code, out = land(world)
    assert code == 5, out
    assert DONE not in out
    assert (stamp(world), heads(world)) == before


def test_a_failed_fetch_changes_nothing(world: World) -> None:
    """MR 2: the fetch fails, exit 5, and the ledger and every ref are as before."""
    project(world)
    add_node(world, "feature/f")
    put_up(world, "feature/f")
    world.git("remote", "set-url", "origin", str(world.tmp / "nowhere.git"))
    before = (stamp(world), heads(world))
    code, out = land(world)
    assert code == 5 and "fetch of main from origin failed" in out, out
    assert (stamp(world), heads(world)) == before


def test_a_fetch_mapping_onto_a_local_ref_is_refused(world: World) -> None:
    """T13 (P392): `+refs/heads/*:refs/heads/*` could move local refs: exit 5, nothing moved."""
    project(world)
    add_node(world, "feature/m")
    put_up(world, "feature/m")
    world.git("config", "--local", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    before = (stamp(world), world.git("for-each-ref"), world.remote_refs())
    code, out = land(world)
    assert code == 5, out
    assert (
        "the setting remote.origin.fetch = +refs/heads/*:refs/heads/* maps onto a local ref" in out
    )
    assert (stamp(world), world.git("for-each-ref"), world.remote_refs()) == before


# ---- T2: merge, squash, rebase; and the line endings of the view -------------------------------


@ODD
@pytest.mark.parametrize("how", ["merge", "squash", "rebase"])
def test_land_gives_what_the_view_gave(world: World, how: str, odd: bool) -> None:
    """T2 (+T11): after `land` the ledger equals the view of a fresh checkout of the new main."""
    project(world)
    if odd:
        world.odd_git_settings()
    add_node(world, "feature/one")
    add_node(world, "feature/two")
    before = (world.top / LEDGER).read_bytes()
    open_and_merge(world, "feature/one", how)
    sha = open_and_merge(world, "feature/two", how)
    view = fresh_view(world, before)
    assert hyper_changes.open_items(view) != {} or view["changes"]["applied"], (
        "the view saw nothing"
    )
    code, out = land(world)
    assert code == 0, out
    assert out.rstrip("\n").endswith(DONE), out
    after = data(world)
    assert after["nodes"] == view["nodes"]
    assert after["changes"]["open"] == view["changes"]["open"]
    assert after["changes"]["applied"] == view["changes"]["applied"]
    assert after["changes"]["landed"] == sha
    assert len(re.findall(r"^folded ", out, flags=re.M)) == 2, out
    assert world.git("rev-parse", "main").strip() == sha
    once = stamp(world)
    code, out = land(world)
    assert code == 0 and not folds(out) and out.rstrip("\n").endswith(DONE), out
    assert stamp(world) == once, "a second land wrote the ledger"


def test_a_producer_line_names_its_entries_and_the_commit(world: World) -> None:
    """MR 5: the producer, its entries, and the commit that brought them."""
    project(world)
    add_node(world, "feature/named")
    sha = open_and_merge(world, "feature/named")
    code, out = land(world)
    assert code == 0, out
    producer = world.git("config", "--get", "branch.feature/named.hacf-producer").strip()
    line = next(ln for ln in out.split("\n") if ln.startswith(f"folded {producer}:"))
    assert "1 change file(s) (000001-ensure-node)" in line, line
    assert f"from {sha[:10]}" in line, line
    assert "not opened from this clone" not in line, line


# ---- T3: no trace ------------------------------------------------------------------------------


def test_a_refused_open_leaves_no_trace(world: World) -> None:
    """T3: a branch that was opened and refused leaves the ledger and lore byte-identical."""
    project(world)
    add_node(world, "feature/refused")
    ledger_bytes = (world.top / LEDGER).read_bytes()
    lore = (world.top / LORE).read_bytes()
    code, out = pr(
        world, "open", "feature/refused", answer="feature/refused", env={"HACF_OUTBOX": "/x"}
    )
    assert code == 5 and PERSON_SENTENCE in out, out
    assert (world.top / LEDGER).read_bytes() == ledger_bytes
    assert (world.top / LORE).read_bytes() == lore
    code, out = land(world)
    assert code == 0 and not folds(out), out
    assert data(world)["nodes"] == yaml.safe_load(ledger_bytes)["nodes"]
    assert data(world)["changes"]["applied"] == {}
    assert (world.top / LORE).read_bytes() == lore


# ---- T4 (G5): a conflict that arrives after open ----------------------------------------------


@ODD
def test_a_conflict_that_arrives_after_open_is_named_and_can_be_settled(
    world: World, odd: bool
) -> None:
    """T4: two branches edit one node, both are opened, both merge; `land` names the conflict."""
    project(world)
    if odd:
        world.odd_git_settings()
    two_edits(world)
    code, out = land(world)
    assert code == 1, out
    ids = conflict_ids(out)
    assert len(ids) == 1 and "changed on the base branch: beta_store" in out, out
    settle = (
        "on a new branch from main: review-template, apply-review --settles "
        f"{ids[0]}, commit, then open"
    )
    assert settle in out, out
    assert out.rstrip("\n").endswith(SEE_ABOVE), out
    print("T4 first land:\n" + out)
    # a settling write on main is refused with MR 6's sentence, and writes no file
    files = sorted(p.name for p in (world.top / CHANGES).rglob("*.json"))
    done = ledger(world, "set-edges", "--id", "beta_store", "--add-depends-on", "alpha_engine")
    assert done.returncode == 5, done.stdout + done.stderr
    assert "changes reach main only by a pull request; make a branch first" in done.stderr
    assert sorted(p.name for p in (world.top / CHANGES).rglob("*.json")) == files
    # on a new branch it works
    world.git("checkout", "-q", "-b", "feature/settle", "main")
    patch = world.tmp / "patch.json"
    patch.write_text(json.dumps({"beta_store": {}}), encoding="utf-8")
    done = ledger(
        world, "apply-review", "--patch", str(patch), "--slice", "S1", "--settles", ids[0]
    )
    assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", CHANGES)
    world.git("commit", "-q", "-m", "settle")
    world.git("checkout", "-q", "main")
    open_and_merge(world, "feature/settle")
    code, out = land(world)
    assert code == 0, out
    print("T4 second land:\n" + out)
    assert hyper_changes.open_items(data(world), "conflict") == {}


# ---- T5: a kill ------------------------------------------------------------------------------


def _run_in_process(world: World, monkeypatch: pytest.MonkeyPatch) -> int:
    """`hyper_pr.main(["land"])` here, with the person guard out of the way (a kill test)."""
    monkeypatch.chdir(world.top)
    monkeypatch.setattr(hyper_pr, "person_only", lambda *a, **k: None)
    return hyper_pr.main(["land"])


def test_a_kill_never_leaves_a_partial_ledger(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T5: killed before the write, inside it, and between the write and MR 4: old or new."""
    project(world)
    add_node(world, "feature/k")
    sha = open_and_merge(world, "feature/k")
    old_main = world.git("rev-parse", "main").strip()
    old = stamp(world)

    def boom(*a, **k):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:  # before the write
        patch.setattr(hyper_changes, "fold", boom)
        with pytest.raises(KeyboardInterrupt):
            _run_in_process(world, patch)
    assert stamp(world) == old and world.git("rev-parse", "main").strip() == old_main

    with monkeypatch.context() as patch:  # inside the write: the replace never happens
        patch.setattr(hyper_ledger.os, "replace", boom)
        with pytest.raises(KeyboardInterrupt):
            _run_in_process(world, patch)
    assert stamp(world) == old, "a killed write changed the ledger"
    assert not list((world.top / "spec" / "compiled").glob(".*.tmp")), "a temp file stayed"

    with monkeypatch.context() as patch:  # between the write and MR 4
        patch.setattr(hyper_pr, "_unmoved", boom)
        with pytest.raises(KeyboardInterrupt):
            _run_in_process(world, patch)
    assert data(world)["changes"]["landed"] == sha, "the write did not finish"
    assert world.git("rev-parse", "main").strip() == old_main
    new = stamp(world)
    code, out = land(world)
    assert code == 0 and out.rstrip("\n").endswith(DONE), out
    assert world.git("rev-parse", "main").strip() == sha
    assert stamp(world) == new, "finishing land rewrote the ledger"


# ---- T6 (G15): the fold comes first ---------------------------------------------------------


def _merged_node(world: World, name: str) -> str:
    """A branch with a new node and a source file, opened and merged on the host."""
    add_node(world, name, mission=False)
    return open_and_merge(world, name)


def _folded(world: World, name: str) -> bool:
    node = f"node_{name.replace('/', '_').replace('-', '_')}"
    return any(n.get("id") == node for n in data(world)["nodes"])


def test_own_commit_on_local_main(world: World) -> None:
    """T6 (a): the ledger is folded, exit 1, the remedy as printed works."""
    project(world)
    _merged_node(world, "feature/own")
    world.commit("own.txt", "mine\n", "my own commit")
    own = world.git("rev-parse", "main").strip()
    code, out = land(world)
    assert code == 1, out
    assert _folded(world, "feature/own")
    head = "the ledger is up to date; local main was not moved:"
    assert head in out and "it has commits of its own that origin/main lacks" in out, out
    assert out.rstrip("\n").endswith(SEE_ABOVE)
    assert world.git("rev-parse", "main").strip() == own
    for command in commands_after(out, head):
        run_printed(world, command)
    assert world.git("rev-parse", "main").strip() == world.git("rev-parse", "origin/main").strip()
    kept = world.git("branch", "--list", "feature/kept-main-*").split()
    assert kept and world.git("rev-parse", kept[-1]).strip() == own


def test_a_dirty_file_in_the_way(world: World) -> None:
    """T6 (b): an untracked file that the merge would overwrite; exit 1; the remedy works."""
    project(world)
    _merged_node(world, "feature/dirty")
    blocker = world.top / "src" / "node_feature_dirty.py"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("# mine, not committed\n", encoding="utf-8")
    old = world.git("rev-parse", "main").strip()
    code, out = land(world)
    assert code == 1, out
    assert _folded(world, "feature/dirty")
    head = "the ledger is up to date; local main was not moved: git could not fast-forward it here"
    assert head in out, out
    assert world.git("rev-parse", "main").strip() == old
    commands = commands_after(out, "commit or move what is in the way, then run:")
    assert commands == ["git merge --ff-only origin/main"], out
    blocker.unlink()
    run_printed(world, commands[0])
    assert world.git("rev-parse", "main").strip() == world.git("rev-parse", "origin/main").strip()


def test_main_in_another_work_tree(world: World) -> None:
    """T6 (c): main is checked out in another work tree; exit 1; the remedy works there."""
    project(world)
    _merged_node(world, "feature/wt")
    world.git("checkout", "-q", "-b", "feature/elsewhere", "main")
    other = world.tmp / "other tree"
    world.git("worktree", "add", "-q", str(other), "main")
    old = world.git("rev-parse", "main").strip()
    code, out = land(world)
    assert code == 1, out
    assert _folded(world, "feature/wt")
    head = "the ledger is up to date; local main was not moved: it is checked out in the work tree"
    assert head in out, out
    assert world.git("rev-parse", "main").strip() == old
    (command,) = commands_after(out, head)
    run_printed(world, command)
    assert world.git("rev-parse", "main").strip() == world.git("rev-parse", "origin/main").strip()


def test_main_not_checked_out(world: World) -> None:
    """T6 (d): main is not checked out anywhere: the ref moves, exit 0."""
    project(world)
    sha = _merged_node(world, "feature/off")
    world.git("checkout", "-q", "-b", "feature/elsewhere", "main")
    code, out = land(world)
    assert code == 0 and out.rstrip("\n").endswith(DONE), out
    assert _folded(world, "feature/off")
    assert world.git("rev-parse", "main").strip() == sha
    assert world.git("symbolic-ref", "--short", "HEAD").strip() == "feature/elsewhere"


# ---- T7 (G8, F12): plain git, and a revert -----------------------------------------------------


@ODD
def test_plain_git_merges_are_folded_and_a_revert_is_named(world: World, odd: bool) -> None:
    """T7 (+T11): with and without change files; then a revert on the host."""
    project(world)
    if odd:
        world.odd_git_settings()
    add_node(world, "feature/a")
    merge_a = open_and_merge(world, "feature/a")
    add_node(world, "feature/b")
    put_up(world, "feature/b", "squash")
    world.git("checkout", "-q", "-b", "feature/c", "main")
    world.commit("src/alpha.py", "# alpha, changed\n", "edit alpha")
    world.git("checkout", "-q", "main")
    put_up(world, "feature/c")
    code, out = land(world)
    assert code == 0, out
    producer_a = world.git("config", "--get", "branch.feature/a.hacf-producer").strip()
    producer_b = world.git("config", "--get", "branch.feature/b.hacf-producer").strip()
    line_a = next(ln for ln in out.split("\n") if ln.startswith(f"folded {producer_a}:"))
    line_b = next(ln for ln in out.split("\n") if ln.startswith(f"folded {producer_b}:"))
    assert "not opened from this clone" not in line_a and f"from {merge_a[:10]}" in line_a, line_a
    assert line_b.endswith("(not opened from this clone)"), line_b
    assert "changed without a ledger entry: alpha_engine (src/alpha.py)" in out, out
    assert "beta_store" not in out
    # a revert on the host after land
    world.git("fetch", "-q", "origin")
    host = world.host_top
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    world._git(host, "revert", "--no-edit", "-m", "1", merge_a)
    world._host_push_main()
    code, out = land(world)
    assert code == 0, out
    gone = f"no longer on origin/main: {producer_a}/000001-ensure-node (nodes: node_feature_a)"
    assert f"{gone}; the ledger keeps its effect" in out, out
    assert _folded(world, "feature/a")
    code, out = land(world)
    assert gone in out and not folds(out), out


def test_a_node_whose_only_file_moved_is_named(world: World) -> None:
    """T11: a file moved to another folder by plain git names its node, at the old path."""
    project(world)
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    (host / "lib").mkdir()
    world._git(host, "mv", "src/beta.py", "lib/beta.py")
    world._git(host, "commit", "-q", "-m", "move beta")
    world._host_push_main()
    code, out = land(world)
    assert code == 0, out
    assert "changed without a ledger entry: beta_store (src/beta.py)" in out, out


# ---- T8: no remote -----------------------------------------------------------------------------


def test_without_a_remote_a_merge_into_the_local_base_is_folded(world: World) -> None:
    """T8: `changes.remote` is null; the base is the local branch; a second land writes nothing."""
    project(world, remote=False)
    add_node(world, "feature/local")
    world.git("merge", "-q", "--no-ff", "-m", "merge local", "feature/local")
    code, out = land(world)
    assert code == 0 and out.rstrip("\n").endswith(DONE), out
    assert _folded(world, "feature/local") and re.search(r"^folded ", out, flags=re.M), out
    once = stamp(world)
    code, out = land(world)
    assert code == 0 and not folds(out), out
    assert stamp(world) == once


# ---- T9: routed writes where they could not travel ----------------------------------------------


MAIN_SENTENCE = "changes reach main only by a pull request; make a branch first"
LORE_SENTENCE = "a lore branch holds only lore that has landed; make a feature branch"


def _lore(world: World, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in PERSON_VARS}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(world.top / ".agents/scripts/hyper_lore.py"), *args],
        cwd=world.top,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _routed_writes(world: World) -> dict[str, subprocess.CompletedProcess]:
    body = world.tmp / "body.md"
    body.write_text("A decision.\n", encoding="utf-8")
    return {
        "ledger write": ledger(
            world, "set-edges", "--id", "beta_store", "--add-depends-on", "orchestration_layer"
        ),
        "propose": _lore(
            world, "propose", "--type", "decision", "--title", "T", "--body-file", str(body)
        ),
        "stale": _lore(world, "stale", "--nodes", "alpha_engine", "--reason", "r"),
    }


def _files(world: World) -> list[str]:
    root = world.top / CHANGES
    return sorted(p.as_posix() for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def test_routed_writes_are_refused_on_the_base_with_a_remote(world: World) -> None:
    """T9: MR 6, on `changes.base` when the project has a remote; no file is written."""
    project(world)
    before = (_files(world), stamp(world))
    for name, done in _routed_writes(world).items():
        assert done.returncode == 5, (name, done.stdout + done.stderr)
        assert MAIN_SENTENCE in done.stderr, (name, done.stderr)
    assert (_files(world), stamp(world)) == before


def test_routed_writes_are_refused_on_a_lore_branch(world: World) -> None:
    """T9: MR 6, on a lore branch."""
    project(world)
    world.git("checkout", "-q", "-b", "hacf/pr/lore-0123abcd", "main")
    before = (_files(world), stamp(world))
    for name, done in _routed_writes(world).items():
        assert done.returncode == 5, (name, done.stdout + done.stderr)
        assert LORE_SENTENCE in done.stderr, (name, done.stderr)
    assert (_files(world), stamp(world)) == before


def test_routed_writes_work_on_a_feature_branch_and_on_a_base_without_a_remote(
    world: World,
) -> None:
    """T9: MR 6 refuses neither a feature branch nor the base of a project with no remote."""
    project(world)
    world.git("checkout", "-q", "-b", "feature/ok", "main")
    for name, done in _routed_writes(world).items():
        assert done.returncode == 0, (name, done.stdout + done.stderr)
    world.git("checkout", "-q", "main")
    other = world.tmp / "norem"
    other.mkdir()
    # a second world cannot share tmp_path's remote; the no-remote base is the same project
    world.git("remote", "remove", "origin")
    section = data(world)
    section["changes"]["remote"] = None
    (world.top / LEDGER).write_text(hyper_ledger.dump_ledger(section), encoding="utf-8")
    done = ledger(
        world, "set-edges", "--id", "beta_store", "--add-depends-on", "orchestration_layer"
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "recorded as change file" in done.stdout


# ---- T10: line endings -------------------------------------------------------------------------


def test_a_folded_file_is_not_changed_in_a_crlf_checkout(world: World) -> None:
    """T10: with core.autocrlf=true the view has no conflict after `land`; a changed letter does."""
    project(world)
    add_node(world, "feature/crlf")
    open_and_merge(world, "feature/crlf")
    world.git("config", "--local", "core.autocrlf", "true")
    code, out = land(world)
    assert code == 0, out
    files = sorted((world.top / CHANGES).rglob("*.json"))
    assert files and all(b"\r\n" in p.read_bytes() for p in files), "the checkout is not CRLF"
    shown = ledger(world, "show")
    assert "0 not landed, 0 open conflict(s)" in shown.stdout, shown.stdout
    assert "an applied file changed" not in shown.stdout, shown.stdout
    check = ledger(world, "change-files", "check")
    assert check.returncode == 0, check.stdout + check.stderr
    once = stamp(world)
    code, out = land(world)
    assert code == 0 and not folds(out), out
    assert stamp(world) == once
    changed = files[0]
    raw = changed.read_bytes()
    changed.write_bytes(raw.replace(b"node_feature_crlf", b"node_feature_crlg", 1))
    shown = ledger(world, "show")
    assert "an applied file changed" in shown.stdout, shown.stdout
    check = ledger(world, "change-files", "check")
    assert check.returncode != 0 and "000001-ensure-node.json: modified" in check.stdout, (
        check.stdout
    )


# ---- T12: odd names ----------------------------------------------------------------------------


def _mark_file(world: World, folder: str, name: bytes) -> Path | None:
    """A valid `mark` change file at `folder/name` (bytes) below the changes folder."""
    document = hyper_changes.serialized(
        {
            "schema": hyper_changes.SCHEMA,
            "tool": hyper_changes.TOOL,
            "op": "mark",
            "args": {"status": "needs_review", "ids": ["alpha_engine"], "reason": "odd"},
            "at": "2026-12-15T00:00:00Z",
            "slice": None,
            "base": {},
            "after": {},
            "saw": [],
            "settles": [],
            "commit": None,
        }
    )
    path = world.top / CHANGES / os.fsdecode(folder.encode()) / os.fsdecode(name)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(document, encoding="utf-8")
    except OSError:
        return None  # a file system that refuses this name skips this name only
    return path


def test_a_file_with_an_odd_name_is_folded_once(world: World) -> None:
    r"""T12: `\xff` in a file name, `"` in a folder name; then both are deleted on the host."""
    project(world)
    world.git("checkout", "-q", "-b", "feature/odd", "main")
    made = {
        "bad": _mark_file(world, "oddprod", b"000001-ma\xffrk.json"),
        "quote": _mark_file(world, 'x"y', b"000001-mark.json"),
    }
    assert made["quote"] is not None
    world.git("add", "-A", "--", CHANGES)
    world.git("commit", "-q", "-m", "odd files")
    world.git("checkout", "-q", "main")
    put_up(world, "feature/odd")
    code, out = land(world)
    assert code == 1, out
    applied = data(world)["changes"]["applied"]
    assert "x\\u0022y/000001-mark" in applied, sorted(applied)
    if made["bad"] is not None:
        bad = next(i for i in applied if i.startswith("oddprod/"))
        assert "\\udcff" in bad and f"conflict {bad} (no node): unreadable" in out, out
    once = stamp(world)
    code, out = land(world)
    assert code == 0 and "conflict" not in out, out
    assert stamp(world) == once
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    world._git(host, "rm", "-q", "-r", "--", CHANGES)
    world._git(host, "commit", "-q", "-m", "delete the odd files")
    world._host_push_main()
    code, out = land(world)
    assert code == 0, out
    for identifier in applied:
        assert f"no longer on origin/main: {identifier}" in out, out


# ---- the order of landing, and files of other tools ---------------------------------------------


def test_the_landing_order_decides_which_edit_wins(world: World) -> None:
    """MR 3: the branch that reached main first wins, whatever its producer's name sorts as."""
    project(world)
    make_branch(
        world,
        "feature/e1",
        "set-edges",
        "--id",
        "beta_store",
        "--add-depends-on",
        "orchestration_layer",
    )
    make_branch(
        world,
        "feature/e2",
        "set-edges",
        "--id",
        "beta_store",
        "--remove-depends-on",
        "alpha_engine",
    )
    producers = {
        name: world.git("config", "--get", f"branch.feature/{name}.hacf-producer").strip()
        for name in ("e1", "e2")
    }
    assert producers["e1"] < producers["e2"], "the names must sort the other way round"
    for name in ("feature/e2", "feature/e1"):  # e2 reaches main first
        put_up(world, name)
    code, out = land(world)
    assert code == 1, out
    assert conflict_ids(out) == [f"{producers['e1']}/000001-set-edges"], out
    beta = next(n for n in data(world)["nodes"] if n["id"] == "beta_store")
    assert beta["edges"]["depends_on"] == [], "the first to land did not win"


def test_files_of_other_tools_are_recorded_and_change_no_node(world: World) -> None:
    """MR 3: a lore entry and a `hyper_pr` file go into `applied` with their content sha256."""
    project(world)
    world.git("checkout", "-q", "-b", "feature/lore", "main")
    body = world.tmp / "body.md"
    body.write_text("A decision.\n", encoding="utf-8")
    done = _lore(world, "propose", "--type", "decision", "--title", "T", "--body-file", str(body))
    assert done.returncode == 0, done.stdout + done.stderr
    other = world.top / CHANGES / "pr-tool" / "000001-mark.json"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text(json.dumps({"schema": "hacf.change/v1", "tool": "hyper_pr"}), encoding="utf-8")
    world.git("add", "--", CHANGES)
    world.git("commit", "-q", "-m", "other tools")
    world.git("checkout", "-q", "main")
    nodes = data(world)["nodes"]
    put_up(world, "feature/lore")
    code, out = land(world)
    assert code == 0, out
    after = data(world)
    assert after["nodes"] == nodes and after["changes"]["open"] == {}
    files = sorted((world.top / CHANGES).rglob("*.json"))
    assert len(files) == 2
    for path in files:
        identifier = f"{path.parent.name}/{path.stem}"
        assert after["changes"]["applied"][identifier] == hyper_changes.content_sha256(
            path.read_bytes()
        )
    assert "lore waits: 1 proposal(s)" in out and "run: hyper_pr.py lore" in out, out


# ---- T14 (P393): `change-files off` after `land` ------------------------------------------------


LORE_WAITS = hyper_changes.LORE_WAITS_NEXT
APPLIED_TXT = ".agents/ledger/lore-applied.txt"


def _branch_with(world: World, branch: str, write) -> None:
    world.git("checkout", "-q", "-b", branch, "main")
    write()
    world.git("add", "--", CHANGES)
    world.git("commit", "-q", "-m", branch)
    world.git("checkout", "-q", "main")
    put_up(world, branch)


def _landed_lore_proposal(world: World) -> str:
    """A lore propose on a branch is put up and lands; return its id."""

    def write() -> None:
        body = world.tmp / "body.md"
        body.write_text("A decision.\n", encoding="utf-8")
        done = _lore(
            world, "propose", "--type", "decision", "--title", "T", "--body-file", str(body)
        )
        assert done.returncode == 0, done.stdout + done.stderr

    _branch_with(world, "feature/lore", write)
    code, out = land(world)
    assert code == 0, out
    (path,) = sorted((world.top / CHANGES).rglob("*-propose.json"))
    identifier = f"{path.parent.name}/{path.stem}"
    assert identifier in data(world)["changes"]["applied"], "MR 3: land records the lore id"
    return identifier


def _off(world: World) -> tuple[int, str]:
    done = ledger(world, "change-files", "off")
    return done.returncode, done.stdout + done.stderr


def test_off_after_land_still_waits_for_lore(world: World) -> None:
    """T14 (a), (c): `applied` names a landed proposal; only lore-applied.txt lets `off` pass."""
    project(world)
    identifier = _landed_lore_proposal(world)
    before = stamp(world)
    code, out = _off(world)
    # (a) applied names the id, lore-applied.txt does not: the proposal still waits
    assert code == 5, out
    assert f"not applied: {identifier}" in out and LORE_WAITS in out, out
    assert "change files: off" not in out
    assert stamp(world) == before, "a refused off wrote the ledger"
    assert data(world)["changes"]["enabled"] is True
    # (c) slice 09's fold writes the proposal's line: off passes
    sha = hyper_changes.content_sha256((world.top / CHANGES / f"{identifier}.json").read_bytes())
    (world.top / APPLIED_TXT).write_text(f"{identifier} {sha} ADR-0001\n", encoding="utf-8")
    code, out = _off(world)
    assert code == 0 and "change files: off" in out, out
    assert data(world)["changes"]["enabled"] is False


def test_off_after_land_refuses_a_file_that_is_not_valid(world: World) -> None:
    """T14 (b): a lore file with no op is in `applied` after `land`; `off` still refuses."""
    project(world)

    def write() -> None:
        path = world.top / CHANGES / "brokenprod" / "000001-propose.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"schema": "hacf.change/v1", "tool": "hyper_lore"}), encoding="utf-8"
        )

    _branch_with(world, "feature/broken", write)
    code, out = land(world)
    assert code == 0, out
    assert "brokenprod/000001-propose" in data(world)["changes"]["applied"]
    before = stamp(world)
    code, out = _off(world)
    assert code == 5, out
    assert "not a valid change file: brokenprod/000001-propose" in out, out
    assert hyper_changes.BROKEN_NEXT in out, out
    assert stamp(world) == before, "a refused off wrote the ledger"


def test_off_after_land_passes_for_a_file_of_another_tool(world: World) -> None:
    """`applied` keeps its meaning for files that are valid and not lore: they do not refuse."""
    project(world)

    def write() -> None:
        other = world.top / CHANGES / "pr-tool" / "000001-mark.json"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text(
            json.dumps({"schema": "hacf.change/v1", "tool": "hyper_pr"}), encoding="utf-8"
        )

    _branch_with(world, "feature/other", write)
    code, out = land(world)
    assert code == 0, out
    code, out = _off(world)
    assert code == 0 and "change files: off" in out, out
