"""Place mode, the lead's release step and the release check (v0619 slice 04).

Every repository, lore store and project here is written by the test under `tmp_path`. The golden
under fixtures/ was recorded before the slice.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from conftest import REPO_ROOT

sys.path.append(str(Path(__file__).resolve().parent))
sys.path.append(str(REPO_ROOT / "dev" / "tests" / "readme_kit"))

import test_check as kit  # noqa: E402
import test_librarian as base  # noqa: E402

project = base.project  # the fixture

GOLDEN = Path(__file__).resolve().parent / "fixtures" / "release.json"
LEAD = REPO_ROOT / "openrig" / "hacf" / "agents" / "hacf" / "guidance" / "lead.md"
LORE_MD = REPO_ROOT / "docs" / "Lore.md"
RELEASE = ("--release", "v0.3.0")


def readme_projects() -> dict[str, dict]:
    """The files of a passing, a failing and two unknown projects."""
    return {
        "pass": {},
        "fail": {"README.md": kit.readme(pitch=kit.ENTRIES[:2])},
        "not-adopted": {"README.md": "# Widget\n\nNo markers.\n"},
        "no-changelog": {"CHANGELOG.md": None},
    }


def observed(tmp_path: Path) -> dict:
    """Exit, stdout, stderr and the files after `check --release` on each project."""
    seen: dict = {}
    for name, files in readme_projects().items():
        root = kit.project(tmp_path / name, files)
        for label, extra in (("text", ()), ("json", ("--json",))):
            before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
            done = kit.run(tmp_path, root, *RELEASE, *extra)
            after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
            assert after == before
            seen[f"{name} {label}"] = [done.returncode, done.stdout, done.stderr]
    return seen


# ---------------------------------------------------------------------------
# T1: a project without lore/librarian/ is as it was
# ---------------------------------------------------------------------------


def test_t1_check_release_without_a_librarian_folder_is_as_at_start(tmp_path: Path) -> None:
    """T1: text and --json, passing, failing and unknown."""
    assert observed(tmp_path) == json.loads(GOLDEN.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# T2: the release check asks for the previous release's report
# ---------------------------------------------------------------------------

MISSING = (
    "lore librarian report for 0.2.0 is missing: run /hyper-lore-librarian for 0.2.0, "
    "or record a skip for this release"
)
LINE = f"lore/librarian:1: {MISSING}"


def with_reports(tmp_path: Path, names: list[str], files: dict | None = None) -> Path:
    """A project with these files under lore/librarian/."""
    reports = {f"lore/librarian/{name}": "{}\n" for name in names}
    return kit.project(tmp_path / "p", {**(files or {}), **reports})


@pytest.mark.parametrize("name", ["v0.2.0.json", "0.2.0.json"])
def test_t2_a_report_for_the_previous_release_passes(tmp_path: Path, name: str) -> None:
    """T2: either spelling of the tag counts."""
    root = with_reports(tmp_path, [name])
    assert kit.report(tmp_path, root, *RELEASE)["problems"] == []
    assert kit.run(tmp_path, root, *RELEASE).returncode == 0


@pytest.mark.parametrize(
    "names",
    [
        ["v0.1.0.json"],
        ["v0.1.0.json", "v0.3.0.json"],
        ["0.1.0.json", "v0.4.0.json"],
        ["v0.1.0.json", "v0.2.0-place-1.json", "v0.2.0-again-1.json", "v0.2.0.md"],
    ],
    ids=["kept-before", "kept-then-skipped", "kept-then-skipped-later", "only-place-and-again"],
)
def test_t2_a_missing_report_is_unknown_with_the_exact_line(
    tmp_path: Path, names: list[str]
) -> None:
    """T2: exit 3, one row; place and again reports and the .md do not count."""
    root = with_reports(tmp_path, names)
    data = kit.report(tmp_path, root, *RELEASE)
    assert (data["exit"], data["status"]) == (3, "unknown")
    assert data["problems"] == [{"file": "lore/librarian", "line": 1, "text": MISSING}]
    done = kit.run(tmp_path, root, *RELEASE)
    assert done.returncode == 3
    rows = [row for row in done.stdout.splitlines() if not row.startswith("warning: ")]
    assert rows == [f"unknown: {LINE}"]


def test_t2_the_json_keys_are_unchanged(tmp_path: Path) -> None:
    """T2: Report gains no field."""
    before = json.loads(json.loads(GOLDEN.read_text(encoding="utf-8"))["pass json"][1])
    root = with_reports(tmp_path, ["v0.1.0.json"])
    assert set(kit.report(tmp_path, root, *RELEASE)) == set(before)


def test_t2_a_failing_readme_stays_failing_and_shows_both_rows(tmp_path: Path) -> None:
    """T2: exit 1 wins and both problems are listed."""
    root = with_reports(tmp_path, ["v0.1.0.json"], readme_projects()["fail"])
    data = kit.report(tmp_path, root, *RELEASE)
    assert (data["exit"], data["status"]) == (1, "fail")
    files = [row["file"] for row in data["problems"]]
    assert "lore/librarian" in files and len(files) > 1


@pytest.mark.parametrize("kind", ["not-adopted", "no-changelog"])
def test_t2_an_unknown_stays_unknown(tmp_path: Path, kind: str) -> None:
    """T2: a README that cannot be told stays 3."""
    root = with_reports(tmp_path, ["v0.1.0.json"], readme_projects()[kind])
    data = kit.report(tmp_path, root, *RELEASE)
    assert (data["exit"], data["status"]) == (3, "unknown")
    # with no CHANGELOG.md there is no released version below X, so nothing is required
    assert any(row["file"] == "lore/librarian" for row in data["problems"]) is (
        kind == "not-adopted"
    )


@pytest.mark.parametrize(
    ("names", "release"),
    [
        (["v0.2.0-place-1.json"], "v0.3.0"),
        (["notes.json", "v0.1.0-again-1.json"], "v0.3.0"),
        ([], "v0.3.0"),
        (["v0.1.0.json"], "v0.1.0"),
        (["v0.3.0.json"], "v0.3.0"),
        (["0.3.0.json", "v0.3.0.md"], "v0.3.0"),
        (["v0.4.0.json"], "v0.3.0"),
        (["v0.1.0-place-1.json", "v0.2.0-again-1.json", "v0.3.0.json"], "v0.3.0"),
        (["v0.1.0.md", "v0.3.0.json"], "v0.3.0"),
    ],
    ids=[
        "place-only",
        "no-report",
        "empty-folder",
        "none-below",
        "first-report",
        "first-report-bare",
        "first-report-later",
        "first-report-after-place",
        "first-report-after-md",
    ],
)
def test_t2_nothing_is_required(tmp_path: Path, names: list[str], release: str) -> None:
    """T2: no report, no release below X, or no report at or before the release below X."""
    root = with_reports(tmp_path, names)
    (root / "lore" / "librarian").mkdir(parents=True, exist_ok=True)
    data = kit.report(tmp_path, root, "--release", release)
    assert not any(row["file"] == "lore/librarian" for row in data["problems"])


def test_t2_without_release_nothing_is_required(tmp_path: Path) -> None:
    """T2: only `check --release` asks."""
    root = with_reports(tmp_path, ["v0.1.0.json"])
    assert kit.run(tmp_path, root).returncode == 0


# ---------------------------------------------------------------------------
# T3: place mode
# ---------------------------------------------------------------------------


def place_project(project: base.Project) -> base.Project:
    """Two new PROPOSED nodes, one more and a CANON rule, released."""
    for node_id in ("ADR-0001", "ADR-0002", "ADR-0003"):
        project.node(node_id, body=f"Body of {node_id}.\n")
    project.node("ADR-0004", "CANON")
    project.release("v1")
    return project


def place_plan(project: base.Project, *ids: str, round_: int = 1, code: int = 0) -> dict:
    """Run `plan --place` and return the plan it wrote."""
    done = project.run("plan", "--tag", "v1", "--place", *ids)
    assert done.returncode == code, done.stdout + done.stderr
    path = project.top / f".agents/state/librarian/v1-place-{round_}/plan.json"
    return json.loads(path.read_text(encoding="utf-8"))


def place_report(project: base.Project, plan: dict, round_: int = 1, **values: dict) -> dict:
    """Judge the plan's ids and report the round."""
    batch = project.batch(f"place-{round_}.json", project.verdicts(list(plan["read"]), **values))
    done = project.run("report", "--tag", "v1", "--place", str(round_), batch)
    assert done.returncode == 0, done.stdout + done.stderr
    return project.report(f"v1-place-{round_}")


def test_t3_place_reads_only_the_named_ids(project: base.Project) -> None:
    """T3: mode place, nothing carried, budget 150,000."""
    plan = place_plan(place_project(project), "ADR-0002", "ADR-0001")
    assert plan["mode"] == "place"
    assert sorted(plan["read"]) == ["ADR-0001", "ADR-0002"]
    assert (plan["carried"], plan["budget"]) == ({}, 150_000)


@pytest.mark.parametrize("bad", ["ADR-0004", "ADR-0099"])
def test_t3_place_takes_only_proposed_ids(project: base.Project, bad: str) -> None:
    """T3: a CANON or unknown id is a usage error and writes nothing."""
    done = place_project(project).run("plan", "--tag", "v1", "--place", "ADR-0001", bad)
    assert done.returncode == 2, done.stdout + done.stderr
    assert f"--place takes PROPOSED ids only: {bad}" in done.stderr
    assert not (project.top / ".agents/state/librarian").exists()


@pytest.mark.parametrize("flag", [("--full",), ("--again", base.ROW), ("--selector", "files")])
def test_t3_place_takes_no_selection_flag(project: base.Project, flag: tuple) -> None:
    """T3: place mode selects exactly the named ids."""
    done = place_project(project).run("plan", "--tag", "v1", "--place", "ADR-0001", *flag)
    assert done.returncode == 2, done.stdout + done.stderr
    assert "--place takes no --full, --selector or --again" in done.stderr


def test_t3_over_budget_stops(project: base.Project) -> None:
    """T3: the budget stop, with the person's row to raise it."""
    place_project(project).node("ADR-0005", body="x" * 800_000 + "\n")
    done = project.run("plan", "--tag", "v1", "--place", "ADR-0005")
    assert done.returncode == 1 and "over budget" in done.stdout


def test_t3_report_writes_the_place_files_once_per_node(project: base.Project) -> None:
    """T3: the report's names, the page command, one round per node, then round 2."""
    plan = place_plan(place_project(project), "ADR-0001", "ADR-0002")
    doc = place_report(project, plan, ADR_0001=base.approve())
    assert (doc["mode"], doc["tag"]) == ("place", "v1")
    assert sorted(doc["verdicts"]) == ["ADR-0001", "ADR-0002"]
    text = (project.top / "lore/librarian/v1-place-1.md").read_text(encoding="utf-8")
    assert (
        "    python3 .agents/scripts/hyper_lore.py review-page --remote --verdicts "
        "lore/librarian/v1-place-1.json --only ADR-0001 --only ADR-0002\n"
    ) in text

    again = project.run("plan", "--tag", "v1", "--place", "ADR-0003", "ADR-0002")
    assert again.returncode == 1, again.stdout + again.stderr
    assert "ADR-0002" in again.stderr and "v1-place-1" in again.stderr

    second = place_plan(project, "ADR-0003", round_=2)
    place_report(project, second, 2)
    assert (project.top / "lore/librarian/v1-place-2.md").is_file()


def test_t3_place_issues_wait_for_the_next_release(project: base.Project) -> None:
    """T3: listed under its own heading, not in the paste-ready list."""
    plan = place_plan(place_project(project), "ADR-0001")
    place_report(project, plan, ADR_0001=base.wait("a field report"))
    text = (project.top / "lore/librarian/v1-place-1.md").read_text(encoding="utf-8")
    assert "## Issues for the person" not in text
    later = text.split("## For the next release\n", 1)[1].split("\n## ", 1)[0]
    assert "ADR-0001" in later and "a field report" in later
    assert "A (Recommended)" not in text


def test_t3_a_place_round_is_not_the_next_pass_base(project: base.Project) -> None:
    """T3: the next pass takes its base from a pass report, never a place report."""
    plan = place_plan(place_project(project), "ADR-0001")
    place_report(project, plan)
    assert project.plan("v1")["mode"] == "full"


def test_t3_check_takes_exactly_the_place_ids(project: base.Project) -> None:
    """T3: with or without the plan, an extra or a missing id is refused."""
    plan = place_plan(place_project(project), "ADR-0001", "ADR-0002")
    doc = place_report(project, plan)
    report = project.top / "lore/librarian/v1-place-1.json"
    path = str(project.top / ".agents/state/librarian/v1-place-1/plan.json")
    for extra in ((), ("--plan", path)):
        done = project.run("check", str(report), *extra)
        assert done.returncode == 0, done.stdout + done.stderr
    more = {**doc["verdicts"], **project.verdicts(["ADR-0003"])}
    fewer = {"ADR-0001": doc["verdicts"]["ADR-0001"]}
    for verdicts, named in ((more, "ADR-0003"), (fewer, "ADR-0002")):
        changed = project.tmp / "changed.json"
        changed.write_text(json.dumps({**doc, "verdicts": verdicts}), encoding="utf-8")
        for extra in ((), ("--plan", path)):
            done = project.run("check", str(changed), *extra)
            assert done.returncode == 1 and named in done.stdout, done.stdout + done.stderr


def test_t3_a_superseding_record_names_what_it_supersedes(project: base.Project) -> None:
    """T3: plan says to name a superseded PROPOSED record too, and the pair then reports."""
    place_project(project).node("ADR-0005", supersedes=["ADR-0001"])
    done = project.run("plan", "--tag", "v1", "--place", "ADR-0005")
    assert done.returncode == 0
    assert "ADR-0005 supersedes ADR-0001 (PROPOSED): name it in --place too" in done.stdout
    plan = place_plan(project, "ADR-0005", "ADR-0001")
    place_report(
        project,
        plan,
        ADR_0005=base.approve(),
        ADR_0001=base.obsolete(successor="ADR-0005"),
    )


def lore_bytes(top: Path) -> dict[Path, bytes]:
    """The graph and every file under lore/, without the librarian's own folder."""
    own = top / "lore" / "librarian"
    paths = [top / base.GRAPH, *(top / "lore").rglob("*")]
    return {p: p.read_bytes() for p in paths if p.is_file() and own not in p.parents}


def test_t3_place_mode_runs_on_a_read_only_store(project: base.Project) -> None:
    """T3: plan, report and check in place mode write no lore."""
    place_project(project).node("ADR-0005", supersedes=["ADR-0001"])
    own = project.top / "lore" / "librarian"
    own.mkdir()
    lore = project.top / "lore"
    locked = [project.top / base.GRAPH, lore, *lore.rglob("*")]
    locked = [p for p in locked if p != own]
    before = lore_bytes(project.top)
    modes = {p: p.stat().st_mode for p in locked}
    try:
        for path in locked:
            path.chmod(0o555 if path.is_dir() else 0o444)
        plan = place_plan(project, "ADR-0005", "ADR-0001")
        place_report(
            project,
            plan,
            ADR_0005=base.approve(),
            ADR_0001=base.obsolete(successor="ADR-0005"),
        )
        done = project.run("check", str(own / "v1-place-1.json"))
        assert done.returncode == 0, done.stdout + done.stderr
    finally:
        for path, mode in modes.items():
            path.chmod(mode)
    assert lore_bytes(project.top) == before


def test_t3_place_mode_writes_no_lore_on_a_writable_store(project: base.Project) -> None:
    """T3: plan, report and check in place mode write no lore on a writable store.

    The read-only run cannot see a write whose error the script ignores, and this one can: the
    store is left writable, and the graph and every file under `lore/` (but `lore/librarian/`),
    new ones included, are compared with what they were before.
    """
    place_project(project).node("ADR-0005", supersedes=["ADR-0001"])
    own = project.top / "lore" / "librarian"
    own.mkdir()
    before = lore_bytes(project.top)
    plan = place_plan(project, "ADR-0005", "ADR-0001")
    place_report(
        project,
        plan,
        ADR_0005=base.approve(),
        ADR_0001=base.obsolete(successor="ADR-0005"),
    )
    done = project.run("check", str(own / "v1-place-1.json"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert lore_bytes(project.top) == before


# ---------------------------------------------------------------------------
# T4: the texts
# ---------------------------------------------------------------------------


def section(path: Path, heading: str) -> str:
    """One `## ` section, whitespace squashed."""
    body = path.read_text(encoding="utf-8").split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    return " ".join(body.split())


@pytest.mark.parametrize(
    "needle",
    [
        "After the push: the lore librarian",
        "only where `lore/librarian/` exists",
        "for a first run the person asked for",
        "run `/hyper-lore-librarian` for the pushed tag",
        "re-run with their row id",
        "a commit touching only `lore/librarian/`",
        "the person's lore lane (`hyper_pr.py lore`)",
        "run place mode on their ids once",
        '"run the librarian for <T> now"',
        '"record a skip for this release"',
        "In a build clone, first bring in the commit that holds the previous release's "
        "`lore/librarian/` report.",
    ],
)
def test_t4_the_leads_release_text(needle: str) -> None:
    """T4: the step, the two exit-3 options, the build-clone line and the lore lane."""
    assert needle in section(LEAD, "## Release a version")


@pytest.mark.parametrize(
    "needle",
    [
        "`lore/librarian/` exists",
        "approve, wait or obsolete",
        "keep, supersede, replace or retire",
        "Approve with this draft",
        "a reject keeps two taps and your own warrant",
        "`lore/librarian/<tag>.json`",
        "issue list",
        "in your lore session",
        "Place mode",
        "`check --release`",
        "budget",
        "writes no lore",
        "runs no lore verb",
        "talks to no one",
        "decides nothing",
        "once per tag",
    ],
)
def test_t4_the_guide_section(needle: str) -> None:
    """T4: docs/Lore.md explains the librarian."""
    assert needle in section(LORE_MD, "## The lore librarian")
