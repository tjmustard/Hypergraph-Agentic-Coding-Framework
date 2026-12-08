"""Deterministic tests for hyper_readme.py check (v069-readme-kit OPR.99.0.18.1).

Every project here is synthetic and lives under tmp_path. The checker runs as a subprocess under
the interpreter running pytest, with git kept away from the user's and system config.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import SCRIPTS_DIR

SCRIPT = SCRIPTS_DIR / "hyper_readme.py"
VERSIONS = ["0.1.0", "0.2.0", "0.3.0"]
ENTRIES = ["v0.1.0", "v0.2.0", "v0.3.0"]
NOT_ADOPTED = "warning: README not adopted (no hacf:pitch marker)"
NO_CHANGE = " (no user-facing change)"


def _env(tmp_path: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        HOME=str(tmp_path / "home"),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CEILING_DIRECTORIES=str(tmp_path),
        GIT_AUTHOR_NAME="Fixture",
        GIT_AUTHOR_EMAIL="fixture@example.invalid",
        GIT_COMMITTER_NAME="Fixture",
        GIT_COMMITTER_EMAIL="fixture@example.invalid",
    )
    return env


def changelog(versions: list[str] = VERSIONS) -> str:
    """Return a Keep a Changelog file; `versions` are oldest first, written newest first."""
    out = ["# Changelog", "", "## [Unreleased]", "", "### Added", "- Work in progress.", ""]
    for index, version in reversed(list(enumerate(versions))):
        out += [f"## [{version}] - 2026-01-{index + 1:02d}", "", "- Something.", ""]
    return "\n".join(out)


def readme(
    pitch: list[str] = ENTRIES,
    features: list[str] = ENTRIES,
    built: list[str] = ENTRIES,
    intro: str = "Widget is a tool. It reads a file and writes a report. It covers the path:",
) -> str:
    """Return an adopted README; a built item may carry the no-user-facing-change mark."""
    out = ["# Widget", "", "<!-- hacf:pitch -->", '<p align="center">']
    out += [f"    <strong>{intro}</strong>", "</p>", ""]
    out += ["<!-- one bullet per released version, e.g. (v9.9.9) -->"]
    for index, entry in enumerate(pitch):
        end = "." if index == len(pitch) - 1 else ";"
        out.append(f"- the clause for step {index} ({entry}){end}")
    out += ["<!-- /hacf:pitch -->", "", "## ✨ Features", ""]
    for index, entry in enumerate(features):
        out += [f"### Step {index} ({entry})", "- **Thing**: does a thing.", ""]
    out += ["## 🗺️ Roadmap", "", "### Built"]
    out += _built_lines(built)
    out += ["", "### Planned", "- v1.0.0: later", "", "## License", "", "MIT.", ""]
    return "\n".join(out)


def _built_lines(built: list[str]) -> list[str]:
    lines = []
    for item in built:
        entry = item.removesuffix(NO_CHANGE)
        lines.append(f"- {entry}: a title{item[len(entry) :]}")
    return lines


def roadmap(built: list[str] = ENTRIES, planned: str = "- v1.0.0: later") -> str:
    """Return a docs/ROADMAP.md."""
    out = ["# Roadmap", "", "## Built", *_built_lines(built)]
    out += ["  Free text indented under a line is allowed.", "", "## Planned", planned, ""]
    return "\n".join(out)


def project(root: Path, files: dict[str, str | None] | None = None) -> Path:
    """Write a passing project under `root`, with `files` overriding (None removes) a file."""
    tree: dict[str, str | None] = {
        "README.md": readme(),
        "CHANGELOG.md": changelog(),
        "docs/ROADMAP.md": roadmap(),
    }
    tree.update(files or {})
    for rel, text in tree.items():
        if text is None:
            continue
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    root.mkdir(parents=True, exist_ok=True)
    return root


def run(tmp_path: Path, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run `hyper_readme.py check` on `root`."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), "check", "--root", str(root), *args],
        cwd=tmp_path,
        env=_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def report(tmp_path: Path, root: Path, *args: str) -> dict:
    """Run with --json and return the report, asserting its exit field matches the process."""
    result = run(tmp_path, root, "--json", *args)
    data = json.loads(result.stdout)
    assert data["exit"] == result.returncode, result.stderr
    return data


def fails_at(tmp_path: Path, root: Path, rel: str, needle: str, *args: str) -> None:
    """Assert exit 1 whose first problem names `rel`, a real line and `needle`."""
    data = report(tmp_path, root, *args)
    assert (data["exit"], data["status"]) == (1, "fail"), data
    first = data["problems"][0]
    assert first["file"] == rel, data["problems"]
    assert first["line"] >= 1
    assert needle in first["text"], data["problems"]
    text = run(tmp_path, root, *args)
    assert text.returncode == 1
    assert f"{rel}:{first['line']}: {first['text']}" in text.stdout


def line_of(root: Path, rel: str, needle: str) -> int:
    """Return the number of the first line of `rel` that holds `needle`."""
    lines = (root / rel).read_text(encoding="utf-8").splitlines()
    return next(number for number, line in enumerate(lines, 1) if needle in line)


# --- passing projects -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("manifest", "text"),
    [
        ("pyproject.toml", '[project]\nname = "w"\nversion = "0.3.0"\n'),
        ("package.json", '{"name": "w", "version": "0.3.0"}\n'),
        (None, ""),
    ],
    ids=["python", "node", "no-manifest"],
)
def test_project_passes(tmp_path: Path, manifest: str | None, text: str) -> None:
    """A Python, a Node and a no-manifest project pass, whatever the source."""
    root = project(tmp_path / "p", {manifest: text} if manifest else None)
    data = report(tmp_path, root)
    assert (data["exit"], data["status"], data["problems"]) == (0, "pass", [])
    assert data["released"] == ENTRIES
    assert data["lists"] == {key: ENTRIES for key in ("pitch", "features", "built", "roadmap")}
    expected = {"version": "v0.3.0", "where": manifest} if manifest else None
    assert data["version_source"] == (expected or {"version": None, "where": None})
    assert data["warnings"] == []


def test_plain_text_output(tmp_path: Path) -> None:
    """Plain output names the version source, unknown included."""
    root = project(tmp_path / "p")
    result = run(tmp_path, root)
    assert result.returncode == 0
    assert "version source: unknown (no v* tag or manifest version)" in result.stdout


def test_default_root_is_the_working_directory(tmp_path: Path) -> None:
    """Without --root the working directory is read."""
    root = project(tmp_path / "p")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "check"],
        cwd=root,
        env=_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_configured_roadmap_path(tmp_path: Path) -> None:
    """readme.roadmap_path in hacf.yml moves the roadmap file."""
    root = project(
        tmp_path / "p",
        {
            "docs/ROADMAP.md": None,
            "plans/road.md": roadmap(),
            ".agents/local/hacf.yml": "readme:\n  roadmap_path: plans/road.md\n",
        },
    )
    assert run(tmp_path, root).returncode == 0


def test_the_script_exists(tmp_path: Path) -> None:
    """A missing script also exits 2, so assert it is there and python3 runs it."""
    assert SCRIPT.is_file()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        cwd=tmp_path,
        env=_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "usage: hyper_readme.py" in result.stdout


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ("readme: [1]\n", "`readme` must be a mapping"),
        ("readme:\n  roadmap_path: 3\n", "readme.roadmap_path must be a path"),
        ("readme:\n  roadmap_path: ../x.md\n", "readme.roadmap_path must stay inside"),
        (":\n- [", "is not valid YAML"),
    ],
    ids=["not-a-mapping", "not-a-string", "outside-root", "bad-yaml"],
)
def test_bad_config_is_a_usage_error(tmp_path: Path, config: str, message: str) -> None:
    """A config that cannot be used exits 2 and says why, with no traceback."""
    root = project(tmp_path / "p", {".agents/local/hacf.yml": config})
    result = run(tmp_path, root)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "hyper_readme.py: .agents/local/hacf.yml" in result.stderr
    assert message in result.stderr
    assert "Traceback" not in result.stderr


def test_missing_root_is_a_usage_error(tmp_path: Path) -> None:
    """A --root that is no directory exits 2 and says so."""
    result = run(tmp_path, tmp_path / "absent")
    assert result.returncode == 2, result.stdout + result.stderr
    assert "hyper_readme.py: --root" in result.stderr
    assert "is not a directory" in result.stderr


# --- failures ---------------------------------------------------------------------------------


def test_missing_bullet_fails(tmp_path: Path) -> None:
    """A released version with no pitch bullet fails at the next one."""
    root = project(tmp_path / "p", {"README.md": readme(pitch=["v0.1.0", "v0.3.0"])})
    fails_at(tmp_path, root, "README.md", "v0.2.0")
    assert report(tmp_path, root)["problems"][0]["line"] == line_of(root, "README.md", "(v0.3.0).")


def test_missing_last_bullet_fails(tmp_path: Path) -> None:
    """A pitch list that ends early fails."""
    root = project(tmp_path / "p", {"README.md": readme(pitch=["v0.1.0", "v0.2.0"])})
    fails_at(tmp_path, root, "README.md", "v0.3.0")


def test_missing_subsection_fails(tmp_path: Path) -> None:
    """A released version with no Features subsection fails."""
    root = project(tmp_path / "p", {"README.md": readme(features=["v0.1.0", "v0.3.0"])})
    fails_at(tmp_path, root, "README.md", "Features")


def test_built_roadmap_difference_fails(tmp_path: Path) -> None:
    """README Built must equal the roadmap file's Built."""
    files = {"docs/ROADMAP.md": roadmap(["v0.1.0", "v0.2.0"])}
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root)
    assert data["exit"] == 1
    assert any("docs/ROADMAP.md" in problem["text"] for problem in data["problems"])


def test_out_of_order_entry_fails(tmp_path: Path) -> None:
    """Four equal lists that are not oldest first still fail."""
    order = ["v0.2.0", "v0.1.0", "v0.3.0"]
    files = {"README.md": readme(order, order, order), "docs/ROADMAP.md": roadmap(order)}
    root = project(tmp_path / "p", files)
    fails_at(tmp_path, root, "docs/ROADMAP.md", "oldest first")


def test_out_of_order_pitch_only_fails(tmp_path: Path) -> None:
    """A reordered pitch differs from README Built."""
    root = project(tmp_path / "p", {"README.md": readme(pitch=["v0.2.0", "v0.1.0", "v0.3.0"])})
    fails_at(tmp_path, root, "README.md", "pitch")


def test_gap_fails(tmp_path: Path) -> None:
    """A released version that no Built entry covers fails."""
    two = ["v0.1.0", "v0.3.0"]
    files = {"README.md": readme(two, two, two), "docs/ROADMAP.md": roadmap(two)}
    fails_at(tmp_path, project(tmp_path / "p", files), "docs/ROADMAP.md", "v0.2.0")


def test_unreleased_version_in_the_lists_fails(tmp_path: Path) -> None:
    """An entry the CHANGELOG never released fails."""
    four = [*ENTRIES, "v0.4.0"]
    files = {"README.md": readme(four, four, four), "docs/ROADMAP.md": roadmap(four)}
    fails_at(tmp_path, project(tmp_path / "p", files), "docs/ROADMAP.md", "v0.4.0")


@pytest.mark.parametrize(
    ("old", "new", "needle"),
    [
        ("(v0.1.0);", "(v0.1.0).", "';'"),
        ("(v0.3.0).", "(v0.3.0);", "'.'"),
        ("- the clause for step 1 (v0.2.0);", "- the clause for step 1;", "bullet"),
        ("It covers the path:", "It covers the path since v0.1.0:", "intro"),
        ("### Step 1 (v0.2.0)", "### Step 1", "subsection"),
        ("- v0.2.0: a title", "- [x] v0.2.0: a title", "Built"),
        ("- v0.2.0: a title", "- v0.2.0: a title\nloose text", "Built"),
        ("## ✨ Features", "## ✨ Features (v0.3.0)", "Features"),
        ("## 🗺️ Roadmap", "## Plans", "Roadmap"),
        ("### Planned", "### Next", "Planned"),
        ("<!-- /hacf:pitch -->", "", "/hacf:pitch"),
        ("<!-- hacf:pitch -->", "", "hacf:pitch"),
    ],
)
def test_malformed_readme_fails(tmp_path: Path, old: str, new: str, needle: str) -> None:
    """Each broken README shape fails, naming its file and line."""
    text = readme()
    assert old in text
    root = project(tmp_path / "p", {"README.md": text.replace(old, new, 1)})
    fails_at(tmp_path, root, "README.md", needle)


@pytest.mark.parametrize(
    ("old", "new", "needle"),
    [
        ("# Roadmap\n", "# Plans\n", "# Roadmap"),
        ("## Planned", "## Later", "## Planned"),
        ("- v1.0.0: later", "- later", "Planned"),
        ("- v0.2.0: a title", "- 0.2.0: a title", "Built"),
    ],
)
def test_malformed_roadmap_fails(tmp_path: Path, old: str, new: str, needle: str) -> None:
    """Each broken roadmap-file shape fails."""
    text = roadmap()
    assert old in text
    root = project(tmp_path / "p", {"docs/ROADMAP.md": text.replace(old, new, 1)})
    fails_at(tmp_path, root, "docs/ROADMAP.md", needle)


def test_missing_roadmap_file_fails(tmp_path: Path) -> None:
    """An adopted README with no roadmap file fails."""
    root = project(tmp_path / "p", {"docs/ROADMAP.md": None})
    fails_at(tmp_path, root, "docs/ROADMAP.md", "missing")


# --- ranges, the no-user-facing mark, ignored text --------------------------------------------


@pytest.mark.parametrize("dash", ["–", "--"])
def test_range_entry_passes(tmp_path: Path, dash: str) -> None:
    """A range, written with either dash, covers its versions."""
    entries = [f"v0.1.0{dash}v0.2.0", "v0.3.0"]
    files = {"README.md": readme(entries, entries, entries), "docs/ROADMAP.md": roadmap(entries)}
    data = report(tmp_path, project(tmp_path / "p", files))
    assert data["exit"] == 0, data["problems"]
    assert data["lists"]["roadmap"] == ["v0.1.0–v0.2.0", "v0.3.0"]


def test_range_is_ordered_by_semver(tmp_path: Path) -> None:
    """v0.10.0 lies inside v0.9.0 to v0.11.0."""
    versions = ["0.9.0", "0.10.0", "0.11.0"]
    entries = ["v0.9.0–v0.11.0"]
    files = {
        "CHANGELOG.md": changelog(versions),
        "README.md": readme(entries, entries, entries),
        "docs/ROADMAP.md": roadmap(entries),
    }
    assert run(tmp_path, project(tmp_path / "p", files)).returncode == 0


@pytest.mark.parametrize(
    ("entries", "needle"),
    [
        (["v0.1.0–v0.2.0", "v0.2.0–v0.3.0"], "overlap"),
        (["v0.1.0–v0.3.0", "v0.3.0"], "overlap"),
        (["v0.0.1–v0.2.0", "v0.3.0"], "v0.0.1"),
        (["v0.2.0–v0.1.0", "v0.3.0"], "backwards"),
    ],
    ids=["overlapping-ranges", "range-then-member", "unreleased-end", "backwards"],
)
def test_bad_range_fails(tmp_path: Path, entries: list[str], needle: str) -> None:
    """Overlapping, backwards and unreleased-ended ranges fail."""
    files = {"README.md": readme(entries, entries, entries), "docs/ROADMAP.md": roadmap(entries)}
    fails_at(tmp_path, project(tmp_path / "p", files), "docs/ROADMAP.md", needle)


def test_no_user_facing_change_passes_without_a_bullet(tmp_path: Path) -> None:
    """A marked entry needs no bullet."""
    built = ["v0.1.0", "v0.2.0" + NO_CHANGE, "v0.3.0"]
    shown = ["v0.1.0", "v0.3.0"]
    files = {"README.md": readme(shown, shown, built), "docs/ROADMAP.md": roadmap(built)}
    data = report(tmp_path, project(tmp_path / "p", files))
    assert data["exit"] == 0, data["problems"]


def test_no_user_facing_change_may_still_have_a_bullet(tmp_path: Path) -> None:
    """A marked entry may have a bullet."""
    built = ["v0.1.0", "v0.2.0" + NO_CHANGE, "v0.3.0"]
    files = {"README.md": readme(built=built), "docs/ROADMAP.md": roadmap(built)}
    assert run(tmp_path, project(tmp_path / "p", files)).returncode == 0


@pytest.mark.parametrize("marked_in", ["readme", "roadmap"])
def test_mark_in_one_built_list_only_excuses_nothing(tmp_path: Path, marked_in: str) -> None:
    """Omission needs the mark in both lists."""
    marked = ["v0.1.0", "v0.2.0" + NO_CHANGE, "v0.3.0"]
    shown = ["v0.1.0", "v0.3.0"]
    built = marked if marked_in == "readme" else ENTRIES
    road = marked if marked_in == "roadmap" else ENTRIES
    files = {"README.md": readme(shown, shown, built), "docs/ROADMAP.md": roadmap(road)}
    assert run(tmp_path, project(tmp_path / "p", files)).returncode == 1


def test_unreleased_and_undated_headings_are_ignored(tmp_path: Path) -> None:
    """Only dated headings are releases."""
    text = changelog().replace(
        "## [Unreleased]", "## [Unreleased]\n\n## [9.0.0]\n\n```\n## [8.0.0] - 2026-01-01\n```"
    )
    data = report(tmp_path, project(tmp_path / "p", {"CHANGELOG.md": text}))
    assert data["exit"] == 0, data["problems"]
    assert data["released"] == ENTRIES


def test_examples_in_code_and_comments_are_not_read(tmp_path: Path) -> None:
    """Fenced and quoted examples are skipped."""
    head = "# Widget\n\nUse `<!--` markers.\n\n```md\n<!-- hacf:pitch -->\n- x (v7.0.0).\n```\n"
    text = readme().replace("# Widget\n", head, 1)
    text = text.replace("## License", "```\n## Features\n### x\n```\n\n## License")
    assert run(tmp_path, project(tmp_path / "p", {"README.md": text})).returncode == 0


# --- unknown and not adopted ------------------------------------------------------------------


@pytest.mark.parametrize("text", [None, "# Changelog\n\n## [Unreleased]\n- x\n"])
def test_no_released_version_is_unknown(tmp_path: Path, text: str | None) -> None:
    """No CHANGELOG, or nothing released, exits 3."""
    root = project(tmp_path / "p", {"CHANGELOG.md": text})
    data = report(tmp_path, root)
    assert (data["exit"], data["status"], data["released"]) == (3, "unknown", [])


@pytest.mark.parametrize("text", [None, "# Widget\n\n## Roadmap\n- [x] v0.1.0\n"])
def test_not_adopted_warns_and_exits_0(tmp_path: Path, text: str | None) -> None:
    """Without the pitch marker the check only warns."""
    root = project(tmp_path / "p", {"README.md": text, "docs/ROADMAP.md": None})
    result = run(tmp_path, root)
    assert result.returncode == 0
    assert NOT_ADOPTED in result.stdout
    data = report(tmp_path, root)
    assert data["status"] == "not-adopted"
    assert data["warnings"] == [NOT_ADOPTED.removeprefix("warning: ")]


def test_unknown_wins_over_not_adopted(tmp_path: Path) -> None:
    """With no CHANGELOG the answer is unknown, never a pass."""
    root = project(tmp_path / "p", {"README.md": "# Widget\n", "CHANGELOG.md": None})
    assert run(tmp_path, root).returncode == 3


def test_undecodable_changelog_is_unknown(tmp_path: Path) -> None:
    """A file that cannot be read is unknown, not a crash."""
    root = project(tmp_path / "p")
    (root / "CHANGELOG.md").write_bytes(b"\xff\xfe\xfa")
    result = run(tmp_path, root)
    assert result.returncode == 3, result.stdout + result.stderr
    assert "Traceback" not in result.stderr


# --- the version source -----------------------------------------------------------------------


def _git(tmp_path: Path, root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], env=_env(tmp_path), check=True, timeout=60)


def test_version_source_order(tmp_path: Path) -> None:
    """The highest v* tag, reachable or not, then the manifest."""
    root = project(tmp_path / "p", {"package.json": '{"version": "2.0.0"}\n'})
    _git(tmp_path, root, "init", "-q", "-b", "work")
    _git(tmp_path, root, "add", "--", "README.md")
    _git(tmp_path, root, "commit", "-qm", "one")
    _git(tmp_path, root, "tag", "v0.2.0")
    # The highest tag sits on a commit HEAD cannot reach; describe would answer v0.2.0.
    _git(tmp_path, root, "checkout", "-q", "-b", "export")
    _git(tmp_path, root, "commit", "-qm", "two", "--allow-empty")
    _git(tmp_path, root, "tag", "v0.10.0")
    _git(tmp_path, root, "tag", "private/v9")
    _git(tmp_path, root, "tag", "private/v9.0.0")
    _git(tmp_path, root, "tag", "v99-notes")
    _git(tmp_path, root, "branch", "v0.10.0")
    _git(tmp_path, root, "checkout", "-q", "work")
    assert report(tmp_path, root)["version_source"] == {"version": "v0.10.0", "where": "git tag"}
    assert "version source: v0.10.0 (git tag)" in run(tmp_path, root).stdout

    _git(tmp_path, root, "tag", "-d", "v0.10.0", "v0.2.0")
    expected = {"version": "v2.0.0", "where": "package.json"}
    assert report(tmp_path, root)["version_source"] == expected

    (root / "package.json").unlink()
    assert report(tmp_path, root)["version_source"] == {"version": None, "where": None}
    assert "version source: unknown" in run(tmp_path, root).stdout


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {"pyproject.toml": '[tool.x]\nversion = "9.9.9"\n[project]\nversion = "1.2.3" # c\n'},
            ("v1.2.3", "pyproject.toml"),
        ),
        (
            {"Cargo.toml": "[package]\nversion = '4.5.6'\n[dependencies]\n"},
            ("v4.5.6", "Cargo.toml"),
        ),
        (
            {
                "pyproject.toml": '[project]\ndynamic = ["version"]\n',
                "package.json": '{"version": "3.0.0"}',
            },
            ("v3.0.0", "package.json"),
        ),
        ({"package.json": "not json"}, (None, None)),
    ],
    ids=["pyproject", "cargo", "dynamic-falls-through", "broken-manifest"],
)
def test_manifest_version(tmp_path: Path, files: dict, expected: tuple) -> None:
    """Each manifest's own version table is read, in order."""
    data = report(tmp_path, project(tmp_path / "p", files))
    assert data["exit"] == 0
    assert (data["version_source"]["version"], data["version_source"]["where"]) == expected


# --- --release --------------------------------------------------------------------------------


def test_release_correct_passes(tmp_path: Path) -> None:
    """A refreshed README passes, and no version source is read."""
    root = project(tmp_path / "p", {"package.json": '{"version": "9.9.9"}'})
    data = report(tmp_path, root, "--release", "v0.3.0")
    assert (data["exit"], data["status"], data["version_source"]) == (0, "pass", None)
    assert "version source" not in run(tmp_path, root, "--release", "v0.3.0").stdout


def test_release_stale_readme_fails(tmp_path: Path) -> None:
    """A release the lists do not carry fails."""
    root = project(tmp_path / "p", {"CHANGELOG.md": changelog([*VERSIONS, "0.4.0"])})
    data = report(tmp_path, root, "--release", "v0.4.0")
    assert (data["exit"], data["status"]) == (1, "fail")
    assert any("v0.4.0" in problem["text"] for problem in data["problems"])


def test_release_without_a_dated_section_fails(tmp_path: Path) -> None:
    """X needs a dated CHANGELOG section."""
    four = [*ENTRIES, "v0.4.0"]
    files = {"README.md": readme(four, four, four), "docs/ROADMAP.md": roadmap(four)}
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root, "--release", "v0.4.0")
    assert data["exit"] == 1
    assert any(problem["file"] == "CHANGELOG.md" for problem in data["problems"])


def test_release_must_be_the_last_entry(tmp_path: Path) -> None:
    """An older version is not the release."""
    root = project(tmp_path / "p")
    fails_at(tmp_path, root, "README.md", "last", "--release", "v0.2.0")


def test_release_is_not_satisfied_by_a_range_end(tmp_path: Path) -> None:
    """A range that ends at X is not the entry X."""
    entries = ["v0.1.0–v0.3.0"]
    files = {"README.md": readme(entries, entries, entries), "docs/ROADMAP.md": roadmap(entries)}
    root = project(tmp_path / "p", files)
    assert run(tmp_path, root).returncode == 0
    assert run(tmp_path, root, "--release", "v0.3.0").returncode == 1


@pytest.mark.parametrize("name", ["pitch", "features", "built", "roadmap"])
def test_release_must_be_last_in_every_list(tmp_path: Path, name: str) -> None:
    """Each of the four lists is held to X."""
    lists = {key: list(ENTRIES) for key in ("pitch", "features", "built")}
    road = list(ENTRIES)
    (road if name == "roadmap" else lists[name]).pop()
    files = {"README.md": readme(**lists), "docs/ROADMAP.md": roadmap(road)}
    data = report(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert data["exit"] == 1
    assert any(f"{name}: the last entry" in problem["text"] for problem in data["problems"])


# Lead ruling P124: a release marked "(no user-facing change)" in both Built lists.
MARKED_LAST = ["v0.1.0", "v0.2.0", "v0.3.0" + NO_CHANGE]


@pytest.mark.parametrize("shown", [["v0.1.0", "v0.2.0"], ENTRIES], ids=["omitted", "included"])
def test_release_marked_in_both_built_lists_passes(tmp_path: Path, shown: list[str]) -> None:
    """P124: the pitch may omit or show X."""
    files = {
        "README.md": readme(shown, shown, MARKED_LAST),
        "docs/ROADMAP.md": roadmap(MARKED_LAST),
    }
    data = report(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert data["exit"] == 0, data["problems"]


def test_release_marked_skips_earlier_marked_entries(tmp_path: Path) -> None:
    """The lists end on the last unmarked one."""
    built = ["v0.1.0", "v0.2.0" + NO_CHANGE, "v0.3.0" + NO_CHANGE]
    files = {"README.md": readme(["v0.1.0"], ["v0.1.0"], built), "docs/ROADMAP.md": roadmap(built)}
    assert run(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0").returncode == 0


@pytest.mark.parametrize("marked_in", ["README.md", "docs/ROADMAP.md"])
def test_release_marked_in_one_built_list_only_fails(tmp_path: Path, marked_in: str) -> None:
    """P124: the mismatch is named."""
    built = MARKED_LAST if marked_in == "README.md" else ENTRIES
    road = MARKED_LAST if marked_in == "docs/ROADMAP.md" else ENTRIES
    # Every list carries the entry, so only the mismatch of the mark can refuse the release.
    files = {"README.md": readme(built=built), "docs/ROADMAP.md": roadmap(road)}
    root = project(tmp_path / "p", files)
    assert run(tmp_path, root).returncode == 0
    fails_at(tmp_path, root, marked_in, "only one Built list", "--release", "v0.3.0")


@pytest.mark.parametrize("name", ["pitch", "features"])
def test_release_marked_with_a_list_ending_on_an_older_entry_fails(
    tmp_path: Path, name: str
) -> None:
    """P124: omitting X does not excuse a stale pitch or Features list."""
    lists = {key: ["v0.1.0", "v0.2.0"] for key in ("pitch", "features")}
    lists[name] = ["v0.1.0"]
    files = {
        "README.md": readme(built=MARKED_LAST, **lists),
        "docs/ROADMAP.md": roadmap(MARKED_LAST),
    }
    data = report(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert data["exit"] == 1
    assert any(f"{name}: the last entry" in problem["text"] for problem in data["problems"])


def test_release_marked_still_needs_a_dated_section(tmp_path: Path) -> None:
    """P124: X still needs its dated section."""
    files = {
        "CHANGELOG.md": changelog(["0.1.0", "0.2.0"]),
        "README.md": readme(["v0.1.0", "v0.2.0"], ["v0.1.0", "v0.2.0"], MARKED_LAST),
        "docs/ROADMAP.md": roadmap(MARKED_LAST),
    }
    data = report(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert data["exit"] == 1
    assert any(problem["file"] == "CHANGELOG.md" for problem in data["problems"])


def test_release_marked_with_no_unmarked_entry_fails_cleanly(tmp_path: Path) -> None:
    """Every Built entry marked, yet the pitch shows an older one: refused, not a crash."""
    built = [entry + NO_CHANGE for entry in ENTRIES]
    files = {"README.md": readme(["v0.1.0"], [], built), "docs/ROADMAP.md": roadmap(built)}
    result = run(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert result.returncode == 1, result.stderr
    assert "Traceback" not in result.stderr
    assert "pitch: the last entry is v0.1.0" in result.stdout


def test_release_with_nothing_released_fails(tmp_path: Path) -> None:
    """An empty CHANGELOG cannot carry the release."""
    root = project(tmp_path / "p", {"CHANGELOG.md": "# Changelog\n\n## [Unreleased]\n"})
    assert run(tmp_path, root, "--release", "v0.3.0").returncode == 1


@pytest.mark.parametrize(
    "files",
    [{"README.md": "# Widget\n"}, {"README.md": None}, {"CHANGELOG.md": None}],
    ids=["not-adopted", "no-readme", "no-changelog"],
)
def test_release_unknown(tmp_path: Path, files: dict) -> None:
    """Not adopted, or no CHANGELOG, is unknown under --release."""
    data = report(tmp_path, project(tmp_path / "p", files), "--release", "v0.3.0")
    assert (data["exit"], data["status"]) == (3, "unknown")


@pytest.mark.parametrize("bad", ["0.3.0", "v0.3", "v0.3.0-rc1", "latest", "", "v0.3.0\n"])
def test_release_bad_version_is_a_usage_error(tmp_path: Path, bad: str) -> None:
    """Anything but vX.Y.Z exits 2."""
    root = project(tmp_path / "p")
    result = run(tmp_path, root, "--release", bad)
    assert result.returncode == 2
    assert "vX.Y.Z" in result.stderr
    assert report(tmp_path, root, "--release", bad)["status"] == "usage"


# --- a Planned DOI moves to Built -------------------------------------------------------------

DOI = "10.1234/abc.def"
CITED = f"  - A. Author, *Journal*, **2026**, 1, 1. https://doi.org/{DOI}"
TWO = ["v0.1.0", "v0.2.0"]


def _planned_then_built(tmp_path: Path, under_built: list[str], tag: bool = True) -> Path:
    """Tag a roadmap that plans v0.2.0 with a DOI, then move v0.2.0 to Built in the tree."""
    root = project(
        tmp_path / "p",
        {
            "README.md": readme(["v0.1.0"], ["v0.1.0"], ["v0.1.0"]),
            "CHANGELOG.md": changelog(["0.1.0"]),
            "docs/ROADMAP.md": "\n".join(
                ["# Roadmap", "", "## Built", "- v0.1.0: a title", "", "## Planned"]
                + ["- v0.2.0: next", "", CITED, "- v1.0.0: later", ""]
            ),
        },
    )
    _git(tmp_path, root, "init", "-q", "-b", "work")
    _git(tmp_path, root, "add", "--", "docs/ROADMAP.md")
    _git(tmp_path, root, "commit", "-qm", "one")
    if tag:
        _git(tmp_path, root, "tag", "v0.1.0")
    listed = readme(TWO, TWO, TWO) + f"\n## References\n\n- https://doi.org/{DOI}\n"
    built = ["# Roadmap", "", "## Built", "- v0.1.0: a title", "- v0.2.0: a title"]
    built += under_built + ["", "## Planned", "- v1.0.0: later", ""]
    return project(
        root,
        {
            "README.md": listed,
            "CHANGELOG.md": changelog(["0.1.0", "0.2.0"]),
            "docs/ROADMAP.md": "\n".join(built),
        },
    )


@pytest.mark.parametrize(
    "under_built",
    [
        [CITED],
        ["", CITED],
        [f"  - {DOI}: considered at planning; no data taken from it"],
        [f"  Removed {DOI.upper()}: not used."],
    ],
    ids=["moved", "after-a-blank-line", "marked", "removal-note"],
)
def test_a_planned_doi_under_its_built_entry_passes(tmp_path: Path, under_built: list) -> None:
    """A moved, marked or removal-noted DOI satisfies the rule."""
    root = _planned_then_built(tmp_path, under_built)
    data = report(tmp_path, root, "--release", "v0.2.0")
    assert (data["exit"], data["problems"], data["warnings"]) == (0, [], [])


def test_a_dropped_planned_doi_fails(tmp_path: Path) -> None:
    """A DOI left behind is one problem on the Built entry's line."""
    root = _planned_then_built(tmp_path, [])
    data = report(tmp_path, root, "--release", "v0.2.0")
    assert data["exit"] == 1
    assert data["problems"] == [
        {
            "file": "docs/ROADMAP.md",
            "line": line_of(root, "docs/ROADMAP.md", "- v0.2.0:"),
            "text": f"DOI {DOI} was cited under Planned v0.2.0 at v0.1.0 and is not under its "
            'Built entry: move it, keep it marked "considered at planning; no data taken from '
            'it", or note its removal there',
        }
    ]


def test_no_tag_is_a_warning_only(tmp_path: Path) -> None:
    """Without history the rule warns and never fails the check."""
    root = _planned_then_built(tmp_path, [], tag=False)
    data = report(tmp_path, root, "--release", "v0.2.0")
    assert (data["exit"], data["problems"]) == (0, [])
    assert len(data["warnings"]) == 1 and "no v* tag" in data["warnings"][0]


@pytest.mark.parametrize(
    "release, rel, needle",
    [("v0.2.0", "docs/OTHER.md", "did not exist at"), ("v0.1.0", None, "not under Planned")],
    ids=["file-absent-at-tag", "entry-not-planned"],
)
def test_missing_history_is_a_warning_that_says_why(
    tmp_path: Path, release: str, rel: str | None, needle: str
) -> None:
    """Each way of having no history is named, and adds no DOI problem."""
    root = _planned_then_built(tmp_path, [])
    if rel:
        (root / "docs/ROADMAP.md").rename(root / rel)
        project(root, {".agents/local/hacf.yml": f"readme:\n  roadmap_path: {rel}\n"})
    data = report(tmp_path, root, "--release", release)
    assert [p for p in data["problems"] if p["text"].startswith("DOI ")] == []
    assert len(data["warnings"]) == 1 and needle in data["warnings"][0], data["warnings"]


def test_check_without_release_reads_no_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plain check never runs `git show`; the version source's listing is its only git call."""
    root = _planned_then_built(tmp_path, [])
    fake = tmp_path / "bin"
    fake.mkdir()
    log = tmp_path / "git.log"
    (fake / "git").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nexit 1\n', encoding="utf-8")
    (fake / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}{os.pathsep}{os.environ['PATH']}")
    assert report(tmp_path, root)["exit"] == 0
    calls = log.read_text(encoding="utf-8").splitlines()
    assert len(calls) == 1 and "for-each-ref" in calls[0], calls
