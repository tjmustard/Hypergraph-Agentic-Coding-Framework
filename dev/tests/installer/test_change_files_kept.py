"""An upgrade and an uninstall leave a project's change files in place (v0617 slice 02, T9)."""

from __future__ import annotations

from pathlib import Path

from .conftest import run_installer
from .test_uninstall import run_uninstaller

CHANGE = ".agents/ledger/changes/work-abc123/000001-mark.json"
BYTES = b'{\n  "schema": "hacf.change/v1"\n}\n'


def test_change_files_survive_an_upgrade_and_an_uninstall(
    project: Path, scratch: Path, upstream, run_install
) -> None:
    """Change files survive an upgrade and an uninstall."""
    run = run_install(project, "-y", "--ides=claude")
    assert run.returncode == 0, run.output
    change = project / CHANGE
    change.parent.mkdir(parents=True)
    change.write_bytes(BYTES)
    assert (project / ".agents" / "scripts" / "hyper_changes.py").is_file()

    run = run_installer(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    assert change.read_bytes() == BYTES

    run = run_uninstaller(scratch, upstream.url, project, "-y")
    assert run.returncode == 0, run.output
    assert change.read_bytes() == BYTES
    assert not (project / ".agents" / "scripts" / "hyper_changes.py").exists()
