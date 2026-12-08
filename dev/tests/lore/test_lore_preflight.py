"""`hyper_lore.py preflight`: read-only; the gate hook is what refuses it (OPR.99.0.25.9)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from conftest import SCRIPTS_DIR, clean_env

LINE = "preflight: no refusal; this proves the mode only when the lore gate hook is loaded"


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    """Run hyper_lore.py in cwd."""
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "hyper_lore.py"), *args],
        cwd=cwd,
        env=clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def listing(root: Path) -> dict[str, bytes | None]:
    """Every path under root, with the bytes of each file."""
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def test_preflight_prints_the_line_and_writes_nothing(tmp_path: Path) -> None:
    """Exit 0, the exact line, and a byte-identical tree: no pending, ticket or lock."""
    pending = tmp_path / ".agents/state/lore/pending"
    pending.mkdir(parents=True)
    (pending / "ADR-0003.json").write_text("{}", encoding="utf-8")
    before = listing(tmp_path)
    done = run(tmp_path, "preflight")
    assert (done.returncode, done.stdout, done.stderr) == (0, LINE + "\n", "")
    assert listing(tmp_path) == before


def test_preflight_takes_no_argument(tmp_path: Path) -> None:
    """Anything besides -h is a usage error."""
    assert run(tmp_path, "preflight", "ADR-0003").returncode == 2
    assert run(tmp_path, "preflight", "-h").returncode == 0


def test_help_lists_preflight(tmp_path: Path) -> None:
    """The command list names it."""
    assert "preflight" in run(tmp_path, "--help").stdout
