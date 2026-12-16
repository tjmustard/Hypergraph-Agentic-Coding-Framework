"""`hyper_pr.py open`, `status` and `abandon` (v0617 slice 07, OPR.99.0.32.7: T1 to T9).

Every test runs the command itself, in a temporary project under `tmp_path` whose only remote is a
local bare repository (see conftest.py). The person's prompt is answered through a pseudo-terminal,
the way the lore review tests do it; the child's environment loses the three variables that mark a
seat, and only the child's. Nothing here pushes, fetches or deletes anywhere but in `tmp_path`.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from conftest import World

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE = REPO_ROOT / "dev" / "tests" / "fixtures" / "lore" / "base"
LEDGER = "spec/compiled/architecture.yml"
PERSON_VARS = ("OPENRIG_SESSION_NAME", "HACF_AUTONOMOUS", "HACF_OUTBOX")
PROMPT = "type the branch name"
PERSON_SENTENCE = "the person runs this, in their own terminal"
LANDED_HOW = "squashed or rebased"
TRAILER = "HACF-Slice: OPR.1.1.1"
INTENT = "Make the demo project do one more thing."


# ---- the project and the command ------------------------------------------------------------


def _clean_env(person: bool = True) -> dict[str, str]:
    """The test's environment, without the variables that mark a seat unless `person` is off."""
    env = {k: v for k, v in os.environ.items() if not (person and k in PERSON_VARS)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def ledger(world: World, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """A ledger command, run by a person in the project (or `cwd`, another work tree of it)."""
    where = cwd or world.top
    return subprocess.run(
        [sys.executable, str(where / ".agents/scripts/hyper_ledger.py"), *args],
        cwd=where,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def project(world: World, *, remote: bool = True, on: bool = True) -> World:
    """Make the world's clone a change-files project: a v2 ledger that git does not track."""
    for name in ("alpha", "beta"):
        world.host_commit(f"src/{name}.py", f"# {name}\n", f"add {name}")
    (world.top / "spec" / "compiled").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE / "ledger.yml", world.top / LEDGER)
    shutil.copyfile(FIXTURE / "graph.yml", world.top / "lore_hypergraph.yml")
    exclude = world.top / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text(
        f"{LEDGER}\nlore_hypergraph.yml\n.agents/state/\n.agents/scripts/\n.agents/config/\n",
        encoding="utf-8",
    )
    if not remote:
        world.git("remote", "remove", "origin")
    if on:
        done = ledger(world, "change-files", "on")
        assert done.returncode == 0, done.stdout + done.stderr
    return world


def make_branch(
    world: World,
    name: str,
    *op: str,
    file: str | None = None,
    mission: bool = False,
    message: str = "work",
) -> str:
    """`name` from main with one commit: a source file, one ledger write and its change file."""
    world.git("checkout", "-q", "-b", name, "main")
    paths = [".agents/ledger/changes"]
    if file:
        (world.top / file).parent.mkdir(parents=True, exist_ok=True)
        (world.top / file).write_text(f"# {file}\n", encoding="utf-8")
        paths.append(file)
    if mission:
        spec = world.top / "missions" / "m1" / "SPEC.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(f"---\nintent: {INTENT}\n---\n# m1\n", encoding="utf-8")
        paths.append("missions/m1/SPEC.md")
    if op:
        done = ledger(world, *op)
        assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", *paths)
    world.git("commit", "-q", "-m", f"{message}\n\n{TRAILER}\n")
    tip = world.git("rev-parse", "HEAD").strip()
    world.git("checkout", "-q", "main")
    return tip


def add_node(world: World, name: str, **kw) -> str:
    """A branch that registers one new node of its own (no two such branches conflict)."""
    node = f"node_{name.replace('/', '_').replace('-', '_')}"
    rel = f"src/{node}.py"
    return make_branch(
        world,
        name,
        "ensure-node",
        "--id",
        node,
        "--dimension",
        "Atomic",
        "--parent",
        "alpha_engine",
        "--files",
        rel,
        file=rel,
        **kw,
    )


def edit_beta(world: World, name: str, edge: str) -> str:
    """A branch that edits one existing node, `beta_store`: two of them collide."""
    return make_branch(world, name, "set-edges", "--id", "beta_store", "--add-depends-on", edge)


def _take_terminal() -> None:
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)  # fd 0 becomes the controlling terminal: /dev/tty


def pr(
    world: World,
    *args: str,
    answer: str | None = None,
    env: dict[str, str] | None = None,
    person: bool = True,
    tty: bool = True,
    cwd: Path | None = None,
    deadline_s: float = 90,
) -> tuple[int, str]:
    """Run `hyper_pr.py <args>`; return the exit code and everything the command printed.

    With `tty` its terminal is a pty, and `answer` is typed at the branch-name prompt.
    """
    command = [sys.executable, str(world.top / ".agents/scripts/hyper_pr.py"), *args]
    child_env = {**_clean_env(person), **(env or {})}
    where = cwd or world.top
    if not tty:
        done = subprocess.run(
            command,
            cwd=where,
            env=child_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            start_new_session=True,
            check=False,
        )
        return done.returncode, done.stdout + done.stderr
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        command,
        cwd=where,
        env=child_env,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
        preexec_fn=_take_terminal,
    )
    os.close(slave)
    output = b""
    typed = False
    limit = time.monotonic() + deadline_s
    try:
        while time.monotonic() < limit:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:  # the child closed the terminal
                break
            if not chunk:
                break
            output += chunk
            if not typed and answer is not None and PROMPT.encode() in output:
                os.write(master, (answer + "\n").encode())
                typed = True
        code = proc.wait(timeout=max(1.0, limit - time.monotonic()))
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        os.close(master)
    return code, output.decode(errors="replace").replace("\r\n", "\n")


def person_pr(world: World, verb: str, branch: str, **kw) -> tuple[int, str]:
    """A person's `open` or `abandon`: the branch name is typed at the prompt."""
    return pr(world, verb, branch, answer=branch, **kw)


def heads(world: World) -> list[str]:
    """Every local branch and its tip."""
    return world.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads").split("\n")


def state_of(world: World, slug: str) -> Path:
    """Where `open` keeps its state for a slug."""
    return world.top / ".agents" / "state" / "pr" / f"{slug}.json"


def unchanged(world: World):
    """A snapshot of the remote's refs and the local branches; compare it with a later one."""
    return world.remote_refs(), heads(world)


def sha256(path: Path) -> str:
    """The sha256 of a file's bytes, computed here."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def host_branch(world: World, slug: str, how: str) -> str:
    """The person merges `hacf/pr/<slug>` on the host."""
    return world.host(f"hacf/pr/{slug}", how)


@pytest.mark.parametrize(
    ("branch", "slug"),
    [
        ("feature/Foo Bar", "foo-bar"),
        ("feature/a__b..c", "a-b-c"),
        ("fix/Thing", "fix-thing"),
        ("feature/feature/x", "feature-x"),
        ("feature/-x-", "x"),
        ("x" * 80, "x" * 60),
        ("feature/" + "ab-" * 30, ("ab-" * 20).rstrip("-")),
        ("feature/_", ""),
    ],
)
def test_the_slug_of_a_branch(branch: str, slug: str) -> None:
    """MR 3: no leading `feature/`, lower case, each run of other characters one `-`, 60 at most."""
    import hyper_pr

    assert hyper_pr.slug_of(branch) == slug


# ---- T1: each refusal, with its exit code, and nothing changed -------------------------------


@pytest.mark.parametrize(
    ("var", "value"),
    [("OPENRIG_SESSION_NAME", "seat@rig"), ("HACF_AUTONOMOUS", "1"), ("HACF_OUTBOX", "/x")],
)
@pytest.mark.parametrize("verb", ["open", "abandon"])
def test_person_verbs_refuse_in_a_seat(world: World, verb: str, var: str, value: str) -> None:
    """MR 2: a seat's variable refuses `open` and `abandon`, even at a real terminal."""
    project(world)
    add_node(world, "feature/seat")
    before = unchanged(world)
    code, out = pr(world, verb, "feature/seat", answer="feature/seat", env={var: value})
    assert code == 5, out
    assert PERSON_SENTENCE in out
    assert unchanged(world) == before


@pytest.mark.parametrize("verb", ["open", "abandon"])
def test_person_verbs_refuse_without_a_terminal(world: World, verb: str) -> None:
    """MR 2: no /dev/tty, no run."""
    project(world)
    add_node(world, "feature/notty")
    before = unchanged(world)
    code, out = pr(world, verb, "feature/notty", tty=False)
    assert code == 5, out
    assert PERSON_SENTENCE in out
    assert unchanged(world) == before


def test_the_guard_refuses_in_this_seat_too(world: World) -> None:
    """Whatever this test run's own environment holds, a seat's variable is refused."""
    project(world)
    add_node(world, "feature/mine")
    code, out = pr(world, "open", "feature/mine", answer="feature/mine", person=False)
    if any(os.environ.get(v) for v in PERSON_VARS):
        assert code == 5 and PERSON_SENTENCE in out
    else:
        assert code == 0, out


def test_the_branch_name_must_be_typed(world: World) -> None:
    """MR 2: a wrong answer at the prompt changes nothing."""
    project(world)
    add_node(world, "feature/typed")
    before = unchanged(world)
    code, out = pr(world, "open", "feature/typed", answer="feature/other")
    assert code == 5, out
    assert unchanged(world) == before


def test_status_is_open_to_a_seat(world: World) -> None:
    """MR 2: `status` runs in a seat, with no terminal."""
    project(world)
    add_node(world, "feature/seen")
    assert person_pr(world, "open", "feature/seen")[0] == 0
    code, out = pr(world, "status", env={"OPENRIG_SESSION_NAME": "seat@rig"}, tty=False)
    assert code == 0 and "hacf/pr/seen" in out and "feature/seen" in out, out


def test_usage_errors_exit_2(world: World) -> None:
    """MR 1: no verb, an unknown verb, a missing branch."""
    project(world)
    for args in ((), ("push",), ("open",), ("abandon",)):
        assert pr(world, *args, tty=False)[0] == 2, args


def test_open_refuses_a_project_without_change_files(world: World) -> None:
    """MR 4.1: change files off."""
    project(world, on=False)
    world.git("branch", "feature/off", "main")
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/off")
    assert code == 5 and "does not put branches up for pull requests" in out, out
    assert unchanged(world) == before


def test_open_refuses_a_project_without_a_remote(world: World) -> None:
    """MR 4.1: `changes.remote` is null."""
    project(world, remote=False)
    world.git("branch", "feature/local", "main")
    before = world.git("for-each-ref", "refs/heads")
    code, out = person_pr(world, "open", "feature/local")
    assert code == 5 and "does not put branches up for pull requests" in out, out
    assert world.git("for-each-ref", "refs/heads") == before


def test_open_refuses_a_tracked_ledger(world: World) -> None:
    """MR 4.2: git tracks spec/compiled/architecture.yml."""
    project(world)
    add_node(world, "feature/tracked")
    world.git("add", "-f", "--", LEDGER)
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/tracked")
    assert code == 5 and "architecture.yml" in out, out
    assert unchanged(world) == before


# Each name with the words of its own refusal (not text the pty echoes back: the typed name).
BAD_NAMES = [
    ("main", "is the base branch"),
    ("swimlane/x", "branches under swimlane/ are not put up"),
    ("research/x", "branches under research/ are not put up"),
    ("hacf/pr/x", "branches under hacf/ are not put up"),
    ("hacf/other", "branches under hacf/ are not put up"),
    ("feature/_", "no slug can be made from"),
    ("_", "no slug can be made from"),
]


@pytest.mark.parametrize(("name", "words"), BAD_NAMES, ids=[n for n, _ in BAD_NAMES])
def test_open_refuses_a_name_it_may_not_use(world: World, name: str, words: str) -> None:
    """MR 3: the base branch, the reserved prefixes, an empty slug.

    Each branch has a commit of its own, so it has not landed and `open` has no other reason to
    refuse it: only the name check can.
    """
    project(world)
    if name != "main":
        add_node(world, name)
    before = unchanged(world)
    code, out = person_pr(world, "open", name)
    assert code == 5, out
    assert words in out, out
    assert "already landed" not in out and "has already landed" not in out, out
    assert unchanged(world) == before


def test_open_refuses_a_branch_that_is_not_local(world: World) -> None:
    """MR 3: a name that is not a local branch."""
    project(world)
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/nowhere")
    assert code == 5 and "is not a local branch" in out, out
    assert unchanged(world) == before


def test_open_refuses_a_state_that_names_another_branch(world: World) -> None:
    """MR 3: the slug's state file names another source branch, and the refusal says which."""
    project(world)
    add_node(world, "feature/same")
    state = state_of(world, "same")
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"source": "other/same", "pushed": None}), encoding="utf-8")
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/same")
    assert code == 5 and "other/same" in out, out
    assert unchanged(world) == before


def test_a_slug_that_starts_with_lore_is_refused(world: World) -> None:
    """T2 (G10): `hacf/pr/lore-*` belongs to lore branches."""
    project(world)
    add_node(world, "feature/lore-search-fix")
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/lore-search-fix")
    assert code == 5 and "starts with lore-, a prefix that belongs to lore branches" in out, out
    assert unchanged(world) == before


def test_open_refuses_when_the_fetch_of_the_base_fails(world: World) -> None:
    """MR 4.4: the remote cannot be fetched from."""
    project(world)
    add_node(world, "feature/nofetch")
    world.git("remote", "set-url", "origin", str(world.tmp / "missing.git"))
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/nofetch")
    assert code == 5 and "the fetch of main from origin" in out, out
    assert heads(world) == before[1]


@pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd_git_settings"])
@pytest.mark.parametrize("how", ["untracked", "modified", "staged", "deleted", "worktree"])
def test_open_refuses_a_change_file_that_is_not_committed(
    world: World, how: str, odd: bool
) -> None:
    """MR 4.3 (F10): a producer's change file that is not committed as it is is refused.

    Untracked, modified, staged or deleted, here or in another work tree; and
    `status.showUntrackedFiles=no` hides none of them (T9).
    """
    project(world)
    add_node(world, "feature/dirty")
    if odd:
        world.odd_git_settings()
    folder = Path(".agents/ledger/changes")
    producer = world.git("config", "--local", "--get", "branch.feature/dirty.hacf-producer").strip()
    top = world.top
    if how == "worktree":
        top = world.tmp / "other-tree"
        world.git("worktree", "add", "-q", str(top), "feature/dirty")
        how = "modified"
    else:
        world.git("checkout", "-q", "feature/dirty")
    committed = top / folder / producer / "000001-ensure-node.json"
    assert committed.is_file()
    if how == "untracked":
        shutil.copyfile(committed, committed.with_name("000009-mark.json"))
    elif how == "modified":
        committed.write_text(committed.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif how == "staged":
        extra = committed.with_name("000009-mark.json")
        shutil.copyfile(committed, extra)
        subprocess.run(["git", "add", "--", str(extra)], cwd=top, check=True)
    elif how == "deleted":
        committed.unlink()
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/dirty", cwd=world.top)
    assert code == 5, out
    assert producer in out, out
    assert unchanged(world) == before


# ---- T3, T4: open twice, a failed push, a lost state file ------------------------------------


def slug_ref(slug: str) -> str:
    """The pull-request branch's ref."""
    return f"refs/heads/hacf/pr/{slug}"


@pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd_git_settings"])
def test_open_twice_then_a_new_commit(world: World, odd: bool) -> None:
    """T3 (and T9): the second `open` pushes nothing and exits 0; a new commit goes up."""
    project(world)
    tip = add_node(world, "feature/two", mission=True)
    if odd:
        world.odd_git_settings()
    shim = world.shim()
    code, out = person_pr(world, "open", "feature/two")
    assert code == 0, out
    print(out)  # the proof quotes one full `open` output (run with -rP)
    assert world.remote_refs()[slug_ref("two")] == tip
    assert f"pushed: hacf/pr/two is on origin at {tip[:10]}" in out, out
    assert "Open a pull request from hacf/pr/two into main on your host" in out, out
    assert "A squash or rebase merge works" in out, out
    text = (world.top / ".agents/state/pr/two.md").read_text(encoding="utf-8")
    assert INTENT in text and "OPR.1.1.1" in text
    assert json.loads(state_of(world, "two").read_text(encoding="utf-8"))["source"] == (
        "feature/two"
    )
    pushed = len(shim.calls("push"))
    assert pushed == 1
    code, out = person_pr(world, "open", "feature/two")
    assert code == 0 and "already on the remote, unchanged" in out, out
    assert len(shim.calls("push")) == pushed
    world.git("checkout", "-q", "feature/two")
    newer = world.commit("src/more.py", "more\n", "more work")
    world.git("checkout", "-q", "main")
    code, out = person_pr(world, "open", "feature/two")
    assert code == 0, out
    assert world.remote_refs()[slug_ref("two")] == newer
    assert world.remote_refs()["refs/heads/main"] == world.git("rev-parse", "main").strip()


def test_a_failed_push_and_a_lost_state_file(world: World) -> None:
    """T4: the push fails once; the same command finishes. A deleted state file changes nothing."""
    project(world)
    tip = add_node(world, "feature/retry")
    code, out = person_pr(world, "open", "feature/retry", env={"PR_REFUSE": "1"})
    assert code == 1, out
    assert "it is not known that the push arrived" in out
    assert slug_ref("retry") not in world.remote_refs()
    code, out = person_pr(world, "open", "feature/retry")
    assert code == 0, out
    assert world.remote_refs()[slug_ref("retry")] == tip
    before = unchanged(world)
    state_of(world, "retry").unlink()
    (world.top / ".agents/state/pr/retry.md").unlink()
    code, out = person_pr(world, "open", "feature/retry")
    assert code == 0, out
    assert unchanged(world) == before
    assert (
        state_of(world, "retry").is_file() and (world.top / ".agents/state/pr/retry.md").is_file()
    )
    state_of(world, "retry").write_text("{broken", encoding="utf-8")
    assert person_pr(world, "open", "feature/retry")[0] == 0
    assert json.loads(state_of(world, "retry").read_text(encoding="utf-8"))["source"] == (
        "feature/retry"
    )


MAPPINGS = {
    "same": "+refs/heads/*:refs/heads/*",
    "up": "+refs/heads/*:refs/heads/up/*",
    "main": "+refs/heads/hacf/pr/map:refs/heads/main",
}


@pytest.mark.parametrize("mapping", list(MAPPINGS.values()), ids=list(MAPPINGS))
def test_open_refuses_a_fetch_mapping_onto_a_local_ref(world: World, mapping: str) -> None:
    """T10 (P392): a `remote.origin.fetch` that names a local ref is refused before any fetch.

    Local main holds a commit the remote lacks, and the person stands on the feature branch.
    `git push` would move local main under the third mapping, whatever `--refmap=` says.
    """
    project(world)
    add_node(world, "feature/map")
    world.commit("src/unpushed.py", "unpushed\n", "an unpushed commit on main")
    world.git("checkout", "-q", "feature/map")
    world.git("config", "--local", "remote.origin.fetch", mapping)
    before = heads(world)
    remote_before = world.remote_refs()
    main_tip = world.git("rev-parse", "main").strip()
    code, out = person_pr(world, "open", "feature/map")
    assert code == 5, out
    assert f"the setting remote.origin.fetch = {mapping} maps onto a local ref" in out, out
    assert "map it under refs/remotes/" in out, out
    assert heads(world) == before
    assert world.git("rev-parse", "main").strip() == main_tip
    assert world.remote_refs() == remote_before
    assert not state_of(world, "map").exists()


def test_abandon_refuses_a_fetch_mapping_onto_main(world: World) -> None:
    """T10 (P392), the abandon case: the delete's push would remove local main; it is refused."""
    project(world)
    add_node(world, "feature/map")
    world.commit("src/unpushed.py", "unpushed\n", "an unpushed commit on main")
    world.git("checkout", "-q", "feature/map")
    assert person_pr(world, "open", "feature/map")[0] == 0
    world.git("checkout", "-q", "main")
    world.git("config", "--local", "remote.origin.fetch", MAPPINGS["main"])
    before = heads(world)
    remote_before = world.remote_refs()
    main_tip = world.git("rev-parse", "main").strip()
    code, out = person_pr(world, "abandon", "feature/map")
    assert code == 5, out
    assert f"the setting remote.origin.fetch = {MAPPINGS['main']} maps onto a local ref" in out, out
    assert world.git("rev-parse", "--verify", "refs/heads/main").strip() == main_tip
    assert heads(world) == before
    assert slug_ref("map") in world.remote_refs()
    assert world.remote_refs() == remote_before
    assert state_of(world, "map").exists()


# ---- T5: the host's "Update branch" button ---------------------------------------------------


def test_the_host_updated_the_branch(world: World) -> None:
    """T5 (F18): a merge commit on the remote branch is refused with its remedy; then it works."""
    project(world)
    add_node(world, "feature/upd")
    assert person_pr(world, "open", "feature/upd")[0] == 0
    world.host_commit("src/elsewhere.py", "e\n", "main moved")
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "upd", "origin/hacf/pr/upd")
    world._git(host, "merge", "-q", "--no-ff", "-m", "Update branch", "origin/main")
    world._git(host, "push", "-q", "origin", "upd:hacf/pr/upd")
    host_tip = world.remote_refs()[slug_ref("upd")]
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/upd")
    assert code == 5, out
    assert "has commits that feature/upd lacks" in out and "merge origin/hacf/pr/upd" in out, out
    assert unchanged(world) == before
    world.git("checkout", "-q", "feature/upd")
    world.git("merge", "-q", "--no-edit", "origin/hacf/pr/upd")
    world.git("checkout", "-q", "main")
    code, out = person_pr(world, "open", "feature/upd")
    assert code == 0, out
    assert world.remote_refs()[slug_ref("upd")] == host_tip


# ---- T6: landed, for every way a host merges --------------------------------------------------


@pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd_git_settings"])
@pytest.mark.parametrize("how", ["merge", "squash", "rebase"])
def test_a_landed_branch_is_known_for_every_merge_method(world: World, how: str, odd: bool) -> None:
    """T6 (and T9): `open` refuses a branch the host has merged, however it merged it."""
    project(world)
    add_node(world, "feature/gone")
    if odd:
        world.odd_git_settings()
    assert person_pr(world, "open", "feature/gone")[0] == 0
    world.host_commit("src/unrelated.py", "u\n", "main moves first")
    world.git("fetch", "-q", "origin")
    host_branch(world, "gone", how)
    before = heads(world)
    code, out = person_pr(world, "open", "feature/gone")
    assert code == 5, out
    said = "" if how == "merge" else f" ({LANDED_HOW})"
    assert f"feature/gone has already landed on origin/main{said}; run: hyper_pr.py land" in out, (
        out
    )
    assert heads(world) == before
    code, out = pr(world, "status", tty=False)
    assert code == 0, out
    line = next((ln for ln in out.splitlines() if ln.startswith("hacf/pr/gone: ")), "")
    assert line.endswith("; landed" if how == "merge" else f"; landed ({LANDED_HOW})"), out


def test_a_squash_that_main_then_edited_is_still_landed(world: World) -> None:
    """T6: merging would conflict, but every change file of the branch is in main's tree."""
    project(world)
    add_node(world, "feature/edited")
    assert person_pr(world, "open", "feature/edited")[0] == 0
    host_branch(world, "edited", "squash")
    world.host_commit("src/node_feature_edited.py", "main edits the same file\n", "edit")
    code, out = person_pr(world, "open", "feature/edited")
    assert code == 5, out
    assert f"feature/edited has already landed on origin/main ({LANDED_HOW})" in out, out


def test_a_branch_that_has_not_landed_while_main_moved(world: World) -> None:
    """T6: main moved on, and the branch is not landed: `open` goes ahead."""
    project(world)
    tip = add_node(world, "feature/ahead")
    world.host_commit("src/other.py", "o\n", "main moves")
    code, out = person_pr(world, "open", "feature/ahead")
    assert code == 0 and "has already landed" not in out, out
    assert world.remote_refs()[slug_ref("ahead")] == tip


def test_status_lists_each_pull_request_branch(world: World) -> None:
    """MR 7: one line per `hacf/pr/*`: source, same tip or not, landed or not; nothing changes."""
    project(world)
    add_node(world, "feature/s1")
    add_node(world, "feature/s2")
    assert person_pr(world, "open", "feature/s1")[0] == 0
    assert person_pr(world, "open", "feature/s2")[0] == 0
    world.git("checkout", "-q", "feature/s1")
    world.commit("src/s1more.py", "m\n", "newer")
    world.git("checkout", "-q", "main")
    world.git("branch", "-f", "hacf/pr/s1", "feature/s1")
    before = unchanged(world)
    fetched = sha256(world.top / ".git" / "FETCH_HEAD")
    code, out = pr(world, "status", tty=False)
    lines = [ln for ln in out.splitlines() if "hacf/pr/" in ln]
    assert code == 0 and len(lines) == 2, out
    first = next(ln for ln in lines if "hacf/pr/s1" in ln)
    second = next(ln for ln in lines if "hacf/pr/s2" in ln)
    assert "feature/s1" in first and "differs" in first
    assert "feature/s2" in second and "same tip" in second and "not landed" in second
    assert "last fetch" in out
    assert unchanged(world) == before
    assert sha256(world.top / ".git" / "FETCH_HEAD") == fetched


# ---- T7: an unsettled conflict ----------------------------------------------------------------


def test_a_conflict_that_no_review_settles_is_refused(world: World) -> None:
    """T7 (MR 4.6): two branches edit one node; the first lands; the second is refused."""
    project(world)
    edit_beta(world, "feature/first", "orchestration_layer")
    edit_beta(world, "feature/second", "alpha_engine")
    # a conflict that already stands on the base does not block: the first goes up
    assert person_pr(world, "open", "feature/first")[0] == 0
    host_branch(world, "first", "merge")
    before = unchanged(world)
    code, out = person_pr(world, "open", "feature/second")
    assert code == 5, out
    assert "this branch brings a conflict that no review of it settles" in out, out
    assert "beta_store" in out and "apply-review" in out, out
    assert heads(world) == before[1]
    world.git("checkout", "-q", "feature/second")
    world.git("merge", "-q", "--no-edit", "origin/main")
    producer = world.git(
        "config", "--local", "--get", "branch.feature/second.hacf-producer"
    ).strip()
    patch = world.tmp / "patch.json"
    patch.write_text(
        json.dumps(
            {
                "beta_store": {
                    "edges": {"depends_on": ["alpha_engine"], "member_of": ["alpha_engine"]}
                }
            }
        ),
        encoding="utf-8",
    )
    done = ledger(
        world,
        "apply-review",
        "--patch",
        str(patch),
        "--slice",
        "S1",
        "--settles",
        f"{producer}/000001-set-edges",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", ".agents/ledger/changes")
    world.git("commit", "-q", "-m", "settle the conflict")
    world.git("checkout", "-q", "main")
    code, out = person_pr(world, "open", "feature/second")
    assert code == 0, out
    assert slug_ref("second") in world.remote_refs()


# ---- T8: abandon -------------------------------------------------------------------------------


def guarded(world: World) -> dict[str, str]:
    """What `abandon` must never touch: the ledger's `show`, the lore graph, the source branch."""
    show = ledger(world, "show").stdout
    return {
        "show": hashlib.sha256(show.encode()).hexdigest(),
        "lore": sha256(world.top / "lore_hypergraph.yml"),
        "ledger": sha256(world.top / LEDGER),
        "source": world.git("rev-parse", "refs/heads/feature/ab").strip(),
    }


def test_abandon_removes_both_branches(world: World) -> None:
    """T8: the remote and local branch, the state and the text are gone; nothing else moved."""
    project(world)
    add_node(world, "feature/ab")
    assert person_pr(world, "open", "feature/ab")[0] == 0
    assert slug_ref("ab") in world.remote_refs() and slug_ref("ab") in " ".join(heads(world))
    assert state_of(world, "ab").is_file()
    before = guarded(world)
    code, out = person_pr(world, "abandon", "feature/ab")
    assert code == 0, out
    assert slug_ref("ab") not in world.remote_refs()
    assert "hacf/pr/ab" not in " ".join(heads(world))
    assert not state_of(world, "ab").exists()
    assert not (world.top / ".agents/state/pr/ab.md").exists()
    assert guarded(world) == before
    assert "refs/heads/main" in world.remote_refs()


def test_abandon_takes_the_pull_request_name(world: World) -> None:
    """MR 9: `abandon hacf/pr/<slug>` works too."""
    project(world)
    add_node(world, "feature/ab")
    assert person_pr(world, "open", "feature/ab")[0] == 0
    assert slug_ref("ab") in world.remote_refs()
    code, out = person_pr(world, "abandon", "hacf/pr/ab")
    assert code == 0, out
    assert "hacf/pr/ab" not in " ".join(heads(world))
    assert slug_ref("ab") not in world.remote_refs()


def test_abandon_refuses_a_foreign_commit(world: World) -> None:
    """T8: the remote branch holds a commit the source lacks; it is named, and nothing changes."""
    project(world)
    add_node(world, "feature/ab")
    assert person_pr(world, "open", "feature/ab")[0] == 0
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "ab", "origin/hacf/pr/ab")
    world.commit("src/host_fix.py", "h\n", "fix made on the host", cwd=host)
    world._git(host, "push", "-q", "origin", "ab:hacf/pr/ab")
    before = unchanged(world)
    files = {p: sha256(world.top / p) for p in (".agents/state/pr/ab.json",)}
    code, out = person_pr(world, "abandon", "feature/ab")
    assert code == 5 and "fix made on the host" in out, out
    assert unchanged(world) == before
    assert {p: sha256(world.top / p) for p in files} == files


def test_abandon_after_a_fast_forward_leaves_the_branch_for_the_host(world: World) -> None:
    """T8 (P391): the remote branch is at main's tip: local clean-up, remote untouched, exit 1."""
    project(world)
    add_node(world, "feature/ab")
    assert person_pr(world, "open", "feature/ab")[0] == 0
    host_branch(world, "ab", "rebase")  # main has not moved: a fast-forward
    assert world.remote_refs()[slug_ref("ab")] == world.remote_refs()["refs/heads/main"]
    world.git("checkout", "-q", "feature/ab")
    world.commit("src/after.py", "a\n", "work after the merge")
    world.git("checkout", "-q", "main")
    # reusing the slug: refused, and the message says what to do; nothing moves
    before = heads(world)
    code, out = person_pr(world, "open", "feature/ab")
    assert code == 5, out
    assert (
        "run hyper_pr.py abandon feature/ab, then delete hacf/pr/ab on the host; or use a new slug"
        in out
    ), out
    assert heads(world) == before
    remote_before = world.remote_refs()
    code, out = person_pr(world, "abandon", "feature/ab")
    assert code == 1, out
    assert "delete hacf/pr/ab on the host" in out
    assert world.remote_refs() == remote_before
    assert "hacf/pr/ab" not in " ".join(heads(world))
    assert not state_of(world, "ab").exists()
    assert not (world.top / ".agents/state/pr/ab.md").exists()
    code, out = person_pr(world, "open", "feature/ab")
    assert code == 5, out
    assert "then delete hacf/pr/ab on the host; or use a new slug" in out, out


def test_abandon_a_branch_the_host_made_without_commits(world: World) -> None:
    """T8 (C2): a host-made branch at main's tip, with a local `hacf/pr/<slug>`."""
    project(world)
    tip = add_node(world, "feature/ab")
    world.git("branch", "hacf/pr/ab", tip)
    state = state_of(world, "ab")
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"source": "feature/ab", "pushed": None}), encoding="utf-8")
    world.host_push("hacf/pr/ab", world.remote_refs()["refs/heads/main"])
    remote_before = world.remote_refs()
    code, out = person_pr(world, "abandon", "feature/ab")
    assert code == 1 and "delete hacf/pr/ab on the host" in out, out
    assert world.remote_refs() == remote_before
    assert "hacf/pr/ab" not in " ".join(heads(world))
    assert not state.exists()


def test_abandon_with_nothing_to_abandon(world: World) -> None:
    """MR 9: no branch anywhere is a refusal, not a success."""
    project(world)
    world.git("branch", "feature/none", "main")
    code, out = person_pr(world, "abandon", "feature/none")
    assert code == 5, out
