#!/usr/bin/env python3
"""hyper_stories.py: lists each user story of a mission with the slices that cover it.

Idea and approach: Zbigniew Sobiecki (https://github.com/zbigniewsobiecki).

CLI:
    hyper_stories.py --mission <dir> [--require] [--json]

It reads the mission's `SPEC.md` and each `slices/*/SPEC.md` and writes nothing.

- A story is a list item that opens a line of the mission's user-stories section (`- **US1 ...`
  or `- US1 ...`). The section is the first `## ` heading whose text, after an optional `<n>. `,
  starts with `User stories` (any case); it ends at the next `## `. A `US<n>` anywhere else (success
  metrics, prose) is not a story.
- A slice names the stories it delivers under a `## Covers` heading. The first non-empty line is
  `US<n>[, US<m> ...]` or `none: <why>`; a slice with `none:` covers nothing and is listed with
  its reason. An empty `## Covers`, a line of only commas, or `none:` with no reason, is not a
  valid line: the slice is listed with the slices that have no valid `## Covers` line.
- A covering slice's tests are the checkbox items (`- [ ]`, `- [x]`) under its `## Proof contract`.

Exit codes: 0 nothing to fix, 1 a story no slice covers, a slice naming an id the mission does not
have, a covering slice with no proof-contract item, or (with `--require`) a slice with no
valid `## Covers` line, 2 usage. A mission in which no slice has a `## Covers` heading at all was
made before v0.6.18: it prints `no Covers lines (made before v0.6.18)` and exits 0, unless
`--require`. Once any slice has the heading, that line never appears.
A mission with no user-stories section prints `no user-story section` and exits 0.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STORIES_HEADING = re.compile(r"^##[ \t]+(?:\d+\.[ \t]*)?user stories", re.IGNORECASE)
STORY_ITEM = re.compile(r"^-[ \t]+(?:\*\*)?US(\d+)\b")
STORY_ID = re.compile(r"US\d+")
CHECKBOX = re.compile(r"^[ \t]*-[ \t]+\[[ xX]\]")
NONE_LINE = re.compile(r"^none:[ \t]*(.*)$", re.IGNORECASE)


def sections(text: str) -> list[tuple[str, list[str]]]:
    """Split a document at its `## ` headings, outside fenced code: (heading line, body lines)."""
    found: list[tuple[str, list[str]]] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            found.append((line.rstrip(), []))
        elif found:
            found[-1][1].append(line)
    return found


def read(path: Path) -> str:
    """Return a file's text, whatever its bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def stories_of(spec_text: str) -> list[str] | None:
    """The story ids of the mission's user-stories section, in order; None with no section."""
    for heading, body in sections(spec_text):
        if not STORIES_HEADING.match(heading):
            continue
        ids: list[str] = []
        for line in body:
            match = STORY_ITEM.match(line)
            if match and f"US{match.group(1)}" not in ids:
                ids.append(f"US{match.group(1)}")
        return ids
    return None


def slice_info(name: str, text: str) -> dict:
    """What one slice SPEC says: its Covers line and the count of its proof-contract items."""
    info: dict = {
        "slice": name,
        "has_heading": False,
        "has_covers": False,
        "covers": [],
        "none": None,
        "bad": [],
        "proof_items": 0,
    }
    seen = False
    for heading, body in sections(text):
        if heading == "## Proof contract":
            info["proof_items"] += sum(1 for line in body if CHECKBOX.match(line))
        elif heading == "## Covers" and not seen:
            seen = True
            info["has_heading"] = True
            first = next((line.strip() for line in body if line.strip()), "")
            none = NONE_LINE.match(first)
            if none:
                info["none"] = none.group(1).strip()
                info["has_covers"] = bool(info["none"])
                continue
            for token in (part.strip() for part in first.split(",")):
                if STORY_ID.fullmatch(token):
                    if token not in info["covers"]:
                        info["covers"].append(token)
                elif token:
                    info["bad"].append(token)
            info["has_covers"] = bool(info["covers"] or info["bad"])
    return info


def check(mission: Path, require: bool) -> dict:
    """Read the mission and return the report; `report["exit"]` is the exit code."""
    stories = stories_of(read(mission / "SPEC.md"))
    report: dict = {"mission": str(mission), "stories": None, "exit": 0}
    if stories is None:
        report["status"] = "no user-story section"
        return report
    slices = [
        slice_info(path.parent.name, read(path))
        for path in sorted((mission / "slices").glob("*/SPEC.md"))
    ]
    any_heading = any(s["has_heading"] for s in slices)
    report.update(
        {
            "stories": [
                {"id": sid, "slices": [s["slice"] for s in slices if sid in s["covers"]]}
                for sid in stories
            ],
            "slices": slices,
            "uncovered": [],
            "no_covers": [s["slice"] for s in slices if not s["has_covers"]],
            "unknown": [],
            "no_proof": [],
        }
    )
    if not any_heading and not require:
        report["status"] = "no Covers lines (made before v0.6.18)"
        return report
    report["uncovered"] = [s["id"] for s in report["stories"] if not s["slices"]]
    for s in slices:
        for sid in [*s["covers"], *s["bad"]]:
            if sid not in stories:
                report["unknown"].append({"slice": s["slice"], "id": sid})
        if s["covers"] and s["proof_items"] == 0:
            report["no_proof"].append(s["slice"])
    failed = report["uncovered"] or report["unknown"] or report["no_proof"]
    if failed or (require and report["no_covers"]):
        report["exit"] = 1
    report["status"] = "fix the lines above" if report["exit"] else "every story is covered"
    return report


def render(report: dict) -> str:
    """The text form of a report."""
    lines = [f"mission: {report['mission']}"]
    if report["stories"] is None or "slices" not in report:
        return "\n".join([*lines, report["status"]])
    for story in report["stories"]:
        names = ", ".join(story["slices"])
        lines.append(f"{story['id']}: {names}" if names else f"{story['id']}: (no slice)")
    if report["status"].startswith("no Covers lines"):
        return "\n".join([*lines, report["status"]])
    for s in report["slices"]:
        if s["none"]:
            lines.append(f"slice {s['slice']}: covers nothing (none: {s['none']})")
    if report["uncovered"]:
        lines.append("uncovered stories: " + ", ".join(report["uncovered"]))
    if report["no_covers"]:
        lines.append("slices with no valid `## Covers` line: " + ", ".join(report["no_covers"]))
    for item in report["unknown"]:
        lines.append(f"slice {item['slice']}: `## Covers` names {item['id']}, not a story here")
    if report["no_proof"]:
        lines.append(
            "covering slices with 0 proof-contract items: " + ", ".join(report["no_proof"])
        )
    lines.append(report["status"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments, print the report and return the exit code."""
    parser = argparse.ArgumentParser(
        prog="hyper_stories.py",
        description=(
            "List each user story of a mission with the slices that cover it. "
            "Idea and approach: Zbigniew Sobiecki (https://github.com/zbigniewsobiecki)."
        ),
    )
    parser.add_argument("--mission", required=True, help="the mission directory")
    parser.add_argument(
        "--require",
        action="store_true",
        help="exit 1 for a slice with no valid `## Covers` line, and for a mission with none",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    mission = Path(args.mission)
    if not (mission / "SPEC.md").is_file():
        print(f"hyper_stories.py: no SPEC.md in {mission}", file=sys.stderr)
        return 2
    report = check(mission, args.require)
    print(json.dumps(report, indent=2) if args.json else render(report))
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
