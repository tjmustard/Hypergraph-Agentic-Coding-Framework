"""Contract tests for the lore gate's text: /hyper-lore-approve and docs/Lore.md.

The gate is procedural. These greps hold the text to that: single-node approval keeps its steps,
bulk approval is the person's own apply-review, and nothing claims the gate proves a human.
Nothing here runs a lore verb and nothing writes inside the repository.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import hyper_gate_hook
import hyper_lore
import pytest
from conftest import REPO_ROOT

SKILL = REPO_ROOT / ".agents/skills/hyper-lore-approve/SKILL.md"
COMMAND = REPO_ROOT / ".claude/commands/hyper-lore-approve.md"
LORE_MD = REPO_ROOT / "docs/Lore.md"

STOPS = "approval stops accidents and rule-following agents, not a determined seat"
CANNOT_PROVE = "it shows a human-run path; it cannot prove that a person, not a seat, chose"
# sha256 of the single-node steps (from "## How to use it" to the next "## " heading) as they
# stood before the "Many nodes" section was added: the flow must not move.
SINGLE_NODE_STEPS_SHA = "7529038f7ab19a31cc15a5427975c02473579302557be68770f4b582b15dcc95"
MISMATCH_REASON = "the example warrant does not match"
# A claim that the gate proves who acted. "cannot prove" and "does not prove" stay allowed.
PROOF_CLAIM = re.compile(
    r"(?<!cannot )(?<!not )(?<!never )\b(?:proves|prove|guarantees|ensures|verifies)\b"
    r"[^.]*\b(?:a|the) (?:human|person)\b",
    re.I,
)


def flat(path: Path) -> str:
    """Return a file's text with every run of whitespace as one space."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def section(path: Path, heading: str) -> str:
    """Return the body of the one `## <heading>` section, whitespace flattened."""
    parts = re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.M)
    found = [part for part in parts if part.split("\n", 1)[0].strip() == heading]
    assert len(found) == 1, f"{path.name}: one '## {heading}' section expected"
    return re.sub(r"\s+", " ", found[0].split("\n", 1)[1])


def test_skill_many_nodes_section() -> None:
    """The seat prepares the page; the person chooses, exports and applies in their terminal."""
    text = section(SKILL, "Many nodes")
    for needle in (
        "hyper_lore.py review-page",
        "tell the person where the page is",
        "chooses each node individually",
        "hyper_lore.py apply-review <export",
        "in their own terminal",
        "A seat never runs `apply-review`",
        "apply-review refuses for now",
        "only after the person approves the superseding decision",
        "single-node flow",
    ):
        assert needle in text, needle


PASTE_FLOW = (
    "pastes into",
    ".agents/state/lore/review-exports/<batch_id>.json",
    "review-check",
    "in their own terminal",
    "The agent never runs `apply-review`",
    "the agent writes the saved file from the paste",
    "the person's check of what will apply",
    "Save file",
    "Use example",
)


@pytest.mark.parametrize(
    ("path", "heading"),
    [(SKILL, "Many nodes"), (LORE_MD, "The lore gate is procedural")],
    ids=["skill", "guide"],
)
def test_the_paste_flow_is_described(path: Path, heading: str) -> None:
    """Copy, paste, the agent saves and checks, the person runs the line."""
    text = section(path, heading)
    for needle in PASTE_FLOW:
        assert needle in text, needle


def test_skill_forbids_changing_the_paste() -> None:
    """The agent saves exactly what was pasted and writes no export of its own."""
    text = section(SKILL, "Many nodes")
    for needle in (
        "exactly what the person pasted",
        "never choose, add or change a decision or a warrant",
        "never write an export the person did not paste",
        "never over an existing file",
    ):
        assert needle in text, needle


def test_lore_md_names_the_warrant_source_check() -> None:
    """What apply-review checks includes the example/typed rule."""
    text = section(LORE_MD, "The lore gate is procedural")
    for needle in ("warrant_source", MISMATCH_REASON, "marked typed but it is the example"):
        assert needle in text, needle


def test_skill_single_node_steps_unchanged() -> None:
    """The numbered single-node flow is byte for byte what it was."""
    text = SKILL.read_text(encoding="utf-8")
    start = text.index("## How to use it\n")
    end = text.find("\n## ", start + 1)
    steps = (text[start:] if end < 0 else text[start:end]).strip()
    assert hashlib.sha256(steps.encode("utf-8")).hexdigest() == SINGLE_NODE_STEPS_SHA


def test_skill_names_every_gated_verb_and_no_lore_id() -> None:
    """The rules name the ticketed verbs and the person-only one; no bare record id ships."""
    rules = section(SKILL, "Rules")
    for verb in (*hyper_gate_hook.GATED, *hyper_gate_hook.PERSON_ONLY):
        assert f"`{verb}`" in rules, verb
    for path in (SKILL, COMMAND, LORE_MD):
        assert not re.search(r"ADR-\d{4}", flat(path)), path.name


def test_lore_md_procedural_section() -> None:
    """The section carries both fixed sentences, both paths and every check apply makes."""
    text = section(LORE_MD, "The lore gate is procedural")
    for needle in (
        STOPS,
        CANNOT_PROVE,
        "approval-request",
        "review-page",
        "apply-review",
        "in their own terminal",
        "No seat runs",
        "supersedes the earlier conversational-gate decision where they differ",
        "other protections stay binding",
        "`validate` lists every applied batch",
        # apply-review's checks
        "HACF_AUTONOMOUS=1",
        "HACF_OUTBOX",
        "switch is off",
        "stdin and stdout",
        "unknown key",
        "batch record",
        "already used",
        "expired",
        "git `user.name` and `user.email`",
        "not in the graph",
        "not PROPOSED",
        "changed since",
        "single-node approval request is pending",
        "supersedes another",
        "empty or only repeats the title",
        "/dev/tty",
        "first 8 characters",
        "all or nothing",
        "stale CANON",
    ):
        assert needle in text, needle


def test_lore_md_gated_verbs_match_the_hook() -> None:
    """The guide names the ticketed verbs and says apply-review is refused in every mode."""
    text = flat(LORE_MD)
    assert f"({', '.join(hyper_gate_hook.GATED)})" in text
    assert "`apply-review` is denied to an agent in every permission mode" in text
    assert hyper_lore.REVIEW_SCHEMA in text


@pytest.mark.parametrize("path", [SKILL, COMMAND, LORE_MD], ids=lambda path: path.name)
def test_no_text_claims_the_gate_proves_a_human(path: Path) -> None:
    """The gate is procedural; no sentence says it proves, verifies or ensures a person."""
    # A heading is its own sentence: "What the gate guarantees" claims nothing about what follows.
    text = re.sub(r"^#.*$", ".", path.read_text(encoding="utf-8"), flags=re.M)
    found = PROOF_CLAIM.search(re.sub(r"\s+", " ", text))
    assert not found, found


@pytest.mark.parametrize(
    "claim",
    ["The ticket proves a human chose.", "It ensures the person decided.", "verifies a human"],
)
def test_the_claim_pattern_catches_a_claim(claim: str) -> None:
    """The guard itself is not vacuous."""
    assert PROOF_CLAIM.search(claim)
