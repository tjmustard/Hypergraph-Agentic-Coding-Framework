"""The installer's migration hint is for a project that had no HACF manifest (B27, OPR.99.0.27.8).

`Migration: review it with …hyper_migrate.py plan` is printed on an upgrade only when
`.agents/hacf-manifest.json` did not exist before the run; a project already on HACF has nothing
to migrate. `--migrate` is unchanged. Every run happens in a temp project.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .conftest import Run

HINT = "Migration: review it with python3 .agents/scripts/hyper_migrate.py plan"
MANIFEST_REL = ".agents/hacf-manifest.json"
ARGS = ("-y", "--ides=claude")


def test_an_upgrade_of_a_project_with_a_manifest_prints_no_hint(
    project: Path, run_install: Callable[..., Run]
) -> None:
    """A project that already has a manifest is not told to review a migration."""
    first = run_install(project, *ARGS)
    assert first.returncode == 0, first.output
    assert (project / MANIFEST_REL).is_file()
    second = run_install(project, *ARGS)
    assert second.returncode == 0, second.output
    assert "UPGRADE mode" in second.output
    assert HINT not in second.output


def test_an_upgrade_of_a_project_without_a_manifest_prints_the_hint(
    project: Path, run_install: Callable[..., Run]
) -> None:
    """HACF scripts but no manifest (a legacy install): the hint stays."""
    first = run_install(project, *ARGS)
    assert first.returncode == 0, first.output
    (project / MANIFEST_REL).unlink()
    second = run_install(project, *ARGS)
    assert second.returncode == 0, second.output
    assert "UPGRADE mode" in second.output
    assert (project / MANIFEST_REL).is_file()  # written by this run, after the check
    assert HINT in second.output


def test_a_fresh_install_prints_no_hint(project: Path, run_install: Callable[..., Run]) -> None:
    """A fresh install never printed it."""
    first = run_install(project, *ARGS)
    assert first.returncode == 0, first.output
    assert HINT not in first.output
