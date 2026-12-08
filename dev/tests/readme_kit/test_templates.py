"""The shipped README, ROADMAP and CHANGELOG templates, and hyper-init (OPR.99.0.18.3).

The templates are read from the kit and filled into a synthetic project under tmp_path; the
checker runs on that copy. Nothing here writes into the repository.
"""

from __future__ import annotations

import re
from pathlib import Path

from conftest import REPO_ROOT
from test_check import project, report

TEMPLATES = REPO_ROOT / ".agents" / "schemas" / "project-templates"
SKILL = REPO_ROOT / ".agents" / "skills" / "hyper-init" / "SKILL.md"
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
CITATION_RE = re.compile(r"\{\{CITATION[^}]*\}\}")
# The fixed map a filled project uses. Every value is invented.
VALUES = {
    "{{PROJECT_NAME}}": "Widget",
    "{{PROJECT_DESCRIPTION}}": "A tool that turns a file into a report.",
    "{{REPO_SLUG}}": "example-owner/widget",
    "{{ONE_LINE_WHAT_IT_IS}}": "a small report tool",
    "{{HOW_IT_WORKS}}": "It reads one file and writes one report.",
    "{{THE_PATH_OR_SCOPE}}": "the path from a file to a report",
    "{{SHORT_CLAUSE}}": "a first report from one input file",
    "{{SHORT_TITLE}}": "First report",
    "{{FEATURE_NAME}}": "Report",
    "{{FEATURE_DESCRIPTION}}": "writes one report",
    "{{FIRST_RELEASE_TITLE}}": "the first report",
}


def template(name: str) -> str:
    """Return a shipped template's text."""
    return (TEMPLATES / name).read_text(encoding="utf-8")


def fill(text: str) -> str:
    """Fill every placeholder from the fixed map."""
    for placeholder, value in VALUES.items():
        text = text.replace(placeholder, value)
    assert PLACEHOLDER_RE.findall(text) == [], "the fixed map does not cover every placeholder"
    return text


def released_roadmap(text: str) -> str:
    """Move the ROADMAP template's v0.1.0 line from Planned to Built, as a release does."""
    line = next(item for item in text.splitlines() if item.startswith("- v0.1.0: "))
    assert text.count(line) == 1
    return text.replace(line + "\n", "").replace("## Built\n", f"## Built\n\n{line}\n")


def released_changelog(text: str) -> str:
    """Date the CHANGELOG template's 0.1.0 heading."""
    assert text.count("## [0.1.0] - YYYY-MM-DD") == 1
    return text.replace("## [0.1.0] - YYYY-MM-DD", "## [0.1.0] - 2026-01-01")


def test_filled_templates_pass_check_once_released(tmp_path: Path) -> None:
    """A project released at v0.1.0 passes check, plain and --release."""
    root = project(
        tmp_path / "p",
        {
            "README.md": fill(template("README.md")),
            "docs/ROADMAP.md": released_roadmap(fill(template("ROADMAP.md"))),
            "CHANGELOG.md": released_changelog(fill(template("CHANGELOG.md"))),
        },
    )
    no_tag = "DOI move to Built not checked: no v* tag"
    for args, warnings in (((), []), (("--release", "v0.1.0"), [no_tag])):
        result = report(tmp_path, root, *args)
        assert (result["exit"], result["status"]) == (0, "pass"), result["problems"]
        assert result["warnings"] == warnings and result["problems"] == []
        assert result["released"] == ["v0.1.0"]
        assert result["lists"] == dict.fromkeys(
            ("pitch", "features", "built", "roadmap"), ["v0.1.0"]
        )


def test_a_new_project_is_unknown_until_its_first_release(tmp_path: Path) -> None:
    """As hyper-init writes them: no dated section yet, so exit 3 and never a failure."""
    root = project(
        tmp_path / "p",
        {
            "README.md": fill(template("README.md")),
            "docs/ROADMAP.md": fill(template("ROADMAP.md")),
            "CHANGELOG.md": fill(template("CHANGELOG.md")),
        },
    )
    result = report(tmp_path, root)
    assert (result["exit"], result["status"]) == (3, "unknown")
    assert [p["text"] for p in result["problems"]] == ["CHANGELOG.md has no released version"]


def test_roadmap_template_plans_the_first_release() -> None:
    """The ROADMAP template has nothing built and v0.1.0 planned."""
    lines = [line for line in template("ROADMAP.md").splitlines() if line]
    assert lines == ["# Roadmap", "## Built", "## Planned", "- v0.1.0: {{FIRST_RELEASE_TITLE}}"]


def test_readme_template_section_order() -> None:
    """The README template follows the standard's section order."""
    text = template("README.md")
    pattern = r'<p align="center">\s*<!-- <img src="assets/brand/banner-[^\n]*\s*</p>'
    banner = re.search(pattern, text)
    assert banner, "no banner <p>"
    # The pitch block comes directly after the banner.
    assert text[banner.end() :].lstrip().startswith("<!-- hacf:pitch -->")
    order = [
        "<!-- hacf:pitch -->",
        "<!-- /hacf:pitch -->",
        "https://img.shields.io/",
        "\n## 🤔 What is {{PROJECT_NAME}}?\n",
        "\n## ✨ Features\n",
        "\n### {{SHORT_TITLE}} (v0.1.0)\n",
        "\n## ⚡ Get Started\n",
        "\n## 🗺️ Roadmap\n",
        "\n### Built\n",
        "\n### Planned\n",
        "\n## 📚 References\n",
        "\n## 📄 License\n",
    ]
    positions = [text.index(item) for item in order]
    assert positions == sorted(positions), list(zip(order, positions))
    assert banner.start() < positions[0]
    headings = re.findall(r"^## .*$", text, re.MULTILINE)
    assert headings[-3:] == ["## 🗺️ Roadmap", "## 📚 References", "## 📄 License"]
    assert headings[1:3] == ["## 🤔 What is {{PROJECT_NAME}}?", "## ✨ Features"]


def test_readme_template_pitch_references_and_comment_block() -> None:
    """One example pitch bullet, the References rule and the comment block."""
    text = template("README.md")
    pitch = text.split("<!-- hacf:pitch -->")[1].split("<!-- /hacf:pitch -->")[0]
    assert "{{PROJECT_NAME}}" in pitch
    bullets = [line for line in pitch.splitlines() if line.startswith("- ")]
    assert bullets == ["- {{SHORT_CLAUSE}} (v0.1.0)."]
    references = text.split("\n## 📚 References\n")[1].split("\n## ")[0]
    for phrase in ("full citation", "DOI", "what it is used for"):
        assert phrase in " ".join(references.split()), phrase
    assert text.startswith("<!--")
    comment = text[: text.index("-->")]
    assert "Fixed by the standard" in comment and "Set per project" in comment


def test_readme_template_keeps_citations_with_a_built_item() -> None:
    """The comment states that citations move with the item; the Built example shows one."""
    text = template("README.md")
    assert "citations move with the item" in text[: text.index("-->")]
    built = text.split("\n### Built\n")[1].split("\n### Planned\n")[0]
    assert "  - {{CITATION" in built


def test_readme_template_badges_use_the_slug_and_add_none() -> None:
    """The three existing badges, rewritten with the slug."""
    text = template("README.md")
    badges = re.findall(r'<img src="(https://img\.shields\.io/[^"]+)"', text)
    assert badges == [
        "https://img.shields.io/badge/release-v0.1.0-blue",
        "https://img.shields.io/github/stars/{{REPO_SLUG}}?style=social",
        "https://img.shields.io/github/license/{{REPO_SLUG}}",
    ]
    assert "{{GITHUB_USERNAME}}" not in text and "{{REPO_NAME}}" not in text


def skill_step(heading: str) -> str:
    """Return one `## Step ...` section of hyper-init, by the start of its heading."""
    sections = SKILL.read_text(encoding="utf-8").split("\n## ")
    found = [item for item in sections if item.startswith(heading)]
    assert len(found) == 1, heading
    return found[0]


def test_hyper_init_writes_the_kit() -> None:
    """hyper-init lists ROADMAP.md, scaffolds the folders and names the walkthrough last."""
    text = SKILL.read_text(encoding="utf-8")
    assert "- `ROADMAP.md`" in skill_step("Step 2 — Read Templates")
    scaffold = skill_step("Step 3b")
    for name in ("docs/ROADMAP.md", "assets/brand/", "prompts/", "prompts/README.md"):
        assert name in scaffold, name
    last = text.split("\n## ")[-1]
    assert last.startswith("Step 4") and "/hyper-readme-kit" in last


def test_hyper_init_names_every_template_placeholder_and_keeps_the_date() -> None:
    """Every placeholder is asked for, and the CHANGELOG date is left for the release."""
    interview = skill_step("Step 1")
    for name in ("README.md", "ROADMAP.md"):
        for placeholder in sorted(set(PLACEHOLDER_RE.findall(template(name)))):
            assert f"`{placeholder}`" in interview, f"{name}: {placeholder}"
        for placeholder in sorted(set(CITATION_RE.findall(template(name)))):
            assert f"`{placeholder}`" in interview, f"{name}: {placeholder}"
    assert "remove that line" in interview
    assert "citation line" in skill_step("Step 3 —")
    assert "YYYY-MM-DD" in skill_step("Step 3 —")


def test_a_project_with_no_citation_keeps_no_placeholder(tmp_path: Path) -> None:
    """With "no citation" chosen, the citation line is removed and no placeholder is left."""
    text = fill(template("README.md"))
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if not CITATION_RE.search(line)]
    assert len(lines) - len(kept) == 1
    filled = "".join(kept)
    assert "{{" not in filled
    root = project(
        tmp_path / "p",
        {
            "README.md": filled,
            "docs/ROADMAP.md": released_roadmap(fill(template("ROADMAP.md"))),
            "CHANGELOG.md": released_changelog(fill(template("CHANGELOG.md"))),
        },
    )
    problems = report(tmp_path, root)["problems"]
    assert [p for p in problems if "{{" in p["text"] or "placeholder" in p["text"]] == []


def test_the_day_one_mismatch_and_the_release_edits_are_stated() -> None:
    """P126: one comment line in the README template, one line in hyper-init's last step."""
    text = template("README.md")
    comment = text[: text.index("-->")].splitlines()
    assert (
        "Until the v0.1.0 release, Features and Built name v0.1.0 while docs/ROADMAP.md lists it "
        "as Planned."
    ) in comment
    assert (
        "At the v0.1.0 release, the lead or the person dates the CHANGELOG's [0.1.0] section; "
        "the doc seat's release refresh then moves v0.1.0 from Planned to Built."
    ) in skill_step("Step 4")
