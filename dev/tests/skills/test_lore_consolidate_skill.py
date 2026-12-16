"""Contract tests for the hyper-lore-consolidate skill (OPR.99.0.25.12).

The skill is prose, so the checks are needles over the skill, its two bridges and the four
registration files. Whitespace is collapsed, so wrapping never hides a needle.
"""

from __future__ import annotations

import re

import pytest
import yaml
from conftest import REPO_ROOT

NAME = "hyper-lore-consolidate"
SKILL_PATH = f".agents/skills/{NAME}/SKILL.md"
CLAUDE_BRIDGE = f".claude/commands/{NAME}.md"
BRIDGES = (CLAUDE_BRIDGE, f".windsurf/workflows/{NAME}.md")
REGISTRATIONS = (
    "AGENTS.md",
    ".agents/install-templates/AGENTS.md",
    "GEMINI.md",
    ".agents/install-templates/GEMINI.md",
    "skills-info.md",
)
TABLE_HEADER = "| member | status at draft | carried forward as | dropped (why) |"

NEEDLES = (
    # who
    "The architect drafts",
    "The red-team seat checks",
    "reads each coverage table",
    "The person alone approves, rejects, reopens, supersedes or applies",
    "A seat never approves, rejects, reopens, supersedes or applies lore",
    # steps
    "hyper_lore.py consolidate plan",
    "`--max N` only if the person asked for a size",
    "## Supersedes and carries forward",
    TABLE_HEADER,
    "one row per member",
    "--type <the members' type>",
    "--context consolidation",
    "--supersedes <every member>",
    "hyper_lore.py consolidate check <ids>",
    "must exit 0",
    "/hyper-lore-approve",
    # the Draft's R-06 (P228)
    "Read every member body",
    "current truth first, then the coverage table",
    "A stale CANON member's row names its stale reason and what changed",
    "--anchors-components <union of the members' components>",
    # a bare check (P227) and the status column (P222)
    "A bare `consolidate check` covers only the PROPOSED consolidated nodes",
    "name its id to check one that is already approved",
    "each member's actual status at draft time (CANON or PROPOSED), never a constant",
    # limits
    "at most 6 consolidated nodes in the first sitting, then at most 12",
    "at most 40 member bodies in the first sitting, then at most 80",
    "a node is never split: one larger than the budget is reviewed alone",
    "there is no limit on how many members one consolidated node replaces",
    # never
    "a user decision (`origin: user-decision`)",
    "Mix stories and decisions",
    "Delete, edit or move any node, body or canon file",
    "Pre-tick or select-all anything",
    "already belongs to another live consolidated node",
    # what the person sees, and the switch
    "each consolidated node beside its members",
    "members move to SUPERSEDED, stay searchable and can be reopened with "
    "`/hyper-lore-approve` (reopen).",
    "`LORE_CONSOLIDATE` is a release switch, not something a seat changes. It is on: the person "
    "approved the consolidation decision record",
)


def _text(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _flat(rel: str) -> str:
    return " ".join(_text(rel).split())


def _frontmatter(rel: str) -> dict:
    return yaml.safe_load(_text(rel).split("---\n")[1])


@pytest.mark.parametrize("needle", NEEDLES)
def test_skill_states(needle):
    """The skill carries each required statement."""
    assert needle in _flat(SKILL_PATH)


def test_skill_sets_no_member_cap():
    """No phrase caps how many members a node replaces."""
    assert not re.search(r"at most \d+ members", _flat(SKILL_PATH), re.IGNORECASE)


def test_skill_frontmatter():
    """The frontmatter is the spec's name and description."""
    assert _frontmatter(SKILL_PATH) == {
        "name": NAME,
        "description": (
            "Drafts consolidated lore decisions for the person to approve: groups related nodes, "
            "writes one PROPOSED decision per group that supersedes its members, and checks it. "
            "Never approves."
        ),
    }


@pytest.mark.parametrize("bridge", BRIDGES)
def test_bridge_names_the_skill(bridge):
    """Each bridge points at the skill and describes itself."""
    assert f"Read `{SKILL_PATH}` and follow its instructions precisely." in _text(bridge)
    assert _frontmatter(bridge)["description"]


def test_claude_bridge_matches_the_skill():
    """The Claude bridge repeats the description and takes arguments."""
    assert _frontmatter(CLAUDE_BRIDGE)["description"] == _frontmatter(SKILL_PATH)["description"]
    assert "$ARGUMENTS" in _text(CLAUDE_BRIDGE)


@pytest.mark.parametrize("rel", REGISTRATIONS)
def test_registered(rel):
    """Each registration file names the skill."""
    assert f"`{NAME}`" in _text(rel)


@pytest.mark.parametrize("rel", (SKILL_PATH, *BRIDGES))
def test_no_lore_ids(rel):
    """Shipped text cites no lore id."""
    assert not re.search(r"\b(ADR|STORY)-[0-9]{4}\b", _text(rel))
