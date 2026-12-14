"""B36: the v0.6.0 bootstrap gate never reads a validator's `notice:` line as a change.

hyper_lore.py validate prints read-only `notice:` lines (canon_supersede_notices) that never
change its exit code. _findings drops them, so run_validators reports no change for one, while
a new `error:` line still counts. The repositories are throwaway ones under tmp_path, with a
stand-in validator script.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from conftest import REPO_ROOT

GATE_PATH = REPO_ROOT / "dev" / "scripts" / "v060_gate.py"


def _load_gate():
    spec = importlib.util.spec_from_file_location("v060_gate", GATE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


gate = _load_gate()

LORE = ".agents/scripts/hyper_lore.py"
LINES = "validator-lines.txt"
# A stand-in for hyper_lore.py validate: it prints validator-lines.txt from its working
# directory (the tree it validates) and exits 0, as a validate run with notices does.
STAND_IN = (
    f"from pathlib import Path\n\nprint(Path('{LINES}').read_text(encoding='utf-8'), end='')\n"
)
NOTICE = "notice: L-0002 is CANON while CANON L-0001 supersedes it, with no back-link"


def test_findings_drops_notice_lines():
    """T1: _findings keeps an error line and drops a notice line."""
    output = f"  {NOTICE}\nerror: L-0003: missing field\n\n"
    assert gate._findings(output, ()) == ["error: L-0003: missing field"]


def _repo_with_validator(tmp_git_repo) -> tuple[Path, str]:
    """Commit the stand-in validator with one error line; return (repo path, base sha)."""
    repo = tmp_git_repo
    repo.write(LORE, STAND_IN)
    repo.write(LINES, "error: L-0003: missing field\n")
    base = repo.commit("fixture: stand-in validator")
    return repo.path, base


def test_run_validators_ignores_a_new_notice(tmp_git_repo):
    """T2: an extra notice line on the working tree is no validator change."""
    path, base = _repo_with_validator(tmp_git_repo)
    tmp_git_repo.write(LINES, f"error: L-0003: missing field\n{NOTICE}\n")
    problems, changes = gate.run_validators(path, "test", base)
    assert problems == []
    assert changes == []


def test_run_validators_reports_a_new_error(tmp_git_repo):
    """T2: an extra error line on the working tree is still one validator change."""
    path, base = _repo_with_validator(tmp_git_repo)
    tmp_git_repo.write(LINES, f"error: L-0003: missing field\n{NOTICE}\nerror: L-0004: bad\n")
    problems, changes = gate.run_validators(path, "test", base)
    assert problems == []
    assert [(change.label, change.new) for change in changes] == [
        (f"{LORE} validate", ["error: L-0004: bad"])
    ]
