"""The upgrade lands the data guard's files and changes nothing until a project adopts (S10).

A fresh install and an upgrade from an install that predates the guard both put
`hyper_data.py`, `hyper_licences.py`, `safe_licences.yml` and the two hooks in place, byte-equal to
the kit; neither creates `SOURCES.yml`, `DATA_ATTRIBUTION.md` or a `data:` key; the uninstaller
removes the three new files. Every run is in a temp project built from a temp upstream.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .conftest import REPO_ROOT, git, git_env, sha256
from .test_uninstall import run_uninstaller

MANIFEST_REL = ".agents/hacf-manifest.json"
NEW_FILES = (
    ".agents/scripts/hyper_data.py",
    ".agents/scripts/hyper_licences.py",
    ".agents/config/safe_licences.yml",
)
HOOKS = ("pre-commit", "pre-push")
NEVER = ("SOURCES.yml", "DATA_ATTRIBUTION.md")
# The public export build of the last release before the guard holds the older hooks' bytes.
EXPORT_TWIN = "95191c6c01bce5350afdfcd8359939c934680e2e"


def older_hook(name: str) -> bytes:
    """The hook as it was before the guard (the v0.6.13 export build)."""
    return subprocess.run(
        ["git", "show", f"{EXPORT_TWIN}:.agents/scripts/{name}"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout


def hooks_dir(project: Path) -> Path:
    """The project's git hooks folder (a plain repository: `.git/hooks`)."""
    return project / ".git" / "hooks"


def assert_guard_files_in_place(project: Path) -> None:
    """The three files and both hooks equal the kit's; nothing a project adopts was created."""
    for rel in NEW_FILES:
        assert (project / rel).read_bytes() == (REPO_ROOT / rel).read_bytes(), rel
    for name in HOOKS:
        kit = (REPO_ROOT / ".agents" / "scripts" / name).read_bytes()
        assert (project / ".agents" / "scripts" / name).read_bytes() == kit, name
        assert (hooks_dir(project) / name).read_bytes() == kit, name
    for rel in NEVER:
        assert not (project / rel).exists(), rel
    local = project / ".agents" / "local" / "hacf.yml"
    assert not local.exists() or "data:" not in local.read_text(encoding="utf-8")


def test_a_fresh_install_lands_the_guard_and_adopts_nothing(project, run_install) -> None:
    """MR 1: the files and hooks equal the kit; no SOURCES.yml, attribution file or data key."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert_guard_files_in_place(project)
    manifest = json.loads((project / MANIFEST_REL).read_text(encoding="utf-8"))
    for rel in NEW_FILES:
        assert rel in manifest["files"], rel


def test_an_upgrade_from_an_install_before_the_guard_lands_it(project, run_install) -> None:
    """MR 1, MR 2: an older install (no guard files, the older hooks) is brought to the kit's."""
    first = run_install(project, "-y", "--ides=claude")
    assert first.returncode == 0, first.output
    manifest = json.loads((project / MANIFEST_REL).read_text(encoding="utf-8"))
    for rel in NEW_FILES:
        (project / rel).unlink()
        manifest["files"].pop(rel, None)
    (project / MANIFEST_REL).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    for name in HOOKS:
        for where in (project / ".agents" / "scripts", hooks_dir(project)):
            (where / name).write_bytes(older_hook(name))
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    assert "UPGRADE mode" in run.output
    assert_guard_files_in_place(project)


def test_after_the_upgrade_a_commit_behaves_as_before(project, run_install, scratch) -> None:
    """MR 2: without SOURCES.yml the installed hooks let an ordinary commit through."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    (project / "notes.txt").write_text("plain text\n", encoding="utf-8")
    git(["add", "notes.txt"], project, git_env(scratch))
    out = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "notes"],
        cwd=project,
        env={**git_env(scratch)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "data guard" not in (out.stdout + out.stderr).lower()
    for rel in NEVER:
        assert not (project / rel).exists()


def test_the_uninstaller_removes_the_three_new_files(
    project, run_install, scratch, upstream
) -> None:
    """MR 1: the manifest lists them and an unmodified copy goes."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    for rel in NEW_FILES:
        assert (project / rel).is_file(), rel
    run = run_uninstaller(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    for rel in NEW_FILES:
        assert not (project / rel).exists(), rel


def test_a_modified_new_file_is_kept_by_the_uninstaller(
    project, run_install, scratch, upstream
) -> None:
    """The same rule as any kit file: an edited copy stays."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    edited = project / ".agents/config/safe_licences.yml"
    before = sha256(edited)
    with edited.open("a", encoding="utf-8") as handle:
        handle.write("# a team note\n")
    assert sha256(edited) != before
    run = run_uninstaller(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    assert edited.exists()
