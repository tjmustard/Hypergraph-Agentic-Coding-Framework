"""Each push and commit of an adopted Git LFS project says what LFS no longer does (OPR.99.0.31.6).

Git LFS is never installed or run: the LFS hook is a stand-in that only holds the text
`git lfs pre-push`, and `filter=lfs` is only a line in a `.gitattributes`.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from test_adoption_schema import ADOPTED, BROKEN, FOREIGN, both, commit_raw, shimmed
from test_commit_check import SOURCES, blob, out
from test_push_guard import P

PUSH_LINE = (
    "⚠️  LFS: this repo uses Git LFS; upload its objects with: git lfs push <remote> <branch>"
)
MAYBE_LINE = PUSH_LINE.replace("this repo uses", "this repo may use")
COMMIT_LINE = (
    "⚠️  data guard: this clone's pre-push is a Git LFS hook, so pushes are not checked "
    "(refresh with: bash .agents/state/hacf/installer/HACF-install.sh)"
)
ATTRS = "*.bin filter=lfs diff=lfs merge=lfs -text\n"
LFS_HOOK = '#!/bin/sh\ngit lfs pre-push "$@"\n'


def adopted_with(tmp_path: Path, attributes: str | None, text: str = ATTRS) -> P:
    """An adopted repo with two branches and, optionally, a `.gitattributes` at both tips."""
    repo = both(tmp_path)
    repo.config({"paths": ["data/**"]})
    repo.write(SOURCES, ADOPTED)
    paths = [".agents/local/hacf.yml", SOURCES]
    if attributes:
        repo.write(attributes, text)
        paths.append(attributes)
    commit_raw(repo, "adopt", *paths)
    repo.git("branch", "other")
    return repo


def both_refs(repo: P) -> list[str]:
    """Two pushed ref lines."""
    return [repo.line(), repo.line("refs/heads/other")]


@pytest.mark.parametrize("where", [".gitattributes", "nested/dir/.gitattributes"])
def test_t6_the_push_line_prints_once_and_changes_no_exit(tmp_path: Path, where: str) -> None:
    """Root or nested attributes: one line for two pushed refs, exit 0, by hook and by push."""
    repo = adopted_with(tmp_path, where)
    done = repo.direct(*both_refs(repo))
    assert done.returncode == 0, out(done)
    assert out(done).count(PUSH_LINE) == 1, out(done)
    done = repo.push("origin", "main", "other")
    assert done.returncode == 0 and out(done).count(PUSH_LINE) == 1, out(done)


def test_t6_the_url_is_never_printed(tmp_path: Path) -> None:
    """`<remote> <branch>` are literal: a push URL can hold a credential."""
    repo = adopted_with(tmp_path, ".gitattributes")
    url = "https://user:sekret@example.invalid/x.git"
    done = repo.direct(repo.line(), remote=url)
    assert done.returncode == 0 and PUSH_LINE in out(done), out(done)
    assert "sekret" not in out(done) and "example.invalid" not in out(done), out(done)


def test_t6_a_refused_push_still_prints_it(tmp_path: Path) -> None:
    """The notice is not a refusal and does not replace one."""
    repo = adopted_with(tmp_path, ".gitattributes")
    repo.write("data/n.xyz", blob(5))
    commit_raw(repo, "unlisted", "data/n.xyz")
    done = repo.direct(repo.line())
    assert done.returncode == 1, out(done)
    assert PUSH_LINE in out(done) and "data/n.xyz" in out(done), out(done)


def test_t6_with_the_guard_off_it_still_prints(tmp_path: Path) -> None:
    """The LFS hook is gone either way."""
    repo = adopted_with(tmp_path, ".gitattributes")
    repo.git("config", "--local", "hacf.dataGuard", "off")
    done = repo.direct(*both_refs(repo))
    assert done.returncode == 0, out(done)
    assert out(done).count(PUSH_LINE) == 1, out(done)


@pytest.mark.parametrize(
    ("attributes", "text"),
    [(None, ""), (".gitattributes", "*.sh text eol=lf\n"), ("notes/attrs.txt", ATTRS)],
    ids=["none", "no filter=lfs", "another file"],
)
def test_t6_without_filter_lfs_it_does_not_print(
    tmp_path: Path, attributes: str | None, text: str
) -> None:
    """Only a `.gitattributes` that names the filter counts."""
    repo = adopted_with(tmp_path, attributes, text)
    done = repo.direct(*both_refs(repo))
    assert done.returncode == 0 and "LFS" not in out(done), out(done)


def test_t6_only_an_adopted_pushed_tip_counts(tmp_path: Path) -> None:
    """A pushed tip without the schema, while another branch is adopted, prints nothing."""
    repo = adopted_with(tmp_path, None)
    repo.git("switch", "-q", "--orphan", "plain")
    repo.git("rm", "-rq", "--cached", "--ignore-unmatch", ".")
    repo.write(".gitattributes", ATTRS)
    commit_raw(repo, "plain", ".gitattributes")
    done = repo.direct(repo.line("refs/heads/plain"))
    assert done.returncode == 0 and "LFS" not in out(done), out(done)


def test_t6_a_deletion_prints_nothing(tmp_path: Path) -> None:
    """A deleted ref has no tip to read."""
    repo = adopted_with(tmp_path, ".gitattributes")
    done = repo.direct(f"(delete) {'0' * 40} refs/heads/gone {repo.sha()}")
    assert done.returncode == 0 and "LFS" not in out(done), out(done)


def test_t6_a_grep_that_fails_says_may(tmp_path: Path) -> None:
    """Any exit of git grep other than 0 and 1 prints the line with `may use`."""
    repo = adopted_with(tmp_path, ".gitattributes")
    real = shutil.which("git")
    shim = tmp_path / "git-shim"
    shim.mkdir()
    script = shim / "git"
    script.write_text(
        f'#!/bin/sh\n[ "$1" = grep ] && exit 128\nexec "{real}" "$@"\n', encoding="utf-8"
    )
    script.chmod(0o755)
    done = repo.direct(repo.line(), path_prefix=shim)
    assert done.returncode == 0 and out(done).count(MAYBE_LINE) == 1, out(done)
    assert PUSH_LINE not in out(done), out(done)


def test_t7_a_repo_that_has_not_adopted_hears_nothing(tmp_path: Path) -> None:
    """Both hooks print nothing and start no python, with filter=lfs and an LFS hook text."""
    repo = both(tmp_path)
    shim, log = shimmed(tmp_path)
    repo.write(".gitattributes", ATTRS)
    repo.write(SOURCES, FOREIGN)
    repo.stage(".gitattributes", SOURCES)
    done = repo.hook(path_prefix=shim)
    assert done.returncode == 0 and out(done) == "", out(done)
    commit_raw(repo, "attrs")
    done = repo.direct(repo.line(), path_prefix=shim)
    assert done.returncode == 0 and out(done) == "", out(done)
    assert log.read_text(encoding="utf-8") == ""


def put_push_hook(repo: P, text: str) -> None:
    """Replace the installed pre-push."""
    repo.install_push(text)


@pytest.mark.parametrize("text", [LFS_HOOK, "#!/bin/sh\nexec git-lfs pre-push\n"])
def test_t8_an_adopted_commit_names_a_git_lfs_pre_push(tmp_path: Path, text: str) -> None:
    """The stand-in hook: the line prints and the commit passes."""
    repo = adopted_with(tmp_path, None)
    put_push_hook(repo, text)
    repo.write("note.txt", "x\n")
    repo.stage("note.txt")
    done = repo.hook()
    assert done.returncode == 0 and out(done).count(COMMIT_LINE) == 1, out(done)


@pytest.mark.parametrize("mode_", ["on", "warn", "off"])
def test_t8_the_line_changes_no_exit_in_any_mode(tmp_path: Path, mode_: str) -> None:
    """A refused commit is still refused; the line prints in every mode."""
    repo = adopted_with(tmp_path, None)
    if mode_ == "off":
        repo.git("config", "--local", "hacf.dataGuard", "off")
    elif mode_ == "warn":
        repo.config({"paths": ["data/**"], "guard": "warn"})
        repo.stage(".agents/local/hacf.yml")
    put_push_hook(repo, LFS_HOOK)
    repo.write("data/n.xyz", blob(5))
    repo.stage("data/n.xyz")
    done = repo.hook()
    assert COMMIT_LINE in out(done), out(done)
    assert (done.returncode != 0) is (mode_ == "on"), out(done)


@pytest.mark.parametrize(
    "text", [None, "#!/bin/sh\necho own\n", "absent"], ids=["kit", "other", "none"]
)
def test_t8_no_line_without_a_git_lfs_pre_push(tmp_path: Path, text: str | None) -> None:
    """The kit's hook, another hook and no hook."""
    repo = adopted_with(tmp_path, None)
    if text == "absent":
        (repo.top / ".git" / "hooks" / "pre-push").unlink()
    elif text:
        put_push_hook(repo, text)
    repo.write("note.txt", "x\n")
    repo.stage("note.txt")
    done = repo.hook()
    assert done.returncode == 0 and "LFS" not in out(done), out(done)


def test_t8_an_unreadable_hook_prints_nothing(tmp_path: Path) -> None:
    """A directory where the hook should be cannot be read."""
    repo = adopted_with(tmp_path, None)
    hook = repo.top / ".git" / "hooks" / "pre-push"
    hook.unlink()
    hook.mkdir()
    repo.write("note.txt", "x\n")
    repo.stage("note.txt")
    done = repo.hook()
    assert done.returncode == 0 and "LFS" not in out(done), out(done)


def test_t8_no_line_when_not_adopted(tmp_path: Path) -> None:
    """The check itself prints nothing in a repo that has not adopted."""
    repo = both(tmp_path)
    put_push_hook(repo, LFS_HOOK)
    repo.write("note.txt", "x\n")
    repo.stage("note.txt")
    done = repo.cli("check", "--staged")
    assert done.returncode == 0 and out(done) == "", out(done)


def answers(repo: P, code: int) -> None:
    """`adopted` exits `code`; it prints nothing unless it cannot tell, then one stderr line."""
    done = repo.cli("adopted")
    assert done.returncode == code, out(done)
    assert done.stdout == "", done.stdout
    assert len(done.stderr.splitlines()) == (1 if code == 3 else 0), done.stderr


def test_t9_adopted_answers_from_the_index_and_every_branch_tip(tmp_path: Path) -> None:
    """Exit 1 with nothing, 0 by the index, 0 by another branch alone; the work tree is not read."""
    repo = both(tmp_path)
    answers(repo, 1)
    repo.write(SOURCES, ADOPTED)
    answers(repo, 1)
    repo.stage(SOURCES)
    answers(repo, 0)
    repo.git("switch", "-q", "-c", "data")
    commit_raw(repo, "adopt")
    repo.git("switch", "-q", "main")
    answers(repo, 0)


def test_t9_adopted_says_no_for_a_file_of_the_projects_own(tmp_path: Path) -> None:
    """A SOURCES.yml without the schema, even one that is not YAML, is not adopted."""
    repo = both(tmp_path)
    for text in (FOREIGN, "entries: [\n"):
        repo.write(SOURCES, text)
        repo.stage(SOURCES)
        answers(repo, 1)


def test_t9_adopted_cannot_tell(tmp_path: Path) -> None:
    """Broken YAML that mentions the schema, then a git that fails."""
    repo = both(tmp_path)
    repo.write(SOURCES, BROKEN)
    repo.stage(SOURCES)
    answers(repo, 3)
    (repo.top / ".git" / "index").write_bytes(b"not an index")
    answers(repo, 3)


def test_t9_an_unexpected_error_is_cannot_tell_not_no(tmp_path: Path) -> None:
    """A crash must not read as `not adopted` (exit 1)."""
    repo = both(tmp_path)
    script = repo.top / ".agents" / "scripts" / "hyper_data.py"
    text = script.read_text(encoding="utf-8")
    broken = text.replace(
        "def _cmd_adopted(", "def _adoption(*_a):\n    raise RuntimeError\n\n\ndef _cmd_adopted("
    )
    assert broken != text
    script.write_text(broken, encoding="utf-8")
    answers(repo, 3)


def test_t8_a_hook_that_equals_the_kit_is_not_an_lfs_hook(tmp_path: Path) -> None:
    """A kit hook that itself mentions `git lfs`, installed, is just the kit's."""
    repo = adopted_with(tmp_path, None)
    text = LFS_HOOK + "# the kit's own\n"
    put_push_hook(repo, text)
    repo.write(".agents/scripts/pre-push", text)
    repo.write("note.txt", "x\n")
    repo.stage("note.txt")
    done = repo.hook()
    assert done.returncode == 0 and "LFS" not in out(done), out(done)
