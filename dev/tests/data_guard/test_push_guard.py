"""The push guard: the pre-push block and `hyper_data.py scan-push` (OPR.99.0.27.5).

Every repository is a temporary `git init` with a bare remote under `tmp_path`, the hook copied in
as `.git/hooks/pre-push` and the kit scripts under `.agents/scripts/`. Every byte is generated,
every object id comes from `git hash-object` at run time, and nothing third-party is read. Tests
push only to those bare remotes.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import synth_repo
import yaml
from test_commit_check import HACF_YML, SOURCES, Repo, blob, out
from test_sources_schema import REPO_ROOT, SCRIPT, covered, own, store, third

HOOK = REPO_ROOT / ".agents" / "scripts" / "pre-push"
START = "0883b6d"  # the hooks before this slice (a private commit)
# Its public export build holds the same hook bytes; the release gate's clone has only that.
EXPORT_TWIN = "95191c6c01bce5350afdfcd8359939c934680e2e"
ZERO = "0" * 40
BLOCKED = "❌ PUSH BLOCKED!"
SHORT = 10
ABSENT = hashlib.sha1(b"an object that no repository here holds").hexdigest()
HISTORY_LINE = (
    "The kit never rewrites history: removing it from what you push is the person's decision "
    '(OPS.md, "The data guard").'
)
OFF_LINE = "⚠️  data guard off for this push (git config --local hacf.dataGuard)"


class P(Repo):
    """A repository with a bare remote called origin and, once installed, the pre-push hook."""

    def __init__(self, tmp_path: Path, name: str = "repo") -> None:
        """Make the repository and its bare remote."""
        root = tmp_path / name
        root.mkdir()
        super().__init__(root)
        self.root = root
        self.remote = root / "remote.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "main", str(self.remote)],
            env=self.env,
            check=True,
        )
        self.git("remote", "add", "origin", str(self.remote))

    def install_push(self, hook_text: str | None = None) -> None:
        """Install the hook as .git/hooks/pre-push."""
        path = self.top / ".git" / "hooks" / "pre-push"
        path.parent.mkdir(parents=True, exist_ok=True)
        if hook_text is None:
            shutil.copyfile(HOOK, path)
        else:
            path.write_text(hook_text, encoding="utf-8")
        path.chmod(0o755)

    def push(self, *args: str, path_prefix: Path | None = None, **env: str):
        """`git push` for real, so git runs the hook."""
        merged = {**self.env, **env}
        if path_prefix is not None:
            merged["PATH"] = f"{path_prefix}{os.pathsep}{merged['PATH']}"
        return subprocess.run(
            ["git", "push", "-q", *args],
            cwd=self.top,
            env=merged,
            capture_output=True,
            text=True,
            check=False,
        )

    def direct(
        self,
        *lines: str,
        remote: str = "origin",
        path_prefix: Path | None = None,
        **env: str,
    ):
        """Run the installed hook with ref lines on stdin, the way `git push` does."""
        merged = {**self.env, **env}
        if path_prefix is not None:
            merged["PATH"] = f"{path_prefix}{os.pathsep}{merged['PATH']}"
        url = str(self.remote) if remote == "origin" else remote
        return subprocess.run(
            ["bash", ".git/hooks/pre-push", remote, url],
            cwd=self.top,
            env=merged,
            input="".join(f"{line}\n" for line in lines),
            capture_output=True,
            text=True,
            check=False,
        )

    def sha(self, rev: str = "HEAD") -> str:
        """A revision's object id."""
        return self.git("rev-parse", rev).strip()

    def remote_refs(self) -> set[str]:
        """The ref names the bare remote holds."""
        done = subprocess.run(
            ["git", "--git-dir", str(self.remote), "for-each-ref", "--format=%(refname)"],
            capture_output=True,
            text=True,
            check=True,
            env=self.env,
        )
        return set(done.stdout.split())

    def put(self, rel: str, data: bytes) -> str:
        """Write a work-tree file and return its blob id."""
        self.write(rel, data)
        return self.oid(rel)

    def save(self, *paths: str, message: str = "c") -> str:
        """Stage explicit paths, commit, and return the commit id."""
        self.stage(*paths)
        self.git("commit", "-q", "-m", message)
        return self.sha()

    def adopt(self, *entries: dict, paths: list[str] | None = None, guard: str | None = None):
        """Commit the tracked config and SOURCES.yml."""
        self.config({"paths": paths or ["data/**"], **({"guard": guard} if guard else {})})
        self.sources(*entries)
        return self.save(HACF_YML, SOURCES, message="adopt")

    def line(self, ref: str = "refs/heads/main", sha: str | None = None, remote_sha: str = ZERO):
        """A ref line for the hook's stdin."""
        return f"{ref} {sha or self.sha(ref)} {ref} {remote_sha}"


def world(tmp_path: Path) -> P:
    """A repository, kit and pre-push hook, with README committed on main."""
    repo = P(tmp_path)
    repo.kit()
    repo.install_push()
    return repo


def research(repo: P, rel: str = "data/r.xyz", n: int = 1) -> str:
    """Write a file the project says is research-use; return its blob id."""
    return repo.put(rel, blob(n))


def refused(done: subprocess.CompletedProcess, *needles: str) -> None:
    """The push was blocked, with the hook's lines and every needle."""
    text = out(done)
    assert done.returncode != 0, text
    assert BLOCKED in text, text
    for needle in needles:
        assert needle in text, f"{needle!r} not in {text!r}"


# ---- the hook text ------------------------------------------------------------------------------


def test_the_hook_parses_and_calls_scan_push() -> None:
    """`bash -n` is clean, the exit-3 comment is there, and the existing loop is untouched."""
    assert subprocess.run(["bash", "-n", str(HOOK)], check=False).returncode == 0
    text = HOOK.read_text(encoding="utf-8")
    assert "scan-push" in text
    assert "exit 3 (cannot tell) BLOCKS here" in text


# ---- MR-1: a repo that has not adopted behaves byte for byte as before ---------------------------


def _shim_python(shim_dir: Path, log: Path) -> None:
    shim_dir.mkdir(parents=True, exist_ok=True)
    shim = shim_dir / "python3"
    shim.write_text(
        f'#!/usr/bin/env bash\necho "python3 $*" >> "{log}"\nexec "{sys.executable}" "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)


def _git_shim(shim_dir: Path, condition: str, after: int = 0) -> Path:
    """A `git` first on PATH that exits 128 for the matching calls after the first `after`."""
    shim_dir.mkdir(parents=True, exist_ok=True)
    count = shim_dir / "count"
    (shim_dir / "git").write_text(
        "#!/usr/bin/env bash\n"
        f"if {condition}; then\n"
        f'  n=$(cat "{count}" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "{count}"\n'
        f"  if (( n > {after} )); then exit 128; fi\n"
        "fi\n"
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    (shim_dir / "git").chmod(0o755)
    return shim_dir


def _swim(repo: P) -> tuple[str, str]:
    main = repo.sha()
    repo.git("checkout", "-q", "-b", "swimlane/x")
    repo.write("work.txt", "swimlane work\n")
    swim = repo.save("work.txt", message="swimlane work")
    repo.git("checkout", "-q", "main")
    return main, swim


def _g_swim_to_main(repo: P) -> list[str]:
    main, swim = _swim(repo)
    return [f"{swim} {swim} refs/heads/main {main}"]


def _g_main_ok(repo: P) -> list[str]:
    main, _ = _swim(repo)
    return [f"refs/heads/main {main} refs/heads/main {ZERO}"]


def _g_research_only(repo: P) -> list[str]:
    _main, swim = _swim(repo)
    repo.git("branch", "research/y", swim)
    return [f"refs/heads/other {swim} refs/heads/other {ZERO}"]


def _g_non_heads(repo: P) -> list[str]:
    main, _ = _swim(repo)
    return [f"refs/heads/main {main} refs/hacf/x {ZERO}"]


def _g_swim_branch(repo: P) -> list[str]:
    main, swim = _swim(repo)
    return [f"refs/heads/swimlane/x {swim} refs/heads/main {ZERO}", f"x {main} y {ZERO}"]


def _g_deletion(repo: P) -> list[str]:
    main, _ = _swim(repo)
    return [f"(delete) {ZERO} refs/heads/old {main}"]


def _g_unknown_object(repo: P) -> list[str]:
    _swim(repo)
    oid = repo.oid("README.md")  # a blob is no commit
    return [f"{oid} {oid} refs/tags/blob {ZERO}"]


def _g_stash(repo: P) -> list[str]:
    _swim(repo)
    repo.write("README.md", "uncommitted\n")
    repo.git("stash", "-q")
    sha = repo.sha("refs/stash")
    return [f"{sha} {sha} refs/heads/leak {ZERO}"]


def _g_v_tag(repo: P) -> list[str]:
    main, _ = _swim(repo)
    repo.git("tag", "v1", main)
    return [f"refs/tags/v1 {main} refs/tags/v1 {ZERO}"]


def _g_nonv_tag(repo: P) -> list[str]:
    main, _ = _swim(repo)
    repo.git("tag", "x1", main)
    return [f"refs/tags/x1 {main} refs/tags/x1 {ZERO}"]


def _g_nonv_tag_allowed(repo: P) -> list[str]:
    repo.git("config", "--local", "--add", "hacf.allowTag", "x*")
    return _g_nonv_tag(repo)


def _g_tag_of_tree(repo: P) -> list[str]:
    _swim(repo)
    tree = repo.sha("HEAD^{tree}")
    repo.git("tag", "vt", tree)
    return [f"refs/tags/vt {tree} refs/tags/vt {ZERO}"]


def _g_nested_tag(repo: P) -> list[str]:
    main, _ = _swim(repo)
    repo.git("tag", "-a", "-m", "one", "v1", main)
    repo.git("tag", "-a", "-m", "two", "v2", "v1")
    tag = repo.sha("v2")
    return [f"refs/tags/v2 {tag} refs/tags/v2 {ZERO}"]


def _g_tracking_only(repo: P) -> list[str]:
    main, _ = _swim(repo)
    repo.git("checkout", "-q", "-b", "tmp")
    repo.write("t.txt", "t\n")
    sha = repo.save("t.txt", message="t")
    repo.git("update-ref", "refs/remotes/origin/y", sha)
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-D", "tmp")
    return [f"{sha} {sha} refs/heads/y {main}"]


GOLDEN = {
    "a swimlane sha pushed as main": _g_swim_to_main,
    "main pushed": _g_main_ok,
    "a research-only sha": _g_research_only,
    "a push outside heads and tags": _g_non_heads,
    "a swimlane branch": _g_swim_branch,
    "a deletion": _g_deletion,
    "an unknown object": _g_unknown_object,
    "a stash commit pushed as a branch": _g_stash,
    "a v tag on main": _g_v_tag,
    "a non-v tag": _g_nonv_tag,
    "a non-v tag the clone allows": _g_nonv_tag_allowed,
    "a tag of a tree": _g_tag_of_tree,
    "a nested tag": _g_nested_tag,
    "a commit only a remote-tracking ref holds": _g_tracking_only,
}


def _norm(text: str, where: str) -> str:
    return re.sub(r"tmp\.[A-Za-z0-9]+", "tmp.X", text.replace(where, "<root>"))


def start_hook() -> str:
    """The pre-push hook before this slice: START, else its export twin."""
    here = subprocess.run(
        ["git", "cat-file", "-e", f"{START}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    commit = START if here.returncode == 0 else EXPORT_TWIN
    return subprocess.run(
        ["git", "show", f"{commit}:.agents/scripts/pre-push"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_the_export_twin_holds_the_start_hook_bytes() -> None:
    """With START present its bytes equal the twin's; on export-only history the twin resolves."""
    twin = subprocess.run(
        ["git", "show", f"{EXPORT_TWIN}:.agents/scripts/pre-push"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert twin
    here = subprocess.run(
        ["git", "cat-file", "-e", f"{START}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    if here.returncode == 0:
        old = subprocess.run(
            ["git", "show", f"{START}:.agents/scripts/pre-push"],
            cwd=REPO_ROOT,
            capture_output=True,
            check=True,
        ).stdout
        assert old == twin
    else:
        assert here.returncode != 0  # export-only history: the twin is the reference


@pytest.mark.parametrize("scenario", list(GOLDEN), ids=list(GOLDEN))
def test_golden_a_repo_without_sources_is_byte_identical(tmp_path: Path, scenario: str) -> None:
    """MR-1: stdout, stderr and the exit code equal the Start hook's; no python3 is started."""
    old_text = start_hook()
    results = []
    for name, hook_text in (("old", old_text), ("new", None)):
        base = tmp_path / name
        base.mkdir()
        repo = P(base)
        repo.kit()
        lines = GOLDEN[scenario](repo)
        repo.install_push(hook_text)
        log = tmp_path / f"{name}-python.log"
        log.write_text("", encoding="utf-8")
        _shim_python(tmp_path / f"{name}-shim", log)
        done = repo.direct(*lines, path_prefix=tmp_path / f"{name}-shim")
        where = str(repo.root)
        results.append(
            (
                _norm(done.stdout, where),
                _norm(done.stderr, where),
                done.returncode,
                _norm(log.read_text(encoding="utf-8"), where),
            )
        )
    assert results[0][:3] == results[1][:3]
    assert results[0][3] == results[1][3]  # the new hook starts no python3 the old one did not


def test_golden_a_real_push_of_main_is_byte_identical(tmp_path: Path) -> None:
    """The same through `git push`: the hook's output rides on git's."""
    results = []
    for name, hook_text in (("old", start_hook()), ("new", None)):
        base = tmp_path / name
        base.mkdir()
        repo = P(base)
        repo.kit()
        repo.install_push(hook_text)
        done = repo.push("origin", "main")
        where = str(repo.root)
        results.append((_norm(done.stdout, where), _norm(done.stderr, where), done.returncode))
    assert results[0] == results[1]
    assert results[0][2] == 0


def test_an_unadopted_push_starts_no_python_and_prints_nothing(tmp_path: Path) -> None:
    """C9: SOURCES.yml on no tip, branch or tracking ref: nothing is run and nothing is printed."""
    repo = world(tmp_path)
    log = tmp_path / "python.log"
    log.write_text("", encoding="utf-8")
    _shim_python(tmp_path / "shim", log)
    done = repo.direct(repo.line(), path_prefix=tmp_path / "shim")
    assert done.returncode == 0 and out(done) == ""
    assert log.read_text(encoding="utf-8") == ""


# ---- the adoption probe -------------------------------------------------------------------------


def test_adoption_is_found_on_a_remote_tracking_ref_alone(tmp_path: Path) -> None:
    """A pushed branch that holds SOURCES.yml, deleted locally, still makes the repo adopted."""
    repo = world(tmp_path)
    repo.git("checkout", "-q", "-b", "x")
    repo.adopt()
    assert repo.push("origin", "x").returncode == 0
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-D", "x")
    repo.put("data/n.xyz", blob(5))
    repo.save("data/n.xyz")
    refused(
        repo.push("origin", "main"),
        f"data/n.xyz: unlisted (blob {repo.oid('data/n.xyz')[:SHORT]}, pushed as refs/heads/main)",
    )


def test_adoption_is_found_on_the_pushed_tip_while_another_branch_is_checked_out(
    tmp_path: Path,
) -> None:
    """MR-10: push branch b (which holds the research file) while main, without SOURCES, is out."""
    repo = world(tmp_path)
    repo.git("checkout", "-q", "-b", "b")
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    repo.git("checkout", "-q", "main")
    assert not (repo.top / SOURCES).exists()
    refused(
        repo.push("origin", "b"),
        f"data/r.xyz: research-use blob {oid[:SHORT]} is reachable from refs/heads/b",
        HISTORY_LINE,
    )
    assert repo.remote_refs() == set()


def test_a_failing_git_in_the_probe_blocks(tmp_path: Path) -> None:
    """A git that cannot say whether the repo has adopted blocks, with the probe's message."""
    repo = world(tmp_path)
    shim = _git_shim(tmp_path / "shim", '[[ "$1" == remote ]]')
    done = repo.direct(repo.line(), path_prefix=shim)
    refused(done, "cannot tell whether this repo has adopted the data guard")


def test_a_mixed_kit_blocks_and_a_local_off_does_not(tmp_path: Path) -> None:
    """Adopted and hyper_data.py missing: block; with --local off, print the off line (P305)."""
    repo = world(tmp_path)
    repo.adopt()
    (repo.top / ".agents/scripts/hyper_data.py").unlink()
    done = repo.direct(repo.line())
    refused(done, "hyper_data.py is missing", "git config --local hacf.dataGuard off")
    repo.git("config", "--local", "hacf.dataGuard", "off")
    done = repo.direct(repo.line())
    assert done.returncode == 0, out(done)
    assert OFF_LINE in out(done)
    repo.git("config", "--local", "--unset", "hacf.dataGuard")
    repo.global_config.write_text("[hacf]\n\tdataGuard = off\n", encoding="utf-8")
    assert repo.direct(repo.line()).returncode != 0  # a global off is no way out


# ---- MR-10: the bypasses, each refused -----------------------------------------------------------


def test_a_denied_blob_is_refused_with_its_path_verdict_and_ref(tmp_path: Path) -> None:
    """The base case: the refusal line, the history line once, nothing reaches the remote."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    done = repo.push("origin", "main")
    refused(done, f"data/r.xyz: research-use blob {oid[:SHORT]} is reachable from refs/heads/main")
    assert out(done).count(HISTORY_LINE) == 1
    assert repo.remote_refs() == set()


def test_a_pushed_deletion_of_sources_is_refused(tmp_path: Path) -> None:
    """R401: a commit in the push that deletes SOURCES.yml, with the person-only way out."""
    repo = world(tmp_path)
    repo.adopt()
    assert repo.push("origin", "main").returncode == 0
    repo.git("rm", "-q", SOURCES)
    repo.put("data/r.xyz", blob(1))
    sha = repo.save("data/r.xyz", message="drop the guard")
    refused(
        repo.push("origin", "main"),
        f"a commit in this push deletes SOURCES.yml ({sha[:7]}); to un-adopt, the person sets "
        "git config --local hacf.dataGuard off first",
    )


def test_a_research_file_overwritten_with_covered_bytes_is_refused(tmp_path: Path) -> None:
    """The denied blob is only in an earlier commit of the range; the walk still finds it."""
    repo = world(tmp_path)
    first = repo.put("data/a.xyz", blob(1))
    repo.stage("data/a.xyz")
    repo.git("commit", "-q", "-m", "research bytes")
    second = repo.put("data/a.xyz", blob(2))
    repo.adopt(covered("data/a.xyz", git_oid=second), store("ts/a.xyz", 9, git_oid=[first]))
    repo.save("data/a.xyz", message="covered bytes")
    refused(
        repo.push("origin", "main"),
        f"research-use blob {first[:SHORT]} is reachable from refs/heads/main",
    )


def test_an_evil_merge_that_adds_a_denied_blob_is_refused(tmp_path: Path) -> None:
    """The merge commit's resolution adds the denied blob; neither parent holds it."""
    repo = world(tmp_path)
    repo.git("checkout", "-q", "-b", "side")
    repo.put("side.txt", b"side\n")
    repo.save("side.txt", message="side")
    repo.git("checkout", "-q", "main")
    repo.put("main.txt", b"main\n")
    repo.save("main.txt", message="main")
    repo.git("merge", "-q", "--no-commit", "--no-ff", "side")
    oid = research(repo, "data/r.xyz", 3)
    repo.config({"paths": ["data/**"]})
    repo.sources(store("ts/r.xyz", 3, git_oid=[oid]))
    repo.stage(HACF_YML, SOURCES, "data/r.xyz")
    repo.git("commit", "-q", "-m", "merge")
    assert len(repo.git("rev-list", "--parents", "-n1", "HEAD").split()) == 3
    refused(repo.push("origin", "main"), f"research-use blob {oid[:SHORT]} is reachable")


def test_a_stale_tracking_ref_does_not_hide_a_denied_blob(tmp_path: Path) -> None:
    """After a simulated purge the old tracking ref still reaches the blob; the walk is full."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    sha = repo.save("data/r.xyz")
    repo.git("update-ref", "refs/remotes/origin/main", sha)  # the remote was purged, not pruned
    refused(
        repo.push("origin", "main"),
        f"data/r.xyz: research-use blob {oid[:SHORT]} is reachable from refs/heads/main",
    )


def test_a_push_by_url_is_a_full_walk_and_refused(tmp_path: Path) -> None:
    """`git push <path> b` names no configured remote: nothing is excluded."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    refused(
        repo.push(str(repo.remote), "main"),
        f"research-use blob {oid[:SHORT]} is reachable from refs/heads/main",
    )


def test_a_tag_on_old_history_reaching_a_denied_blob_is_refused(tmp_path: Path) -> None:
    """A v tag on a commit already on main still reaches the blob."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    repo.git("tag", "v9.9", "HEAD")
    done = repo.push("origin", "refs/tags/v9.9")
    refused(done, f"research-use blob {oid[:SHORT]} is reachable from refs/tags/v9.9")


def test_a_denied_blob_renamed_to_an_unguarded_name_is_refused(tmp_path: Path) -> None:
    """The walk judges the object id, not the path."""
    repo = world(tmp_path)
    oid = repo.put("docs/readme.bin", blob(4))
    repo.adopt(store("ts/r.xyz", 4, git_oid=[oid]))
    repo.save("docs/readme.bin")
    refused(
        repo.push("origin", "main"),
        f"docs/readme.bin: research-use blob {oid[:SHORT]} is reachable from refs/heads/main",
    )


# ---- the range scan and the passes --------------------------------------------------------------


def test_an_unlisted_guarded_blob_in_the_new_objects_is_refused(tmp_path: Path) -> None:
    """No entry: the range scan names the path, the blob and the ref."""
    repo = world(tmp_path)
    repo.adopt()
    oid = repo.put("data/n.xyz", blob(5))
    repo.save("data/n.xyz")
    refused(
        repo.push("origin", "main"),
        f"data/n.xyz: unlisted (blob {oid[:SHORT]}, pushed as refs/heads/main)",
    )


def test_an_unknown_guarded_blob_is_refused(tmp_path: Path) -> None:
    """An `unknown` entry names its verdict."""
    repo = world(tmp_path)
    oid = repo.put("data/n.xyz", blob(5))
    repo.adopt({"path": "data/n.xyz", "git_oid": oid, "verdict": "unknown"})
    repo.save("data/n.xyz")
    refused(
        repo.push("origin", "main"),
        f"data/n.xyz: unknown (blob {oid[:SHORT]}, pushed as refs/heads/main)",
    )


def test_a_covered_file_and_an_own_glob_file_pass(tmp_path: Path) -> None:
    """A covered path entry passes; so does a file an own glob decides."""
    repo = world(tmp_path)
    a = repo.put("data/a.xyz", blob(1))
    repo.put("data/b.xyz", blob(2))
    repo.adopt(
        covered("data/a.xyz", git_oid=a),
        own("data/b.*", allow_overlap=True),
        paths=["**/*.xyz"],
    )
    repo.save("data/a.xyz", "data/b.xyz")
    done = repo.push("origin", "main")
    assert done.returncode == 0, out(done)
    assert repo.remote_refs() == {"refs/heads/main"}


def test_a_deletion_of_a_published_guarded_file_passes(tmp_path: Path) -> None:
    """Removing a file from the tip adds no guarded blob."""
    repo = world(tmp_path)
    a = repo.put("data/a.xyz", blob(1))
    repo.adopt(covered("data/a.xyz", git_oid=a))
    repo.save("data/a.xyz")
    assert repo.push("origin", "main").returncode == 0
    repo.git("rm", "-q", "data/a.xyz")
    repo.git("commit", "-q", "-m", "drop it")
    done = repo.push("origin", "main")
    assert done.returncode == 0, out(done)


def test_no_walk_runs_when_the_deny_set_is_empty_and_nothing_new_is_guarded(
    tmp_path: Path,
) -> None:
    """The debug line says so: no deny walk, and the range scan finds no guarded blob."""
    repo = world(tmp_path)
    repo.adopt()
    done = repo.push("origin", "main", HACF_DATA_DEBUG="1")
    assert done.returncode == 0, out(done)
    assert "debug: deny walk skipped (empty deny set)" in out(done)
    assert "debug: range scan: 0 guarded blob(s) judged" in out(done)


# ---- the modes ----------------------------------------------------------------------------------


def test_tracked_warn_does_not_relax_the_push(tmp_path: Path) -> None:
    """R402: `warn` is commit-only; a denied blob still blocks the push and nothing extra prints."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid), guard="warn")
    repo.save("data/r.xyz")
    done = repo.push("origin", "main")
    refused(done, "research-use blob")
    assert "data guard warn" not in out(done)


def test_a_local_off_passes_with_its_line(tmp_path: Path) -> None:
    """`git config --local hacf.dataGuard off` lets the push through and says so."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    repo.git("config", "--local", "hacf.dataGuard", "off")
    done = repo.push("origin", "main")
    assert done.returncode == 0, out(done)
    assert OFF_LINE in out(done)


def test_a_global_off_is_ignored(tmp_path: Path) -> None:
    """MR-11: only --local is read."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    repo.global_config.write_text("[hacf]\n\tdataGuard = off\n", encoding="utf-8")
    refused(repo.push("origin", "main"), "research-use blob")


# ---- the failure map (MR-6) ---------------------------------------------------------------------

FAIL_CALLS = {
    "remote (the hook)": ('[[ "$1" == remote ]]', 0),
    "remote (scan-push)": ('[[ "$1" == remote ]]', 1),
    "for-each-ref (the hook)": (
        '[[ "$1" == for-each-ref && " $* " == *" --format=%(objectname)"* ]]',
        0,
    ),
    "for-each-ref (scan-push)": (
        '[[ "$1" == for-each-ref && " $* " == *" --format=%(objectname)"* ]]',
        2,
    ),
    "cat-file --batch-check (the hook)": (
        '[[ "$1" == cat-file && " $* " == *" --batch-check"* ]]',
        0,
    ),
    "cat-file --batch-check (scan-push)": (
        '[[ "$1" == cat-file && " $* " == *" --batch-check"* ]]',
        1,
    ),
    "cat-file blob": ('[[ "$1" == cat-file && "$2" == blob ]]', 0),
    "log": ('[[ "$1" == log ]]', 0),
    "rev-list (deny walk)": ('[[ "$1" == rev-list && " $* " != *" --not "* ]]', 0),
    "rev-list (range scan)": ('[[ "$1" == rev-list && " $* " == *" --not "* ]]', 0),
}


@pytest.mark.parametrize("call", list(FAIL_CALLS), ids=list(FAIL_CALLS))
def test_a_git_that_fails_each_call_blocks(tmp_path: Path, call: str) -> None:
    """Every git call the block and scan-push make fails closed."""
    repo = world(tmp_path)
    a = repo.put("data/a.xyz", blob(1))
    repo.adopt(covered("data/a.xyz", git_oid=a), store("ts/z.xyz", 7, git_oid=[ABSENT]))
    repo.save("data/a.xyz")
    assert repo.direct(repo.line()).returncode == 0  # sound without the shim
    condition, after = FAIL_CALLS[call]
    shim = _git_shim(tmp_path / "shim", condition, after)
    done = repo.direct(repo.line(), path_prefix=shim)
    assert done.returncode != 0 and BLOCKED in out(done), out(done)


def test_missing_pyyaml_blocks_with_exit_3(tmp_path: Path) -> None:
    """A python3 that cannot import yaml: scan-push exits 3 and the hook blocks on it."""
    repo = world(tmp_path)
    repo.adopt()
    shim = tmp_path / "noyaml"
    shim.mkdir()
    (shim / "python3").write_text(
        "#!/usr/bin/env bash\nshift\n"
        f'exec "{sys.executable}" -c \'import runpy, sys; sys.modules["yaml"] = None; '
        'sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name="__main__")\' "$@"\n',
        encoding="utf-8",
    )
    (shim / "python3").chmod(0o755)
    done = repo.direct(repo.line(), path_prefix=shim)
    refused(done, "PyYAML is missing", "the data guard could not run (exit 3)")


def test_a_newer_schema_blocks_with_the_upgrade_hint(tmp_path: Path) -> None:
    """A SOURCES.yml newer than v1 on a candidate tip is exit 3."""
    repo = world(tmp_path)
    repo.config({"paths": ["data/**"]})
    repo.sources(schema="hacf.sources/v2")
    repo.save(HACF_YML, SOURCES)
    refused(repo.direct(repo.line()), "upgrade the HACF kit", "could not run (exit 3)")


def test_an_invalid_copy_refuses_and_names_the_tip(tmp_path: Path) -> None:
    """R401: each copy is validated; the refusal names the tip's ref."""
    repo = world(tmp_path)
    repo.config({"paths": ["data/**"]})
    repo.write(SOURCES, "schema: hacf.sources/v1\nentries:\n  - path: data/a.xyz\n")
    repo.save(HACF_YML, SOURCES)
    done = repo.direct(repo.line())
    refused(done, "refs/heads/main: SOURCES.yml: entry 1 (data/a.xyz)")
    assert "the data guard refused this push (above)" in out(done)


# ---- nothing but SOURCES.yml and the config is ever read ---------------------------------------


def test_no_data_blob_is_read(tmp_path: Path) -> None:
    """F5: every `cat-file blob` is of SOURCES.yml or the config; history uses oids and types."""
    repo = world(tmp_path)
    oid = research(repo)
    repo.adopt(third("research-use", "data/r.xyz", git_oid=oid))
    repo.save("data/r.xyz")
    log = tmp_path / "git.log"
    shim = tmp_path / "logshim"
    shim.mkdir()
    (shim / "git").write_text(
        f'#!/usr/bin/env bash\necho "$*" >> "{log}"\nexec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    (shim / "git").chmod(0o755)
    repo.direct(repo.line(), path_prefix=shim)
    allowed = {repo.oid(SOURCES), repo.oid(HACF_YML)}
    calls = [c.split() for c in log.read_text(encoding="utf-8").splitlines()]
    reads = [c for c in calls if c[:2] == ["cat-file", "blob"]]
    assert reads and all(c[2] in allowed for c in reads), reads
    banned = {"show", "diff", "blame", "grep", "archive"}
    # The one content search (OPR.99.0.31.6 MR 4): it opens `.gitattributes` blobs only.
    lfs = ["grep", "-qF", "-e", "filter=lfs", repo.sha(), "--", ":(glob)**/.gitattributes"]
    assert lfs in calls, calls
    assert not [c for c in calls if c[0] in banned and c != lfs], calls
    assert not [c for c in calls if c[0] == "cat-file" and "-p" in c], calls
    assert not [c for c in calls if c[0] == "log" and ("-p" in c or "--patch" in c)], calls


def test_the_script_spells_no_git_write_verb() -> None:
    """The push guard reads: no push, fetch, update-ref, add or commit is spelled."""
    text = SCRIPT.read_text(encoding="utf-8")
    for verb in ('"push"', '"fetch"', '"update-ref"', '"add"', '"commit"', '"gc"', '"prune"'):
        assert verb not in text


# ---- the budget (R405): the proof measures N = 50,000; this test is the small one --------------


def test_the_deny_walk_at_n_2000_takes_at_most_10_seconds(tmp_path: Path) -> None:
    """A repo of 2,000 commits: scan-push for one ref, a one-oid deny set, an empty remote."""
    top = tmp_path / "synth"
    files = {
        HACF_YML: yaml.safe_dump({"data": {"paths": ["data/**"]}}).encode(),
        SOURCES: yaml.safe_dump(
            {
                "schema": "hacf.sources/v1",
                "entries": [
                    own("data/**", allow_overlap=True),
                    store("ts/absent.xyz", 8, git_oid=[ABSENT]),
                ],
            },
            sort_keys=False,
        ).encode(),
    }
    tip = synth_repo.build(top, 2000, files)
    kit = top / ".agents" / "scripts"
    kit.mkdir(parents=True)
    for source in (REPO_ROOT / ".agents" / "scripts").glob("*.py"):
        shutil.copyfile(source, kit / source.name)
    (top / ".agents" / "config").mkdir()
    shutil.copyfile(
        REPO_ROOT / ".agents" / "config" / "safe_licences.yml",
        top / ".agents" / "config" / "safe_licences.yml",
    )
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(bare)], cwd=top, check=True)
    started = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-B", str(kit / "hyper_data.py"), "scan-push", "origin", str(bare)],
        cwd=top,
        input=f"refs/heads/main {tip} refs/heads/main {ZERO}\n",
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HACF_DATA_DEBUG": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
    )
    wall = time.monotonic() - started
    assert done.returncode == 0, out(done)
    assert "debug: deny walk" in out(done)
    assert wall <= 10, f"{wall:.1f}s\n{out(done)}"


# ---- v0617 slice 06 (B53): the LFS notice with several pushed tips -----------------------------

LFS_PUSH_LINE = (
    "⚠️  LFS: this repo uses Git LFS; upload its objects with: git lfs push <remote> <branch>"
)


def test_t9_the_lfs_notice_prints_once_for_several_tips(tmp_path: Path) -> None:
    """T9: four pushed tips, only one with a `filter=lfs` line: the notice is said once."""
    repo = world(tmp_path)
    repo.adopt()
    repo.git("branch", "plain-a")
    repo.git("checkout", "-q", "-b", "lfs", "main")
    repo.write(".gitattributes", "*.bin filter=lfs diff=lfs merge=lfs -text\n")
    repo.save(".gitattributes", message="lfs")
    repo.git("checkout", "-q", "-b", "plain-b", "main")
    repo.write("note.txt", "n\n")
    repo.save("note.txt", message="note")
    repo.git("checkout", "-q", "main")
    refs = ["refs/heads/plain-a", "refs/heads/lfs", "refs/heads/plain-b", "refs/heads/main"]
    done = repo.direct(*(repo.line(ref) for ref in refs))
    assert done.returncode == 0, out(done)
    assert out(done).count(LFS_PUSH_LINE) == 1, out(done)
    done = repo.push("origin", "plain-a", "lfs", "plain-b", "main")
    assert done.returncode == 0 and out(done).count(LFS_PUSH_LINE) == 1, out(done)
