"""The shipped phone recipe names roles only (OPR.99.0.25.9 MR 6 and 7)."""

from __future__ import annotations

import re

from conftest import REPO_ROOT

# No home or system path, socket, host address or terminal-multiplexer socket flag.
HOST_VALUES = re.compile(r"(?:/(?:home|Users|tmp|run|var|etc)/|~/|\.sock\b|tmux -[SL]\b|@)")


def part(name: str, heading: str) -> str:
    """The body of one `### <heading>` section of a shipped file."""
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    found = re.search(rf"^### {heading}\n(.*?)(?=^##|\Z)", text, re.M | re.S)
    assert found, f"{name}: no '### {heading}'"
    return found.group(1)


def test_lore_md_phone_section_is_roles_only() -> None:
    """The heading exists, gives both paste blocks and holds no host value."""
    body = part("docs/Lore.md", "Approving from your phone")
    flat = " ".join(body.split())
    for needle in ("outside any rig", "Show the diff and stop.", "/hyper-lore-approve <ID>"):
        assert needle in flat, needle
    assert not HOST_VALUES.search(body)


def test_ops_lore_section_is_short_and_points_to_the_recipe() -> None:
    """At most 12 lines; the optional key and the pointer, no value."""
    body = part("openrig/hacf/OPS.md", "Lore approval").strip()
    assert len(body.splitlines()) <= 12
    for needle in ("lore_desk.session", "Approving from your phone"):
        assert needle in " ".join(body.split()), needle
    assert not HOST_VALUES.search(body)
