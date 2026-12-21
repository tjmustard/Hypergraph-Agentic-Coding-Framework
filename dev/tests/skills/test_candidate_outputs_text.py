"""Every kit text says the project's generator writes a novel output to tests/candidate_outputs/.

The firewall denies a seat's Write, cp, tee and redirects there (and Read), and that stays.
T1 reads each text and needs the new sentence and none of the old ones that had a seat write
there; T2 pins the rendered firewall rules, which this change must not touch. The texts are
read only; nothing is written.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import hyper_firewall
import pytest
from conftest import REPO_ROOT

GOLDEN = REPO_ROOT / "dev/tests/firewall/golden/claude_rules.json"
GEN = "the command that produces the output, run with its output path"

# One needle per file (and per site); whitespace runs are collapsed before matching.
NEEDLES: dict[str, list[str]] = {
    "openrig/hacf/agents/hacf/guidance/execute.md": [
        "the project's generator writes it to `tests/candidate_outputs/<SID>/`, never you",
        "Seats do not write, read or grade there.",
    ],
    "openrig/hacf/agents/hacf/guidance/audit.md": [
        "the project's generator writes them to `tests/candidate_outputs/<SID>/`, never the audit",
    ],
    "openrig/hacf/agents/hacf/guidance/lead.md": [
        f"project's generator ({GEN}) writes it to `tests/candidate_outputs/`, never a seat",
        "seats do not write, read or grade there, and only the person may promote it",
    ],
    "openrig/hacf/agents/hacf/guidance/resolve.md": [
        "the project's generator writes to `tests/candidate_outputs/` (never a seat)",
    ],
    "openrig/hacf/bin/brief.sh": [
        "by the project's generator, run with that output path, never by you",
    ],
    "openrig/hacf/CULTURE.md": [
        "a novel output is written to `tests/candidate_outputs/` by the project's generator, "
        "never by a seat, and waits for a person to look at it; only that person promotes it "
        "to `tests/fixtures/`.",
    ],
    ".agents/skills/hyper-sop/SKILL.md": [
        f"by the project's generator ({GEN}) for human review; "
        "seats do not write, read or grade there",
    ],
    "docs/MasterSOP.md": [
        f"The project's generator ({GEN}) writes the result to `tests/candidate_outputs/`",
        "Seats do not write, read or grade there.",
    ],
    "docs/Whitepaper.md": [
        f"The project's generator ({GEN}) writes a non-deterministic output to "
        "`tests/candidate_outputs/`, never a seat",
        "the project's generator writes them to `tests/candidate_outputs/` (seats do not write, "
        "read or grade there)",
    ],
    "README.md": [
        f"The project's generator ({GEN}) writes a novel output to `tests/candidate_outputs/`; "
        "seats do not write, read or grade there",
        f"The project's generator ({GEN}) writes novel outputs to `tests/candidate_outputs/`; "
        "seats do not write, read or grade there.",
    ],
    "AGENTS.md": [
        f"The project's generator ({GEN}) writes a candidate output to "
        "`tests/candidate_outputs/<SID>/`; seats do not write, read or grade there.",
        "the project's generator, not a seat, writes a candidate output there",
    ],
    ".agents/skills/hyper-audit/SKILL.md": [
        f"The project's generator ({GEN}) writes the test's candidate outputs to "
        "`tests/candidate_outputs/<SID>/`; the audit does not write, read or grade there",
    ],
    "dev/tests/fixtures/synthetic/README.md": [
        "is written to `tests/candidate_outputs/<SID>/` by the project's generator, "
        "never by a seat",
    ],
    ".agents/install-templates/AGENTS.md": [
        f"The project's generator ({GEN}) writes a candidate output to "
        "`tests/candidate_outputs/<SID>/`; seats do not write, read or grade there.",
        "the project's generator, not a seat, writes a candidate output there",
    ],
}

# The old wordings that had a seat put an output there.
OLD = [
    r"write the result to `tests/candidate_outputs",
    r"send the candidate outputs to `tests/candidate_outputs",
    r"(builder|auditor?|audit|seat)( or (the )?(builder|auditor?|audit))? writes "
    r"(the result|the output|it|them) to `tests/candidate_outputs",
    r"lands in `tests/candidate_outputs",
    r"routed to `tests/candidate_outputs",
    r"(outputs?|result) (go|goes) to `tests/candidate_outputs",
    r"outputs go to `tests/candidate_outputs",
    r"goes to\s+tests/candidate_outputs",
    r"send the test's candidate outputs to `tests/candidate_outputs",
    r"go to `tests/candidate_outputs",
]


def _text(rel: str) -> str:
    return re.sub(r"\s+", " ", (REPO_ROOT / rel).read_text(encoding="utf-8"))


@pytest.mark.parametrize("rel", sorted(NEEDLES))
def test_text_says_the_generator_writes_there(rel):
    """T1: the new sentence is in the file, and no wording left says a seat writes there."""
    text = _text(rel)
    for needle in NEEDLES[rel]:
        assert needle in text, f"{rel}: missing: {needle}"
    for pattern in OLD:
        assert not re.search(pattern, text, re.IGNORECASE), f"{rel}: old wording: {pattern}"


def test_every_listed_text_is_covered():
    """T1: the needle table names the fourteen kit texts (the guidance files counted apart)."""
    assert len(NEEDLES) == 14
    for rel in NEEDLES:
        assert Path(REPO_ROOT / rel).is_file(), rel


def test_firewall_render_is_unchanged():
    """T2: the shipped .agentignore renders to the golden rules, byte for byte (the deny stays)."""
    shipped = (REPO_ROOT / ".agentignore").read_text(encoding="utf-8")
    rendered = json.dumps(hyper_firewall.render_claude(shipped), indent=2) + "\n"
    assert rendered == GOLDEN.read_text(encoding="utf-8")
    deny = json.loads(rendered)["permissions"]["deny"]
    assert "Edit(/tests/candidate_outputs/**)" in deny
    assert "Read(/tests/candidate_outputs/**)" in deny
