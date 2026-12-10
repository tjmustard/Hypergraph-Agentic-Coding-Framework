"""`hyper_migrate.py detect` skips `memory_file` for a project that already has a HACF manifest.

A HACF project writes its own memory files; they are not legacy notes (B27, OPR.99.0.27.8). Every
project is a temp git repository built with the v0.5.9 fixture builder; nothing runs `detect` on
this checkout.
"""

from __future__ import annotations

from pathlib import Path

import test_migrate_specs as specs
import test_migrate_stores as stores

MANIFEST = ".agents/hacf-manifest.json"
SIGNAL = "memory_file:"
OTHER = "legacy_ledger:"


def _detect(project: Path) -> str:
    proc = specs.migrate(project, "detect")
    assert proc.returncode in (0, 1), proc.stdout + proc.stderr
    return proc.stdout


def _with_own_memory(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    project = stores.build(tmp_path)
    note = project / ".agents" / "memory" / "own-notes.md"
    note.write_text("A note this project wrote for itself.\n", encoding="utf-8")
    return project


def test_a_project_without_a_manifest_still_gets_the_memory_file_signal(tmp_path: Path) -> None:
    """The legacy signal stays for a project that has no HACF manifest."""
    project = _with_own_memory(tmp_path)
    assert not (project / MANIFEST).exists()
    assert f"{SIGNAL} .agents/memory/own-notes.md" in _detect(project)


def test_a_project_with_a_manifest_does_not_get_the_memory_file_signal(tmp_path: Path) -> None:
    """With `.agents/hacf-manifest.json` present the same file raises no `memory_file`."""
    project = _with_own_memory(tmp_path)
    (project / MANIFEST).write_text("{}\n", encoding="utf-8")
    assert SIGNAL not in _detect(project)


def test_the_manifest_changes_only_the_memory_file_signal(tmp_path: Path) -> None:
    """Every other signal is the same with and without the manifest."""
    plain = _with_own_memory(tmp_path / "plain")
    marked = _with_own_memory(tmp_path / "marked")
    (marked / MANIFEST).write_text("{}\n", encoding="utf-8")

    def others(text: str) -> list[str]:
        return [
            line
            for line in text.splitlines()
            if SIGNAL not in line and not line.startswith("detect:")
        ]

    assert others(_detect(plain)) == others(_detect(marked))
