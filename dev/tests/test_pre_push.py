"""Tests for .agents/scripts/pre-push: swimlane and research work never reaches a remote."""

from __future__ import annotations

import os
import shutil

import pytest
from conftest import REPO_ROOT

HOOK = REPO_ROOT / ".agents" / "scripts" / "pre-push"
ZERO = "0" * 40


def run_hook(repo, *lines: str):
    """Feed the hook its stdin lines, as git does for `git push origin ...`."""
    stdin = "".join(f"{line}\n" for line in lines)
    return repo.run(["bash", str(HOOK), "origin", "file:///dev/null"], stdin=stdin)


@pytest.fixture
def lanes(tmp_git_repo):
    """Return (repo, main_sha, swim_sha): swim_sha is a commit only on swimlane/x."""
    main_sha = tmp_git_repo.git("rev-parse", "HEAD").strip()
    tmp_git_repo.git("checkout", "-q", "-b", "swimlane/x")
    tmp_git_repo.write("work.txt", "swimlane work\n")
    swim_sha = tmp_git_repo.commit("swimlane work", "work.txt")
    tmp_git_repo.git("checkout", "-q", "main")
    return tmp_git_repo, main_sha, swim_sha


def test_pre_push_refuses_swimlane_sha_to_main(lanes):
    """`<sha>:refs/heads/main` is refused while only swimlane/x has the sha."""
    repo, main_sha, swim_sha = lanes
    proc = run_hook(repo, f"{swim_sha} {swim_sha} refs/heads/main {main_sha}")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "is on no ordinary local branch" in proc.stdout

    # The branch point is on main too, so it may be pushed.
    proc = run_hook(repo, f"refs/heads/main {main_sha} refs/heads/main {ZERO}")
    assert proc.returncode == 0, proc.stdout + proc.stderr

    # Once main contains the sha, pushing it passes.
    repo.git("merge", "-q", "--ff-only", "swimlane/x")
    proc = run_hook(repo, f"{swim_sha} {swim_sha} refs/heads/main {main_sha}")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_pre_push_refuses_research_only_sha(lanes):
    """A sha contained only in research/* and swimlane/* branches is refused."""
    repo, main_sha, swim_sha = lanes
    repo.git("branch", "research/y", swim_sha)
    proc = run_hook(repo, f"refs/heads/other {swim_sha} refs/heads/other {ZERO}")
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_pre_push_refuses_non_heads_refs(lanes):
    """A push to a remote ref outside refs/heads/ and refs/tags/ is refused."""
    repo, main_sha, _ = lanes
    for remote_ref in ("refs/hacf/x", "refs/notes/commits", "refs/remotes/origin/main"):
        proc = run_hook(repo, f"refs/heads/main {main_sha} {remote_ref} {ZERO}")
        assert proc.returncode == 1, remote_ref
        assert "only refs/heads/ and refs/tags/" in proc.stdout
    repo.git("tag", "v1", main_sha)
    proc = run_hook(repo, f"refs/tags/v1 {main_sha} refs/tags/v1 {ZERO}")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_pre_push_refuses_swimlane_branch(lanes):
    """Pushing a local swimlane/ or research/ branch is refused, whatever the remote name."""
    repo, main_sha, swim_sha = lanes
    proc = run_hook(repo, f"refs/heads/swimlane/x {swim_sha} refs/heads/main {ZERO}")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    repo.git("branch", "research/z", main_sha)
    proc = run_hook(repo, f"refs/heads/research/z {main_sha} refs/heads/research/z {ZERO}")
    assert proc.returncode == 1, proc.stdout + proc.stderr


def test_pre_push_deletion_and_unknown_objects(lanes):
    """A deletion skips the containment check; a sha with no commit is refused."""
    repo, main_sha, _ = lanes
    proc = run_hook(repo, f"(delete) {ZERO} refs/heads/old {main_sha}")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    blob = repo.run(["git", "hash-object", "-w", "--stdin"], stdin="blob\n").stdout.strip()
    proc = run_hook(repo, f"{blob} {blob} refs/tags/blob {ZERO}")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"cannot peel {blob} (pushed as 'refs/tags/blob') to a commit" in proc.stdout


def test_pre_push_git_error_blocks(lanes, tmp_path):
    """When git cannot list the containing branches, the push is refused (fail closed)."""
    repo, main_sha, _ = lanes
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "git").write_text(
        '#!/usr/bin/env bash\n[ "$1" = for-each-ref ] && exit 128\n'
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    (shim / "git").chmod(0o755)
    line = f"refs/heads/main {main_sha} refs/heads/main {ZERO}\n"
    proc = repo.run(
        ["bash", str(HOOK), "origin", "file:///dev/null"],
        stdin=line,
        PATH=f"{shim}{os.pathsep}{os.environ['PATH']}",
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Cannot tell which branches contain" in proc.stdout


def test_pre_push_real_push(lanes, tmp_path):
    """Through a real `git push`, the sha refspec trick is refused and main still pushes."""
    repo, _, swim_sha = lanes
    remote = tmp_path / "remote.git"
    repo.run(["git", "init", "-q", "--bare", str(remote)])
    hooks = tmp_path / "push-hooks"
    hooks.mkdir()
    shutil.copy(HOOK, hooks / "pre-push")
    (hooks / "pre-push").chmod(0o755)
    repo.git("config", "core.hooksPath", str(hooks))
    repo.git("remote", "add", "origin", str(remote))

    proc = repo.run(["git", "push", "origin", f"{swim_sha}:refs/heads/main"])
    assert proc.returncode != 0
    assert "PUSH BLOCKED" in proc.stdout + proc.stderr
    proc = repo.run(["git", "push", "origin", "swimlane/x"])
    assert proc.returncode != 0
    proc = repo.run(["git", "push", "origin", "main"])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    pushed = repo.run(["git", "--git-dir", str(remote), "rev-parse", "main"]).stdout.strip()
    assert pushed == repo.git("rev-parse", "main").strip()


@pytest.fixture
def guarded(lanes, tmp_path):
    """Return (repo, remote, main_sha, swim_sha) with the hook installed as the repo's pre-push.

    The only remote is a bare repository under tmp_path, which already holds main.
    """
    repo, main_sha, swim_sha = lanes
    remote = tmp_path / "remote.git"
    repo.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)])
    repo.git("remote", "add", "origin", str(remote))
    repo.git("config", "--unset", "core.hooksPath")
    hook = repo.path / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    shutil.copy(HOOK, hook)
    hook.chmod(0o755)
    proc = push(repo, "main")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return repo, remote, main_sha, swim_sha


def push(repo, *args: str):
    """Run `git push <args>` to the scratch remote."""
    return repo.run(["git", "push", *args[:-1], "origin", args[-1]])


def remote_refs(repo, remote) -> set[str]:
    """Return the ref names the scratch remote holds."""
    proc = repo.run(["git", "--git-dir", str(remote), "for-each-ref", "--format=%(refname)"])
    assert proc.returncode == 0, proc.stderr
    return set(proc.stdout.split())


def assert_refused(proc, repo, remote, reason: str) -> None:
    """The push failed with `reason` and the remote still holds only main."""
    output = proc.stdout + proc.stderr
    assert proc.returncode != 0, output
    assert "PUSH BLOCKED" in output
    assert reason in output
    assert remote_refs(repo, remote) == {"refs/heads/main"}


def stash_commit(repo) -> str:
    """Stash a change to a tracked file and return the stash commit."""
    repo.write("README.md", "uncommitted secret\n")
    repo.git("stash", "-q")
    return repo.git("rev-parse", "refs/stash").strip()


def no_branch(repo, sha: str, remote_ref: str) -> str:
    """Return the containment refusal for `sha` pushed as `remote_ref`."""
    short = repo.git("rev-parse", "--short", sha).strip()
    return (
        f"commit {short} (pushed as '{remote_ref}') is on no ordinary local branch; "
        "push the branch that holds it"
    )


def test_pre_push_refuses_stash_pushed_as_branch(guarded):
    """Red-team reproduction 1: `git push origin refs/stash:refs/heads/leak`."""
    repo, remote, _, _ = guarded
    sha = stash_commit(repo)
    proc = push(repo, "refs/stash:refs/heads/leak")
    assert_refused(proc, repo, remote, no_branch(repo, sha, "refs/heads/leak"))


@pytest.mark.parametrize("name", ["leak", "v0.0.0-leak"])
def test_pre_push_refuses_tag_on_stash_commit(guarded, name):
    """Red-team reproduction 2: a tag on the stash commit, a v* name included."""
    repo, remote, _, _ = guarded
    sha = stash_commit(repo)
    repo.git("tag", name, sha)
    proc = push(repo, f"refs/tags/{name}")
    assert_refused(proc, repo, remote, no_branch(repo, sha, f"refs/tags/{name}"))


def test_pre_push_refuses_tag_on_swimlane_only_commit(guarded):
    """A v* tag on a commit only swimlane/x holds is refused."""
    repo, remote, _, swim_sha = guarded
    repo.git("tag", "v1.0.0", swim_sha)
    proc = push(repo, "refs/tags/v1.0.0")
    assert_refused(proc, repo, remote, no_branch(repo, swim_sha, "refs/tags/v1.0.0"))


@pytest.mark.parametrize("remote_ref", ["refs/heads/y", "refs/tags/v2.0.0"])
def test_pre_push_refuses_remote_tracking_only_commit(guarded, tmp_path, remote_ref):
    """A fetched commit that only refs/remotes/origin/x holds is refused."""
    repo, remote, _, _ = guarded
    other = tmp_path / "other"
    for argv in (
        ["git", "clone", "-q", str(remote), str(other)],
        ["git", "-C", str(other), "commit", "-q", "--allow-empty", "-m", "theirs"],
        ["git", "-C", str(other), "push", "-q", "origin", "HEAD:refs/heads/x"],
        ["git", "fetch", "-q", "origin"],
    ):
        proc = repo.run(argv)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    sha = repo.git("rev-parse", "refs/remotes/origin/x").strip()
    assert repo.git("for-each-ref", "--contains", sha, "refs/heads/") == ""
    proc = push(repo, f"{sha}:{remote_ref}")
    output = proc.stdout + proc.stderr
    assert proc.returncode != 0, output
    assert no_branch(repo, sha, remote_ref) in output
    assert remote_refs(repo, remote) == {"refs/heads/main", "refs/heads/x"}


def test_pre_push_passes_export_shape_release_push(guarded):
    """F17: public/main holds export commit E, main lacks it; the atomic release push passes."""
    repo, remote, main_sha, _ = guarded
    repo.git("checkout", "-q", "-b", "public/main", main_sha)
    repo.write("export.txt", "export\n")
    export = repo.commit("export v9.9.9", "export.txt")
    repo.git("checkout", "-q", "main")
    repo.git("tag", "-a", "-m", "v9.9.9", "v9.9.9", export)
    proc = repo.run(
        ["git", "push", "--atomic", "origin", f"{export}:refs/heads/main", "refs/tags/v9.9.9"]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for ref in ("refs/heads/main", "refs/tags/v9.9.9^{commit}"):
        pushed = repo.run(["git", "--git-dir", str(remote), "rev-parse", ref]).stdout.strip()
        assert pushed == export, ref


@pytest.mark.parametrize(
    "annotate", [[], ["-a", "-m", "release"]], ids=["lightweight", "annotated"]
)
def test_pre_push_passes_v_tags_on_main(guarded, annotate):
    """Lightweight and annotated v* tags on main push."""
    repo, remote, _, _ = guarded
    repo.git("tag", *annotate, "v1.2.3", "main")
    proc = push(repo, "refs/tags/v1.2.3")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "refs/tags/v1.2.3" in remote_refs(repo, remote)


def test_pre_push_non_v_tag_needs_allow_tag(guarded):
    """private/v1 is refused until a hacf.allowTag glob matches it."""
    repo, remote, _, _ = guarded
    repo.git("tag", "private/v1", "main")
    reason = (
        "tag 'private/v1' is not a v* tag; to allow it in this clone: "
        "git config --add hacf.allowTag '<glob>'"
    )
    assert_refused(push(repo, "refs/tags/private/v1"), repo, remote, reason)

    repo.git("config", "--add", "hacf.allowTag", "other/*")
    assert_refused(push(repo, "refs/tags/private/v1"), repo, remote, reason)

    repo.git("config", "--add", "hacf.allowTag", "private/*")
    proc = push(repo, "refs/tags/private/v1")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "refs/tags/private/v1" in remote_refs(repo, remote)


def test_pre_push_allow_tag_is_per_clone_only(guarded):
    """P123: a global `hacf.allowTag` allows nothing; a local one does."""
    repo, remote, _, _ = guarded
    repo.git("tag", "private/v1", "main")
    repo.git("config", "--global", "--add", "hacf.allowTag", "private/*")  # the scratch global
    assert "private/*" in repo.git("config", "--global", "--get-all", "hacf.allowTag")
    refused = push(repo, "refs/tags/private/v1")
    assert refused.returncode != 0 and "is not a v* tag" in refused.stdout + refused.stderr
    assert remote_refs(repo, remote) == {"refs/heads/main"}
    repo.git("config", "--local", "--add", "hacf.allowTag", "private/*")
    proc = push(repo, "refs/tags/private/v1")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "refs/tags/private/v1" in remote_refs(repo, remote)


def test_the_prefix_line_prints_only_for_a_prefix_refusal(guarded):
    """P123 finding 4: a tag-name or peel refusal does not talk about research/ and swimlane/."""
    repo, remote, _, swim = guarded
    prefix = "The 'research/' and 'swimlane/' prefixes"
    repo.git("tag", "private/v1", "main")
    tag = push(repo, "refs/tags/private/v1")
    assert tag.returncode != 0 and "is not a v* tag" in tag.stdout + tag.stderr
    assert prefix not in tag.stdout + tag.stderr
    branch = push(repo, "refs/heads/swimlane/x")
    assert branch.returncode != 0
    assert prefix in branch.stdout + branch.stderr


def test_pre_push_allow_tag_does_not_skip_containment(guarded):
    """An allow-listed tag name still needs an ordinary local branch under its commit."""
    repo, remote, _, _ = guarded
    sha = stash_commit(repo)
    repo.git("config", "--add", "hacf.allowTag", "*")
    repo.git("tag", "private/leak", sha)
    proc = push(repo, "refs/tags/private/leak")
    assert_refused(proc, repo, remote, no_branch(repo, sha, "refs/tags/private/leak"))


def test_pre_push_passes_tag_and_branch_deletion(guarded):
    """Deleting a non-v* tag (no longer allow-listed) and a branch both pass."""
    repo, remote, _, _ = guarded
    repo.git("config", "hacf.allowTag", "private/*")
    repo.git("tag", "private/v1", "main")
    for refspec in ("refs/tags/private/v1", "main:refs/heads/old"):
        proc = push(repo, refspec)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    repo.git("config", "--unset-all", "hacf.allowTag")
    for refspec in (":refs/tags/private/v1", ":refs/heads/old"):
        proc = push(repo, refspec)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    assert remote_refs(repo, remote) == {"refs/heads/main"}


def test_pre_push_peels_nested_tag(guarded):
    """A tag of a tag peels to its commit: it passes on main and is refused on a stash."""
    repo, remote, _, _ = guarded
    sha = stash_commit(repo)
    for outer, inner, target in (("v2-outer", "v2-inner", "main"), ("v3-outer", "v3-inner", sha)):
        repo.git("tag", "-a", "-m", "inner", inner, target)
        repo.git("tag", "-a", "-m", "outer", outer, inner)
    proc = push(repo, "refs/tags/v3-outer")
    assert_refused(proc, repo, remote, no_branch(repo, sha, "refs/tags/v3-outer"))
    proc = push(repo, "refs/tags/v2-outer")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "refs/tags/v2-outer" in remote_refs(repo, remote)


@pytest.mark.parametrize("annotate", [[], ["-a", "-m", "tree"]], ids=["lightweight", "annotated"])
def test_pre_push_refuses_tag_of_tree(guarded, annotate):
    """A tag whose object has no commit under it is refused."""
    repo, remote, _, _ = guarded
    repo.git("tag", *annotate, "v-tree", "main^{tree}")
    sha = repo.git("rev-parse", "refs/tags/v-tree").strip()
    reason = f"cannot peel {sha} (pushed as 'refs/tags/v-tree') to a commit"
    assert_refused(push(repo, "refs/tags/v-tree"), repo, remote, reason)
