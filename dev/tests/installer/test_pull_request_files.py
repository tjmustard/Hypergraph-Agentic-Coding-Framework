"""The installer ships the pull-request scripts, the uninstaller removes them and keeps the data.

v0617 slice 12, T4. The pull-request page lives in `docs/`, which the installer never copies into
a project (the same as every other page there), so the test says that too.
"""

from __future__ import annotations

from pathlib import Path

from .conftest import run_installer
from .test_uninstall import run_uninstaller

SCRIPTS = ("hyper_pr.py", "hyper_pr_check.py", "hyper_pr_lore.py", "hyper_changes.py")
CHANGE = ".agents/ledger/changes/work-abc123/000001-mark.json"
APPLIED = ".agents/ledger/lore-applied.txt"
CHANGE_BYTES = b'{\n  "schema": "hacf.change/v1"\n}\n'
APPLIED_BYTES = b"work-abc123/000001-mark.json 0000 ADR-0001\n"


def test_the_installer_ships_the_scripts_and_the_uninstaller_keeps_the_data(
    project: Path, scratch: Path, upstream, run_install
) -> None:
    """T4: four scripts in, four scripts out, and the change files and `lore-applied.txt` stay."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    for name in SCRIPTS:
        assert (project / ".agents" / "scripts" / name).is_file(), name
    assert not (project / "docs" / "PULL_REQUESTS.md").exists()
    (project / CHANGE).parent.mkdir(parents=True)
    (project / CHANGE).write_bytes(CHANGE_BYTES)
    (project / APPLIED).write_bytes(APPLIED_BYTES)

    run = run_installer(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    assert (project / CHANGE).read_bytes() == CHANGE_BYTES
    assert (project / APPLIED).read_bytes() == APPLIED_BYTES

    run = run_uninstaller(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    for name in SCRIPTS:
        assert not (project / ".agents" / "scripts" / name).exists(), name
    assert (project / CHANGE).read_bytes() == CHANGE_BYTES
    assert (project / APPLIED).read_bytes() == APPLIED_BYTES
