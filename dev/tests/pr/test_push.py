"""`hyper_pr.push_branch` and `delete_branch` (v0617 slice 06, OPR.99.0.32.6).

Every repository is a temporary `git init` under `tmp_path` and every remote is a local bare
repository there (see conftest.py). A `git` wrapper first on PATH logs the product's own calls,
so a test can say that no `git push` ran. Nothing here contacts a host.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import stat
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

import hyper_data
import hyper_pr
import pytest
import yaml
from hyper_pr import NeedsHostBranch, NotKnown, Refused

if TYPE_CHECKING:
    from conftest import World

REPO_ROOT = Path(__file__).resolve().parents[3]

SENTENCE = "it is not known that the push arrived; run the same command again"
BRANCH = "hacf/pr/work"
REF = f"refs/heads/{BRANCH}"


def push(world: World, branch: str = BRANCH, **kw) -> str:
    """`push_branch` on the project clone and the remote called origin."""
    return hyper_pr.push_branch(world.top, "origin", branch, **kw)


def pushes(shim) -> list[str]:
    """The `git push` calls the product made."""
    return shim.calls("push")


# ---- T1: refused before git runs ------------------------------------------------------------

BAD_BRANCHES = [
    "main",
    "feature/x",
    "swimlane/x",
    "hacf/pr/../x",
    "hacf/pr/A",
    "hacf/pr/",
    "hacf/pr/-x",
    "hacf/pr/x:main",
    "+hacf/pr/x",
    "hacf/pr/x y",
    "hacf/pr/x\n",
    "hacf/pr/" + "a" * 64,
    "refs/heads/hacf/pr/x",
    "refs/tags/v1.0.0",
    "v1.0.0",
    "--all",
    "",
]


@pytest.mark.parametrize("name", BAD_BRANCHES, ids=repr)
def test_t1_a_bad_branch_is_refused_before_git_runs(world: World, name: str) -> None:
    """T1: only `hacf/pr/<slug>` is legal, and no git command runs for anything else."""
    world.branch("work")
    shim = world.shim()
    with pytest.raises(Refused):
        push(world, name)
    with pytest.raises(Refused):
        hyper_pr.delete_branch(world.top, "origin", name, "0" * 40)
    assert shim.calls() == []


def test_t1_the_longest_slug_is_legal(world: World) -> None:
    """T1: 63 characters pass the slug rule, so the matcher is not stricter than its contract."""
    slug = "a" + "b-" * 31
    assert len(slug) == 63
    world.branch(slug)
    assert push(world, f"hacf/pr/{slug}") == "pushed"


@pytest.mark.parametrize("remote", ["--all", "", "nowhere", "file:///nowhere.git", "origin/x"])
def test_t1_a_remote_that_is_not_a_configured_name_is_refused(world: World, remote: str) -> None:
    """T1: a URL, a flag or an unknown name is no remote; the real URL is refused too."""
    world.branch("work")
    shim = world.shim()
    before = world.remote_refs()
    for name in (remote, world.url):
        with pytest.raises(Refused):
            hyper_pr.push_branch(world.top, name, BRANCH)
    assert pushes(shim) == [] and world.remote_refs() == before


def test_t1_a_remote_with_two_push_urls_is_refused(world: World) -> None:
    """T1: one name, two destinations: nothing is pushed, to either."""
    world.branch("work")
    second = world.second_remote()
    world.git("remote", "set-url", "--add", "--push", "origin", world.url)
    world.git("remote", "set-url", "--add", "--push", "origin", str(second))
    shim = world.shim()
    with pytest.raises(Refused, match="exactly one push URL"):
        push(world)
    assert pushes(shim) == [] and REF not in world.remote_refs()


def test_t1_there_must_be_a_local_branch(world: World) -> None:
    """T1: a legal name with no local branch is refused, not pushed."""
    shim = world.shim()
    with pytest.raises(Refused, match="no local branch"):
        push(world, "hacf/pr/ghost")
    assert pushes(shim) == []


# ---- T2: the hook must be ours --------------------------------------------------------------


def _hook_absent(world: World) -> None:
    (world.top / ".git" / "hooks" / "pre-push").unlink()


def _hook_not_executable(world: World) -> None:
    (world.top / ".git" / "hooks" / "pre-push").chmod(0o644)


def _hook_one_byte(world: World) -> None:
    path = world.top / ".git" / "hooks" / "pre-push"
    path.write_bytes(path.read_bytes() + b"#")


def _hooks_path_empty(world: World) -> None:
    empty = world.tmp / "no-hooks"
    empty.mkdir()
    world.git("config", "--local", "core.hooksPath", str(empty))


def _hook_is_lfs(world: World) -> None:
    path = world.top / ".git" / "hooks" / "pre-push"
    path.write_text('#!/bin/sh\ngit lfs pre-push "$@"\n', encoding="utf-8")


@pytest.mark.parametrize(
    "spoil",
    [_hook_absent, _hook_not_executable, _hook_one_byte, _hooks_path_empty, _hook_is_lfs],
    ids=lambda f: f.__name__.removeprefix("_"),
)
def test_t2_a_hook_that_is_not_the_kits_refuses_the_push(world: World, spoil) -> None:
    """T2: absent, not executable, one byte off, hooksPath elsewhere, an LFS hook: all refused."""
    world.branch("work")
    spoil(world)
    shim = world.shim()
    before = world.remote_refs()
    with pytest.raises(Refused, match=re.escape(hyper_pr.REFRESH)):
        push(world)
    with pytest.raises(Refused, match=re.escape(hyper_pr.REFRESH)):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, "0" * 40)
    assert pushes(shim) == [] and world.remote_refs() == before


def test_t2_the_refresh_command_is_the_one_stale_hooks_prints(world: World) -> None:
    """T2: the text this module repeats is the text `hyper_data.stale_hooks` prints."""
    _hook_one_byte(world)
    lines = [ln for ln in hyper_data.stale_hooks(world.top) if "pre-push" in ln]
    assert len(lines) == 1 and hyper_pr.REFRESH in lines[0]


# ---- T3, T11: pushed, then equal --------------------------------------------------------------


def _t3_pushed_then_equal(world: World) -> None:
    tip = world.branch("work")
    shim = world.shim()
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == tip
    assert len(pushes(shim)) == 1
    assert push(world) == "equal"
    assert len(pushes(shim)) == 1, "the second call pushed again"


def test_t3_pushed_then_equal_with_no_second_push(world: World) -> None:
    """T3: the second call asks, finds the tip, and runs no `git push`."""
    _t3_pushed_then_equal(world)


def test_t3_a_push_url_that_is_another_repository(world: World) -> None:
    """T3: `pushurl` sends the push elsewhere; the question goes there too."""
    tip = world.branch("work")
    other = world.second_remote()
    world.git("config", "--local", "remote.origin.pushurl", str(other))
    shim = world.shim()
    assert push(world) == "pushed"
    assert world._git(other, "rev-parse", REF).strip() == tip
    assert REF not in world.remote_refs(), "the fetch URL's repository got the branch"
    assert push(world) == "equal"
    assert len(pushes(shim)) == 1


def test_t3_a_hidden_url_is_never_printed(world: World, capfd) -> None:
    """MR 4: the push URL can hold a credential, so no error or return value names it."""
    world.branch("work")
    world.git("config", "--local", "remote.origin.pushurl", "file:///nowhere/sekret-token.git")
    with pytest.raises(NotKnown) as caught:
        push(world)
    assert "sekret" not in str(caught.value) and "nowhere" not in str(caught.value)


def test_t3_advancing_a_pushed_branch_is_a_fast_forward(world: World) -> None:
    """MR 4: a remote tip that is an ancestor of the local one is pushed past, not refused."""
    world.branch("work")
    assert push(world) == "pushed"
    world.git("checkout", "-q", BRANCH)
    new = world.commit("more.txt", "more\n")
    world.git("checkout", "-q", "main")
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == new


# ---- T4 (F17): no tag, no submodule recursion -------------------------------------------------


def test_t4_follow_tags_and_submodule_recurse_send_one_branch(world: World, tmp_path: Path) -> None:
    """T4: `push.followTags=true`, an annotated tag on the tip and `submodule.recurse=true`."""
    tip = world.branch("work")
    world.git("config", "--local", "push.followTags", "true")
    world.git("config", "--local", "submodule.recurse", "true")
    world.git("tag", "-a", "v9.9.9", "-m", "release", tip)
    shim = world.shim()
    assert push(world) == "pushed"
    assert set(world.remote_refs()) == {"refs/heads/main", REF}
    (argv,) = pushes(shim)
    assert argv == f"push --no-follow-tags --recurse-submodules=no origin {REF}:{REF}"
    (tmp_path / "t4-argv.txt").write_text(f"git {argv}\n", encoding="utf-8")


# ---- T5, T11: never overwrite ----------------------------------------------------------------


def _t5_remote_has_a_commit_local_lacks(world: World) -> None:
    world.branch("work")
    # Another person's commit on the remote branch: the project clone has never fetched it.
    world.git("checkout", "-q", "-b", "theirs", "main")
    theirs = world.commit("theirs.txt", "theirs\n")
    world.git("checkout", "-q", "main")
    world.host_push(BRANCH, theirs)
    world.git("branch", "-D", "theirs")
    world.git("prune", "--expire=now")  # the commit is now unknown here
    shim = world.shim()
    with pytest.raises(Refused, match="not an ancestor"):
        push(world)
    assert world.remote_refs()[REF] == theirs
    assert pushes(shim) == []


def _t5_diverged(world: World) -> None:
    world.branch("work")
    world.git("checkout", "-q", "-b", "theirs", "main")
    theirs = world.commit("theirs.txt", "theirs\n")
    world.git("checkout", "-q", "main")
    world.host_push(BRANCH, theirs)  # known here, but not an ancestor of the local branch
    shim = world.shim()
    with pytest.raises(Refused, match="not an ancestor"):
        push(world)
    assert world.remote_refs()[REF] == theirs
    assert pushes(shim) == []


def test_t5_a_remote_commit_the_local_branch_lacks_is_not_overwritten(world: World) -> None:
    """T5: the remote's tip is unknown here: refused, and the remote is as it was."""
    _t5_remote_has_a_commit_local_lacks(world)


def test_t5_a_diverged_branch_is_not_overwritten(world: World) -> None:
    """T5: the remote's tip is known here but is not an ancestor: refused."""
    _t5_diverged(world)


def test_t11_t3_and_t5_after_odd_git_settings(world: World, tmp_path: Path) -> None:
    """T11: the same answers with the settings that change a careless git call."""
    world.odd_git_settings()
    _t3_pushed_then_equal(world)


def test_t11_t5_unknown_tip_after_odd_git_settings(world: World) -> None:
    """T11: T5's first case, with the odd settings."""
    world.odd_git_settings()
    _t5_remote_has_a_commit_local_lacks(world)


def test_t11_t5_diverged_after_odd_git_settings(world: World) -> None:
    """T11: T5's second case, with the odd settings."""
    world.odd_git_settings()
    _t5_diverged(world)


# ---- T6: a refusal and a time limit -----------------------------------------------------------


def test_t6_a_remote_that_refuses_raises_the_sentence(world: World, monkeypatch) -> None:
    """T6: git exits non-zero, `ls-remote` finds nothing: not known to have arrived."""
    world.branch("work")
    monkeypatch.setenv("PR_REFUSE", "1")
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    assert REF not in world.remote_refs()
    monkeypatch.delenv("PR_REFUSE")
    assert push(world) == "pushed"


def test_t6_a_slow_pre_receive_ends_with_its_process_group(
    world: World, monkeypatch, tmp_path: Path
) -> None:
    """T6: past a one-second limit the whole group ends; a second call then finishes."""
    world.branch("work")
    pidfile = tmp_path / "pre-receive.pid"
    monkeypatch.setenv("PR_SLEEP", "30")
    monkeypatch.setenv("PR_PIDFILE", str(pidfile))
    started = time.monotonic()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world, timeout=1)
    assert time.monotonic() - started < 15
    pid = int(pidfile.read_text(encoding="utf-8"))
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("the hook's process outlived the time limit")
    assert REF not in world.remote_refs()
    monkeypatch.delenv("PR_SLEEP")
    assert push(world) == "pushed"


# ---- T12-T14 (P388): a rewritten URL, a symref, git's own stderr ------------------------------


def test_t12_a_push_url_that_insteadof_rewrites_again_is_refused(world: World) -> None:
    """T12: `ls-remote` would ask another repository than the push goes to: Refused, both named."""
    world.branch("work")
    other = world.second_remote()
    # The audit's setup: the push URL is `remote.git` (by pushInsteadOf), and asking `ls-remote`
    # about it rewrites it again (by insteadOf) to `other.git`.
    world.git("remote", "set-url", "origin", "probe:x")
    world.git("config", "--local", f"url.{world.url}.pushInsteadOf", "probe:x")
    world.git("config", "--local", f"url.{other}.insteadOf", world.url)
    assert world.git("remote", "get-url", "--push", "origin").strip() == world.url
    shim = world.shim()
    with pytest.raises(Refused) as caught:
        push(world)
    assert world.url in str(caught.value) and str(other) in str(caught.value)
    assert shim.calls("ls-remote") == [f"ls-remote --get-url -- {world.url}"]
    assert pushes(shim) == [] and REF not in world.remote_refs()
    with pytest.raises(Refused):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, "0" * 40)
    assert pushes(shim) == []


def test_t12_a_credential_in_either_url_is_not_printed() -> None:
    """The message names both URLs and leaves out a `user:password@` part."""
    assert "s3cret" not in hyper_pr._hide("https://tj:s3cret@host.invalid/x.git")
    assert hyper_pr._hide("https://tj:s3cret@host.invalid/x.git") == "https://host.invalid/x.git"
    assert hyper_pr._hide("/tmp/x.git") == "/tmp/x.git"


PROTOCOLS = ["0", "1", "2"]


def _protocol(world: World, version: str) -> None:
    """The client's protocol, in the probe clone's own config (never the user's)."""
    world.git("config", "--local", "protocol.version", version)


@pytest.mark.parametrize("version", PROTOCOLS)
@pytest.mark.parametrize("target", ["main", "other"])
def test_t13a_a_remote_ref_that_is_a_symref_is_refused_before_the_push(
    world: World, target: str, version: str
) -> None:
    """T13 (a): the remote's `hacf/pr/work` points at `main` (or another branch); nothing moves."""
    _protocol(world, version)
    world.branch("work")
    world.git("checkout", "-q", "-b", "side", "main")
    other = world.commit("side.txt", "side\n", "side")
    world.git("checkout", "-q", "main")
    world.host_push("other", other)
    world.git("symbolic-ref", REF, f"refs/heads/{target}", cwd=world.bare)
    before = world.remote_refs()
    shim = world.shim()
    with pytest.raises(Refused, match="symbolic ref"):
        push(world)
    assert pushes(shim) == [] and world.remote_refs() == before
    asked = [c for c in shim.calls() if "--symref" in c.split()]
    assert asked and all(c.startswith("-c protocol.version=2 ls-remote") for c in asked)
    with pytest.raises(Refused, match="symbolic ref"):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, before[f"refs/heads/{target}"])
    assert pushes(shim) == [] and world.remote_refs() == before


@pytest.mark.parametrize("version", PROTOCOLS)
def test_t13b_a_remote_branch_at_mains_tip_is_refused_on_every_protocol(
    world: World, version: str, monkeypatch
) -> None:
    """T13 (b): an ordinary branch at main's tip (what a link shows on protocol 0 or 1)."""
    _protocol(world, version)
    world.branch("work")
    world.host_push(BRANCH, world.git("rev-parse", "main").strip())
    # A server that falls back to protocol 0 whatever the client asks: the option is not sent.
    monkeypatch.setattr(hyper_pr, "PROTOCOL", (), raising=False)
    before = world.remote_refs()
    shim = world.shim()
    with pytest.raises(Refused, match=r"already points at main's commit.*new slug"):
        push(world)
    assert pushes(shim) == [] and world.remote_refs() == before


@pytest.mark.parametrize("version", PROTOCOLS)
def test_t13b_a_link_to_main_on_a_server_that_falls_back_is_refused(
    world: World, version: str, monkeypatch
) -> None:
    """T13 (a)+(b): the audit's probe, with the symref hidden as it is on protocol 0 or 1."""
    _protocol(world, version)
    world.branch("work")
    world.git("symbolic-ref", REF, "refs/heads/main", cwd=world.bare)
    monkeypatch.setattr(hyper_pr, "PROTOCOL", (), raising=False)
    shim = world.shim()
    main_before = world.remote_refs()["refs/heads/main"]
    with pytest.raises(Refused):
        push(world)
    assert pushes(shim) == [] and world.remote_refs()["refs/heads/main"] == main_before


@pytest.mark.parametrize("version", PROTOCOLS)
def test_t13b_a_record_repo_with_the_host_made_branch_at_mains_tip_is_not_refused(
    world: World, version: str, monkeypatch
) -> None:
    """T13 (b), P390: beside an accepted-published record the host's branch at main passes."""
    _protocol(world, version)
    anchor, tip = _record_world(world)
    world.host_push(BRANCH, anchor)
    assert world.remote_refs()[REF] == world.remote_refs()["refs/heads/main"]
    monkeypatch.setattr(hyper_pr, "PROTOCOL", (), raising=False)
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == tip


@pytest.mark.parametrize("version", PROTOCOLS)
def test_t13c_a_main_that_moves_during_the_push_is_never_pushed(world: World, version: str) -> None:
    """T13 (c): the remote's `post-receive` commits to `main`; the call fails and says so."""
    _protocol(world, version)
    tip = world.branch("work")
    post = world.bare / "hooks" / "post-receive"
    post.write_text(f"#!/bin/sh\ngit update-ref refs/heads/main {tip}\n", encoding="utf-8")
    post.chmod(post.stat().st_mode | stat.S_IXUSR)
    try:
        result = push(world)
    except Exception as exc:  # noqa: BLE001 - the type is checked by name below
        assert type(exc).__name__ == "MainMoved" and "main moved during the push" in str(exc)
    else:
        pytest.fail(f"push_branch returned {result!r} although main moved during the push")
    assert world.remote_refs()["refs/heads/main"] == tip


def test_t13_a_remote_without_main_or_head_skips_the_comparison(world: World) -> None:
    """A remote that has neither `main` nor `HEAD` still takes a first push."""
    world.branch("work")
    bare = world.second_remote("empty.git")
    world.git("remote", "set-url", "origin", str(bare))
    assert push(world) == "pushed"


def _git_stderr(world: World, *args: str) -> str:
    """What real git writes to stderr for `args` in the project clone."""
    done = subprocess.run(
        [shutil.which("git") or "git", *args],
        cwd=world.top,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0 and done.stderr
    return done.stderr


def _heard(capfd) -> str:
    shown = capfd.readouterr()
    return shown.err


def test_t14_the_first_ls_remote_shows_gits_stderr(world: World, tmp_path: Path, capfd) -> None:
    """T14, the leg that was red on it1: a missing remote repository, git's text byte for byte."""
    world.branch("work")
    gone = tmp_path / "missing.git"
    world.git("remote", "set-url", "origin", str(gone))
    want = _git_stderr(world, "ls-remote", "--symref", "--", str(gone), REF)
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    assert want in _heard(capfd)


def test_t14_the_ssh_passphrase_case_shows_the_ssh_text(
    world: World, tmp_path: Path, capfd
) -> None:
    """T14: the audit's case. A fake `core.sshCommand` says what ssh would; no host is contacted."""
    world.branch("work")
    fake = tmp_path / "fake-ssh"
    fake.write_text(
        "#!/bin/sh\necho 'fake-ssh: Permission denied (publickey).' >&2\nexit 255\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    world.git("config", "--local", "core.sshCommand", str(fake))
    world.git("remote", "set-url", "origin", "ssh://git@host.invalid/x.git")
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    assert "fake-ssh: Permission denied (publickey)." in _heard(capfd)
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, "0" * 40)
    assert "fake-ssh: Permission denied (publickey)." in _heard(capfd)


def test_t14_a_call_before_the_ls_remote_shows_gits_stderr(world: World, capfd) -> None:
    """T14 (stands in for the `--get-url` leg, see the report): a bad config fails `git remote`."""
    world.branch("work")
    config = world.top / ".git" / "config"
    config.write_text(
        config.read_text(encoding="utf-8") + '[url "a"]\n\tinsteadOf\n', encoding="utf-8"
    )
    capfd.readouterr()
    with pytest.raises(Refused, match=r"git remote failed"):
        push(world)
    assert "missing value for 'url.a.insteadof'" in _heard(capfd)


def test_t14_the_push_shows_the_hooks_text(world: World, monkeypatch, capfd) -> None:
    """T14: the push's own stderr (the remote's refusal) reaches the user."""
    world.branch("work")
    monkeypatch.setenv("PR_REFUSE", "1")
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    assert "refused by the fixture" in _heard(capfd)


def test_t14_the_second_ls_remote_shows_gits_stderr(world: World, tmp_path: Path, capfd) -> None:
    """T14: the push lands and the repository then vanishes; the second `ls-remote` fails aloud."""
    world.branch("work")
    moved = tmp_path / "moved.git"
    post = world.bare / "hooks" / "post-receive"
    post.write_text(f'#!/bin/sh\ncd /\nmv "{world.bare}" "{moved}"\n', encoding="utf-8")
    post.chmod(post.stat().st_mode | stat.S_IXUSR)
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    assert "does not appear to be a git repository" in _heard(capfd)
    assert REF in {
        line.split(" ", 1)[1]
        for line in world._git(
            moved, "for-each-ref", "--format=%(objectname) %(refname)"
        ).splitlines()
    }


# ---- T7: delete with a lease ------------------------------------------------------------------


def test_t7_an_old_expected_sha_is_refused_and_the_branch_stays(world: World) -> None:
    """T7: a commit arrived after the caller looked: nothing is deleted."""
    old = world.branch("work")
    assert push(world) == "pushed"
    world.git("checkout", "-q", BRANCH)
    new = world.commit("more.txt", "more\n")
    world.git("checkout", "-q", "main")
    assert push(world) == "pushed"
    shim = world.shim()
    with pytest.raises(Refused, match="not at the expected"):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, old)
    assert world.remote_refs()[REF] == new and pushes(shim) == []


def test_t7_the_delete_carries_the_lease_and_the_branch_goes(world: World) -> None:
    """MR 5: the one lease in HACF is on the deletion; an absent branch is `absent`."""
    tip = world.branch("work")
    assert hyper_pr.delete_branch(world.top, "origin", BRANCH, tip) == "absent"
    assert push(world) == "pushed"
    shim = world.shim()
    assert hyper_pr.delete_branch(world.top, "origin", BRANCH, tip) == "deleted"
    (argv,) = pushes(shim)
    assert argv == (
        f"push --no-follow-tags --recurse-submodules=no --force-with-lease={REF}:{tip} "
        f"origin :{REF}"
    )
    assert REF not in world.remote_refs()


def test_t7_a_lease_that_is_not_a_full_commit_id_is_refused(world: World) -> None:
    """MR 5: an abbreviation or a ref name is no lease value."""
    tip = world.branch("work")
    assert push(world) == "pushed"
    for bad in (tip[:10], "main", "", tip.upper()):
        with pytest.raises(Refused):
            hyper_pr.delete_branch(world.top, "origin", BRANCH, bad)
    assert REF in world.remote_refs()


# ---- T15 (P391): delete_branch never deletes or moves the remote's main ------------------------

DELETE_REFUSED = r"(does not delete the remote branch.*points at main's commit|symbolic ref)"


def _fallback_server(world: World) -> str:
    """Make `origin` a server that falls back to protocol 0, with no monkeypatch of hyper_pr.

    The clone's own config points `core.sshCommand` at a script under tmp_path that runs the
    requested git service locally on the bare remote with `GIT_PROTOCOL` unset, so the server
    never hears that the client asked for protocol 2.
    """
    script = world.tmp / "fake-ssh"
    script.write_text(
        '#!/bin/sh\nfor a; do last="$a"; done\nunset GIT_PROTOCOL\nexec sh -c "$last"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    world.git("config", "--local", "core.sshCommand", str(script))
    world.git("config", "--local", "ssh.variant", "simple")
    url = f"ssh://probe.invalid{world.bare}"
    world.git("remote", "set-url", "origin", url)
    return url


def _recipe_falls_back(world: World, url: str) -> None:
    """The recipe is real only if protocol 2 is not spoken through it: no symref is announced."""
    out = world.git("-c", "protocol.version=2", "ls-remote", "--symref", url, REF, "HEAD")
    assert f"ref: refs/heads/main\t{REF}" not in out


def _t15_refused(world: World, tip: str) -> None:
    """The delete is refused before any push; `main` and the branch are as they were."""
    before = world.remote_refs()
    shim = world.shim()
    with pytest.raises(Refused, match=DELETE_REFUSED):
        hyper_pr.delete_branch(world.top, "origin", BRANCH, tip)
    assert pushes(shim) == []
    after = world.remote_refs()
    assert after == before and after["refs/heads/main"] == tip and REF in after


@pytest.mark.parametrize("version", ["0", "1"])
def test_t15a_a_link_to_main_on_a_server_that_falls_back_is_not_deleted(
    world: World, version: str
) -> None:
    """T15 (a): on a real fallback server the link shows main's tip; main must survive."""
    _protocol(world, version)
    world.branch("work")
    url = _fallback_server(world)
    world.git("symbolic-ref", REF, "refs/heads/main", cwd=world.bare)
    _recipe_falls_back(world, url)
    _t15_refused(world, world.remote_refs()["refs/heads/main"])


def test_t15b_a_link_to_main_over_file_is_not_deleted(world: World) -> None:
    """T15 (b): protocol 2 sees the symref."""
    _protocol(world, "2")
    world.branch("work")
    world.git("remote", "set-url", "origin", f"file://{world.bare}")
    world.git("symbolic-ref", REF, "refs/heads/main", cwd=world.bare)
    _t15_refused(world, world.remote_refs()["refs/heads/main"])


@pytest.mark.parametrize("server", ["file", "fallback"])
def test_t15c_a_fast_forward_merged_branch_is_not_deleted(world: World, server: str) -> None:
    """T15 (c): the branch and main are at one tip, as after a fast-forward merge."""
    world.branch("work")
    assert push(world) == "pushed"
    world.host(BRANCH, "rebase")
    tip = world.remote_refs()["refs/heads/main"]
    assert world.remote_refs()[REF] == tip
    if server == "fallback":
        _recipe_falls_back(world, _fallback_server(world))
    else:
        world.git("remote", "set-url", "origin", f"file://{world.bare}")
    _t15_refused(world, tip)


def test_t15d_the_host_made_branch_beside_a_record_is_not_deleted(world: World) -> None:
    """T15 (d): no C2 exemption; the record that lets a push through does not let a delete."""
    anchor, _tip = _record_world(world)
    world.host_push(BRANCH, anchor)
    _t15_refused(world, anchor)


# ---- T8 (C2): the first push beside an accepted-published record --------------------------------


def _record_world(world: World) -> tuple[str, str]:
    """The project adopts a record for the remote; returns (the anchor, the branch's tip)."""
    from test_accepted_published import record
    from test_commit_check import HACF_YML, SOURCES, blob
    from test_sources_schema import doc

    url = f"file://{world.bare}"
    world.git("remote", "set-url", "origin", url)
    anchor = world.host_commit("data/a.xyz", blob(1), "data")
    oid = world.git("rev-parse", f"{anchor}:data/a.xyz").strip()
    world.git("checkout", "-q", "-b", BRANCH, "main")
    world.commit(HACF_YML, yaml.safe_dump({"data": {"paths": ["data/**"]}}), "config")
    entry = record([oid], anchor, [url])
    world.commit(SOURCES, yaml.safe_dump(doc(entry), sort_keys=False), "sources")
    tip = world.commit("notes.txt", "n\n", "an ordinary change")
    world.git("checkout", "-q", "main")
    return anchor, tip


def test_t8_a_new_branch_beside_a_record_needs_the_host_to_make_it(world: World) -> None:
    """T8: no push runs; after the host makes the branch an ordinary change passes."""
    anchor, tip = _record_world(world)
    shim = world.shim()
    before = world.remote_refs()
    with pytest.raises(NeedsHostBranch) as caught:
        push(world)
    assert str(caught.value) == (
        f"create the branch {BRANCH} from main on the host first, then run this again"
    )
    assert pushes(shim) == [] and world.remote_refs() == before
    # The host makes the branch at main's tip (the anchor); then the change is an ordinary one.
    world.host_push(BRANCH, anchor)
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == tip


def test_t8_a_guarded_blob_is_still_refused_by_the_real_hook(world: World, capfd) -> None:
    """T8: the guard, the hook and the record do not change: a new data blob is refused."""
    from test_commit_check import blob

    anchor, _tip = _record_world(world)
    world.host_push(BRANCH, anchor)
    world.git("checkout", "-q", BRANCH)
    world.commit("data/b.xyz", blob(2), "an unlisted data file")
    world.git("checkout", "-q", "main")
    capfd.readouterr()
    with pytest.raises(NotKnown, match=re.escape(SENTENCE)):
        push(world)
    shown = capfd.readouterr()
    assert "PUSH BLOCKED" in shown.out + shown.err and "data/b.xyz" in shown.out + shown.err
    assert world.remote_refs()[REF] == anchor


# ---- T10: no other `git push` in HACF ---------------------------------------------------------

# Every existing hit, by file and the exact text of its line, with how many such lines the file
# has: a tool name in a deny list (hyper_executors.py), and the state store's own `main:main` push,
# a different repository from any project's (hacf-state.py: the argv, its dispatch and its error
# text, and its verb's parser line). The count is pinned, so a second `"push",` line in
# hacf-state.py fails.
KNOWN_HITS = Counter(
    {
        (".agents/scripts/hyper_executors.py", '"Bash(git push *)",'): 1,
        ("openrig/hacf/bin/hacf-state.py", '"push",'): 1,
        ("openrig/hacf/bin/hacf-state.py", 'if args.verb == "push":'): 1,
        (
            "openrig/hacf/bin/hacf-state.py",
            "pusher = verbs.add_parser("
            '"push", help="push one snapshot commit to the remote\'s main")',
        ): 1,
        ("openrig/hacf/bin/hacf-state.py", 'raise Usage(f"git push failed (exit {code})")'): 1,
    }
)
# git's global options may sit between `git` and the verb: `-C <dir>`, `-c <k=v>`, an option that
# takes a value (`--git-dir=<d>` or `--git-dir <d>`), or a flag (`--no-pager`, `-p`). The verb may
# be quoted.
_VALUE = r"""(?:"[^"]*"|'[^']*'|[^\s"']+)"""
PUSH_TEXT = re.compile(
    r"\bgit\b(?:\s+(?:-[Cc]\s+" + _VALUE + r"|--(?:git-dir|work-tree|namespace|config-env"
    r"|super-prefix|attr-source)(?:=\S+|\s+" + _VALUE + r")|--?[A-Za-z][A-Za-z-]*(?:=\S+)?))*"
    r"""\s+["']?push\b"""
)


def push_hits(name: str, text: str) -> list[str]:
    """The text of each line of one file that spells a push, one entry per line, in order.

    `git push` in any text (a comment, a docstring, a message), with git's global options between
    the two words or a quoted verb, and, in Python, a string whose decoded value is `push` or
    holds `git<space>push` (so a tab between the words counts), found by the parser and not by a
    pattern over the raw line. Two identical lines are two entries.
    """
    lines = text.splitlines()
    hit_lines = {i for i, line in enumerate(lines) if PUSH_TEXT.search(line)}
    if name.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            tree = None
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value == "push" or PUSH_TEXT.search(node.value):
                    hit_lines.add(node.lineno - 1)
    return [lines[i].strip() for i in sorted(hit_lines)]


def drift(found: Counter, known: Counter) -> list[str]:
    """How `found` differs from the pinned `known`: a new hit, a missing one, a changed count."""
    return [
        f"{rel}: {text!r} x{found[(rel, text)]}, pinned x{known[(rel, text)]}"
        for rel, text in sorted(set(found) | set(known))
        if found[(rel, text)] != known[(rel, text)]
    ]


@pytest.mark.parametrize(
    "name, text",
    [
        ("x.py", 'subprocess.run(["git", "push", "origin"])'),
        ("x.py", "subprocess.run('git push origin')"),
        ("x.py", "run('git   push')"),
        ("x.py", '_git(top, "push", "-q")'),
        ("x.py", 'os.system("git\\tpush")'),
        ("x.py", '    "git push -q",'),
        ("x.py", "args = (\n    'push',\n)"),
        ("x.py", '"""\ngit push\n"""'),
        # P388 (2): git's global options before the verb, and a quoted verb.
        ("x.py", 'subprocess.run(["git", "-C", d, "push", "origin"])'),
        ("x.py", 'subprocess.run("git -C /x push origin", shell=True)'),
        ("x.py", 'os.system(f"git -C {d} push origin")'),
        ("x.py", 'os.system("git --no-pager push")'),
        ("x.py", 'subprocess.run(["git", "-c", "a=b", "push"])'),
        ("x.py", 'os.system("git --git-dir=/x/.git push")'),
        ("x.py", 'os.system("git --git-dir /x/.git -c a=b push")'),
        ("x.sh", 'git -C "$dir" push origin x'),
        ("x.sh", 'git -C "my dir" push origin x'),
        ("x.sh", "git -c a=b push origin x"),
        ("x.sh", "git --no-pager push origin x"),
        ("x.sh", 'git "push" origin x'),
        ("x.sh", "git 'push' origin x"),
        ("x.sh", "git -p push"),
    ],
)
def test_t10_the_matcher_finds_every_form_it_claims(name: str, text: str) -> None:
    """The search itself: argv lists, shell strings and files, options before the verb, quotes."""
    assert push_hits(name, text), text


@pytest.mark.parametrize(
    "text",
    ['print("pushed")', "# pull and fetch", '"pushover"', "git pull origin x", "git -C d status"],
)
def test_t10_the_matcher_ignores_other_words(text: str) -> None:
    """The search does not flag words that only contain `push`, or another git verb."""
    assert push_hits("x.py", text) == []


def test_t10_a_second_identical_line_counts_twice() -> None:
    """Identical lines are two hits, and a second `"push",` in hacf-state.py breaks the pin."""
    rel = "openrig/hacf/bin/hacf-state.py"
    src = (
        'a = ["git",\n    "push",\n    "origin"]\n'
        'b = [\n    "git",\n    "push",\n    "--force",\n    "origin",\n]\n'
    )
    hits = push_hits(rel, src)
    assert hits.count('"push",') == 2
    found = Counter({(rel, h): hits.count(h) for h in hits})
    assert drift(found, KNOWN_HITS) != []
    assert drift(KNOWN_HITS, KNOWN_HITS) == []


def test_t10_no_other_code_pushes() -> None:
    """T10: `.agents/scripts/**` and `openrig/hacf/bin/**` hold exactly the pinned pushes."""
    found: Counter = Counter()
    for root in (REPO_ROOT / ".agents" / "scripts", REPO_ROOT / "openrig" / "hacf" / "bin"):
        for path in sorted(
            p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
        ):
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = str(path.relative_to(REPO_ROOT))
            if rel == ".agents/scripts/hyper_pr.py":
                continue
            found.update((rel, hit) for hit in push_hits(rel, text))
    assert not drift(found, KNOWN_HITS), (
        f"push spellings differ from KNOWN_HITS: {drift(found, KNOWN_HITS)}"
    )


def test_t10_hyper_pr_holds_the_only_push_argv() -> None:
    """The two push argv lists in this module are the whole of it, and spell no banned flag."""
    text = (REPO_ROOT / ".agents" / "scripts" / "hyper_pr.py").read_text(encoding="utf-8")
    argvs = re.findall(r"\[\s*\"push\",.*?\]", text, flags=re.DOTALL)
    assert len(argvs) == 2 and text.count('"push"') == 2
    spelled = "\n".join(argvs).replace("--force-with-lease", "")
    for banned in ("--force", "--no-verify", "--mirror", "--all", "--tags", "core.hooksPath"):
        assert banned not in spelled, banned
    # The module never sets or clears a GIT_* variable: no environment of its own is passed.
    tree = ast.parse(text)
    keywords = {kw.arg for n in ast.walk(tree) if isinstance(n, ast.Call) for kw in n.keywords}
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "env" not in keywords and "environ" not in names and "putenv" not in names


# ---- T16 (P392): a fetch mapping onto a local ref ---------------------------------------------

LOCAL_MAPPINGS = {
    "onto_main": f"+{REF}:refs/heads/main",
    "glob_onto_heads": "+refs/heads/*:refs/heads/up/*",
}


def _local_heads(world: World) -> str:
    return world.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")


@pytest.mark.parametrize("mapping", list(LOCAL_MAPPINGS.values()), ids=list(LOCAL_MAPPINGS))
@pytest.mark.parametrize("verb", ["push", "delete"])
def test_t16_a_fetch_mapping_onto_a_local_ref_is_refused_first(
    world: World, mapping: str, verb: str
) -> None:
    """T16 (a): `git push` would move or delete a local head; nothing runs, nothing moves."""
    tip = world.branch("work")
    if verb == "delete":
        assert push(world) == "pushed"
    world.git("config", "--local", "remote.origin.fetch", mapping)
    heads_before, remote_before = _local_heads(world), world.remote_refs()
    shim = world.shim()
    with pytest.raises(Refused, match="remote.origin.fetch") as seen:
        if verb == "push":
            push(world)
        else:
            hyper_pr.delete_branch(world.top, "origin", BRANCH, tip)
    assert mapping in str(seen.value) and "map it under refs/remotes/" in str(seen.value)
    assert shim.calls("ls-remote") == [] and pushes(shim) == []
    assert _local_heads(world) == heads_before
    assert world.remote_refs() == remote_before


def test_t16_a_negative_refspec_and_a_value_without_a_destination_are_fine(world: World) -> None:
    """T16: neither names a local ref, so an ordinary push goes ahead."""
    tip = world.branch("work")
    world.git("config", "--local", "--add", "remote.origin.fetch", "^refs/heads/x")
    world.git("config", "--local", "--add", "remote.origin.fetch", "refs/heads/y")
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == tip


def test_t16_only_the_remote_the_call_uses_is_read(world: World) -> None:
    """T16: another remote's mapping onto a local ref does not stop a call on origin."""
    tip = world.branch("work")
    world.git("remote", "add", "elsewhere", str(world.second_remote()))
    world.git("config", "--local", "remote.elsewhere.fetch", "+refs/heads/*:refs/heads/up/*")
    assert push(world) == "pushed"
    assert world.remote_refs()[REF] == tip
