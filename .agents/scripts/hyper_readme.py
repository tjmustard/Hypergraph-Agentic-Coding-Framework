#!/usr/bin/env python3
r"""hyper_readme.py: check a project's README standard against its CHANGELOG and roadmap file.

CLI:
    check [--release vX.Y.Z] [--json] [--root <dir>]

It reads <root>/README.md, <root>/CHANGELOG.md, the roadmap file (`readme.roadmap_path` in
`.agents/local/hacf.yml`, else `docs/ROADMAP.md`) and <root>/docs/**/*.md, writes nothing and
never uses the network. It works for a project in any language: stdlib plus PyYAML.

Exit codes: 0 pass (or the README has not adopted the standard), 1 fail, 2 usage or a bad config,
3 unknown (nothing to compare with). Under --release, 3 is never a pass.

The formats:
- An entry is a version `vX.Y.Z`, or a range `vA.B.C–vX.Y.Z` (en dash or `--`) that covers every
  released version between its ends. Released versions are the CHANGELOG's
  `## [X.Y.Z] - <YYYY-MM-DD>` headings; `[Unreleased]` never counts.
- The roadmap file: `# Roadmap`, then `## Built` lines `- <entry>: <title>` (optionally ending
  ` (no user-facing change)`; indented free text is allowed), then `## Planned` lines
  `- vX.Y.Z: <title>`. Indented lines under a Built entry carry the citations that entry had under
  Planned (citations move with the item; the README template and the doc seat's release refresh
  state the rule). `check --release X` reports each DOI that X's Planned item carried in the roadmap
  file at the highest `v*` tag and that no indented line under X's Built entry names.
- The README: a pitch block between `<!-- hacf:pitch -->` and `<!-- /hacf:pitch -->` with bullets
  `- <clause> (<entry>);`, the last ending `.`; a `## … Features` heading without a version, with
  `### <title> (<entry>)` subsections; a `## … Roadmap` heading with `### Built` and
  `### Planned`. Text in code fences and HTML comments is not read.

The four entry lists must be the same sequence, oldest first, and the Built entries must cover the
released versions with no gap or overlap. A Built entry marked as having no user-facing change in
both Built lists may be left out of the pitch and Features lists.

References: README.md and docs/**/*.md (not the roadmap file) are scanned for citations. A DOI
(`10.NNNN/…`, bare or inside a URL) counts wherever it stands, code and comments included; a
numbered reference `[n]` counts outside code fences, code spans and `$…$` and `$$…$$` math
(pandoc's rule: an opening `$` is followed by a non-space, a closing `$` is preceded by a
non-space and not followed by a digit; `\$` is literal) (a span is read within one line). If
anything is cited, the README needs a `## … References` heading, and every DOI cited
must appear in that section (outside code fences and comments). A DOI ends before whitespace or
any of `) ] > < , ; ? " '` and a backtick, or at an `&gt;` or `&lt;` entity; in a
`zenodo.org/badge/DOI/<doi>.svg` URL it ends before the trailing `.svg`. DOIs compare lower-cased,
without trailing `. : * _ |`.
Caveat: parentheses are not balanced, so a DOI holding them is cut at the first `)`, and two
DOIs that differ only after it compare equal. A 4-space-indented ``` line inside a top-level
fence closes it here (CommonMark says it does not), so a later `[n]` then counts: a stricter false
fail, and rare. The check never fetches a DOI and never judges
whether a citation is needed. A README that has not adopted the standard is not judged.

The version source (the highest `v*` git tag, else the manifest's version, else unknown) is
printed for information in plain mode and decides nothing. `--release X` takes X as given: X must
have a dated CHANGELOG section and be the last entry of every list. A marked X may be left out of
the pitch and Features lists, which must then end on the last unmarked Built entry.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _runtime import require_runtime  # noqa: E402

EXIT_PASS, EXIT_FAIL, EXIT_USAGE, EXIT_UNKNOWN = 0, 1, 2, 3
LOCAL_REL = ".agents/local/hacf.yml"
README_REL = "README.md"
CHANGELOG_REL = "CHANGELOG.md"
LIBRARIAN_DIR = "lore/librarian"
LIBRARIAN_STEM_RE = re.compile(r"v?\d+\.\d+\.\d+")
SOURCES_REL = "SOURCES.yml"
DATA_HEADING = "### Data licence"
DEFAULT_ROADMAP = "docs/ROADMAP.md"
NOT_ADOPTED = "README not adopted (no hacf:pitch marker)"
PITCH_OPEN, PITCH_CLOSE = "hacf:pitch", "/hacf:pitch"
NO_CHANGE = "(no user-facing change)"
LISTS = ("pitch", "features", "built", "roadmap")

_V = r"v(\d+\.\d+\.\d+)"
_ENTRY = rf"{_V}(?:(?:–|--){_V})?"
RELEASE_RE = re.compile(r"v\d+\.\d+\.\d+")
RELEASED_RE = re.compile(r"## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}(?:\s.*)?")
PITCH_RE = re.compile(rf"- (?P<clause>.*\S) \({_ENTRY}\)(?P<end>[;.])")
SUBSECTION_RE = re.compile(rf"### .*\S \({_ENTRY}\)")
BUILT_RE = re.compile(rf"- {_ENTRY}: \S.*")
PLANNED_RE = re.compile(rf"- {_V}: \S.*")
HEADING_RE = re.compile(r"(#{1,6})\s+(.*?)\s*")
FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
# An inline code span, or the opening of an HTML comment outside one.
COMMENT_OPEN_RE = re.compile(r"(`+).*?(?<!`)\1(?!`)|<!--")
DOI_RE = re.compile(r"""10\.\d{4,9}/[^\s)\]><`,;"'?]+""")
ENTITY_END_RE = re.compile(r"&[lg]t", re.I)  # `&gt;`, `&lt;` end a DOI (the `;` already does)
ZENODO_BADGE_RE = re.compile(r"zenodo\.org/badge/DOI/$", re.I)
NUMBERED_RE = re.compile(r"\[\d+\]")
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")
# A fence at any depth: indented in a list item, or inside a block quote.
NESTED_FENCE_RE = re.compile(r"([ \t>]*)(`{3,}|~{3,})(.*)")

Version = tuple


class ConfigError(Exception):
    """The project's configuration cannot be used."""


class Unreadable(Exception):
    """A file exists but cannot be read, so nothing can be said about it."""

    def __init__(self, rel: str, reason: object) -> None:
        """Name the file and why it cannot be read."""
        super().__init__(f"{rel} cannot be read: {reason}")
        self.rel = rel


@dataclass(frozen=True)
class Entry:
    """One list entry: a version, or a range from `low` to `high`, and where it stands."""

    low: Version
    high: Version
    line: int = field(compare=False)
    marked: bool = field(default=False, compare=False)

    @property
    def text(self) -> str:
        """Return the entry as written in reports (a range uses the en dash)."""
        if self.low == self.high:
            return _name(self.low)
        return f"{_name(self.low)}–{_name(self.high)}"


@dataclass
class Section:
    """One entry list: the file, the line of its heading, and its entries in order."""

    rel: str
    line: int = 1
    entries: list = field(default_factory=list)


@dataclass
class Report:
    """The outcome of one check."""

    status: str = "pass"
    exit: int = EXIT_PASS
    released: list = field(default_factory=list)
    lists: dict = field(default_factory=lambda: {name: [] for name in LISTS})
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    version_source: dict | None = None

    def add(self, rel: str, line: int, text: str) -> None:
        """Record one problem."""
        self.problems.append({"file": rel, "line": line, "text": text})

    def finish(self, status: str, code: int) -> Report:
        """Set the outcome and return the report."""
        self.status, self.exit = status, code
        return self


def _version(text: str) -> Version:
    return tuple(int(part) for part in text.split("."))


def _name(version: Version) -> str:
    return "v" + ".".join(str(part) for part in version)


def _entry(match: re.Match, first: int, line: int, marked: bool = False) -> Entry:
    """Build an Entry from the two version groups that start at group `first`."""
    low = _version(match.group(first))
    high = _version(match.group(first + 1)) if match.group(first + 1) else low
    return Entry(low, high, line, marked)


# --- reading ----------------------------------------------------------------------------------


def _read(path: Path, rel: str) -> str | None:
    """Return a file's text, None when it does not exist."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise Unreadable(rel, error) from error


def visible_lines(text: str) -> tuple[list[str], list[tuple[int, str]]]:
    """Blank out fenced code and HTML comments, keeping line numbers.

    Returns:
        The visible lines, and (line number, name) for each pitch marker comment.
    """
    lines: list[str] = []
    markers: list[tuple[int, str]] = []
    fence = ""
    comment: list[str] | None = None  # the open comment's text so far
    opened_at = 0
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            closing = FENCE_RE.fullmatch(line)
            if closing and closing.group(1).startswith(fence) and not closing.group(2).strip():
                fence = ""
            lines.append("")
            continue
        if comment is None:
            opening = FENCE_RE.fullmatch(line)
            # A backtick fence's info string holds no backtick; otherwise it is inline code.
            if opening and not (opening.group(1)[0] == "`" and "`" in opening.group(2)):
                fence = opening.group(1)
                lines.append("")
                continue
        kept, rest = [], line
        while rest:
            if comment is None:
                found = next(
                    (m for m in COMMENT_OPEN_RE.finditer(rest) if m.group(0) == "<!--"), None
                )
                if found is None:
                    kept.append(rest)
                    break
                kept.append(rest[: found.start()])
                rest, comment, opened_at = rest[found.end() :], [], number
            else:
                body, closed, rest = rest.partition("-->")
                comment.append(body)
                if closed:
                    name = " ".join(comment).strip()
                    if name in (PITCH_OPEN, PITCH_CLOSE):
                        markers.append((opened_at, name))
                    comment = None
        lines.append("".join(kept).rstrip())
    return lines, markers


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return (line number, level, title) for every ATX heading."""
    found = []
    for number, line in enumerate(lines, 1):
        match = HEADING_RE.fullmatch(line)
        if match:
            found.append((number, len(match.group(1)), match.group(2)))
    return found


def _body(lines: list[str], start: int, level: int) -> list[tuple[int, str]]:
    """Return the numbered lines after line `start` up to the next heading of `level` or above."""
    body = []
    for number in range(start + 1, len(lines) + 1):
        match = HEADING_RE.fullmatch(lines[number - 1])
        if match and len(match.group(1)) <= level:
            break
        body.append((number, lines[number - 1]))
    return body


def released_versions(text: str) -> dict[Version, int]:
    """Return {version: line} for each dated `## [X.Y.Z]` heading of a CHANGELOG."""
    released: dict[Version, int] = {}
    for number, line in enumerate(visible_lines(text)[0], 1):
        match = RELEASED_RE.fullmatch(line)
        if match:
            released.setdefault(_version(match.group(1)), number)
    return released


def _built(report: Report, section: Section, body: list[tuple[int, str]]) -> None:
    """Read Built lines into `section`; anything else that is not indented text is a problem."""
    for number, line in body:
        if not line.strip() or line[0].isspace() or line.startswith("#"):
            continue
        marked = line.endswith(" " + NO_CHANGE)
        match = BUILT_RE.fullmatch(line[: -len(NO_CHANGE) - 1] if marked else line)
        if match:
            section.entries.append(_entry(match, 1, number, marked))
        else:
            report.add(section.rel, number, "a Built line must be `- <entry>: <title>`")


def parse_roadmap(report: Report, rel: str, text: str) -> Section:
    """Check the roadmap file's shape and return its Built list."""
    lines = visible_lines(text)[0]
    headings = _headings(lines)
    section = Section(rel)
    after = 0
    for level, title in ((1, "Roadmap"), (2, "Built"), (2, "Planned")):
        label = f"{'#' * level} {title}"
        number = next((n for n, lv, t in headings if (lv, t) == (level, title) and n > after), None)
        if number is None:
            order = " (in the order # Roadmap, ## Built, ## Planned)"
            report.add(rel, after or 1, f"no `{label}` heading{order}")
            continue
        after = number
        if title == "Built":
            section.line = number
            _built(report, section, _body(lines, number, level))
        elif title == "Planned":
            for at, line in _body(lines, number, level):
                if line.startswith(("-", "*", "+")) and not PLANNED_RE.fullmatch(line):
                    report.add(rel, at, "a Planned line must be `- vX.Y.Z: <title>`")
    return section


def _parse_pitch(report: Report, lines: list[str], markers: list[tuple[int, str]]) -> Section:
    """Read the pitch block's bullets and check their punctuation and the intro."""
    opens = [number for number, name in markers if name == PITCH_OPEN]
    closes = [number for number, name in markers if name == PITCH_CLOSE]
    section = Section(README_REL, opens[0] if opens else closes[0])
    if len(opens) != 1 or len(closes) != 1 or closes[0] <= opens[0]:
        report.add(
            README_REL,
            section.line,
            "the pitch block needs one `<!-- hacf:pitch -->` followed by one "
            "`<!-- /hacf:pitch -->`",
        )
        return section
    bullets = []
    for number in range(opens[0], closes[0] + 1):
        line = lines[number - 1]
        if line.startswith("- "):
            bullets.append((number, line))
        elif re.search(r"\bv\d", line):
            report.add(README_REL, number, "the pitch intro must name no version")
    for index, (number, line) in enumerate(bullets):
        match = PITCH_RE.fullmatch(line)
        if not match:
            report.add(README_REL, number, "a pitch bullet must be `- <clause> (<entry>);`")
            continue
        section.entries.append(_entry(match, 2, number))
        last = index == len(bullets) - 1
        want = "." if last else ";"
        if match.group("end") != want:
            which = "the last pitch bullet" if last else "every pitch bullet but the last"
            report.add(README_REL, number, f"{which} must end with '{want}'")
    return section


def parse_readme(
    report: Report, lines: list[str], markers: list[tuple[int, str]]
) -> dict[str, Section]:
    """Return the README's pitch, features and built lists, recording every shape problem."""
    sections = {"pitch": _parse_pitch(report, lines, markers)}
    headings = _headings(lines)
    top = [(number, title) for number, level, title in headings if level == 2]

    features = Section(README_REL)
    plain = [n for n, t in top if re.search(r"\bFeatures$", t) and not re.search(r"\bv\d", t)]
    if len(plain) != 1:
        near = [n for n, t in top if re.search(r"\bFeatures\b", t)]
        at = plain[1] if len(plain) > 1 else (near[0] if near else 1)
        report.add(README_REL, at, "needs one `## … Features` heading that carries no version")
    if plain:
        features.line = plain[0]
        for number, line in _body(lines, plain[0], 2):
            if not line.startswith("### "):
                continue
            match = SUBSECTION_RE.fullmatch(line)
            if match:
                features.entries.append(_entry(match, 1, number))
            else:
                report.add(
                    README_REL, number, "a Features subsection must be `### <title> (<entry>)`"
                )
    sections["features"] = features

    built = Section(README_REL)
    roadmaps = [n for n, t in top if re.search(r"\bRoadmap$", t)]
    if len(roadmaps) != 1:
        at = roadmaps[1] if roadmaps else 1
        report.add(README_REL, at, "needs one `## … Roadmap` heading")
    if roadmaps:
        built.line = roadmaps[0]
        end = roadmaps[0] + len(_body(lines, roadmaps[0], 2))
        inside = {t: n for n, level, t in headings if level == 3 and roadmaps[0] < n <= end}
        for title in ("Built", "Planned"):
            if title not in inside:
                report.add(
                    README_REL, roadmaps[0], f"the Roadmap section needs a `### {title}` heading"
                )
        if "Built" in inside:
            built.line = inside["Built"]
            _built(report, built, _body(lines, inside["Built"], 3))
    sections["built"] = built
    return sections


# --- comparing --------------------------------------------------------------------------------


def _compare(
    report: Report,
    name: str,
    actual: Section,
    base_name: str,
    base: Section,
    optional: set,
) -> None:
    """Record the first place where `actual` is not `base`, less any `optional` entries."""
    index = 0
    for expected in base.entries:
        if index < len(actual.entries) and actual.entries[index] == expected:
            index += 1
        elif expected not in optional:
            if index < len(actual.entries):
                found = actual.entries[index]
                at, has = found.line, f"has {found.text}"
            else:
                at, has = actual.line, "ends"
            report.add(
                actual.rel,
                at,
                f"{name} {has} where {base_name} has {expected.text} ({base.rel}:{expected.line})",
            )
            return
    if index < len(actual.entries):
        extra = actual.entries[index]
        report.add(
            actual.rel,
            extra.line,
            f"{name} has {extra.text}, which {base_name} does not have at this place",
        )


def _coverage(report: Report, section: Section, released: dict[Version, int]) -> None:
    """Record entries that are out of order or overlapping, or do not cover `released` exactly."""
    covered: dict[Version, str] = {}
    previous: Entry | None = None
    for entry in section.entries:
        rel, line = section.rel, entry.line
        if entry.low > entry.high:
            report.add(rel, line, f"the range {entry.text} runs backwards")
            continue
        unknown = [v for v in (entry.low, entry.high) if v not in released]
        if unknown:
            report.add(
                rel,
                line,
                f"{entry.text}: {_name(unknown[0])} is not a released version in {CHANGELOG_REL}",
            )
        members = [v for v in released if entry.low <= v <= entry.high]
        twice = sorted(v for v in members if v in covered)
        if twice:
            report.add(
                rel, line, f"{entry.text} and {covered[twice[0]]} overlap at {_name(twice[0])}"
            )
        elif previous is not None and entry.low <= previous.high:
            report.add(
                rel,
                line,
                f"{entry.text} follows {previous.text}: entries must be oldest first",
            )
        covered.update(dict.fromkeys(members, entry.text))
        previous = entry
    for version in sorted(set(released) - set(covered)):
        report.add(
            section.rel,
            section.line,
            f"no Built entry covers {_name(version)} ({CHANGELOG_REL}:{released[version]})",
        )


def _release(
    report: Report,
    release: Version,
    sections: dict[str, Section],
    released: dict[Version, int],
) -> None:
    """Apply the --release rules for version `release`."""
    wanted = Entry(release, release, 0)
    name = wanted.text
    if release not in released:
        report.add(CHANGELOG_REL, 1, f"no dated `## [{name[1:]}]` section")
    matching = {
        key: [entry for entry in sections[key].entries if entry == wanted]
        for key in ("built", "roadmap")
    }
    marks = {key: any(entry.marked for entry in found) for key, found in matching.items()}
    if all(matching.values()) and marks["built"] != marks["roadmap"]:
        key = "built" if marks["built"] else "roadmap"
        report.add(
            sections[key].rel,
            matching[key][0].line,
            f"{name} is marked {NO_CHANGE} in only one Built list",
        )
    unmarked = [entry for entry in sections["built"].entries if not entry.marked]
    for key in LISTS:
        section = sections[key]
        last = section.entries[-1] if section.entries else None
        if last == wanted:
            continue
        want = name
        if all(marks.values()) and key in ("pitch", "features") and wanted not in section.entries:
            older = unmarked[-1] if unmarked else None
            if last == older:
                continue
            if older:
                want = f"{name}, or {older.text} (the last unmarked Built entry)"
        found = last.text if last else "missing"
        report.add(
            section.rel,
            last.line if last else section.line,
            f"{key}: the last entry is {found}, not {want}",
        )


# --- references -------------------------------------------------------------------------------


def _blank_math(lines: list[str]) -> list[str]:
    r"""Blank `$...$` and `$$...$$` math in code-blanked lines, one output line per input line.

    `$$` opens display math and the next `$$` closes it, on a later line too; an unclosed one
    runs to the end. An inline `$` opens only before a non-space and closes at the next `$` that
    follows a non-space and no digit (pandoc's rule, so `$5 and $10` is no math). `\$` is literal.
    """
    out: list[str] = []
    display = False
    for line in lines:
        chars = list(line)
        i = 0
        while i < len(line):
            if display:
                end = line.find("$$", i)
                stop = len(line) if end < 0 else end + 2
                chars[i:stop] = " " * (stop - i)
                display = end < 0
                i = stop
            elif line[i] == "\\":
                i += 2
            elif line.startswith("$$", i):
                display = True
                chars[i : i + 2] = "  "
                i += 2
            elif line[i] == "$" and line[i + 1 : i + 2].strip():
                end = next(
                    (
                        j
                        for j in range(i + 2, len(line))
                        if line[j] == "$"
                        and line[j - 1].strip()
                        and line[j - 1] != "\\"
                        and not line[j + 1 : j + 2].isdigit()
                    ),
                    -1,
                )
                if end < 0:
                    i += 1
                else:
                    chars[i : end + 1] = " " * (end + 1 - i)
                    i = end + 1
            else:
                i += 1
        out.append("".join(chars))
    return out


def _prose_lines(text: str) -> list[str]:
    """Blank out fenced code, code spans and math, keeping comments and line numbers."""
    lines: list[str] = []
    fence, prefix = "", ""
    for line in text.splitlines():
        if fence:
            # A fence also ends where its block quote or list item does.
            quote_over = ">" in prefix and not line.lstrip().startswith(">")
            item_over = len(prefix) > 3 and line[:1].strip() != ""
            if quote_over or item_over:
                fence = ""
        found = NESTED_FENCE_RE.fullmatch(line)
        if fence:
            if found and found.group(2).startswith(fence) and not found.group(3).strip():
                fence = ""
            lines.append("")
        elif found and not (found.group(2)[0] == "`" and "`" in found.group(3)):
            prefix, fence = found.group(1), found.group(2)
            lines.append("")
        else:
            lines.append(CODE_SPAN_RE.sub(" ", line))
    return _blank_math(lines)


def _dois(line: str) -> list[str]:
    """Return the normalized DOIs on a line.

    A DOI also ends at `?` and at an `&gt;` or `&lt;` entity, and in a zenodo badge URL
    (`zenodo.org/badge/DOI/<doi>.svg`) it ends before the trailing `.svg` (P131).
    """
    found = []
    for match in DOI_RE.finditer(line):
        doi = ENTITY_END_RE.split(match[0], maxsplit=1)[0]
        if ZENODO_BADGE_RE.search(line[: match.start()]) and doi.lower().endswith(".svg"):
            doi = doi[: -len(".svg")]
        found.append(doi.lower().rstrip(".:*_|"))
    return found


def _doc_files(root: Path, roadmap: str) -> list[tuple[str, str]]:
    """Return (relative path, text) for each docs/**/*.md file but `roadmap`, in path order."""
    files = []
    for path in sorted((root / "docs").rglob("*.md")):
        rel = path.relative_to(root).as_posix()
        if rel == roadmap or not path.is_file():
            continue
        text = _read(path, rel)
        if text is not None:
            files.append((rel, text))
    return files


def _references(report: Report, files: list[tuple[str, str]], readme: list[str]) -> None:
    """Require a References section for any citation, listing every DOI cited in `files`.

    Args:
        report: The report that receives the problems.
        files: (relative path, text) for each file to scan, in reporting order.
        readme: The README's visible lines.
    """
    first: tuple[str, int] | None = None
    cited: dict[str, tuple[str, int]] = {}  # each DOI's first citation
    for rel, text in files:
        for number, (line, prose) in enumerate(
            zip(text.splitlines(), _prose_lines(text), strict=True), 1
        ):
            dois = _dois(line)
            for doi in dois:
                cited.setdefault(doi, (rel, number))
            if first is None and (dois or NUMBERED_RE.search(prose)):
                first = (rel, number)
    if first is None:
        return
    sections = [
        number
        for number, level, title in _headings(readme)
        if level == 2 and re.search(r"\bReferences$", title)
    ]
    if not sections:
        rel, number = first
        report.add(rel, number, f"references: section missing; cited in {rel}:{number}")
        return
    listed = {
        doi for start in sections for _, line in _body(readme, start, 2) for doi in _dois(line)
    }
    for doi, (rel, number) in cited.items():
        if doi not in listed:
            report.add(rel, number, f"references: {doi} cited in {rel}:{number} is not listed")


# --- the version source -----------------------------------------------------------------------


def _git_env() -> dict[str, str]:
    """Return the environment without the variables that point git at another repository."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_DIR")}
    env.pop("GIT_WORK_TREE", None)
    env.pop("GIT_COMMON_DIR", None)
    return env


def _highest_tag(root: Path) -> str | None:
    """Return the highest `vX.Y.Z` tag of the repository at `root`, reachable from HEAD or not."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "for-each-ref", "--format=%(refname:short)", "refs/tags/v*"],
            env=_git_env(),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    # A branch of the same name makes the short form `tags/<name>`.
    names = [line.removeprefix("tags/") for line in result.stdout.split()]
    tags = [name for name in names if RELEASE_RE.fullmatch(name)]
    return max(tags, key=lambda name: _version(name[1:]), default=None)


def _toml_version(text: str, table: str) -> str | None:
    """Return `[table]`'s literal `version` string (Python 3.10 has no TOML reader)."""
    current = ""
    for line in text.splitlines():
        header = re.match(r"\s*\[+\s*([^\]]*?)\s*\]+", line)
        if header:
            current = header.group(1)
            continue
        match = re.match(r"""\s*version\s*=\s*(["'])([^"']+)\1""", line)
        if match and current == table:
            return match.group(2)
    return None


def _manifest_version(root: Path) -> tuple[str, str] | None:
    """Return (version, file name) from the first manifest that states one."""
    for name, table in (
        ("pyproject.toml", "project"),
        ("package.json", None),
        ("Cargo.toml", "package"),
    ):
        try:
            text = _read(root / name, name)
        except Unreadable:
            continue
        if text is None:
            continue
        if table:
            version = _toml_version(text, table)
        else:
            try:
                data = json.loads(text)
            except ValueError:
                continue
            version = data.get("version") if isinstance(data, dict) else None
        if isinstance(version, str) and version:
            return version, name
    return None


def version_source(root: Path) -> dict:
    """Return {version, where}: the highest `v*` tag, else a manifest's version, else None."""
    tag = _highest_tag(root)
    if tag:
        return {"version": tag, "where": "git tag"}
    manifest = _manifest_version(root)
    if manifest:
        version, where = manifest
        if re.match(r"\d", version):
            version = "v" + version
        return {"version": version, "where": where}
    return {"version": None, "where": None}


# --- citations that move from Planned to Built ------------------------------------------------


def _indented(lines: list[str], number: int) -> list[str]:
    """Return the indented and blank lines that follow the list entry on line `number`."""
    found = []
    for line in lines[number:]:
        if line.strip() and not line[0].isspace():
            break
        found.append(line)
    return found


def _planned_dois(root: Path, rel: str, version: Version) -> tuple[list[str], str | None]:
    """Return the DOIs `version` carried under Planned in `rel` at the highest `v*` tag.

    Args:
        root: The project directory.
        rel: The roadmap file's path relative to `root`.
        version: The version whose Planned entry is read.

    Returns:
        The DOIs in the indented lines under that entry, and None; or no DOI and a note saying
        why there is no history to read.
    """
    tag = _highest_tag(root)
    if tag is None:
        return [], "no v* tag"
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "show", f"refs/tags/{tag}:./{rel}"],
            # C messages to tell a missing file apart; a partial clone must not fetch.
            env={**_git_env(), "LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1"},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return [], f"git could not read {rel} at {tag}"
    if result.returncode != 0:
        absent = "does not exist" in result.stderr or "exists on disk, but not in" in result.stderr
        if absent:
            return [], f"{rel} did not exist at {tag}"
        return [], f"git could not read {rel} at {tag}"
    lines = visible_lines(result.stdout.removeprefix("\ufeff"))[0]
    for start, level, title in _headings(lines):
        if (level, title) != (2, "Planned"):
            continue
        for number, line in _body(lines, start, level):
            match = PLANNED_RE.fullmatch(line)
            if match and _version(match.group(1)) == version:
                under = _indented(lines, number)
                return [doi for item in under for doi in _dois(item)], None
    return [], f"{_name(version)} was not under Planned at {tag}"


def _moved_citations(
    report: Report, root: Path, release: Version, built: Section, text: str
) -> None:
    """Report each Planned DOI of `release` that is not under its Built entry.

    A missing Built entry is left to the release and coverage rules.
    """
    entry = next((e for e in built.entries if e == Entry(release, release, 0)), None)
    if entry is None:
        return
    dois, note = _planned_dois(root, built.rel, release)
    if note is not None:
        report.warnings.append(f"DOI move to Built not checked: {note}")
        return
    under = _indented(visible_lines(text)[0], entry.line)
    kept = {doi for line in under for doi in _dois(line)}
    missing = [doi for doi in dict.fromkeys(dois) if doi not in kept]
    if not missing:
        return
    tag = _highest_tag(root)
    for doi in missing:
        report.add(
            built.rel,
            entry.line,
            f"DOI {doi} was cited under Planned {entry.text} at {tag} and is not under its Built "
            'entry: move it, keep it marked "considered at planning; no data taken from it", or '
            "note its removal there",
        )


# --- the check --------------------------------------------------------------------------------


def roadmap_path(root: Path) -> str:
    """Return the roadmap file's path relative to `root`, from hacf.yml or the default."""
    try:
        text = _read(root / LOCAL_REL, LOCAL_REL)
    except Unreadable as error:
        raise ConfigError(str(error)) from error
    if text is None:
        return DEFAULT_ROADMAP
    require_runtime()
    import yaml

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ConfigError(f"{LOCAL_REL} is not valid YAML: {error}") from error
    if data is not None and not isinstance(data, dict):
        raise ConfigError(f"{LOCAL_REL}: the root must be a mapping")
    section = (data or {}).get("readme")
    if section is not None and not isinstance(section, dict):
        raise ConfigError(f"{LOCAL_REL}: `readme` must be a mapping")
    value = (section or {}).get("roadmap_path")
    if value is None:
        return DEFAULT_ROADMAP
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{LOCAL_REL}: readme.roadmap_path must be a path")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ConfigError(f"{LOCAL_REL}: readme.roadmap_path must stay inside the project")
    return path.as_posix()


def _data_lines(changelog: str, release: Version) -> tuple[int, list[str] | None]:
    """(heading line, bullets) of the `### Data licence` subsection of the release's section."""
    lines = visible_lines(changelog)[0]
    start = next(
        (
            n
            for n, line in enumerate(lines)
            if (m := RELEASED_RE.fullmatch(line)) and _version(m.group(1)) == release
        ),
        None,
    )
    if start is None:
        return 1, None
    end = next((n for n in range(start + 1, len(lines)) if lines[n].startswith("## ")), len(lines))
    heading = next((n for n in range(start + 1, end) if lines[n].strip() == DATA_HEADING), None)
    if heading is None:
        return start + 1, None
    bullets = []
    for line in lines[heading + 1 : end]:
        if line.startswith("#"):
            break
        if line.startswith("- "):
            bullets.append(line.rstrip())
    return heading + 1, bullets


def _data_step(root: Path, release: Version, report: Report) -> bool:
    """The data-licence gate, for an adopted project. True when the check must stop."""
    try:
        text = (root / SOURCES_REL).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = None  # the data step reports it
    mentions = text is None or "hacf.sources/" in text
    if not (Path(__file__).resolve().parent / "hyper_data.py").is_file():
        if not mentions:
            return False
        report.add(SOURCES_REL, 1, "SOURCES.yml present but hyper_data.py is missing")
        report.finish("unknown", EXIT_UNKNOWN)
        return True
    try:
        import hyper_data
    except ImportError as error:
        if not mentions:
            return False
        report.add(SOURCES_REL, 1, f"SOURCES.yml present but hyper_data.py cannot be used: {error}")
        report.finish("unknown", EXIT_UNKNOWN)
        return True
    state = True if text is None else hyper_data.adopted_text(text)
    if state is not True:
        if state is None:
            report.add(SOURCES_REL, 1, hyper_data.NOT_YAML)
        return False
    try:
        changelog = _read(root / CHANGELOG_REL, CHANGELOG_REL)
    except Unreadable:
        return False  # the README steps report it
    if changelog is None:
        report.add(
            CHANGELOG_REL, 1, "CHANGELOG.md is missing: the release's data-licence lines go there"
        )
        return False
    line, listed = _data_lines(changelog, release)
    try:
        problems, info = hyper_data.release_check(root.resolve(), listed)
    except hyper_data.SourcesError as error:
        report.add(SOURCES_REL, 1, str(error))
        return False
    except (hyper_data.ConfigError, hyper_data.hyper_licences.LicenceSourceError) as error:
        raise ConfigError(str(error)) from None
    except (hyper_data.NewerSchema, hyper_data.GitError, OSError) as error:
        report.add(SOURCES_REL, 1, f"cannot tell: {error}")
        report.finish("unknown", EXIT_UNKNOWN)
        return True
    report.info = info
    for text in problems:
        report.add(SOURCES_REL if text.startswith(SOURCES_REL) else CHANGELOG_REL, line, text)
    return False


def _librarian_step(root: Path, release: Version, report: Report) -> None:
    """Ask for the previous release's lore librarian report, where the project keeps them.

    A project keeps them when `lore/librarian/` holds a `<version>.json`; the librarian's place
    and second-pass reports do not count. The duty starts with the first report: the previous
    release is asked for only when a report at or before it is kept.
    """
    folder = root / LIBRARIAN_DIR
    kept = [
        _version(path.stem.removeprefix("v"))
        for path in folder.glob("*.json")
        if LIBRARIAN_STEM_RE.fullmatch(path.stem)
    ]
    if not kept:
        return
    try:
        changelog = _read(root / CHANGELOG_REL, CHANGELOG_REL)
    except Unreadable:
        return  # the README steps report it
    below = [version for version in released_versions(changelog or "") if version < release]
    if not below or min(kept) > max(below):
        return
    previous = _name(max(below)).removeprefix("v")
    if any((folder / f"{stem}.json").is_file() for stem in (previous, f"v{previous}")):
        return
    report.add(
        LIBRARIAN_DIR,
        1,
        f"lore librarian report for {previous} is missing: run /hyper-lore-librarian for "
        f"{previous}, or record a skip for this release",
    )
    if report.exit != EXIT_FAIL:
        report.finish("unknown", EXIT_UNKNOWN)


def check(root: Path, release: Version | None = None) -> Report:
    """Check the project at `root`; with `release`, also apply the release rules.

    In a project with SOURCES.yml the data-licence step runs first, and its refusal wins over a
    later `unknown`.
    """
    report = Report()
    if release is not None and (root / SOURCES_REL).is_file() and _data_step(root, release, report):
        return report
    refused = bool(report.problems)
    _check(root, release, report)
    if refused and report.exit != EXIT_FAIL:
        report.finish("fail", EXIT_FAIL)
    if release is not None:
        _librarian_step(root, release, report)
    return report


def _check(root: Path, release: Version | None, report: Report) -> Report:
    """The README, roadmap and CHANGELOG steps, recording into `report`."""
    rel = roadmap_path(root)
    if release is None:
        report.version_source = version_source(root)
    try:
        changelog = _read(root / CHANGELOG_REL, CHANGELOG_REL)
        released = released_versions(changelog or "")
        report.released = [_name(version) for version in sorted(released)]
        if changelog is None or (release is None and not released):
            what = (
                "no CHANGELOG.md" if changelog is None else "CHANGELOG.md has no released version"
            )
            report.add(CHANGELOG_REL, 1, what)
            return report.finish("unknown", EXIT_UNKNOWN)
        readme = _read(root / README_REL, README_REL) or ""
        lines, markers = visible_lines(readme)
        if not markers:
            report.warnings.append(NOT_ADOPTED)
            if release is None:
                return report.finish("not-adopted", EXIT_PASS)
            return report.finish("unknown", EXIT_UNKNOWN)
        sections = parse_readme(report, lines, markers)
        text = _read(root / rel, rel)
        scanned = [(README_REL, readme), *_doc_files(root, rel)]
    except Unreadable as error:
        report.add(error.rel, 1, str(error))
        return report.finish("unknown", EXIT_UNKNOWN)
    if text is None:
        report.add(rel, 1, "the roadmap file is missing")
        sections["roadmap"] = Section(rel)
    else:
        sections["roadmap"] = parse_roadmap(report, rel, text)
    report.lists = {key: [entry.text for entry in sections[key].entries] for key in LISTS}

    if text is not None:
        roadmap, built = sections["roadmap"], sections["built"]
        _compare(report, "README Built", built, rel, roadmap, set())
        _coverage(report, roadmap, released)
        # Only an entry marked in both Built lists may be left out.
        optional = {e for e in built.entries if e.marked} & {e for e in roadmap.entries if e.marked}
        for key, name in (("pitch", "the pitch"), ("features", "Features")):
            _compare(report, name, sections[key], "README Built", built, optional)
    if release is not None:
        _release(report, release, sections, released)
        if text is not None:
            _moved_citations(report, root, release, sections["roadmap"], text)
    _references(report, scanned, lines)
    if report.problems:
        return report.finish("fail", EXIT_FAIL)
    return report


def render(report: Report) -> str:
    """Return the plain-text report: the version source, warnings, problems and the verdict."""
    out = []
    source = report.version_source
    if source is not None:
        if source["version"] is None:
            out.append("version source: unknown (no v* tag or manifest version)")
        else:
            out.append(f"version source: {source['version']} ({source['where']})")
    out += [f"warning: {warning}" for warning in report.warnings]
    out += getattr(report, "info", [])
    out += [f"{report.status}: {p['file']}:{p['line']}: {p['text']}" for p in report.problems]
    if report.status == "pass":
        out.append(
            "pass: the README, the roadmap file and CHANGELOG.md agree on "
            f"{len(report.released)} released version(s)"
        )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return the exit code."""
    parser = argparse.ArgumentParser(description="Check a project's README standard.")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("check", help="compare the README, roadmap file and CHANGELOG")
    sub.add_argument("--release", metavar="vX.Y.Z", help="require this version to be released")
    sub.add_argument("--json", action="store_true", help="print the report as JSON")
    sub.add_argument("--root", default=".", help="the project directory (default: .)")
    args = parser.parse_args(argv)

    report = Report()
    try:
        release = None
        if args.release is not None:
            if not RELEASE_RE.fullmatch(args.release):
                raise ConfigError(f"--release takes vX.Y.Z, not {args.release!r}")
            release = _version(args.release[1:])
        root = Path(args.root)
        if not root.is_dir():
            raise ConfigError(f"--root {args.root} is not a directory")
        report = check(root, release)
    except ConfigError as error:
        print(f"hyper_readme.py: {error}", file=sys.stderr)
        if not args.json:
            return EXIT_USAGE
        report.add("", 0, str(error))
        report.finish("usage", EXIT_USAGE)
    if args.json:
        print(json.dumps(vars(report), indent=2, ensure_ascii=False))
    else:
        print(render(report))
    return report.exit


if __name__ == "__main__":
    sys.exit(main())
