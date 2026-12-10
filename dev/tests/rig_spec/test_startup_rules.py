"""Every hacf role's delivered start-up set carries the required rules (v064-context OPR.99.0.8.5).

The delivered set of a profile is what the rig spec hands that seat at launch: the rig's
`culture_file` (CULTURE.md), its shared start-up files in rig.yaml order (startup/context.md,
startup/protocol.md), the member's own start-up files (the lead's startup/lead-first-move.md) and
the profile's role file from agents/hacf/agent.yaml. Each REQUIRED pattern is the exact phrase the
source file uses; only runs of whitespace are collapsed, because the files wrap their lines. A
trim (slice OPR.99.0.8.6) that drops a phrase fails here with the role and the rule's name.
"""

from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RIG_DIR = REPO_ROOT / "openrig" / "hacf"
sys.path.insert(0, str(REPO_ROOT / ".agents" / "scripts"))

import hyper_licences  # noqa: E402  (the one source of the licence-first lines)

# (name, exact phrase, where it lives today)
REQUIRED = [
    (
        "footer-line-1",
        "Agentic-Assistant: OpenRig (Claude Code harness) · model",
        "CULTURE.md",
    ),
    ("footer-line-2", "Agentic-Framework: HACF v", "CULTURE.md"),
    (
        "no-co-author",
        "Never add a Claude or Anthropic co-author trailer",
        "CULTURE.md",
    ),
    (
        "push-only-with-the-person",
        "never push or publish without the person's own word for that specific work",
        "startup/protocol.md",
    ),
    (
        "no-secrets",
        "Never print, log or commit a secret (a token, a key, a password or an .env value).",
        "CULTURE.md",
    ),
    ("no-no-verify", "Never `--no-verify` a commit or `-n` a hook.", "startup/protocol.md"),
    ("no-ask-user-question", "Never use `AskUserQuestion`", "startup/protocol.md"),
    ("no-git-add-all", "never runs `git add -A` or `git add .`", "startup/protocol.md"),
    # P25 (lead ruling, v064-context .7): the lore rule is back in CULTURE.md
    (
        "lore-propose-only",
        "Seats propose lore and never approve or reject it; the person approves it with "
        "`/hyper-lore-approve`.",
        "CULTURE.md",
    ),
    (
        "record-before-idle",
        "a seat records its work (a row, NOTES or a handoff) before it goes idle",
        "startup/protocol.md",
    ),
    (
        "licence-first",
        "Don't look at any code unless the license is confirmed safe first.",
        "CULTURE.md",
    ),
]


def squash(text: str) -> str:
    """Collapse each run of whitespace to one space."""
    return re.sub(r"\s+", " ", text)


def delivered_files(role: str) -> list[Path]:
    """The files the rig spec delivers to a seat of this profile, in delivery order."""
    rig = yaml.safe_load((RIG_DIR / "rig.yaml").read_text(encoding="utf-8"))
    files = [RIG_DIR / rig["culture_file"]]
    files += [RIG_DIR / f["path"] for f in rig["startup"]["files"]]
    member = next(m for pod in rig["pods"] for m in pod["members"] if m["profile"] == role)
    files += [RIG_DIR / f["path"] for f in (member.get("startup") or {}).get("files") or []]
    agent_dir = RIG_DIR / member["agent_ref"].split(":", 1)[1]
    agent = yaml.safe_load((agent_dir / "agent.yaml").read_text(encoding="utf-8"))
    files += [agent_dir / f["path"] for f in agent["profiles"][role]["startup"]["files"]]
    return files


def delivered_text(role: str) -> str:
    """The delivered set of a profile as one whitespace-collapsed text."""
    return squash("\n".join(p.read_text(encoding="utf-8") for p in delivered_files(role)))


def missing_rules(text: str) -> list[str]:
    """The names of the REQUIRED rules whose phrase is not in text."""
    return [name for name, phrase, _where in REQUIRED if squash(phrase) not in text]


ROLES = list(
    yaml.safe_load((RIG_DIR / "agents" / "hacf" / "agent.yaml").read_text(encoding="utf-8"))[
        "profiles"
    ]
)


def test_culture_has_the_licence_first_section() -> None:
    """CULTURE.md states the licence-first rule: the sentence, the safe lists and the scope."""
    text = (RIG_DIR / "CULTURE.md").read_text(encoding="utf-8")
    # v0.6.14: the heading is renamed (the rule now covers data); a named deliberate change.
    assert "\n## Licence first for third-party code and data\n" in text
    assert "Don't look at any code unless the license is confirmed safe first." in text
    # B31: the three bullets are rendered from safe_licences.yml, not pinned here as literals.
    for line in (
        hyper_licences.culture_safe_line(),
        hyper_licences.culture_data_line(),
        hyper_licences.culture_not_safe_line(),
    ):
        assert f"\n{line}\n" in text
    assert "\nIt covers data too: " in text
    assert "whoever wrote it" in text and "not safe until the person says otherwise" in text


def test_the_licence_bullets_are_not_pinned_as_literals() -> None:
    """B31: a change to safe_licences.yml must not need a hand edit of this file."""
    source = inspect.getsource(test_culture_has_the_licence_first_section)
    for literal in ("Zlib", "PSF-2.0", "Unlicense", "Commons Clause", "CC BY 4.0"):
        assert literal not in source, literal


def test_seven_profiles_and_eleven_rules() -> None:
    """The table names 11 rules (the licence rule is last) and the rig has the 7 HACF profiles."""
    assert len(REQUIRED) == 11 and len({r[0] for r in REQUIRED}) == 11
    assert ROLES == ["lead", "architect", "red-team", "resolve", "execute", "audit", "scribe"]


def test_lead_set_has_lead_first_move() -> None:
    """Only the lead's delivered set holds lead-first-move.md."""
    assert RIG_DIR / "startup" / "lead-first-move.md" in delivered_files("lead")
    for role in ROLES[1:]:
        assert RIG_DIR / "startup" / "lead-first-move.md" not in delivered_files(role)
    for role in ROLES:
        files = delivered_files(role)
        assert files[:3] == [
            RIG_DIR / "CULTURE.md",
            RIG_DIR / "startup" / "context.md",
            RIG_DIR / "startup" / "protocol.md",
        ]
        assert files[-1].parent.name == "guidance" and all(f.is_file() for f in files)


def _params():
    for role in ROLES:
        for name, phrase, where in REQUIRED:
            yield pytest.param(role, name, phrase, where, id=f"{role}-{name}")


@pytest.mark.parametrize(("role", "name", "phrase", "where"), list(_params()))
def test_rule_in_delivered_set(role: str, name: str, phrase: str, where: str) -> None:
    """Each role's delivered start-up set carries each required rule, word for word."""
    assert squash(phrase) in delivered_text(role), (
        f"role {role}: required rule {name!r} missing (expected in {where})"
    )


def test_a_dropped_rule_is_named() -> None:
    """Removing one phrase from a delivered set reports exactly that rule."""
    text = delivered_text("execute")
    phrase = squash(dict((n, p) for n, p, _w in REQUIRED)["no-no-verify"])
    assert phrase in text
    assert "no-no-verify" in missing_rules(text.replace(phrase, ""))
    assert "no-no-verify" not in missing_rules(text)


def test_protocol_and_guidance_follow_the_routing_config() -> None:
    """OPR.99.0.14.5: routing resolves first, discovery stays as rule and fallback, rows tag."""
    raw = (RIG_DIR / "startup" / "protocol.md").read_text(encoding="utf-8")
    text = squash(raw)
    for phrase in (
        'seat-config.py" resolve --section routing --json',
        "discover",
        "rig ps --nodes --rig kernel --json",
        "rig gateway human list --json",
        "When the command fails or prints no JSON, use the discovery steps",
        "canonicalSessionName",
    ):
        assert phrase in text, phrase
    blocks = re.findall(r"```sh\n(.*?)```", raw, re.S)
    creates = [b for b in blocks if "rig queue create" in b]
    assert len(creates) == 2 and all("--tags " in b for b in creates), creates
    for name in ("lead.md", "architect.md"):
        path = RIG_DIR / "agents" / "hacf" / "guidance" / name
        assert "resolve --section routing" in squash(path.read_text(encoding="utf-8")), name


def test_step_7_says_what_to_do_without_a_challenge() -> None:
    """OPR.99.0.22.8 MR 3: startup step 7 covers a start-up text with no startup-proof challenge."""
    text = (RIG_DIR / "startup" / "context.md").read_text(encoding="utf-8")
    step = re.search(r"^7\. .*?(?=\n\n)", text, re.M | re.S)
    assert step, "context.md has no step 7"
    assert (
        "If your startup text carries no such challenge, say so in your first report instead."
        in squash(step.group(0))
    )


def test_lead_lore_row_names_the_lore_session_and_two_paste_blocks() -> None:
    """OPR.99.0.25.9 MR 8: roles only; the section names no session, socket or host."""
    text = (RIG_DIR / "agents" / "hacf" / "guidance" / "lead.md").read_text(encoding="utf-8")
    found = re.search(r"^## Lore\n.*?(?=^## )", text, re.M | re.S)
    assert found, "lead.md has no Lore section"
    lore = squash(found.group(0))
    for needle in (
        "the project's lore session (`lore_desk.session` in the host config, else ask the "
        "operator)",
        "Show the diff and stop.",
        "/hyper-lore-approve <ID>",
    ):
        assert needle in lore, needle
    for pattern in ("@", "/tmp/", ".sock", "tmux -S"):
        assert pattern not in lore, pattern


def test_slice_row_tag_contract() -> None:
    """OPR.99.0.25.7: the tags the guard reads; `slice:` takes the SPEC id, never a directory."""
    for name in ("startup/protocol.md", "agents/hacf/guidance/lead.md"):
        text = squash((RIG_DIR / name).read_text(encoding="utf-8"))
        assert "--tags mission:<mission>,slice:<id>" in text, name
        assert '--tags "mission:<mission>,slice:<SPEC id>"' in text, name
        assert "a directory-name tag is unreadable" in text, name
    for name in ("startup/protocol.md", "agents/hacf/guidance/lead.md", "OPS.md"):
        text = (RIG_DIR / name).read_text(encoding="utf-8")
        assert not re.search(r"slice:(<NN|[0-9]{2}-)", text), name


def test_ops_guard_section() -> None:
    """OPR.99.0.25.7: OPS.md documents the guard's per-seat rule before the host operations."""
    text = (RIG_DIR / "OPS.md").read_text(encoding="utf-8")
    heading = "## The context guard and a dirty tree (v0.6.12)\n"
    assert heading in text and text.index(heading) < text.index("## Host operations\n")
    section = squash(text.split(heading, 1)[1].split("\n## ", 1)[0])
    for needle in (
        "ownership unknown (",
        "before it goes idle",
        "a directory-name tag is unreadable",
    ):
        assert needle in section, needle
    assert "blocked is durable" not in section


def test_readme_guard_rule_is_per_seat() -> None:
    """OPR.99.0.25.7: the rig README no longer says that any dirt blocks every seat."""
    text = squash((RIG_DIR / "README.md").read_text(encoding="utf-8"))
    assert "blocks **every** seat, because the rig's seats work in all of them" not in text
