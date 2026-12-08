"""Deterministic tests for the References check (v069-readme-kit OPR.99.0.18.4).

Every DOI here is synthetic (the 10.5555 test prefix) and nothing is ever fetched.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_check import NOT_ADOPTED, changelog, project, readme, report, roadmap, run

DOI = "10.5555/widget.2026.001"
OTHER = "10.5555/widget.2026.002"


def cited(body: str = "", listed: str | None = None) -> str:
    """Return a passing README with `body` before the License and, if given, a References list."""
    extra = f"## Method\n\n{body}\n\n" if body else ""
    if listed is not None:
        extra += f"## 📚 References\n\n{listed}\n\n"
    return readme().replace("## License", extra + "## License")


def line_of(text: str, needle: str) -> int:
    """Return the number of the first line of `text` that holds `needle`."""
    return next(n for n, line in enumerate(text.splitlines(), 1) if needle in line)


def texts(data: dict) -> list[str]:
    """Return the problem texts in order."""
    return [problem["text"] for problem in data["problems"]]


def passes(tmp_path: Path, files: dict[str, str | None], *args: str) -> None:
    """Assert a clean pass."""
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root, *args)
    assert (data["exit"], data["status"], data["problems"]) == (0, "pass", []), data


def fails_with(tmp_path: Path, files: dict[str, str | None], *expected: str) -> dict:
    """Assert exit 1 whose problems are exactly `expected`, in this order."""
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root)
    assert (data["exit"], data["status"]) == (1, "fail"), data
    assert texts(data) == list(expected), data
    return data


# --- the MR 5 cases ---------------------------------------------------------------------------


def test_no_citations_passes(tmp_path: Path) -> None:
    """With nothing cited, no References section is needed."""
    passes(tmp_path, {"docs/x.md": "# Notes\n\nVersion 10.4 of the tool, see [a link](y.md).\n"})


def test_doi_in_docs_not_in_references_fails(tmp_path: Path) -> None:
    """A DOI cited in docs/ must be listed in the README's References."""
    files = {
        "README.md": cited(listed=f"- Other work. {OTHER}"),
        "docs/x.md": f"# Notes\n\nThe method of {DOI} is used.\n",
    }
    data = fails_with(tmp_path, files, f"references: {DOI} cited in docs/x.md:3 is not listed")
    assert (data["problems"][0]["file"], data["problems"][0]["line"]) == ("docs/x.md", 3)
    text = run(tmp_path, tmp_path / "p")
    assert text.returncode == 1
    assert f"references: {DOI} cited in docs/x.md:3 is not listed" in text.stdout


def test_doi_inside_a_doi_org_url_counts(tmp_path: Path) -> None:
    """A DOI written as a doi.org URL is a citation."""
    files = {
        "README.md": cited(listed="- Nothing relevant."),
        "docs/deep/x.md": f"See [the paper](https://doi.org/{DOI}).\n",
    }
    fails_with(tmp_path, files, f"references: {DOI} cited in docs/deep/x.md:1 is not listed")


@pytest.mark.parametrize("form", [f"doi: {DOI}", f"https://doi.org/{DOI}"])
def test_listed_doi_passes_in_either_form(tmp_path: Path, form: str) -> None:
    """Listing a DOI bare or as a URL satisfies a citation."""
    files = {
        "README.md": cited(f"We follow {DOI}.", listed=f"- A paper. {form}"),
        "docs/x.md": f"<https://doi.org/{DOI}>\n",
    }
    passes(tmp_path, files)


def test_case_and_trailing_period_are_normalized(tmp_path: Path) -> None:
    """DOIs compare lower-cased, without a trailing period."""
    files = {
        "README.md": cited(listed=f"- A paper. https://doi.org/{DOI}."),
        "docs/x.md": f"As shown in {DOI.upper()}.\nAnd again {DOI}, here.\n",
    }
    passes(tmp_path, files)


WRAPPED = [
    '<a href="https://doi.org/{0}">{0}</a>',
    "<i>{0}</i>",
    "`{0}`",
    "**{0}**",
    "_{0}_",
    "__{0}__",
    "{0}:",
    "| {0}| a |",
    "{0}...",
    "**{0}**:.",
]


@pytest.mark.parametrize("form", WRAPPED)
def test_a_wrapped_citation_matches_a_plain_listing(tmp_path: Path, form: str) -> None:
    """Markup and punctuation around a cited DOI are not part of it."""
    files = {"README.md": cited(listed=f"- {DOI}"), "docs/x.md": form.format(DOI) + "\n"}
    passes(tmp_path, files)


@pytest.mark.parametrize("form", WRAPPED)
def test_a_wrapped_listing_matches_a_plain_citation(tmp_path: Path, form: str) -> None:
    """The same holds on the listed side."""
    files = {"README.md": cited(listed=form.format(DOI)), "docs/x.md": f"{DOI}\n"}
    passes(tmp_path, files)


@pytest.mark.parametrize("form", WRAPPED)
def test_a_wrapped_citation_must_still_be_listed(tmp_path: Path, form: str) -> None:
    """Parsing the wrapping excuses nothing."""
    files = {"README.md": cited(listed=f"- {OTHER}"), "docs/x.md": form.format(DOI) + "\n"}
    fails_with(tmp_path, files, f"references: {DOI} cited in docs/x.md:1 is not listed")


P131 = [
    "[![DOI](https://zenodo.org/badge/DOI/{0}.svg)](https://doi.org/{0})",
    "https://zenodo.org/badge/DOI/{0}.svg",
    "{0}?utm_source=x",
    "https://doi.org/{0}?ref=1",
    "&lt;{0}&gt;",
    "{0}&gt;",
    "{0}&lt;",
]


@pytest.mark.parametrize("form", P131)
def test_p131_forms_match_their_plain_twin_on_the_cited_side(tmp_path: Path, form: str) -> None:
    """P131: the badge form, `?` and an entity end a cited DOI where the plain twin does."""
    passes(tmp_path, {"README.md": cited(listed=f"- {DOI}"), "docs/x.md": form.format(DOI) + "\n"})


@pytest.mark.parametrize("form", P131)
def test_p131_forms_match_their_plain_twin_on_the_listed_side(tmp_path: Path, form: str) -> None:
    """P131: the same forms in the References list."""
    passes(tmp_path, {"README.md": cited(listed=form.format(DOI)), "docs/x.md": f"{DOI}\n"})


@pytest.mark.parametrize("form", P131)
def test_p131_forms_must_still_be_listed(tmp_path: Path, form: str) -> None:
    """P131 loosens no rule: an unlisted DOI in any of these forms still fails."""
    files = {"README.md": cited(listed=f"- {OTHER}"), "docs/x.md": form.format(DOI) + "\n"}
    fails_with(tmp_path, files, f"references: {DOI} cited in docs/x.md:1 is not listed")


def test_a_doi_is_cut_at_a_closing_parenthesis(tmp_path: Path) -> None:
    """The stated caveat: parentheses are not balanced, on either side."""
    stem = "10.5555/s0022(05"
    files = {"README.md": cited(listed=f"- {stem})1"), "docs/x.md": f"{stem})2\n"}
    passes(tmp_path, files)


def test_the_configured_roadmap_file_is_not_scanned(tmp_path: Path) -> None:
    """readme.roadmap_path is excluded; a docs/ROADMAP.md that is not the roadmap is scanned."""
    files = {
        ".agents/local/hacf.yml": "readme:\n  roadmap_path: ./docs/plan/PLAN.md\n",
        "docs/ROADMAP.md": None,
        "docs/plan/PLAN.md": roadmap() + f"  Based on {DOI} [1].\n",
    }
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root)
    assert (data["exit"], data["problems"]) == (0, []), data
    (root / "docs/ROADMAP.md").write_text(f"An old plan, {DOI}.\n", encoding="utf-8")
    assert texts(report(tmp_path, root)) == [
        "references: section missing; cited in docs/ROADMAP.md:1"
    ]


def test_numbered_reference_in_a_code_fence_or_span_does_not_count(tmp_path: Path) -> None:
    """`[1]` in code is an index, not a citation."""
    code = (
        "Use `values[1]` or ``a `[2]` b``.\n\n"
        "```python\nprint(values[1])\n```\n\n"
        "~~~\n[3]\n~~~\n\n"
        "1. Step:\n\n      ```\n      items[4]\n      ```\n\n"
        "> ```\n> items[5]\n> ```"
    )
    passes(tmp_path, {"README.md": cited(code), "docs/x.md": code + "\n"})


@pytest.mark.parametrize("rel", ["README.md", "docs/x.md"])
def test_numbered_reference_without_a_references_section_fails(tmp_path: Path, rel: str) -> None:
    """A numbered reference needs a References section."""
    sentence = "This follows earlier work [1]."
    text = cited(sentence) if rel == "README.md" else f"{sentence}\n"
    at = line_of(text, sentence)
    data = fails_with(tmp_path, {rel: text}, f"references: section missing; cited in {rel}:{at}")
    assert (data["problems"][0]["file"], data["problems"][0]["line"]) == (rel, at)


@pytest.mark.parametrize(
    "text",
    [
        "> ```\n> code\n\nAfter the quote [1].",
        "- item\n\n      ```\n      code\nAfter the list [1].",
        "``unmatched [1] `span",
        "```not a fence``` but prose [1]",
        "<!-- a comment [1] -->",
    ],
)
def test_numbered_reference_outside_code_counts(tmp_path: Path, text: str) -> None:
    """Only real fences and code spans excuse a number."""
    root = project(tmp_path / "p", {"docs/x.md": text + "\n"})
    assert "section missing" in texts(report(tmp_path, root))[0]


@pytest.mark.parametrize(
    "body",
    [
        "Value $x[0]$ here.",
        "$$\nA[1] + B[2]\n$$",
        "Inline $$a[3]$$ display.",
        "Code `$x[6]$` and\n\n```\n$x[7]$\n```",
        "Opens $$\nnever closed\n\n[8] later",
        "Display $$a\n```\n$$\n```\nb[9] $$ done.",
    ],
)
def test_numbered_reference_inside_math_does_not_count(tmp_path: Path, body: str) -> None:
    """`[n]` inside `$...$` or `$$...$$` math is an index, not a citation (D2a)."""
    passes(tmp_path, {"README.md": cited(body)})


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("See [4].", "[4]"),
        ("costs $5 [3] and $10", "[3]"),
        ("\\$x[5]\\$", "[5]"),
        ("Price $ x[10]$ and [11].", "[10]"),
        ("Cost $a[12]$5 here", "[12]"),
    ],
)
def test_numbered_reference_outside_math_counts(tmp_path: Path, text: str, number: str) -> None:
    """Currency, escaped dollars and non-math `$` leave a `[n]` a citation (F27)."""
    root = project(tmp_path / "p", {"docs/x.md": text + "\n"})
    data = report(tmp_path, root)
    assert texts(data) == ["references: section missing; cited in docs/x.md:1"], (number, data)


def test_numbered_reference_with_a_references_section_passes(tmp_path: Path) -> None:
    """With the section present a numbered reference needs nothing more."""
    passes(tmp_path, {"README.md": cited("Earlier work [1].", listed="[1] A paper.")})


# --- the rest of MR 1-4 -----------------------------------------------------------------------


def test_doi_without_a_references_section_names_the_first_citation(tmp_path: Path) -> None:
    """One missing-section problem, at the first citation: the README before docs/."""
    text = cited(f"See {DOI}.")
    files = {"README.md": text, "docs/a.md": f"{OTHER} and [1]\n"}
    at = line_of(text, DOI)
    fails_with(tmp_path, files, f"references: section missing; cited in README.md:{at}")


def test_each_missing_doi_is_reported_once(tmp_path: Path) -> None:
    """Every unlisted DOI is named at its first citation, files in path order."""
    files = {
        "README.md": cited(listed="- Nothing."),
        "docs/b.md": f"{DOI}\n{OTHER}\n",
        "docs/a.md": f"intro\n{OTHER}; {OTHER}\n",
    }
    fails_with(
        tmp_path,
        files,
        f"references: {OTHER} cited in docs/a.md:2 is not listed",
        f"references: {DOI} cited in docs/b.md:1 is not listed",
    )


def test_a_longer_listed_doi_does_not_cover_a_shorter_one(tmp_path: Path) -> None:
    """DOIs match whole, not as a substring of the section's text."""
    files = {"README.md": cited(listed=f"- {DOI}9"), "docs/x.md": f"{DOI}\n"}
    fails_with(tmp_path, files, f"references: {DOI} cited in docs/x.md:1 is not listed")


@pytest.mark.parametrize("hidden", ["```\n{}\n```", "<!-- {} -->"])
def test_a_doi_in_code_or_a_comment_is_still_cited(tmp_path: Path, hidden: str) -> None:
    """Only numbered references are excused inside code."""
    files = {"README.md": cited(listed="- Nothing."), "docs/x.md": hidden.format(DOI) + "\n"}
    root = project(tmp_path / "p", files)
    assert report(tmp_path, root)["exit"] == 1


@pytest.mark.parametrize("hidden", ["```\n{}\n```", "<!-- {} -->"])
def test_a_doi_hidden_in_the_references_section_is_not_listed(tmp_path: Path, hidden: str) -> None:
    """A fenced or commented-out entry is not in the section's text."""
    files = {"README.md": cited(listed=hidden.format(DOI))}
    root = project(tmp_path / "p", files)
    data = report(tmp_path, root)
    assert data["exit"] == 1
    assert f"{DOI} cited in README.md" in texts(data)[0]


def test_a_references_heading_inside_a_fence_is_no_section(tmp_path: Path) -> None:
    """The heading must be a real one."""
    files = {"README.md": cited("```\n## References\n```\n\nWork [1].")}
    root = project(tmp_path / "p", files)
    assert "section missing" in texts(report(tmp_path, root))[0]


def test_a_doi_outside_the_references_section_is_not_listed(tmp_path: Path) -> None:
    """The section ends at the next level-2 heading; its subsections belong to it."""
    inside = cited(f"We use {DOI}.", listed=f"### Papers\n\n- {DOI}")
    passes(tmp_path / "in", {"README.md": inside})
    outside = cited(f"We use {DOI}.", listed="- Nothing.")
    root = project(tmp_path / "out", {"README.md": outside})
    assert report(tmp_path, root)["exit"] == 1


def test_only_readme_and_docs_are_scanned_and_the_roadmap_is_excluded(tmp_path: Path) -> None:
    """docs/ROADMAP.md, other folders and non-Markdown files are not scanned."""
    root = project(
        tmp_path / "p",
        {"notes/x.md": f"{DOI} [1]\n", "OTHER.md": f"{DOI}\n", "docs/data.txt": f"{DOI}\n"},
    )
    path = root / "docs/ROADMAP.md"
    path.write_text(path.read_text(encoding="utf-8") + f"  Based on {DOI} [1].\n", "utf-8")
    assert report(tmp_path, root)["exit"] == 0


def test_release_mode_checks_references(tmp_path: Path) -> None:
    """--release applies the same References rules."""
    root = project(tmp_path / "p", {"docs/x.md": "Work [1].\n"})
    data = report(tmp_path, root, "--release", "v0.3.0")
    assert data["exit"] == 1
    assert texts(data) == ["references: section missing; cited in docs/x.md:1"]
    clean = project(tmp_path / "q")
    assert report(tmp_path, clean, "--release", "v0.3.0")["exit"] == 0


def test_not_adopted_readme_only_warns(tmp_path: Path) -> None:
    """Without the pitch marker citations are not judged."""
    root = project(tmp_path / "p", {"README.md": "# W [1]\n", "docs/x.md": f"{DOI}\n"})
    result = run(tmp_path, root)
    assert result.returncode == 0
    assert NOT_ADOPTED in result.stdout
    assert "references:" not in result.stdout
    assert run(tmp_path, root, "--release", "v0.3.0").returncode == 3


def test_unknown_stays_unknown(tmp_path: Path) -> None:
    """With no released version the answer is still 3, whatever is cited."""
    files = {"CHANGELOG.md": changelog([]), "docs/x.md": f"{DOI}\n"}
    assert run(tmp_path, project(tmp_path / "p", files)).returncode == 3


def test_references_problems_follow_the_list_problems(tmp_path: Path) -> None:
    """The first problem of an already failing project is unchanged."""
    files = {"docs/ROADMAP.md": None, "docs/x.md": "Work [1].\n"}
    data = report(tmp_path, project(tmp_path / "p", files))
    assert texts(data)[0] == "the roadmap file is missing"
    assert texts(data)[-1] == "references: section missing; cited in docs/x.md:1"


def test_undecodable_doc_is_unknown(tmp_path: Path) -> None:
    """A doc that cannot be read is unknown, naming the whole path."""
    root = project(tmp_path / "p")
    (root / "docs/my notes.md").write_bytes(b"\xff\xfe\xfa")
    data = report(tmp_path, root)
    assert (data["exit"], data["status"]) == (3, "unknown")
    assert data["problems"][0]["file"] == "docs/my notes.md"


def test_a_directory_named_like_a_doc_is_skipped(tmp_path: Path) -> None:
    """Only files are scanned."""
    root = project(tmp_path / "p")
    (root / "docs/folder.md").mkdir()
    assert report(tmp_path, root)["exit"] == 0
