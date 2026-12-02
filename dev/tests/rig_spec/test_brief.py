"""openrig/hacf/bin/brief.sh resolves its own rig and takes every run fact from its run record.

Mission release-0.6.1 R8 / US-005. No network and no real `rig`: a fake `rig` on a temp PATH
answers `whoami --json`, and HOME points at a temp dir that holds the run record.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
BRIEF = REPO_ROOT / "openrig" / "hacf" / "bin" / "brief.sh"
SLICE = "missions/m1/slices/01-first/SPEC.md"
OTHER_RIG = "other-rig"  # a stand-in for another team's rig name


GRANT_ROW = "qitem-20990101000000-aaaaaaaaaaaaaaaa"
GRANT = f'- Lore copy-aside around hypergraph_updater.py: "yes, copy aside" (row {GRANT_ROW})'


def _fake_rig(bin_dir: Path, rig_name: str | None, exit_code: int = 0) -> None:
    """`whoami --json`, and `queue show` of the one synthetic answered row."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    payload = '{"identity":{"rigName":"%s"}}' % rig_name if rig_name else "{}"
    row = json.dumps({"qitemId": GRANT_ROW, "state": "done", "answers": ["yes, copy aside"]})
    script = bin_dir / "rig"
    script.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "whoami --json" ]; then\n'
        f"  echo '{payload}'\n"
        f"  exit {exit_code}\n"
        "fi\n"
        f'if [ "$*" = "queue show {GRANT_ROW} --full --json" ]; then\n'
        f"  echo '{row}'\n"
        "  exit 0\n"
        "fi\n"
        "exit 1\n"
    )
    script.chmod(0o755)


def _setup(tmp_path: Path, rig_name: str, record_lines: list[str], *, rig_exit: int = 0):
    home = tmp_path / "home"
    project = tmp_path / "project"
    (project / "missions/m1/slices/01-first").mkdir(parents=True)
    (project / SLICE).write_text("# slice\n")
    (project / "spec/compiled").mkdir(parents=True)
    (project / "spec/compiled/MiniPRD_07_Legacy.md").write_text("# legacy\n")
    record = home / ".hacf" / rig_name / "current-run.md"
    record.parent.mkdir(parents=True)
    text = "\n".join(line.replace("{project}", str(project)) for line in record_lines) + "\n"
    record.write_text(text)
    bin_dir = tmp_path / "bin"
    _fake_rig(bin_dir, rig_name, rig_exit)
    env = {
        "HOME": str(home),
        # the fake rig first; system dirs only for bash, sed, awk and python3
        "PATH": os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"]),
        "LC_ALL": "C",
    }
    return project, env


def _run(env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(BRIEF), *args], env=env, capture_output=True, text=True, timeout=30
    )


BASE_RECORD = [
    "# Current run",
    "- Project root: {project}",
    "- Rig spec: /specs/rig-copy",
    "- Feature: demo",
    "- Phase: 2.execute",
    "- Base: 1111111",
    "- Branch: feature/demo",
]


def test_brief_is_executable() -> None:
    """The shipped script has the owner execute bit."""
    assert BRIEF.stat().st_mode & stat.S_IXUSR


@pytest.mark.parametrize("kind", ["execute", "audit"])
def test_case_a_other_rig_names_only_itself(tmp_path: Path, kind: str) -> None:
    """Case A: another rig's brief names only that rig, its record and its project."""
    project, env = _setup(tmp_path, OTHER_RIG, BASE_RECORD)
    result = _run(env, kind, SLICE, "OPR.1.1", "2222222")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert f"~/.hacf/{OTHER_RIG}/current-run.md" in out
    assert f"orch-lead@{OTHER_RIG}" in out
    assert str(project) in out
    assert "/specs/rig-copy/startup/context.md" in out
    assert f"/specs/rig-copy/agents/hacf/guidance/{kind}.md" in out
    assert "none recorded" in out
    # every ~/.hacf/ path and every address belongs to this rig
    for i, chunk in enumerate(out.split("~/.hacf/")[1:]):
        assert chunk.startswith(f"{OTHER_RIG}/"), (i, chunk[:40])
    for chunk in out.split("@")[1:]:
        assert chunk.startswith(OTHER_RIG), chunk[:40]
    banned_text = ("v060_gate", "HACF_PY310", "hacf-py310", "@hacf", "copy aside")
    banned_text += ("lore_hypergraph",)
    for banned in banned_text:
        assert banned not in out, banned


def test_case_b_grants_and_environment_verbatim(tmp_path: Path) -> None:
    """Case B: the record's grants and environment lines are copied verbatim."""
    grant = GRANT
    record = BASE_RECORD + ["", "## Per-run grants", grant, ""]
    record += ["## Environment", "- HACF_PY310=/x/py"]
    _, env = _setup(tmp_path, "hacf", record)
    result = _run(env, "execute", SLICE, "OPR.1.1", "2222222")
    assert result.returncode == 0, result.stderr
    assert grant in result.stdout.splitlines()
    assert "- HACF_PY310=/x/py" in result.stdout.splitlines()
    assert "none recorded" not in result.stdout
    assert "orch-lead@hacf" in result.stdout
    assert OTHER_RIG not in result.stdout


def test_failing_grant_copies_no_grant(tmp_path: Path) -> None:
    """One bad line: NOT COPIED with the lint's lines, no grant text, Environment unchanged."""
    bad = '- Waiver: "never said" (row qitem-20990101000000-bbbbbbbbbbbbbbbb)'
    record = BASE_RECORD + ["", "## Per-run grants", GRANT, bad, ""]
    record += ["## Environment", "- HACF_PY310=/x/py"]
    _, env = _setup(tmp_path, "hacf", record)
    result = _run(env, "execute", SLICE, "OPR.1.1", "2222222")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    at = lines.index("Per-run grants: NOT COPIED (grant-lint exit 1):")
    assert lines[at + 1] == f"line 10: matches its row {GRANT_ROW}"
    assert lines[at + 2] == "line 11: fail: row qitem-20990101000000-bbbbbbbbbbbbbbbb unresolved"
    for text in ("copy-aside around", "yes, copy aside", "Waiver", "never said"):
        assert text not in result.stdout, text
    assert "- HACF_PY310=/x/py" in lines
    assert "5. Rules:" in result.stdout


def _lint_stub(directory: Path, code: int, line: str) -> None:
    directory.mkdir(parents=True)
    (directory / "grant-lint.py").write_text(f"print({line!r})\nraise SystemExit({code})\n")


def _copied_brief(tmp_path: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    """brief.sh as the lead runs it: a lone copy outside the rig spec."""
    copy = tmp_path / "copied" / "brief.sh"
    copy.parent.mkdir()
    shutil.copy2(BRIEF, copy)
    return subprocess.run(
        ["bash", str(copy), *args], env=env, capture_output=True, text=True, timeout=30
    )


def test_copied_brief_runs_the_rig_specs_lint(tmp_path: Path) -> None:
    """A lone copy of brief.sh finds the rig spec's lint."""
    spec = tmp_path / "spec-kit"
    _lint_stub(spec / "bin", 1, "stub says no")
    record = [x for x in BASE_RECORD if not x.startswith("- Rig spec:")]
    record += [f"- Rig spec: {spec}", "", "## Per-run grants", GRANT]
    _, env = _setup(tmp_path, "hacf", record)
    result = _copied_brief(tmp_path, env, "execute", SLICE, "S", "1")
    assert result.returncode == 0, result.stderr
    assert "Per-run grants: NOT COPIED (grant-lint exit 1):\nstub says no\n" in result.stdout
    assert GRANT not in result.stdout


def test_copied_brief_without_any_lint_copies_no_grant(tmp_path: Path) -> None:
    """No lint anywhere: nothing is copied."""
    record = BASE_RECORD + ["", "## Per-run grants", GRANT]
    _, env = _setup(tmp_path, "hacf", record)
    result = _copied_brief(tmp_path, env, "execute", SLICE, "S", "1")
    assert result.returncode == 0, result.stderr
    assert "Per-run grants: NOT COPIED (grant-lint exit 2):" in result.stdout
    assert GRANT not in result.stdout


def test_case_c_missing_rig_spec_refused(tmp_path: Path) -> None:
    """Case C: a record without `Rig spec:` is refused with exit 2."""
    record = [line for line in BASE_RECORD if not line.startswith("- Rig spec:")]
    _, env = _setup(tmp_path, "hacf", record)
    result = _run(env, "execute", SLICE, "OPR.1.1", "2222222")
    assert result.returncode == 2
    assert "Rig spec" in result.stderr
    assert result.stdout == ""


def test_case_d_rig_failure_refused(tmp_path: Path) -> None:
    """Case D: a failing `rig` is refused with exit 2."""
    _, env = _setup(tmp_path, "hacf", BASE_RECORD, rig_exit=1)
    result = _run(env, "execute", SLICE, "OPR.1.1", "2222222")
    assert result.returncode == 2
    assert "rig" in result.stderr
    assert result.stdout == ""


def test_rig_missing_or_nameless_refused(tmp_path: Path) -> None:
    """A `rig` with no rigName, or no `rig` at all, is refused with exit 2."""
    _, env = _setup(tmp_path, "hacf", BASE_RECORD)
    _fake_rig(tmp_path / "bin", None)
    assert _run(env, "execute", SLICE, "S", "1").returncode == 2
    (tmp_path / "bin" / "rig").unlink()
    result = _run(env, "execute", SLICE, "S", "1")
    assert result.returncode == 2
    assert "rig" in result.stderr


def test_case_e_legacy_name_resolves(tmp_path: Path) -> None:
    """Case E: a legacy NN_Name resolves to spec/compiled/MiniPRD_NN_Name.md."""
    _, env = _setup(tmp_path, "hacf", BASE_RECORD)
    result = _run(env, "execute", "07_Legacy", "S07", "2222222")
    assert result.returncode == 0, result.stderr
    assert "spec/compiled/MiniPRD_07_Legacy.md" in result.stdout


def test_slice_dir_and_missing_slice(tmp_path: Path) -> None:
    """A slice dir resolves to its SPEC.md; a missing slice is refused."""
    _, env = _setup(tmp_path, "hacf", BASE_RECORD)
    result = _run(env, "audit", "missions/m1/slices/01-first", "S", "1")
    assert result.returncode == 0, result.stderr
    assert SLICE in result.stdout
    assert "~/.hacf/hacf/loops/hacf-loop-01-first.md" in result.stdout
    assert _run(env, "execute", "missions/m1/slices/99-none", "S", "1").returncode == 2
    assert _run(env, "execute", "08_Missing", "S", "1").returncode == 2


def test_usage_refused(tmp_path: Path) -> None:
    """A bad kind or too few arguments is refused with exit 2."""
    _, env = _setup(tmp_path, "hacf", BASE_RECORD)
    assert _run(env, "review", SLICE, "S", "1").returncode == 2
    assert _run(env, "execute", SLICE).returncode == 2
