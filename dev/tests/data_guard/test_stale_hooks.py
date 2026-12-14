"""`hyper_data.py validate` reports a clone whose hooks differ from the kit's (S10, R418).

The line is information: the exit code is what it was. Every repository is a temp `git init`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_sources_schema import cli, covered, doc, make_repo, own, write_sources

HOOKS = ("pre-commit", "pre-push")


def line(hook: str) -> str:
    """The expected report line for one hook."""
    return (
        f"stale hooks: {hook} differs from .agents/scripts/{hook} "
        "(refresh with: bash .agents/state/hacf/installer/HACF-install.sh; "
        "--mode=repair keeps existing hooks)"
    )


def adopted(tmp_path: Path) -> Path:
    """A repository with a valid SOURCES.yml, the kit's two hooks and the same two installed."""
    top = make_repo(tmp_path)
    write_sources(top, doc(own("outputs/**")))
    kit = top / ".agents" / "scripts"
    kit.mkdir(parents=True)
    for name in HOOKS:
        (kit / name).write_text(f"#!/bin/sh\n# kit {name}\n", encoding="utf-8")
        (top / ".git" / "hooks" / name).write_text(f"#!/bin/sh\n# kit {name}\n", encoding="utf-8")
    return top


def test_equal_hooks_print_nothing(tmp_path: Path) -> None:
    """Byte-equal hooks: no line and the usual ok line."""
    top = adopted(tmp_path)
    done = cli(top, "validate")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "stale hooks" not in done.stdout
    assert "SOURCES.yml: ok" in done.stdout


@pytest.mark.parametrize("hook", HOOKS)
def test_a_differing_hook_is_reported_and_the_exit_is_unchanged(tmp_path: Path, hook: str) -> None:
    """One differing hook: one line naming it; exit 0 as before."""
    top = adopted(tmp_path)
    (top / ".git" / "hooks" / hook).write_text("#!/bin/sh\n# an older hook\n", encoding="utf-8")
    done = cli(top, "validate")
    assert done.returncode == 0, done.stdout + done.stderr
    lines = [x for x in done.stdout.splitlines() if x.startswith("stale hooks")]
    assert lines == [line(hook)]


@pytest.mark.parametrize("hook", HOOKS)
def test_a_missing_hook_is_reported(tmp_path: Path, hook: str) -> None:
    """A hook the clone does not have is as stale as one that differs."""
    top = adopted(tmp_path)
    (top / ".git" / "hooks" / hook).unlink()
    done = cli(top, "validate")
    assert done.returncode == 0, done.stdout + done.stderr
    assert [x for x in done.stdout.splitlines() if x.startswith("stale hooks")] == [line(hook)]


def test_both_stale_hooks_are_reported_in_order(tmp_path: Path) -> None:
    """pre-commit first, then pre-push."""
    top = adopted(tmp_path)
    for name in HOOKS:
        (top / ".git" / "hooks" / name).write_text("old\n", encoding="utf-8")
    done = cli(top, "validate")
    assert [x for x in done.stdout.splitlines() if x.startswith("stale hooks")] == [
        line("pre-commit"),
        line("pre-push"),
    ]


def test_a_stale_hook_does_not_change_a_refusal(tmp_path: Path) -> None:
    """An invalid SOURCES.yml still exits 1 with its own lines, stale hooks or not."""
    top = adopted(tmp_path)
    write_sources(top, doc(covered("data/a.xyz", 1, licence="GPL-3.0-only")))
    fresh = cli(top, "validate")
    (top / ".git" / "hooks" / "pre-push").write_text("old\n", encoding="utf-8")
    stale = cli(top, "validate")
    assert fresh.returncode == stale.returncode == 1
    body = [x for x in stale.stdout.splitlines() if not x.startswith("stale hooks")]
    assert body == fresh.stdout.splitlines()
    assert line("pre-push") in stale.stdout


def test_a_repository_without_the_kit_scripts_reports_nothing(tmp_path: Path) -> None:
    """With no `.agents/scripts/<hook>` there is nothing to compare against."""
    top = make_repo(tmp_path)
    write_sources(top, doc(own("outputs/**")))
    done = cli(top, "validate")
    assert done.returncode == 0 and "stale hooks" not in done.stdout


def test_without_sources_validate_says_nothing_new(tmp_path: Path) -> None:
    """The stale-hook line is for a project with SOURCES.yml.

    The positive control shows the setup would report stale hooks once adopted.
    """
    top = make_repo(tmp_path)
    kit = top / ".agents" / "scripts"
    kit.mkdir(parents=True)
    for name in HOOKS:
        (kit / name).write_text(f"#!/bin/sh\n# kit {name}\n", encoding="utf-8")
        (top / ".git" / "hooks" / name).write_text(f"#!/bin/sh\n# old {name}\n", encoding="utf-8")
    done = cli(top, "validate")
    assert "stale hooks" not in done.stdout + done.stderr
    write_sources(top, doc(own("outputs/**")))
    adopted_run = cli(top, "validate")
    assert line("pre-commit") in adopted_run.stdout
    assert line("pre-push") in adopted_run.stdout
