"""The data guard wins over a Git LFS pre-push hook only in an adopted project (OPR.99.0.31.6).

Git LFS is never installed or run: the LFS hook is a stand-in that only holds the text
`git lfs pre-push`. Every run is in a temp project built from a temp upstream.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conftest import REPO_ROOT, git, git_env, snapshot
from .test_uninstall import run_uninstaller

MANIFEST_REL = ".agents/hacf-manifest.json"
LFS_HOOK = b'#!/bin/sh\ngit lfs pre-push "$@"\n'
DASH_HOOK = b'#!/bin/sh\nexec git-lfs pre-push "$@"\n'
OTHER_HOOK = b"#!/bin/sh\necho the project's own hook\n"
ADOPTED = "schema: hacf.sources/v1\nentries: []\n"
BROKEN = "schema: hacf.sources/v1\nentries: [\n"
FOREIGN = "entries: [a, b]\n"
NOT_YAML = "entries: [\n"  # broken, and no mention of hacf.sources/


def hook(project: Path) -> Path:
    """The project's installed pre-push hook."""
    return project / ".git" / "hooks" / "pre-push"


def put_hook(project: Path, content: bytes) -> None:
    """Install a pre-push hook of the project's own."""
    hook(project).parent.mkdir(parents=True, exist_ok=True)
    hook(project).write_bytes(content)
    hook(project).chmod(0o755)


def stage_sources(project: Path, scratch: Path, text: str) -> None:
    """Put a SOURCES.yml in the project's index."""
    (project / "SOURCES.yml").write_text(text, encoding="utf-8")
    git(["add", "--", "SOURCES.yml"], project, git_env(scratch))


def backups(project: Path) -> list[Path]:
    """Every backup of a pre-push hook."""
    return sorted(project.glob(".agents/.backup/*/git-hooks/pre-push"))


def kit(project: Path) -> bytes:
    """The kit's pre-push, as installed in the project."""
    return (project / ".agents" / "scripts" / "pre-push").read_bytes()


def kept_line(where: str = ".git/hooks/pre-push") -> str:
    """MR 3's line for a project that has not adopted."""
    return (
        "Git hooks: pre-push NOT installed: kept your Git LFS pre-push hook. HACF's push checks "
        "(research/ and swimlane/ refs, tags) do not run here. To use them instead, replace "
        f"{where} with .agents/scripts/pre-push and upload LFS objects with: "
        "git lfs push <remote> <branch>"
    )


def replaced_line(backup: str) -> str:
    """MR 3's line for a hook that was replaced."""
    return (
        f"Git hooks: pre-push replaced your Git LFS pre-push hook (backup: {backup}). Pushes no "
        "longer upload LFS objects; after each push run: git lfs push <remote> <branch>"
    )


def manifest_hooks(project: Path) -> dict:
    """The git hooks the manifest owns."""
    manifest = json.loads((project / MANIFEST_REL).read_text(encoding="utf-8"))
    return (manifest.get("hooks") or {}).get("git") or {}


def assert_no_lfs_line(output: str) -> None:
    """Neither of MR 3's lines, nor the dry run's."""
    assert "Git LFS" not in output, output


@pytest.mark.parametrize(
    ("content", "sources"),
    [(LFS_HOOK, None), (DASH_HOOK, None), (LFS_HOOK, FOREIGN), (LFS_HOOK, NOT_YAML)],
    ids=["git lfs", "git-lfs", "a SOURCES.yml of the project's own", "broken, no mention"],
)
def test_t1_a_project_that_has_not_adopted_keeps_its_lfs_hook(
    project, run_install, scratch, upstream, content: bytes, sources: str | None
) -> None:
    """The hook is byte-identical, reported, unowned by the manifest; uninstall leaves it."""
    put_hook(project, content)
    if sources:
        stage_sources(project, scratch, sources)
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert hook(project).read_bytes() == content
    assert f"- {kept_line()}" in run.output, run.output
    assert "replaced your Git LFS" not in run.output, run.output
    assert backups(project) == []
    owned = manifest_hooks(project)
    assert "pre-push" not in owned
    assert {"pre-commit", "commit-msg"} <= set(owned)
    for name in ("pre-commit", "commit-msg"):
        assert (project / ".git" / "hooks" / name).is_file(), name
    gone = run_uninstaller(scratch, upstream.url, project, "-y")
    assert gone.returncode == 0, gone.output
    assert hook(project).read_bytes() == content
    assert not (project / ".git" / "hooks" / "pre-commit").exists()


def assert_replaced(project: Path, output: str, content: bytes) -> None:
    """The kit's hook is installed and owned, the old one is backed up, MR 3's line printed."""
    assert hook(project).read_bytes() == kit(project)
    [backup] = backups(project)
    assert backup.read_bytes() == content
    assert f"- {replaced_line(backup.relative_to(project).as_posix())}" in output, output
    assert "pre-push NOT installed" not in output, output
    assert "pre-push" in manifest_hooks(project)


def test_t2_an_adopted_project_gets_the_kit_hook(project, run_install, scratch) -> None:
    """Adopted in the index: replaced, backed up, reported."""
    put_hook(project, LFS_HOOK)
    stage_sources(project, scratch, ADOPTED)
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert_replaced(project, run.output, LFS_HOOK)


def test_t2_adoption_on_a_branch_tip_alone_replaces_it(project, run_install, scratch) -> None:
    """A branch other than the checked-out one adopted."""
    env = git_env(scratch)
    git(["commit", "-q", "--allow-empty", "-m", "first"], project, env)
    git(["switch", "-q", "-c", "data"], project, env)
    stage_sources(project, scratch, ADOPTED)
    git(["commit", "-q", "-m", "adopt"], project, env)
    git(["switch", "-q", "main"], project, env)
    put_hook(project, LFS_HOOK)
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert_replaced(project, run.output, LFS_HOOK)


def test_t3_a_sources_file_that_cannot_be_read_replaces_it(project, run_install, scratch) -> None:
    """It mentions hacf.sources/ and does not parse: the guard wins."""
    put_hook(project, LFS_HOOK)
    stage_sources(project, scratch, BROKEN)
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert_replaced(project, run.output, LFS_HOOK)


@pytest.mark.parametrize(
    "script",
    ["import sys\nsys.exit(2)\n", "raise RuntimeError('broken')\n"],
    ids=["another exit code", "a crash, which also exits 1"],
)
def test_t3_an_answer_that_is_not_clear_replaces_it(
    project, run_install, make_upstream, script: str
) -> None:
    """Only a clean exit 1 keeps the LFS hook."""
    source = make_upstream({".agents/scripts/hyper_data.py": script})
    put_hook(project, LFS_HOOK)
    run = run_install(project, "-y", "--ides=claude", source=source)
    assert run.returncode == 0, run.output
    assert_replaced(project, run.output, LFS_HOOK)


@pytest.mark.parametrize("sources", [None, ADOPTED], ids=["not adopted", "adopted"])
def test_t4_a_hook_without_git_lfs_is_replaced_as_before(
    project, run_install, scratch, sources: str | None
) -> None:
    """Today's behaviour, with neither new line."""
    put_hook(project, OTHER_HOOK)
    if sources:
        stage_sources(project, scratch, sources)
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert hook(project).read_bytes() == kit(project)
    [backup] = backups(project)
    assert backup.read_bytes() == OTHER_HOOK
    assert_no_lfs_line(run.output)


@pytest.mark.parametrize(
    ("sources", "says", "not_says"),
    [
        (None, "[DRY-RUN] would keep your Git LFS pre-push hook", "would replace your Git LFS"),
        (ADOPTED, "[DRY-RUN] would replace your Git LFS pre-push hook", "would keep your Git LFS"),
    ],
    ids=["not adopted", "adopted"],
)
def test_t5_a_dry_run_names_the_outcome_and_writes_nothing(
    project, run_install, scratch, sources: str | None, says: str, not_says: str
) -> None:
    """An upgrade's dry run: the project is byte-identical after it."""
    first = run_install(project, "-y", "--ides=claude")
    assert first.returncode == 0, first.output
    put_hook(project, LFS_HOOK)
    if sources:
        stage_sources(project, scratch, sources)
    before = snapshot(project)
    run = run_install(project, "-y", "--ides=claude", "--dry-run")
    assert run.returncode == 0, run.output
    assert says in run.output, run.output
    assert not_says not in run.output, run.output
    assert f"would install {'.git/hooks/pre-push'}" not in run.output, run.output
    assert snapshot(project) == before


def test_t5_a_dry_run_asks_the_new_kit_not_the_installed_one(project, run_install, scratch) -> None:
    """The installed script may predate `adopted`; a dry run does not rely on it."""
    first = run_install(project, "-y", "--ides=claude")
    assert first.returncode == 0, first.output
    (project / ".agents" / "scripts" / "hyper_data.py").write_text(
        "import sys\nsys.exit(2)\n", encoding="utf-8"
    )
    put_hook(project, LFS_HOOK)
    run = run_install(project, "-y", "--ides=claude", "--dry-run")
    assert run.returncode == 0, run.output
    assert "[DRY-RUN] would keep your Git LFS pre-push hook" in run.output, run.output


@pytest.mark.parametrize("dry", [[], ["--dry-run"]], ids=["repair", "repair dry run"])
def test_t5_repair_keeps_the_hook_and_prints_no_new_line(
    project, run_install, scratch, dry: list[str]
) -> None:
    """`--mode=repair` keeps a present hook, adopted or not."""
    first = run_install(project, "-y", "--ides=claude")
    assert first.returncode == 0, first.output
    put_hook(project, LFS_HOOK)
    stage_sources(project, scratch, ADOPTED)
    run = run_install(project, "-y", "--ides=claude", "--mode=repair", *dry)
    assert run.returncode == 0, run.output
    assert hook(project).read_bytes() == LFS_HOOK
    assert_no_lfs_line(run.output)


def test_t4_a_hook_that_equals_the_kit_is_not_an_lfs_hook(
    project, run_install, make_upstream
) -> None:
    """A kit hook that itself mentions `git lfs`, already installed, is just the kit's."""
    text = (REPO_ROOT / ".agents" / "scripts" / "pre-push").read_text(encoding="utf-8")
    source = make_upstream({".agents/scripts/pre-push": text + "# see git lfs pre-push\n"})
    for _ in range(2):
        run = run_install(project, "-y", "--ides=claude", source=source)
        assert run.returncode == 0, run.output
        assert_no_lfs_line(run.output)
    assert hook(project).read_bytes() == kit(project)
    assert "pre-push" in manifest_hooks(project)
