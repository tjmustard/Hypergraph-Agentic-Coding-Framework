"""The release gate's role text and a simulated stale release (v069-readme-kit OPR.99.0.18.2).

The text tests read the kit's guidance files; only runs of whitespace are collapsed, because the
files wrap their lines. The stale-release project is synthetic and lives under tmp_path.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import REPO_ROOT
from test_check import ENTRIES, VERSIONS, changelog, project, readme, report, roadmap

GUIDANCE = REPO_ROOT / "openrig" / "hacf" / "agents" / "hacf" / "guidance"
CHECK = "python3 .agents/scripts/hyper_readme.py check --release vX.Y.Z"


def section(name: str, heading: str) -> str:
    """Return one `## ` section of a guidance file, heading excluded, whitespace collapsed."""
    lines = (GUIDANCE / name).read_text(encoding="utf-8").splitlines()
    assert lines.count(heading) == 1, f"{name}: expected one {heading!r}"
    body = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return " ".join(" ".join(body).split())


def refresh() -> str:
    """Return scribe.md's release refresh section."""
    return section("scribe.md", "## Release refresh")


def release_step() -> str:
    """Return lead.md's release step section."""
    return section("lead.md", "## Release a version")


@pytest.mark.parametrize(
    "phrase",
    [
        "`release vX.Y.Z` (and only then)",
        "`CHANGELOG.md`'s `[X.Y.Z]` section",
        "you never invent the version",
        "roadmap file",
        "`missions/<release mission>/slices/<release slice>/readme-refresh.md`",
        "It is a working note, not proof",
        "for a project without missions",
        "CHANGELOG items not in the README",
        "Roadmap changes not in the README",
        "Citations to check (doc seat judgment)",
        "Planned citations not carried to Built",
        "Citations move with the item",
        "pitch bullet",
        "Features subsection",
        "Built line",
        "from Planned to Built",
        CHECK,
        "report its exit code",
        "Outside a release row, the `[Unreleased]`-only rule stands.",
        "Never bump a version, push or tag",
    ],
)
def test_scribe_release_refresh(phrase: str) -> None:
    """The doc seat's release mode says what it reads, writes, runs and never does."""
    assert phrase in refresh()


@pytest.mark.parametrize(
    "phrase",
    [
        "On the person's word for release vX.Y.Z",
        "release refresh",
        CHECK,
        "the person's push word",
        "**refused**",
        "do not tag",
        "decision row",
        "naming the reason",
        '"adopt the README standard now"',
        '"defer adoption to the next release"',
        "run record",
        "proceed only on",
        "fix the call",
    ],
)
def test_lead_release_step(phrase: str) -> None:
    """The lead's release step names the check and what each exit code means."""
    assert phrase in release_step()


@pytest.mark.parametrize(
    ("code", "words"),
    [
        (0, ["proceed", "tag and push"]),
        (1, ["refused", "hand the gap back to the scribe", "do not tag"]),
        (3, ["decision row to the person", "Do not proceed", "recorded answer"]),
        (2, ["fix the call"]),
    ],
)
def test_lead_exit_codes(code: int, words: list[str]) -> None:
    """Each exit code's own bullet carries its action: 1 refuses, 3 waits for the person."""
    lines = (GUIDANCE / "lead.md").read_text(encoding="utf-8")
    body = lines.split("## Release a version\n", 1)[1].split("\n## ", 1)[0]
    items = [" ".join(item.split()) for item in re.split(r"\n(?=- |\S)", body)]
    (item,) = [item for item in items if item.startswith(f"- **Exit {code}")]
    for word in words:
        assert word in item, f"exit {code}: {word!r} not in {item!r}"


@pytest.mark.parametrize("name", ["lead.md", "architect.md"])
def test_roadmap_upkeep_sentence(name: str) -> None:
    """Whoever changes the plan updates the roadmap file's Planned section in the same step."""
    text = " ".join((GUIDANCE / name).read_text(encoding="utf-8").split())
    sentence = (
        "Whoever changes the plan (a replan, a new mission, an intent row from the person) "
        "updates the roadmap file's Planned section"
    )
    assert text.count(sentence) == 1
    assert "in the same step" in text.split(sentence, 1)[1][:200]


def test_a_simulated_stale_release_is_refused_then_passes(tmp_path: Path) -> None:
    """A dated [N] with no README entry exits 1; the pitch, Features and Built lines make it 0."""
    version, entry = "0.4.0", "v0.4.0"
    stale = project(
        tmp_path / "p",
        {
            "CHANGELOG.md": changelog([*VERSIONS, version]),
            "docs/ROADMAP.md": roadmap(planned=f"- {entry}: next"),
        },
    )
    data = report(tmp_path, stale, "--release", entry)
    assert (data["exit"], data["status"]) == (1, "fail"), data
    assert any(entry in problem["text"] for problem in data["problems"]), data

    refreshed = [*ENTRIES, entry]
    project(
        stale,
        {
            "README.md": readme(refreshed, refreshed, refreshed),
            "CHANGELOG.md": None,  # keep the dated section written above
            "docs/ROADMAP.md": roadmap(refreshed),
        },
    )
    data = report(tmp_path, stale, "--release", entry)
    assert (data["exit"], data["status"]) == (0, "pass"), data
