"""Contract tests for the hyper-lore-librarian skill (v0619 slice 02).

The skill is prose, so the checks are needles over the skill, its two bridges and the five
registration files. Whitespace is collapsed, so wrapping never hides a needle.
"""

from __future__ import annotations

import re

import pytest
import yaml
from conftest import REPO_ROOT

NAME = "hyper-lore-librarian"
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
NEEDLES = (
    "The librarian proposes and never decides",
    "The lead, after a release push in a project that has `lore/librarian/`",
    "Never from a hook or the workflow engine",
    "It talks to no one",
    "Run no `hyper_lore.py` verb",
    "Drop or trim a selected node for cost",
    "hyper_librarian.py plan --tag <tag>",
    "On exit 1 stop and hand the plan to the lead: the lead asks the person; never drop nodes",
    "batches of at most 12 ids",
    "at most 4 subagents at once",
    "general-purpose type",
    "Give each only:",
    "hyper_librarian.py packet <ids>",
    ".agents/state/librarian/<tag>/batch-NN.json",
    "do not read `lore/librarian/`",
    "run no `hyper_lore.py` verb",
    "edit or create no file but the batch file",
    "Give it no earlier verdict, no report path and none of your own reasoning",
    "hyper_librarian.py report --tag <tag>",
    "--override <ID>=<value> --override-reason",
    "the report path, the page command it printed and the issue list",
    "touches only `lore/librarian/`",
    "lands through the person's lore lane (`hyper_pr.py lore`)",
    "`origin: user-decision`",
    "`rewrite: <what it should say>`",
    "`<what>, produced by <who or what>`",
    'still valid; a stale node is "keep stale", with what changed in `evidence`',
    "a newer record lists it in `supersedes`",
    "the rule needs rewriting",
    "only when following the rule now would make an agent do wrong",
    "`reason`: why, and what it should say",
    "`reason`: what is wrong",
    "A CANON entry never carries `draft` or `missing`",
    "The terminal list is the person's, in their lore session; never run it",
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


def test_skill_frontmatter():
    """The frontmatter names the skill and says it only proposes."""
    front = _frontmatter(SKILL_PATH)
    assert front["name"] == NAME
    assert "never writes lore" in front["description"]


@pytest.mark.parametrize("bridge", BRIDGES)
def test_bridge_names_the_skill(bridge):
    """Each bridge points at the skill and describes itself."""
    assert f"Read `{SKILL_PATH}` and follow its instructions precisely." in _text(bridge)
    assert _frontmatter(bridge)["description"] == _frontmatter(SKILL_PATH)["description"]


def test_claude_bridge_takes_arguments():
    """The Claude bridge takes the tag."""
    assert "$ARGUMENTS" in _text(CLAUDE_BRIDGE)


@pytest.mark.parametrize("rel", REGISTRATIONS)
def test_registered(rel):
    """Each registration file names the skill."""
    assert f"`{NAME}`" in _text(rel)


@pytest.mark.parametrize("rel", (SKILL_PATH, *BRIDGES))
def test_no_lore_ids(rel):
    """Shipped text cites no lore id."""
    assert not re.search(r"\b(ADR|STORY)-[0-9]{4}\b", _text(rel))
