"""HACF's own README passes the README standard it ships (OPR.0.6.9.1).

Runs `hyper_readme.py check --json` on the repository root. "not-adopted" also exits 0, so the
status is asserted too. Reads files, writes nothing.
"""

from __future__ import annotations

import json
import subprocess
import sys

from conftest import REPO_ROOT

CHECKER = REPO_ROOT / ".agents" / "scripts" / "hyper_readme.py"


def test_the_repository_readme_passes_the_standard() -> None:
    """`check` on the repository root is a pass, not merely "not adopted"."""
    result = subprocess.run(
        [sys.executable, "-B", str(CHECKER), "check", "--json", "--root", str(REPO_ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(result.stdout)
    assert report["problems"] == []
    assert (report["status"], result.returncode) == ("pass", 0)
    assert report["warnings"] == []
