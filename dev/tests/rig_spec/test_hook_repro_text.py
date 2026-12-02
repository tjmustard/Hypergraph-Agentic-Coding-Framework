"""red-team.md and OPS.md teach reproducing a hook finding without a commit or push (MR 9d).

OPR.99.0.19.7, P119 residue 2. The `git commit*` and `git push*` bans stay; the supported route is
to run the hook script directly in a scratch repository and read its exit code.
"""

from __future__ import annotations

from test_roles import OPS, RIG

RED_TEAM = RIG / "agents" / "hacf" / "guidance" / "red-team.md"
PRE_PUSH = (
    "printf '%s %s %s %s\\n' refs/stash <sha> refs/heads/leak "
    "0000000000000000000000000000000000000000 | .agents/scripts/pre-push origin <bare>"
)
PRE_COMMIT = ".agents/scripts/pre-commit"
TREE = "`Bash(git commit*)` also matches `git commit-tree`"


def squash(text: str) -> str:
    """The text with every run of whitespace as one space, so line wrapping does not matter."""
    return " ".join(text.split())


def missing(text: str, *needles: str) -> list[str]:
    """The needles the text lacks, wrapping aside."""
    flat = squash(text)
    return [n for n in needles if squash(n) not in flat]


def test_red_team_md_holds_the_paragraph_with_both_commands_and_the_commit_tree_note() -> None:
    """A "Reproducing hook findings" section with the pre-push line, pre-commit and the note."""
    text = RED_TEAM.read_text(encoding="utf-8")
    assert "## Reproducing hook findings" in text
    section = text.split("## Reproducing hook findings", 1)[1].split("\n## ", 1)[0]
    assert missing(section, PRE_PUSH, PRE_COMMIT, "git add", TREE) == []
    assert "The `git commit*` and `git push*` bans stay" in squash(section)


def test_ops_md_holds_the_two_hook_direct_examples() -> None:
    """OPS.md's line on the commit ban carries the pre-push and pre-commit examples."""
    text = OPS.read_text(encoding="utf-8")
    pre_commit = f"`pre-commit`: `git add` in the scratch repository, then run `{PRE_COMMIT}`"
    assert missing(text, PRE_PUSH, pre_commit) == []
