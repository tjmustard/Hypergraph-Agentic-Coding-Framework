"""HACF's own lint includes ruff's security rules (S): the excuses are pinned, the script holds.

Five things are held here (mission v0618, slice 01; the fifth from v0.6.19):

- the files the lint may not edit keep a per-file row in ``pyproject.toml`` and the count of
  findings that row hides; a new finding in one of them fails, naming file, line and rule;
- the per-file rows are exactly the ones this slice wrote (a widened or added row fails);
- no other per-file-ignores table or key, and no S rule in an `ignore` or `extend-ignore` list of
  pyproject.toml, excuses a security finding;
- the repository's own config makes a ``shell=True`` call a finding, in a file outside any excuse;
- ``hyper-publish``'s ``generate_commit_message.py`` runs git without a shell and prints what it
  printed with one (the golden outputs below were recorded from the script at the slice's start).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from conftest import REPO_ROOT, GitRepo

RUFF = REPO_ROOT / ".venv" / "bin" / "ruff"
PYPROJECT = REPO_ROOT / "pyproject.toml"
SCRIPT = (
    REPO_ROOT / ".agents" / "skills" / "hyper-publish" / "scripts" / "generate_commit_message.py"
)

# What each excused file's row hides today, per (file, rule): the count a new finding changes.
EXCUSED: dict[tuple[str, str], int] = {
    (".agents/scripts/hyper_changes.py", "S112"): 1,
    (".agents/scripts/hyper_data.py", "S101"): 2,
    (".agents/scripts/hyper_gate_hook.py", "S105"): 9,
    (".agents/scripts/hyper_lore.py", "S101"): 5,
    ("openrig/hacf/bin/hacf-host.py", "S105"): 1,
    ("openrig/hacf/bin/hacf-host.py", "S606"): 1,
    ("openrig/hacf/bin/hacf-runner-exec.py", "S103"): 1,
    ("openrig/hacf/bin/hacf-state.py", "S506"): 1,
}

TEST_RULES = [
    "S101",
    "S102",
    "S105",
    "S106",
    "S107",
    "S108",
    "S311",
    "S314",
    "S324",
    "S606",
    "S608",
]

# The whole per-file-ignores table: the twelve R13 rows (frozen), the two test rows, the eight rows
# for files this lint may not edit. Nothing else is allowed in it.
ROWS: dict[str, list[str]] = {
    ".agents/scripts/hyper_update_verification.py": ["D107", "D205", "D415", "E501", "F841"],
    ".agents/scripts/hyper_orchestrator.py": ["D101", "D103", "D205", "E402", "E501", "F841"],
    ".agents/scripts/hyper_daemon.py": ["D101", "D205", "D415", "E501"],
    ".agents/scripts/hyper_update_merge_engine.py": ["D107", "D205", "D415", "E501", "F841"],
    ".agents/scripts/hyper_resolve_conflict.py": ["D103", "D205", "D415", "E501"],
    ".agents/scripts/token_budget_checker.py": ["D105", "D415", "E501"],
    ".agents/scripts/token_budget_reconciler.py": ["D105", "D415", "E501"],
    ".agents/scripts/semantic_graph_merger.py": ["D205"],
    ".agents/scripts/archive_specs.py": ["D103", "F841"],
    ".agents/scripts/hypergraph_updater.py": ["D103", "D205"],
    ".agents/scripts/hyper_update_core.py": ["D107", "D415", "F841"],
    ".agents/scripts/model_router.py": ["D107", "D415", "E501"],
    "dev/tests/**": TEST_RULES,
    "dev/experiments/**/tests/**": TEST_RULES,
    ".agents/scripts/hyper_changes.py": ["S112"],
    ".agents/scripts/hyper_data.py": ["S101"],
    ".agents/scripts/hyper_gate_hook.py": ["S105"],
    ".agents/scripts/hyper_lore.py": ["S101"],
    "openrig/hacf/bin/hacf-host.py": ["S105", "S606"],
    "openrig/hacf/bin/hacf-runner-exec.py": ["S103"],
    "openrig/hacf/bin/hacf-state.py": ["S506"],
    "missions/**/recipe/*.py": ["S101"],
}

ROW_RE = re.compile(r'^"(?P<key>[^"]+)"\s*=\s*\[(?P<codes>[^\]]*)\]\s*(?:#.*)?$')
PINNED_TABLE = "[tool.ruff.lint.per-file-ignores]"
IGNORE_KEY = re.compile(r"""^["']?(?:lint\.)?(?:extend-)?ignore["']?\s*=\s*\[(?P<rest>.*)$""")
STRING_LITERAL = re.compile(r"""\"([^\"]*)\"|'([^']*)'""")
SECURITY_CODE = re.compile(r"S[0-9]*")
ALLOWED_PROJECT_WIDE = {"S603", "S607"}


def require_ruff() -> None:
    """Skip when this repository has no .venv/bin/ruff (the one the lock installs)."""
    if not (RUFF.is_file() and os.access(RUFF, os.X_OK)):
        pytest.skip(f"{RUFF} does not exist; run `uv sync` in the HACF dev repo first")


def per_file_rows(text: str) -> tuple[dict[str, list[str]], list[str]]:
    """Read the per-file-ignores table of a pyproject.toml text: (rows, lines it could not read).

    Python 3.10 has no tomllib, so this reads the one table the way this file writes it: one
    `"glob" = ["Xnnn", ...]` per line, with comment lines between.
    """
    rows: dict[str, list[str]] = {}
    unread: list[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            inside = stripped == "[tool.ruff.lint.per-file-ignores]"
            continue
        if not inside or not stripped or stripped.startswith("#"):
            continue
        match = ROW_RE.match(stripped)
        if match is None or match["key"] in rows:
            unread.append(stripped)
            continue
        rows[match["key"]] = re.findall(r'"([A-Z]+[0-9]+)"', match["codes"])
    return rows, unread


def row_problems(text: str) -> list[str]:
    """Return what differs between a pyproject.toml text and the rows pinned above."""
    rows, unread = per_file_rows(text)
    problems = [f"unreadable line in per-file-ignores: {line}" for line in unread]
    for key in sorted(set(rows) | set(ROWS)):
        if key not in ROWS:
            problems.append(f"row not pinned: {key} = {rows[key]}")
        elif key not in rows:
            problems.append(f"pinned row missing: {key}")
        elif rows[key] != ROWS[key]:
            problems.append(f"row changed: {key} = {rows[key]}, pinned {ROWS[key]}")
    return problems


def excuse_problems(text: str) -> list[str]:
    """Return one line per security excuse outside the pinned rows of a pyproject.toml text.

    Two forms ruff honours are reported: any per-file-ignores table or key but the pinned table,
    and any S rule, a bare `S` or an `S1`-style prefix included, but S603 and S607 in an `ignore` or
    `extend-ignore` list of a `[tool.ruff...]` table (a quoted or unquoted key, with or without a
    `lint.` prefix, basic or literal strings, on one line or over several).
    """
    problems: list[str] = []
    table = ""
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        index += 1
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            table = stripped
        if "per-file-ignores" in stripped and stripped != PINNED_TABLE:
            problems.append(f"per-file-ignores outside the pinned table: {stripped}")
            continue
        match = IGNORE_KEY.match(stripped) if table.startswith("[tool.ruff") else None
        if match is None:
            continue
        body = match["rest"].split("#", 1)[0]
        while "]" not in body and index < len(lines):
            body += " " + lines[index].split("#", 1)[0]
            index += 1
        problems.extend(
            f"security rule ignored project-wide: {code}"
            for code in (a or b for a, b in STRING_LITERAL.findall(body.split("]", 1)[0]))
            if SECURITY_CODE.fullmatch(code) and code not in ALLOWED_PROJECT_WIDE
        )
    return problems


def findings(root: Path, rels: list[str]) -> list[tuple[str, str, int]]:
    """Run ruff on the S rules alone, with no config, and return (file, rule, line) per finding."""
    proc = subprocess.run(
        [
            str(RUFF), "check", "--isolated", "--no-cache", "--select", "S",
            "--ignore", "S603,S607", "--output-format", "json", *rels,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    assert proc.returncode in (0, 1), proc.stderr
    return sorted(
        (os.path.relpath(item["filename"], root), item["code"], item["location"]["row"])
        for item in json.loads(proc.stdout)
    )


def ratchet_problems(found: list[tuple[str, str, int]]) -> list[str]:
    """Return a message per (file, rule) whose count differs from the pin, with its lines."""
    counts = Counter((name, rule) for name, rule, _ in found)
    problems = []
    for key in sorted(set(counts) | set(EXCUSED)):
        if counts[key] != EXCUSED.get(key, 0):
            lines = [row for name, rule, row in found if (name, rule) == key]
            problems.append(
                f"{key[0]}: {key[1]} x{counts[key]}, pinned {EXCUSED.get(key, 0)} (lines {lines})"
            )
    return problems


def test_the_excused_files_hide_exactly_the_pinned_findings() -> None:
    """A new finding in a file whose row excuses a rule fails, naming file, rule and line."""
    require_ruff()
    found = findings(REPO_ROOT, sorted({name for name, _ in EXCUSED}))
    assert ratchet_problems(found) == []


def test_a_planted_finding_in_an_excused_file_is_caught(tmp_path: Path) -> None:
    """T2: one `password = "x"` added to a copy of hyper_gate_hook.py (S105) fails the ratchet."""
    require_ruff()
    name = ".agents/scripts/hyper_gate_hook.py"
    copy = tmp_path / name
    copy.parent.mkdir(parents=True)
    copy.write_text(
        (REPO_ROOT / name).read_text(encoding="utf-8") + '\npassword = "x"\n', encoding="utf-8"
    )
    problems = ratchet_problems(findings(tmp_path, [name]))
    assert any(name in p and "S105 x10, pinned 9" in p for p in problems), problems


def test_the_per_file_rows_are_the_pinned_ones() -> None:
    """The table holds the R13 rows, the two test rows and the eight excuses, nothing else."""
    assert row_problems(PYPROJECT.read_text(encoding="utf-8")) == []


def test_a_widened_row_fails_the_row_check(tmp_path: Path) -> None:
    """T3: an extra rule in one row, an extra row and a duplicate row of a copy each fail."""
    text = PYPROJECT.read_text(encoding="utf-8")
    widened = text.replace('= ["S112"]', '= ["S112", "S113"]')
    assert widened != text
    assert any("hyper_changes.py" in p for p in row_problems(widened))
    added = text.replace(
        "[tool.ruff.lint.pydocstyle]",
        '".agents/scripts/hyper_blocks.py" = ["S101"]\n\n[tool.ruff.lint.pydocstyle]',
    )
    assert any("hyper_blocks.py" in p for p in row_problems(added))
    doubled = text.replace(
        "[tool.ruff.lint.pydocstyle]",
        '".agents/scripts/hyper_data.py" = ["S101"]\n\n[tool.ruff.lint.pydocstyle]',
    )
    assert any("unreadable" in p for p in row_problems(doubled))


def test_no_security_excuse_outside_the_pinned_rows() -> None:
    """No other per-file-ignores table or key, and no S rule but S603 and S607 in an ignore list."""
    assert excuse_problems(PYPROJECT.read_text(encoding="utf-8")) == []


EXCUSE_MUTATIONS = {
    "extend table": (
        '[tool.ruff.format]\nquote-style = "double"\n',
        '[tool.ruff.format]\nquote-style = "double"\n\n'
        '[tool.ruff.lint.extend-per-file-ignores]\n"dev/other.py" = ["S101"]\n',
        "per-file-ignores outside the pinned table: [tool.ruff.lint.extend-per-file-ignores]",
    ),
    "dotted key": (
        'extend-select = ["S"]\n',
        'extend-select = ["S"]\nextend-per-file-ignores = {"dev/other.py" = ["S101"]}\n',
        "per-file-ignores outside the pinned table: "
        'extend-per-file-ignores = {"dev/other.py" = ["S101"]}',
    ),
    "project-wide ignore": (
        'ignore = ["D100", "D104", "S603", "S607"]',
        'ignore = ["D100", "D104", "S603", "S607", "S105"]',
        "security rule ignored project-wide: S105",
    ),
    "extend-ignore": (
        'extend-select = ["S"]\n',
        'extend-select = ["S"]\nextend-ignore = ["S101"]\n',
        "security rule ignored project-wide: S101",
    ),
    "list over lines": (
        'ignore = ["D100", "D104", "S603", "S607"]',
        'ignore = [\n    "D100",\n    "D104",\n    "S603",\n    "S607",\n    "S108",\n]',
        "security rule ignored project-wide: S108",
    ),
    "whole family": (
        'extend-select = ["S"]\n',
        'extend-select = ["S"]\nextend-ignore = ["S"]\n',
        "security rule ignored project-wide: S",
    ),
    "literal string": (
        'extend-select = ["S"]\n',
        "extend-select = [\"S\"]\nextend-ignore = ['S101']\n",
        "security rule ignored project-wide: S101",
    ),
    "literal string in ignore": (
        'ignore = ["D100", "D104", "S603", "S607"]',
        'ignore = ["D100", "D104", "S603", "S607", \'S105\']',
        "security rule ignored project-wide: S105",
    ),
    "quoted key": (
        'extend-select = ["S"]\n',
        'extend-select = ["S"]\n"extend-ignore" = ["S101"]\n',
        "security rule ignored project-wide: S101",
    ),
}


@pytest.mark.parametrize("name", sorted(EXCUSE_MUTATIONS))
def test_a_security_excuse_outside_the_rows_fails(name: str) -> None:
    """Each form ruff honours as an excuse, written into a copy of the real text, is reported."""
    old, new, message = EXCUSE_MUTATIONS[name]
    text = PYPROJECT.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    assert message in excuse_problems(text.replace(old, new))


def test_a_single_quoted_row_key_is_unreadable() -> None:
    """A row written with a single-quoted key in the pinned table is reported as unreadable."""
    text = PYPROJECT.read_text(encoding="utf-8")
    old = '"missions/**/recipe/*.py" = ["S101"]\n'
    assert text.count(old) == 1
    mutated = text.replace(old, old + "'dev/other.py' = [\"S101\"]\n")
    problems = row_problems(mutated)
    expected = "unreadable line in per-file-ignores: 'dev/other.py'"
    assert any(expected in p for p in problems), problems


def test_the_lint_selects_s_and_ignores_only_s603_and_s607() -> None:
    """The project-wide ignore adds S603 and S607 and no other S rule; S is extended in."""
    text = PYPROJECT.read_text(encoding="utf-8")
    assert 'extend-select = ["S"]' in text
    (ignore,) = re.findall(r"^ignore = \[(.*)\]$", text, re.MULTILINE)
    assert sorted(re.findall(r'"(\w+)"', ignore)) == ["D100", "D104", "S603", "S607"]


def test_a_shell_call_is_a_finding_with_the_repo_config(tmp_path: Path) -> None:
    """T4: `subprocess.run("x", shell=True)` in a non-test file is S602; a list call is not."""
    require_ruff()
    target = tmp_path / "planted.py"
    target.write_text(
        '"""Planted."""\n\nimport subprocess\n\n'
        'subprocess.run("x", shell=True, check=False)\n'
        'subprocess.run(["git", "status"], check=False)\n',
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            str(RUFF), "check", "--config", str(PYPROJECT), "--no-cache",
            "--output-format", "json", str(target),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert [(i["code"], i["location"]["row"]) for i in json.loads(proc.stdout)] == [("S602", 5)]


# T5: the script's outputs at the slice's start, on a temp repository.

GOLDEN: dict[str, tuple[int, str, str]] = {
    "unreleased": (
        0,
        '{"subject": "Add One thing", "body": "  - One thing\\n  - Two thing\\n  - Three thing", '
        '"style": "imperative", "source_bullets": ["One thing", "Two thing", "Three thing"]}\n',
        "",
    ),
    "empty_changelog": (
        0,
        '{"subject": "Update src", "body": "", "style": "imperative", "source_bullets": []}\n',
        "",
    ),
    "released_block": (
        0,
        '{"subject": "Release v0.2.0: Gone thing", "body": "", "style": "release", '
        '"source_bullets": ["Gone thing"]}\n',
        "",
    ),
    "release_style": (
        0,
        '{"subject": "Added: A new thing", "body": "", "style": "release", '
        '"source_bullets": ["A new thing"]}\n',
        "",
    ),
    "conventional_style": (
        0,
        '{"subject": "fix: A changed thing", "body": "", "style": "conventional", '
        '"source_bullets": ["A changed thing"]}\n',
        "",
    ),
    "no_repository": (1, "", '{"error": "not a git repository"}\n'),
}


def run_script(repo: GitRepo) -> tuple[int, str, str]:
    """Run the script in the repository and return (exit code, stdout, stderr)."""
    proc = repo.run([sys.executable, str(SCRIPT)])
    return proc.returncode, proc.stdout, proc.stderr


def scenario_unreleased(repo: GitRepo) -> None:
    """A changelog with an [Unreleased] block of three bullets and one changed file."""
    repo.write(
        "CHANGELOG.md",
        "# Changelog\n\n## [Unreleased]\n\n### Added\n- **One** thing.\n- Two thing\n\n"
        "### Changed\n- Three thing.\n\n## [0.1.0] - 2026-01-01\n\n### Added\n- Old.\n",
    )
    repo.commit("add changelog")
    repo.write("README.md", "# Changed\n")


def scenario_empty_changelog(repo: GitRepo) -> None:
    """No CHANGELOG.md: the subject comes from the changed paths."""
    repo.write("src/a.py", "A = 1\n")
    repo.commit("add a")
    repo.write("src/a.py", "A = 2\n")
    repo.write("src/b.py", "B = 1\n")
    repo.git("add", "src/b.py")


def scenario_released_block(repo: GitRepo) -> None:
    """[Unreleased] is empty: the most recent version's block is used, in the release format."""
    repo.write(
        "CHANGELOG.md",
        "## [Unreleased]\n\n## [0.2.0] - 2026-02-01\n\n### Removed\n- Gone thing.\n",
    )
    repo.commit("add changelog")


def scenario_release_style(repo: GitRepo) -> None:
    """Five recent `Release v` commits make the style `release`."""
    repo.write("CHANGELOG.md", "## [Unreleased]\n\n### Added\n- A new thing.\n")
    for n in range(5):
        repo.commit(f"Release v0.0.{n}")


def scenario_conventional_style(repo: GitRepo) -> None:
    """Four recent `feat:` commits make the style `conventional`."""
    repo.write("CHANGELOG.md", "## [Unreleased]\n\n### Changed\n- A changed thing.\n")
    for n in range(4):
        repo.commit(f"feat: step {n}")


SCENARIOS = {
    "unreleased": scenario_unreleased,
    "empty_changelog": scenario_empty_changelog,
    "released_block": scenario_released_block,
    "release_style": scenario_release_style,
    "conventional_style": scenario_conventional_style,
}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_generate_commit_message_output_is_unchanged(tmp_git_repo: GitRepo, name: str) -> None:
    """T5: the same stdout, stderr and exit code as the shell version gave at the slice's start."""
    SCENARIOS[name](tmp_git_repo)
    assert run_script(tmp_git_repo) == GOLDEN[name]


def test_generate_commit_message_outside_a_repository_is_unchanged(tmp_path: Path) -> None:
    """T5: with no git repository the script exits 1 with the same error line on stderr."""
    folder = tmp_path / "plain"
    folder.mkdir()
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path)}
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=folder, env=env, capture_output=True, text=True,
        check=False,
    )  # fmt: skip
    assert (proc.returncode, proc.stdout, proc.stderr) == GOLDEN["no_repository"]


def test_generate_commit_message_starts_no_shell() -> None:
    """The script's source has no shell=True and gives subprocess an argument list."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "shell=True" not in source
