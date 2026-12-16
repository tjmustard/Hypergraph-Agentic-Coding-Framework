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
# sha256 of the single-node steps (from "## How to use it" to the next "## " heading). The flow
# was last changed on purpose by the remote single-node slice (09-lore-remote-single): step 1 now
# runs `hyper_lore.py preflight` and stops on a gate hook refusal, so no warrant is collected in a
# mode that cannot confirm it. With change files on, step 1 sends a refused command to
# `hyper_pr.py lore --decide` and step 10 recommends `hyper_pr.py lore` on a lore branch (v0617
# slice 12). Any other change to these steps must change this value on purpose too.
SINGLE_NODE_STEPS_SHA = "73dbe7b0db661bfc5bbf54b7cef55efc7fd1437a17d90eb8753ef521102a4238"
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


LEAD = REPO_ROOT / "openrig/hacf/agents/hacf/guidance/lead.md"
DECISIONS_PATH = f"{hyper_lore.REMOTE_REL}/<batch_id>.decisions.json"


def test_lore_md_consolidating_lore() -> None:
    """What a consolidated node is, who may do what, what moves, and the switch."""
    text = section(LORE_MD, "Consolidating lore")
    for needle in (
        "SUPERSEDED",
        "--exclude",
        "reopen",
        "never consolidated",
        "LORE_CONSOLIDATE",
        "consolidate check",
        "list --superseded-by",
        "It is on (`LORE_CONSOLIDATE`)",
        "Superseded members can be reopened too",
        "members move to SUPERSEDED",
    ):
        assert needle in text, needle


def test_lore_md_remote_batch() -> None:
    """The remote flow, its one save path, its limits and what its checks cannot stop."""
    text = section(LORE_MD, "The approval flow")
    text = text[text.index("### Approving a batch from your phone") :]
    for needle in (
        "lore_review_remote",
        "--channel remote-batch",
        hyper_gate_hook.REMOTE_TOO_MANY,
        "effects_shown",
        "300 seconds",
        "ticket expired, re-run",
        "not a boundary",
        "LORE_REMOTE_BATCH",
        DECISIONS_PATH,
        "only place",
        "review-exports/` belongs to the terminal path",
        "in rounds",
    ):
        assert needle in text, needle


def test_lore_md_names_the_record_keys_and_schemas() -> None:
    """Every optional record key and both remote schema names, read from the code."""
    text = section(LORE_MD, "The lore gate is procedural")
    for needle in (
        *hyper_lore.OPTIONAL_RECORD_KEYS,
        *hyper_lore.RECORD_SOURCES,
        *hyper_lore.CHANNELS,
        *hyper_lore.EFFECT_KEYS,
        hyper_lore.REMOTE_MANIFEST_SCHEMA,
        hyper_lore.REMOTE_DECISIONS_SCHEMA,
    ):
        assert f"`{needle}`" in text, needle


def test_lore_md_remote_exception_and_limits() -> None:
    """The one exception sits beside the gated-verb sentence; the limits are in one place."""
    assert "The one exception is `apply-review --channel remote-batch`" in section(
        LORE_MD, "The approval flow"
    )
    limits = section(LORE_MD, "Limits in one place")
    for needle in ("300 seconds", hyper_gate_hook.REMOTE_TOO_MANY, "6 consolidated nodes", "80"):
        assert needle in limits, needle


def test_skill_says_to_read_a_consolidated_nodes_members() -> None:
    """One paragraph under Many nodes."""
    assert (
        "A consolidated node lists every member that approval moves to SUPERSEDED; the request "
        "binds each member's status and text, and approval refuses if any changed. Read the "
        "members before you ask the person."
    ) in section(SKILL, "Many nodes")


def test_lead_lore_row_names_the_one_save_path() -> None:
    """The lead's lore rows send a remote batch's decisions file to one place only."""
    text = section(LEAD, "Lore")
    assert DECISIONS_PATH in text
    assert "review-exports/` belongs to the terminal path" in text


# -- every shipped list of the gated verbs names supersede (v0617 slice 05, B58) -----------------

SKIPPED_TOP = {".git", "missions", "lore", "spec", "dev", "tests", "media", "node_modules"}
SKIPPED_NAMES = {"CHANGELOG.md", "ROADMAP.md", "LICENSE.md"}
TEXT_SUFFIXES = {".md", ".txt", ".yml", ".yaml"}
RETIRE_WORDS = ("approve", "reject", "retire", "reopen")


def shipped_text_files() -> list[Path]:
    """Return the shipped text files: the tree minus work records, tests and history."""
    found = []
    for path in sorted(REPO_ROOT.rglob("*")):
        rel = path.relative_to(REPO_ROOT)
        if rel.parts[0] in SKIPPED_TOP or "__pycache__" in rel.parts:
            continue
        if path.is_file() and path.suffix in TEXT_SUFFIXES and path.name not in SKIPPED_NAMES:
            found.append(path)
    return found


def gated_verb_lists(text: str) -> list[str]:
    """Return each paragraph that lists approve, reject, retire and reopen (any verb form)."""
    paragraphs = re.split(r"\n\s*\n", text)
    forms = [re.compile(rf"\b{word}(?:s|d)?\b", re.I) for word in RETIRE_WORDS]
    return [p for p in paragraphs if all(form.search(p) for form in forms)]


def test_the_search_finds_the_lists_it_is_meant_to_check() -> None:
    """The search reaches the known lists, so an empty result cannot pass for a clean tree."""
    found = {
        path.relative_to(REPO_ROOT).as_posix()
        for path in shipped_text_files()
        if gated_verb_lists(path.read_text(encoding="utf-8"))
    }
    assert {
        "AGENTS.md",
        "GEMINI.md",
        ".agents/schemas/autonomy_prompt.md",
        "openrig/hacf/startup/protocol.md",
        "openrig/hacf/agents/hacf/guidance/audit.md",
        "openrig/hacf/agents/hacf/guidance/lead.md",
        "openrig/hacf/agents/hacf/guidance/resolve.md",
        ".agents/install-templates/AGENTS.md",
        ".agents/install-templates/GEMINI.md",
    } <= found


# No shipped file is excluded: every list of the gated verbs names supersede. A new entry fails
# test_the_exclusion_list_is_pinned until it is added here and in the pin on purpose.
T3_EXCLUDED: dict[str, str] = {}
REOPEN_FORM = re.compile(r"\breopen(?:s|ed|ing)?\b", re.I)
SUPERSEDE_FORM = re.compile(r"\bsupersed(?:e|es|ed|ing)\b", re.I)
SIBLING_VERB = re.compile(r"\b(?:(?:approv|retir)(?:e|es|ed|ing)|reject(?:s|ed|ing)?)\b", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z`*(\"])")
LIST_ITEM_START = re.compile(r"\n(?=\s*(?:[-*]|\d+\.)\s)")


def sentences_naming_reopen(text: str) -> list[str]:
    """Return each sentence that lists reopen, in any form, beside approve, reject or retire.

    A sentence ends at a full stop or where a list item starts. Whitespace is folded.
    """
    found = []
    for paragraph in re.split(r"\n\s*\n", text):
        for item in LIST_ITEM_START.split(paragraph):
            for sentence in SENTENCE_END.split(re.sub(r"\s+", " ", item)):
                if REOPEN_FORM.search(sentence) and SIBLING_VERB.search(sentence):
                    found.append(sentence)
    return found


def reopen_sentences_without_supersede(exclude: dict[str, str]) -> list[str]:
    """Return 'path: sentence start' for each shipped sentence naming reopen but not supersede."""
    missing = []
    for path in shipped_text_files():
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in exclude:
            continue
        for sentence in sentences_naming_reopen(path.read_text(encoding="utf-8")):
            if not SUPERSEDE_FORM.search(sentence):
                missing.append(f"{rel}: {sentence[:80]!r}")
    return missing


def test_the_sentence_search_reaches_the_known_lists() -> None:
    """The sentence rule sees the nine B58 lists, so an empty result cannot pass for clean."""
    for rel in (
        "AGENTS.md",
        "GEMINI.md",
        ".agents/schemas/autonomy_prompt.md",
        "openrig/hacf/startup/protocol.md",
        "openrig/hacf/agents/hacf/guidance/audit.md",
        "openrig/hacf/agents/hacf/guidance/lead.md",
        "openrig/hacf/agents/hacf/guidance/resolve.md",
        ".agents/install-templates/AGENTS.md",
        ".agents/install-templates/GEMINI.md",
        ".agents/skills/hyper-lore-consolidate/SKILL.md",
    ):
        assert sentences_naming_reopen((REPO_ROOT / rel).read_text(encoding="utf-8")), rel


def test_every_list_of_the_gated_verbs_includes_supersede() -> None:
    """A shipped sentence that names reopen, in any form, names supersede too."""
    assert reopen_sentences_without_supersede(T3_EXCLUDED) == []


VERB_FORMS = {
    "approve": ("approve", "approves", "approved", "approving"),
    "reject": ("reject", "rejects", "rejected", "rejecting"),
    "retire": ("retire", "retires", "retired", "retiring"),
    "reopen": ("reopen", "reopens", "reopened", "reopening"),
}


@pytest.mark.parametrize(
    "verb,form", [(verb, form) for verb, forms in VERB_FORMS.items() for form in forms]
)
def test_the_sentence_rule_matches_every_form_of_every_verb(verb: str, form: str) -> None:
    """T3's anchor matches each form of approve, reject, retire and reopen, so no list slips by."""
    partner = "approves" if verb == "reopen" else "reopens"
    sentence = f"A seat never {form} or {partner} lore."
    assert sentences_naming_reopen(sentence) == [sentence]


def test_the_exclusion_list_is_pinned() -> None:
    """No file is excluded, and the search still reaches the Whitepaper list it no longer skips."""
    assert T3_EXCLUDED == {}
    assert reopen_sentences_without_supersede({}) == []
    assert sentences_naming_reopen((REPO_ROOT / "docs/Whitepaper.md").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "rel",
    [
        "AGENTS.md",
        ".agents/install-templates/AGENTS.md",
        "GEMINI.md",
        ".agents/install-templates/GEMINI.md",
        ".agents/schemas/autonomy_prompt.md",
        "openrig/hacf/startup/protocol.md",
        "openrig/hacf/agents/hacf/guidance/audit.md",
        "openrig/hacf/agents/hacf/guidance/lead.md",
        "openrig/hacf/agents/hacf/guidance/resolve.md",
    ],
)
def test_each_list_also_covers_apply_review(rel: str) -> None:
    """The nine lists of B58 name apply-review, in the list or beside it."""
    (paragraph,) = gated_verb_lists((REPO_ROOT / rel).read_text(encoding="utf-8"))
    assert "apply-review" in paragraph, rel


def test_gemini_says_the_two_new_verbs_need_a_terminal() -> None:
    """Gemini asks in the terminal for supersede like the others, and apply-review needs one."""
    for rel in ("GEMINI.md", ".agents/install-templates/GEMINI.md"):
        (paragraph,) = [
            p
            for p in re.split(r"\n\s*\n", (REPO_ROOT / rel).read_text(encoding="utf-8"))
            if "Gemini CLI has no PreToolUse gate hook" in p
        ]
        flat_text = re.sub(r"\s+", " ", paragraph)
        assert "reopen, review, supersede)" in flat_text, rel
        assert "`apply-review` needs a terminal too" in flat_text, rel
