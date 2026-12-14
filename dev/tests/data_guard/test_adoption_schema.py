"""Adoption is a root SOURCES.yml that declares the hacf.sources schema (OPR.99.0.31.2).

Every repository is a temporary `git init` under `tmp_path`, with the two hooks and the kit
scripts copied in. Every byte is generated here and nothing third-party is read.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest
from test_commit_check import HACF_YML, SOURCES, blob, out
from test_push_guard import BLOCKED, P, _shim_python, refused, world
from test_release_lines import Project
from test_sources_schema import cli, make_repo

NOT_YAML = "SOURCES.yml mentions hacf.sources but is not valid YAML"
NOTICE = "notice: SOURCES.yml does not declare the hacf.sources schema; not adopted"
UNADOPT = (
    "SOURCES.yml no longer declares schema hacf.sources/v1 in an adopted repo; to un-adopt, "
    "the person sets git config --local hacf.dataGuard off first"
)
DELETED = (
    "SOURCES.yml is deleted in an adopted repo; to un-adopt, the person sets git config "
    "--local hacf.dataGuard off first"
)
FOREIGN = "entries: [a, b]\n"
MENTION = "# not ours; see hacf.sources/v1\nentries: [a, b]\n"
ADOPTED = "schema: hacf.sources/v1\nentries: []\n"
BROKEN = "schema: hacf.sources/v1\nentries: [\n"


def both(tmp_path: Path) -> P:
    """A repository with a bare remote, the kit and both hooks."""
    repo = world(tmp_path)
    repo.install()
    return repo


def commit_raw(repo: P, message: str, *paths: str) -> str:
    """Commit in a clone that has no pre-commit hook, then put the hook back."""
    hook = repo.top / ".git" / "hooks" / "pre-commit"
    had = hook.exists()
    hook.unlink(missing_ok=True)
    if paths:
        repo.stage(*paths)
    repo.git("commit", "-q", "-m", message)
    if had:
        repo.install()
    return repo.sha()


def adopt_and_push(repo: P) -> None:
    """Commit the config and an adopted SOURCES.yml, and give the remote a copy."""
    repo.config({"paths": ["data/**"]})
    repo.write(SOURCES, ADOPTED)
    commit_raw(repo, "adopt", HACF_YML, SOURCES)
    done = repo.push("origin", "main")
    assert done.returncode == 0, out(done)


def shimmed(tmp_path: Path) -> tuple[Path, Path]:
    """A python3 shim directory and the log of every python3 it starts."""
    log = tmp_path / "python.log"
    log.write_text("", encoding="utf-8")
    _shim_python(tmp_path / "shim", log)
    return tmp_path / "shim", log


# ---- T1: a foreign SOURCES.yml ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "python"), [(FOREIGN, False), (MENTION, True)], ids=["no mention", "comment only"]
)
def test_a_foreign_file_is_not_adopted_at_commit_or_push(
    tmp_path: Path, text: str, python: bool
) -> None:
    """Both hooks print nothing; python starts only when the file mentions hacf.sources/."""
    repo = both(tmp_path)
    shim, log = shimmed(tmp_path)
    repo.write(SOURCES, text)
    repo.write("data/n.xyz", blob(5))
    repo.stage(SOURCES, "data/n.xyz")
    done = repo.hook(path_prefix=shim)
    assert done.returncode == 0 and out(done) == "", out(done)
    assert bool(log.read_text(encoding="utf-8")) is python
    log.write_text("", encoding="utf-8")
    commit_raw(repo, "foreign", SOURCES)
    done = repo.direct(repo.line(), path_prefix=shim)
    assert done.returncode == 0 and out(done) == "", out(done)
    assert bool(log.read_text(encoding="utf-8")) is python


def test_deleting_or_replacing_a_foreign_file_is_not_refused(tmp_path: Path) -> None:
    """A project's own SOURCES.yml is its own: delete it, then adopt, then push."""
    repo = both(tmp_path)
    repo.write(SOURCES, MENTION)
    commit_raw(repo, "their own file", SOURCES)
    repo.git("rm", "-q", SOURCES)
    done = repo.hook()
    assert done.returncode == 0 and out(done) == "", out(done)
    commit_raw(repo, "drop their file")
    adopt_and_push(repo)


def test_a_foreign_copy_on_another_branch_adds_nothing(tmp_path: Path) -> None:
    """Beside an adopted tip, a foreign file is no copy: no problem line."""
    repo = both(tmp_path)
    repo.git("checkout", "-q", "-b", "other")
    repo.write(SOURCES, FOREIGN)
    commit_raw(repo, "foreign", SOURCES)
    repo.git("checkout", "-q", "main")
    adopt_and_push(repo)
    done = repo.direct(repo.line("refs/heads/other"))
    assert done.returncode == 0 and out(done) == "", out(done)


# ---- T2: every way to write the schema ----------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "schema: hacf.sources/v1\nentries: []\n",
        'schema: "hacf.sources/v1"\nentries: []\n',
        "schema: 'hacf.sources/v1'\nentries: []\n",
        "schema: hacf.sources/v1  # note\nentries: []\n",
        "schema: hacf.sources/v1\r\nentries: []\r\n",
        "﻿schema: hacf.sources/v1\nentries: []\n",
    ],
    ids=["plain", "double", "single", "comment", "crlf", "bom"],
)
def test_each_form_of_the_schema_line_is_adopted(tmp_path: Path, text: str) -> None:
    """A guarded file with no entry is refused at commit."""
    repo = both(tmp_path)
    repo.config({"paths": ["data/**"]})
    repo.write(SOURCES, text.encode("utf-8"))
    repo.write("data/n.xyz", blob(5))
    repo.stage(HACF_YML, SOURCES, "data/n.xyz")
    done = repo.hook()
    assert done.returncode != 0 and "unlisted: data/n.xyz" in out(done), out(done)


# ---- T3: removing the schema --------------------------------------------------------------------

REMOVALS = {
    "line removed": "entries: []\n",
    "line commented out": "# schema: hacf.sources/v1\nentries: []\n",
}


@pytest.mark.parametrize("text", list(REMOVALS.values()), ids=list(REMOVALS))
def test_removing_the_schema_is_refused_at_commit(tmp_path: Path, text: str) -> None:
    """HEAD adopted, the index not: refused like a deletion."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    repo.write(SOURCES, text)
    repo.stage(SOURCES)
    done = repo.hook()
    assert done.returncode != 0 and UNADOPT in out(done), out(done)


@pytest.mark.parametrize("text", list(REMOVALS.values()), ids=list(REMOVALS))
def test_removing_the_schema_is_refused_at_push(tmp_path: Path, text: str) -> None:
    """The commit that removes it is named."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    repo.write(SOURCES, text)
    sha = commit_raw(repo, "un-adopt", SOURCES)
    refused(
        repo.push("origin", "main"),
        f"a commit in this push removes the hacf.sources schema from SOURCES.yml ({sha[:7]}); "
        "to un-adopt, the person sets git config --local hacf.dataGuard off first",
    )


def test_re_adding_the_schema_does_not_hide_its_removal(tmp_path: Path) -> None:
    """The tip is adopted again, but a commit in the range removed the schema."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    repo.write(SOURCES, "entries: []\n")
    sha = commit_raw(repo, "un-adopt", SOURCES)
    repo.write(SOURCES, ADOPTED)
    commit_raw(repo, "re-adopt", SOURCES)
    refused(repo.push("origin", "main"), "removes the hacf.sources schema", sha[:7])


def test_a_merge_that_takes_the_unadopted_side_is_refused(tmp_path: Path) -> None:
    """Each parent is compared: one adopted parent and an unadopted result is a removal."""
    repo = both(tmp_path)
    repo.git("checkout", "-q", "-b", "side")
    repo.write(SOURCES, FOREIGN)
    commit_raw(repo, "foreign", SOURCES)
    repo.git("checkout", "-q", "main")
    adopt_and_push(repo)
    repo.git("merge", "-q", "--no-commit", "-s", "ours", "side")
    repo.write(SOURCES, FOREIGN)
    sha = commit_raw(repo, "merge side", SOURCES)
    refused(repo.push("origin", "main"), "removes the hacf.sources schema", sha[:7])


def test_a_deletion_keeps_its_messages(tmp_path: Path) -> None:
    """Deleting an adopted file is refused with today's words at commit and push."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    repo.git("rm", "-q", SOURCES)
    done = repo.hook()
    assert done.returncode != 0 and DELETED in out(done), out(done)
    sha = commit_raw(repo, "delete")
    refused(
        repo.push("origin", "main"),
        f"a commit in this push deletes SOURCES.yml ({sha[:7]}); to un-adopt, the person sets",
    )


# ---- T4: a mention that does not parse ----------------------------------------------------------


def test_a_broken_file_that_mentions_the_schema_is_refused(tmp_path: Path) -> None:
    """Fail closed at commit, at push and in validate."""
    repo = both(tmp_path)
    repo.write(SOURCES, BROKEN)
    repo.stage(SOURCES)
    done = repo.hook()
    assert done.returncode != 0 and NOT_YAML in out(done), out(done)
    commit_raw(repo, "broken", SOURCES)
    done = repo.push("origin", "main")
    assert done.returncode != 0 and BLOCKED in out(done), out(done)
    assert f"refs/heads/main: {NOT_YAML}" in out(done)
    listed = cli(repo.top, "validate")
    assert listed.returncode == 1 and NOT_YAML in listed.stdout, out(listed)


def test_a_broken_head_copy_cannot_be_dropped_silently(tmp_path: Path) -> None:
    """HEAD cannot be read, so removing the file is refused too."""
    repo = both(tmp_path)
    repo.write(SOURCES, BROKEN)
    commit_raw(repo, "broken", SOURCES)
    repo.git("rm", "-q", SOURCES)
    done = repo.hook()
    assert done.returncode != 0 and NOT_YAML in out(done), out(done)


# ---- T6: the other readers ----------------------------------------------------------------------


@pytest.mark.parametrize("text", [FOREIGN, MENTION, "- a list\n"], ids=["map", "comment", "list"])
def test_validate_on_a_foreign_file_is_a_notice(tmp_path: Path, text: str) -> None:
    """No other check runs and the exit is 0."""
    top = make_repo(tmp_path)
    (top / SOURCES).write_text(text, encoding="utf-8")
    done = cli(top, "validate")
    assert done.returncode == 0 and done.stdout == f"{NOTICE}\n", done.stdout + done.stderr


def test_release_lines_and_the_release_gate_on_a_foreign_file(tmp_path: Path) -> None:
    """release-lines exits 1 with the notice; the release check runs no data step."""
    project = Project(tmp_path)
    (project.top / SOURCES).write_text(FOREIGN, encoding="utf-8")
    listed = project.lines()
    assert listed.returncode == 1 and listed.stdout == "", listed.stdout + listed.stderr
    assert listed.stderr == f"{NOTICE}\n"
    project.changelog(None)
    done: subprocess.CompletedProcess = project.gate()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "SOURCES.yml" not in done.stdout


def test_the_release_gate_reports_a_broken_mention(tmp_path: Path) -> None:
    """The gate cannot tell, so it refuses with the adoption error."""
    project = Project(tmp_path)
    (project.top / SOURCES).write_text(BROKEN, encoding="utf-8")
    project.changelog(None)
    done = project.gate()
    assert done.returncode == 1 and NOT_YAML in done.stdout, done.stdout + done.stderr


# ---- P350: a symlink or a gitlink in the file's place -------------------------------------------


def replace_sources(repo: P, kind: str) -> None:
    """Stage a symlink or a gitlink where the adopted SOURCES.yml was."""
    if kind == "symlink":
        (repo.top / SOURCES).unlink()
        (repo.top / SOURCES).symlink_to("elsewhere.yml")
        repo.stage(SOURCES)
        return
    absent = hashlib.sha1(b"a commit that no repository here holds").hexdigest()
    target = repo.sha() if kind == "gitlink, commit here" else absent
    repo.git("rm", "-q", "--cached", SOURCES)
    repo.git("update-index", "--add", "--cacheinfo", f"160000,{target},{SOURCES}")


KINDS = ["symlink", "gitlink, commit here", "gitlink, commit absent"]


@pytest.mark.parametrize("kind", KINDS)
def test_replacing_the_file_by_a_link_is_refused_at_push(tmp_path: Path, kind: str) -> None:
    """A type change removes the schema: the push is refused, never a git error or a pass."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    replace_sources(repo, kind)
    sha = commit_raw(repo, "link")
    refused(
        repo.push("origin", "main"),
        f"a commit in this push removes the hacf.sources schema from SOURCES.yml ({sha[:7]}); "
        "to un-adopt, the person sets git config --local hacf.dataGuard off first",
    )


@pytest.mark.parametrize("kind", KINDS)
def test_replacing_the_file_by_a_link_is_refused_at_commit(tmp_path: Path, kind: str) -> None:
    """The index copy is not adopted, and it is not a deletion."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    replace_sources(repo, kind)
    done = repo.hook()
    assert done.returncode != 0 and UNADOPT in out(done), out(done)


# ---- what nothing else pins ---------------------------------------------------------------------


def test_a_merge_whose_second_parent_alone_is_adopted_is_refused(tmp_path: Path) -> None:
    """Every parent is compared, not only the first."""
    repo = both(tmp_path)
    repo.git("branch", "plain")
    adopt_and_push(repo)
    repo.git("checkout", "-q", "plain")
    repo.write(SOURCES, FOREIGN)
    commit_raw(repo, "foreign", SOURCES)
    repo.git("merge", "-q", "--no-commit", "-s", "ours", "main")
    sha = commit_raw(repo, "merge main")
    parents = repo.git("rev-list", "--parents", "-1", "HEAD").split()[1:]
    assert len(parents) == 2 and parents[1] == repo.sha("main")
    refused(repo.push("origin", "plain"), "removes the hacf.sources schema", sha[:7])


def test_an_unadopted_push_reads_nothing_else(tmp_path: Path) -> None:
    """A mention in a comment starts python, which judges no file by data.paths."""
    repo = both(tmp_path)
    repo.config({"paths": ["data/**"]})
    repo.write(SOURCES, MENTION)
    repo.write("data/n.xyz", blob(5))
    commit_raw(repo, "data beside their file", HACF_YML, SOURCES, "data/n.xyz")
    done = repo.push("origin", "main")
    assert done.returncode == 0 and out(done) == "", out(done)


@pytest.mark.parametrize("status", [1, 128])
def test_a_failing_cat_file_in_the_commit_probe_blocks(tmp_path: Path, status: int) -> None:
    """A git that cannot read the copy is never read as "no mention"."""
    repo = both(tmp_path)
    adopt_and_push(repo)
    repo.write("docs/x.md", b"x\n")
    repo.stage("docs/x.md")
    shim = tmp_path / "git-shim"
    shim.mkdir()
    (shim / "git").write_text(
        f'#!/usr/bin/env bash\nif [[ "$1" == cat-file && "$2" == blob ]]; then exit {status}; fi\n'
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    (shim / "git").chmod(0o755)
    done = repo.hook(path_prefix=shim)
    assert done.returncode != 0, out(done)
    assert "git could not tell whether this repo has adopted the data guard (exit 128)" in out(done)
