"""Release lines and the release gate (OPR.99.0.27.7).

`hyper_data.py release-lines` prints one data-licence line per case; `hyper_readme.py check
--release` refuses a release, in a project with SOURCES.yml, whose dated CHANGELOG section lacks the
matching `### Data licence` lines or ships absent case data without saying so. Every project here
is synthetic and lives under tmp_path; every hash is computed at run time; the real `~/.hacf-data/`
is never read (HOME is a temp dir and each store is set by `git config --local hacf.dataStore`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_sources_schema import (
    REPO_ROOT,
    SCRIPTS,
    cc_by,
    cli,
    covered,
    doc,
    git,
    make_repo,
    own,
    store,
    third,
    write_sources,
)

READMEC = SCRIPTS / "hyper_readme.py"
START = "0883b6d"  # hyper_readme.py before this slice (a private commit)
# The public export build of START holds the same bytes; the release gate's clone has only the
# export history, so START is absent there.
EXPORT_TWIN = "95191c6c01bce5350afdfcd8359939c934680e2e"
SKIP_SUFFIX = "; data absent, tests skipped"
HEADING = "### Data licence"

README = """# Widget

<!-- hacf:pitch -->
<p align="center">
    <strong>Widget is a tool. It reads a file and writes a report. It covers the path:</strong>
</p>

- the clause for step 0 (v0.1.0).
<!-- /hacf:pitch -->

## ✨ Features

### Step 0 (v0.1.0)
- **Thing**: does a thing.

## 🗺️ Roadmap

### Built
- v0.1.0: a title

### Planned
- v1.0.0: later

## License

MIT.
"""
ROADMAP = "# Roadmap\n\n## Built\n- v0.1.0: a title\n\n## Planned\n- v1.0.0: later\n"


def changelog(lines: list[str] | None, version: str = "0.1.0") -> str:
    """A CHANGELOG with one dated section; `lines` is its `### Data licence` body (None: none)."""
    out = ["# Changelog", "", "## [Unreleased]", "", "- Work in progress.", ""]
    out += [f"## [{version}] - 2026-01-01", "", "- Something.", ""]
    if lines is not None:
        out += [HEADING, "", *lines, ""]
    out += ["### Notes", "", "- A later subsection.", ""]
    return "\n".join(out)


def sha(data: bytes) -> str:
    """A sha256 computed at run time."""
    return hashlib.sha256(data).hexdigest()


class Project:
    """A git project with a README kit, a SOURCES.yml and a store under tmp_path."""

    def __init__(self, tmp_path: Path, *entries: dict, readme: str | None = README) -> None:
        """Write the project, an empty store directory and a HOME under tmp_path."""
        self.tmp = tmp_path
        self.top = make_repo(tmp_path)
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.root = tmp_path / "store"
        self.root.mkdir()
        git(self.top, "config", "--local", "hacf.dataStore", str(self.root))
        empty = tmp_path / "gitconfig"
        empty.write_text("", encoding="utf-8")
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": str(empty),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        if readme is not None:
            (self.top / "README.md").write_text(readme, encoding="utf-8")
        (self.top / "docs").mkdir()
        (self.top / "docs" / "ROADMAP.md").write_text(ROADMAP, encoding="utf-8")
        if entries:
            write_sources(self.top, doc(*entries))

    def changelog(self, lines: list[str] | None) -> None:
        """Write CHANGELOG.md with this `### Data licence` body."""
        (self.top / "CHANGELOG.md").write_text(changelog(lines), encoding="utf-8")

    def put(self, ref: str, data: bytes) -> str:
        """Write a store file; return its sha256."""
        path = self.root / ref
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return sha(data)

    def lines(self, *args: str) -> subprocess.CompletedProcess:
        """Run `hyper_data.py release-lines`."""
        return cli(self.top, "release-lines", *args, env=self.env)

    def gate(
        self, *args: str, script: Path = READMEC, version: str = "v0.1.0"
    ) -> subprocess.CompletedProcess:
        """Run `check --release` on the project with `script`."""
        return subprocess.run(
            [sys.executable, "-B", str(script), "check", "--root", str(self.top)]
            + (["--release", version] if version else [])
            + list(args),
            cwd=self.tmp,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )


def two_cases(p: Project) -> list[str]:
    """The release-lines of a project: a covered (DOI) and an own case."""
    done = p.lines()
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


@pytest.fixture
def sources_entries() -> list[dict]:
    """A covered entry with a DOI and an own glob, one case each."""
    return [
        cc_by("data/b.xyz", 2, cases=["case-b"], doi="10.1234/abc"),
        own("outputs/**", cases=["case-a"]),
    ]


# ---- release-lines (MR 1) ---------------------------------------------------------------------


def test_one_line_per_case_sorted_with_the_licence_display(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """A covered entry shows the display name and a doi link; own shows `own data` and none."""
    p = Project(tmp_path, *sources_entries)
    done = p.lines()
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "- case-a: own data; none; in repo",
        "- case-b: CC BY 4.0; https://doi.org/10.1234/abc; in repo",
    ]


def test_a_url_is_the_source_when_there_is_no_doi(tmp_path: Path) -> None:
    """`<source>` is the doi link, else the url."""
    entry = covered("data/a.xyz", 1, cases=["only"], url="https://example.invalid/set-a")
    p = Project(tmp_path, entry)
    assert p.lines().stdout.splitlines() == ["- only: CC0; https://example.invalid/set-a; in repo"]


@pytest.mark.parametrize("verdict", ["research-use", "not-covered"])
def test_a_store_entry_is_private_and_not_published(tmp_path: Path, verdict: str) -> None:
    """A research-use or not-covered store entry says `private store, not published`."""
    entry = store("ts/a.xyz", 4, verdict=verdict, cases=["rxn-1"], doi="10.5555/zz")
    p = Project(tmp_path, entry)
    assert p.lines().stdout.splitlines() == [
        f"- rxn-1: {verdict}; https://doi.org/10.5555/zz; private store, not published"
    ]


def test_an_unknown_entry_says_unknown(tmp_path: Path) -> None:
    """The `unknown` verdict is written as `unknown`."""
    entry = {"path": "data/u.xyz", "git_oid": hashlib.sha1(b"u").hexdigest(), "verdict": "unknown"}
    p = Project(tmp_path, {**entry, "cases": ["c-u"]})
    assert p.lines().stdout.splitlines() == ["- c-u: unknown; none; in repo"]


def test_a_case_with_two_entries_gets_a_line_each_in_entry_order(tmp_path: Path) -> None:
    """Sorted by case, then by entry order inside a case."""
    p = Project(
        tmp_path,
        store("ts/z.xyz", 4, cases=["m", "a"], url="https://example.invalid/z"),
        covered("data/y.xyz", 1, cases=["m"], url="https://example.invalid/y"),
        third("research-use", "data/w.xyz", 3, cases=["a"]),
    )
    assert p.lines().stdout.splitlines() == [
        "- a: research-use; https://example.invalid/z; private store, not published",
        "- a: research-use; https://doi.org/10.0000/example; in repo",
        "- m: research-use; https://example.invalid/z; private store, not published",
        "- m: CC0; https://example.invalid/y; in repo",
    ]


def test_an_entry_without_cases_prints_nothing(tmp_path: Path) -> None:
    """Only a case named in `cases` gets a line."""
    p = Project(tmp_path, covered("data/a.xyz", 1), store("ts/a.xyz", 4))
    done = p.lines()
    assert (done.returncode, done.stdout) == (0, "")


def test_mark_absent_only_marks_store_entries_that_are_absent_or_mismatched(
    tmp_path: Path,
) -> None:
    """The suffix appears only with --mark-absent, only for a store entry that is not present."""
    p = Project(tmp_path)
    here, there = b"present-bytes", b"right-bytes"
    write_sources(
        p.top,
        doc(
            store("ts/here.xyz", 1, sha256=p.put("ts/here.xyz", here), cases=["c-here"]),
            store("ts/gone.xyz", 2, cases=["c-gone"]),
            store("ts/bad.xyz", 3, sha256=sha(there), cases=["c-bad"]),
            covered("data/a.xyz", 1, cases=["c-repo"]),
        ),
    )
    p.put("ts/bad.xyz", b"other-bytes")
    plain = p.lines().stdout.splitlines()
    assert not any(line.endswith(SKIP_SUFFIX) for line in plain)
    marked = p.lines("--mark-absent").stdout.splitlines()
    assert [line.endswith(SKIP_SUFFIX) for line in marked] == [True, True, False, False]
    assert [line.split(":")[0] for line in marked] == [
        "- c-bad",
        "- c-gone",
        "- c-here",
        "- c-repo",
    ]
    assert [line.removesuffix(SKIP_SUFFIX) for line in marked] == plain


def test_no_sources_file_is_exit_one(tmp_path: Path) -> None:
    """There is nothing to print without SOURCES.yml."""
    p = Project(tmp_path)
    assert p.lines().returncode == 1


def test_a_config_error_is_exit_two(tmp_path: Path) -> None:
    """--mark-absent needs the store root; a root inside the work tree is a config error."""
    p = Project(tmp_path, store("ts/a.xyz", 4, cases=["c"]))
    git(p.top, "config", "--local", "hacf.dataStore", str(p.top / "inside"))
    done = p.lines("--mark-absent")
    assert done.returncode == 2
    assert "outside the repository" in done.stderr


def test_release_lines_never_prints_store_content(tmp_path: Path) -> None:
    """A store file's bytes appear nowhere in the output."""
    p = Project(tmp_path)
    marker = b"CONTENT-MARKER-REL"
    write_sources(p.top, doc(store("ts/a.xyz", 1, sha256=p.put("ts/a.xyz", marker), cases=["c"])))
    done = p.lines("--mark-absent")
    assert "CONTENT-MARKER-REL" not in done.stdout + done.stderr


# ---- the gate (MR 1) --------------------------------------------------------------------------


def want_lines(p: Project, *args: str) -> list[str]:
    """What the gate expects, as `release-lines` prints it."""
    return p.lines(*args).stdout.splitlines()


def test_equal_lines_pass_when_the_readme_kit_passes(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """The subsection equals release-lines: the README steps' own result (here 0) stands."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(want_lines(p))
    done = p.gate()
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.rstrip().splitlines()[-1].startswith("pass:")


def test_a_missing_subsection_is_refused(tmp_path: Path, sources_entries: list[dict]) -> None:
    """No `### Data licence` in the dated section: exit 1, and the output says so."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(None)
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr
    assert HEADING in done.stdout
    assert "CHANGELOG.md" in done.stdout


def test_a_missing_line_and_an_extra_line_are_each_printed(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """Exit 1; each line the subsection lacks and each line it adds is named."""
    p = Project(tmp_path, *sources_entries)
    full = want_lines(p)
    extra = "- case-x: CC0; none; in repo"
    p.changelog([full[0], extra])
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr
    assert full[1] in done.stdout  # the missing line
    assert extra in done.stdout  # the extra line


def test_an_extra_line_alone_is_refused(tmp_path: Path, sources_entries: list[dict]) -> None:
    """A subsection with every line plus one invented line differs as a set."""
    p = Project(tmp_path, *sources_entries)
    p.changelog([*want_lines(p), "- case-z: CC0; none; in repo"])
    assert p.gate().returncode == 1


def test_the_lines_are_a_set_so_their_order_does_not_matter(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """The same lines in another order pass."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(list(reversed(want_lines(p))))
    assert p.gate().returncode == 0


def test_the_subsection_stops_at_the_next_heading(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """A bullet under a later `###` is not a data-licence line."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(want_lines(p))
    text = (p.top / "CHANGELOG.md").read_text(encoding="utf-8")
    (p.top / "CHANGELOG.md").write_text(text + "\n- case-q: CC0; none; in repo\n", encoding="utf-8")
    assert p.gate().returncode == 0


def test_absent_store_data_without_the_suffix_is_refused(tmp_path: Path) -> None:
    """R410, Q5: an absent store file needs `; data absent, tests skipped` on its line."""
    p = Project(tmp_path, store("ts/a.xyz", 4, cases=["rxn-1"]))
    p.changelog(want_lines(p))
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr
    assert "data absent, tests skipped" in done.stdout
    assert "rxn-1" in done.stdout


def test_absent_store_data_with_the_suffix_is_not_refused(tmp_path: Path) -> None:
    """The suffix matches the line without it, and records the skip."""
    p = Project(tmp_path, store("ts/a.xyz", 4, cases=["rxn-1"]))
    p.changelog(want_lines(p, "--mark-absent"))
    done = p.gate()
    assert done.returncode == 0, done.stdout + done.stderr


def test_mismatched_store_data_needs_the_suffix_too(tmp_path: Path) -> None:
    """A store file with the wrong bytes is as absent as a missing one."""
    p = Project(tmp_path)
    write_sources(p.top, doc(store("ts/a.xyz", 4, sha256=sha(b"want"), cases=["rxn-1"])))
    p.put("ts/a.xyz", b"have")
    p.changelog(want_lines(p))
    assert p.gate().returncode == 1
    p.changelog(want_lines(p, "--mark-absent"))
    assert p.gate().returncode == 0


def test_present_store_data_needs_no_suffix_and_is_reported(tmp_path: Path) -> None:
    """A present file passes without the suffix; the store-report lines are printed either way."""
    p = Project(tmp_path)
    write_sources(
        p.top, doc(store("ts/a.xyz", 4, sha256=p.put("ts/a.xyz", b"here"), cases=["rxn-1"]))
    )
    p.changelog(want_lines(p))
    done = p.gate()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ts/a.xyz\tpresent\trxn-1" in done.stdout
    assert "store: 1 present, 0 absent, 0 mismatched" in done.stdout


def test_the_store_report_is_printed_on_a_refusal_too(tmp_path: Path) -> None:
    """Information either way."""
    p = Project(tmp_path, store("ts/a.xyz", 4, cases=["rxn-1"]))
    p.changelog(None)
    done = p.gate()
    assert done.returncode == 1
    assert "store: 0 present, 1 absent, 0 mismatched" in done.stdout


def test_a_project_without_the_readme_kit_still_gets_the_data_step(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """No hacf:pitch marker: a missing subsection is exit 1, not the kit's 3."""
    p = Project(tmp_path, *sources_entries, readme="# Widget\n\nNo markers.\n")
    p.changelog(None)
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr
    assert HEADING in done.stdout


def test_without_the_readme_kit_and_with_the_lines_the_kit_result_stands(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """The data step passes; the README steps' unknown (3) is the result."""
    p = Project(tmp_path, *sources_entries, readme="# Widget\n\nNo markers.\n")
    p.changelog(want_lines(p))
    assert p.gate().returncode == 3


def test_no_changelog_section_for_the_release_is_refused_by_the_data_step(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """A release with no dated section has no `### Data licence` either: exit 1."""
    p = Project(tmp_path, *sources_entries, readme="# Widget\n")
    p.changelog(want_lines(p))
    done = p.gate(version="v0.9.0")
    assert done.returncode == 1, done.stdout + done.stderr


def test_no_changelog_is_refused_not_unknown(tmp_path: Path, sources_entries: list[dict]) -> None:
    """P310: SOURCES.yml and no CHANGELOG.md: exit 1, and the message names the missing file."""
    p = Project(tmp_path, *sources_entries)
    assert not (p.top / "CHANGELOG.md").exists()
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr
    assert "CHANGELOG.md" in done.stdout and "missing" in done.stdout


def test_no_changelog_without_sources_is_still_unknown(tmp_path: Path) -> None:
    """P310 is for a project with SOURCES.yml: without one the kit's own exit 3 stands."""
    p = Project(tmp_path)
    assert p.gate().returncode == 3


def test_the_gate_runs_only_for_a_release(tmp_path: Path, sources_entries: list[dict]) -> None:
    """Plain `check` has no release to compare, so it is unchanged by SOURCES.yml."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(None)
    assert p.gate(version="").returncode == 0


def test_a_missing_hyper_data_is_unknown(tmp_path: Path, sources_entries: list[dict]) -> None:
    """SOURCES.yml present and no sibling hyper_data.py: unknown, exit 3, with the reason."""
    p = Project(tmp_path, *sources_entries)
    p.changelog(None)
    lone = tmp_path / "lone"
    lone.mkdir()
    for name in ("hyper_readme.py", "_runtime.py"):
        shutil.copy(SCRIPTS / name, lone / name)
    done = p.gate(script=lone / "hyper_readme.py")
    assert done.returncode == 3, done.stdout + done.stderr
    assert "unknown" in done.stdout
    assert "SOURCES.yml present but hyper_data.py is missing" in done.stdout


def test_a_data_refusal_wins_over_a_later_unknown_in_json(
    tmp_path: Path, sources_entries: list[dict]
) -> None:
    """--json reports status fail and exit 1 when the data step refused and the kit is unknown."""
    p = Project(tmp_path, *sources_entries, readme="# Widget\n")
    p.changelog(None)
    done = p.gate("--json")
    data = json.loads(done.stdout)
    assert (done.returncode, data["exit"], data["status"]) == (1, 1, "fail")


def test_an_invalid_sources_file_is_refused(tmp_path: Path) -> None:
    """A SOURCES.yml that does not validate cannot give lines: exit 1."""
    p = Project(tmp_path, {"path": "data/a.xyz", "verdict": "own", "cases": ["c"]})
    p.changelog([])
    done = p.gate()
    assert done.returncode == 1, done.stdout + done.stderr


# ---- without SOURCES.yml, nothing changes (MR 2) ---------------------------------------------


def start_readme_bytes() -> bytes:
    """hyper_readme.py as it was before this slice: START, else its export twin."""
    here = subprocess.run(
        ["git", "cat-file", "-e", f"{START}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    commit = START if here.returncode == 0 else EXPORT_TWIN
    return subprocess.run(
        ["git", "show", f"{commit}:.agents/scripts/hyper_readme.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    ).stdout


@pytest.fixture
def old_script(tmp_path: Path) -> Path:
    """The Start checker, beside the runtime it needs."""
    folder = tmp_path / "old-scripts"
    folder.mkdir()
    (folder / "hyper_readme.py").write_bytes(start_readme_bytes())
    shutil.copy(SCRIPTS / "_runtime.py", folder / "_runtime.py")
    return folder / "hyper_readme.py"


def test_the_twin_holds_the_start_bytes() -> None:
    """With START present its bytes equal the twin's; on export-only history the twin resolves."""
    twin = subprocess.run(
        ["git", "show", f"{EXPORT_TWIN}:.agents/scripts/hyper_readme.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=False,
    )
    assert twin.returncode == 0 and twin.stdout
    here = subprocess.run(
        ["git", "cat-file", "-e", f"{START}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    )
    if here.returncode == 0:
        old = subprocess.run(
            ["git", "show", f"{START}:.agents/scripts/hyper_readme.py"],
            cwd=REPO_ROOT,
            capture_output=True,
            check=True,
        ).stdout
        assert old == twin.stdout


SCENARIOS = {
    "pass": (README, changelog(None)),
    "pass-with-an-unrelated-subsection": (README, changelog(["- not a data line"])),
    "not-adopted": ("# Widget\n", changelog(None)),
    "no-readme": (None, changelog(None)),
    "no-changelog": (README, None),
    "wrong-version": (README, changelog(None, "0.2.0")),
}


@pytest.mark.parametrize("scenario", list(SCENARIOS), ids=list(SCENARIOS))
@pytest.mark.parametrize("args", [["--release", "v0.1.0"], [], ["--release", "v0.1.0", "--json"]])
def test_a_project_without_sources_behaves_as_at_start(
    tmp_path: Path, old_script: Path, scenario: str, args: list[str]
) -> None:
    """MR 2: stdout, stderr and the exit code equal the Start checker's on the same project."""
    readme_text, log = SCENARIOS[scenario]
    p = Project(tmp_path, readme=readme_text)
    if log is not None:
        (p.top / "CHANGELOG.md").write_text(log, encoding="utf-8")
    runs = []
    for script in (old_script, READMEC):
        done = subprocess.run(
            [sys.executable, "-B", str(script), "check", "--root", str(p.top), *args],
            cwd=tmp_path,
            env=p.env,
            capture_output=True,
            text=True,
            check=False,
        )
        runs.append((done.returncode, done.stdout, done.stderr))
    assert runs[0] == runs[1]


def test_the_kits_own_release_check_is_unchanged(old_script: Path) -> None:
    """MR 2: `check --release` of the current release here: same exit and output as at Start."""
    text = (REPO_ROOT / "HACF-install.sh").read_text(encoding="utf-8")
    release = "v" + re.findall(r'^HACF_VERSION="([^"]+)"', text, re.M)[0]
    runs = []
    for script in (old_script, READMEC):
        done = subprocess.run(
            [sys.executable, "-B", str(script), "check", "--release", release],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        runs.append((done.returncode, done.stdout, done.stderr))
    assert runs[0] == runs[1]
    assert runs[0][0] == 0, runs[0]


# ---- the guidance lines (MR 3) ----------------------------------------------------------------

GUIDANCE = REPO_ROOT / "openrig" / "hacf" / "agents" / "hacf" / "guidance"
SCRIBE_LINE = (
    "In a project with SOURCES.yml, the dated section also needs a ### Data licence subsection: "
    "paste python3 .agents/scripts/hyper_data.py release-lines (with --mark-absent when the store "
    "is not on this machine); never invent a line."
)
LEAD_LINE = (
    "In a project with SOURCES.yml, that section also needs its ### Data licence lines (the "
    "scribe's refresh adds them); the check refuses the release without them."
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_scribe_release_refresh_step_three_carries_the_line() -> None:
    """The scribe's "Release refresh" step 3 holds the sentence once."""
    text = (GUIDANCE / "scribe.md").read_text(encoding="utf-8")
    section = _section(text, "## Release refresh")
    step3 = section[section.index("\n3. ") : section.index("\n4. ")]
    assert _flat(step3).count(_flat(SCRIBE_LINE)) == 1
    assert _flat(text).count(_flat(SCRIBE_LINE)) == 1


def test_lead_release_a_version_step_one_carries_the_line() -> None:
    """The lead's "Release a version" step 1 holds the sentence once."""
    text = (GUIDANCE / "lead.md").read_text(encoding="utf-8")
    section = _section(text, "## Release a version")
    step1 = section[section.index("\n1. ") : section.index("\n2. ")]
    assert _flat(step1).count(_flat(LEAD_LINE)) == 1
    assert _flat(text).count(_flat(LEAD_LINE)) == 1


def test_no_home_path_is_written_in_the_new_code() -> None:
    """ADR-0041: no person, host or path of a machine in a tracked file this slice touches."""
    for path in (
        SCRIPTS / "hyper_data.py",
        READMEC,
        GUIDANCE / "lead.md",
        GUIDANCE / "scribe.md",
        Path(__file__),
    ):
        assert "/ho" + "me/" not in path.read_text(encoding="utf-8"), path
