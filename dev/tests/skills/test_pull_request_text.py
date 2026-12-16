"""The pull-request page and the seats' text name commands that exist (v0617 slice 12, T2 and T3).

The text is prose, so the checks read it: every command line in `docs/PULL_REQUESTS.md` and in
the changed skills and guidance goes through the parser of the script it names, and every row of
the page's table of what to run names only commands that exist. Nothing here writes inside the
repository, and `hyper_pr.py` is only ever parsed, in a directory that is no git work tree.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from conftest import REPO_ROOT

SCRIPTS = REPO_ROOT / ".agents" / "scripts"
PAGE = REPO_ROOT / "docs" / "PULL_REQUESTS.md"
VERBS = {"open", "abandon", "status", "land", "lore", "check"}
GUIDANCE = REPO_ROOT / "openrig" / "hacf" / "agents" / "hacf" / "guidance"
CHANGED = (
    REPO_ROOT / ".agents" / "skills" / "hyper-publish" / "SKILL.md",
    REPO_ROOT / ".agents" / "skills" / "hyper-lore-approve" / "SKILL.md",
    REPO_ROOT / ".agents" / "skills" / "hyper-audit" / "SKILL.md",
    GUIDANCE / "lead.md",
    GUIDANCE / "scribe.md",
    GUIDANCE / "audit.md",
    REPO_ROOT / "openrig" / "hacf" / "startup" / "protocol.md",
)
SPAN = re.compile(r"`([^`\n]+)`")
COMMAND = re.compile(r"^(?:python3 \.agents/scripts/)?(hyper_pr|hyper_ledger|hyper_lore)\.py( .+)$")
NOT_A_GIT_TREE = "this is not inside a git work tree"


def commands(text: str, *, only_lines_with: tuple[str, ...] = ()) -> list[str]:
    """The code spans (and fenced lines) that start with a script, placeholders made concrete."""
    found = []
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
            continue
        if only_lines_with and not any(word in line for word in only_lines_with):
            continue
        spans = [line.strip()] if fenced else SPAN.findall(line)
        for span in spans:
            if COMMAND.match(span) and "…" not in span and "|" not in span:
                found.append(re.sub(r"<[^>]*>", "x", span))
    return found


def parse(command: str, capsys: pytest.CaptureFixture[str]) -> int:
    """0 when the real parser takes the command; 2 when it is a usage error."""
    match = COMMAND.match(command)
    assert match, command
    script, rest = match.group(1), (match.group(2) or "").split()
    sys.path.insert(0, str(SCRIPTS))
    try:
        if script == "hyper_pr":
            import hyper_pr

            code = hyper_pr.main(rest)
            out = capsys.readouterr()
            # run where no git work tree is: a parsed command is refused for that, never run
            return 0 if code == hyper_pr.EXIT_REFUSED and NOT_A_GIT_TREE in out.err else 2
        module = __import__(script)
        try:
            module.build_parser().parse_args(rest)
        except SystemExit:
            return 2
        return 0
    finally:
        sys.path.remove(str(SCRIPTS))


@pytest.fixture
def outside_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A directory with no git work tree above it, and no seat variable."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    return tmp_path


def test_t2_the_parser_check_bites(outside_git: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """T2: a line the real parser rejects is rejected here, and a good one is not."""
    assert parse("hyper_pr.py land", capsys) == 0
    assert parse("hyper_pr.py land --force", capsys) == 2
    assert parse("hyper_pr.py abandon", capsys) == 2
    assert parse("python3 .agents/scripts/hyper_ledger.py change-files status", capsys) == 0
    assert parse("python3 .agents/scripts/hyper_ledger.py change-files sideways", capsys) == 2


def test_t2_every_command_line_of_the_page_and_the_changed_text_parses(
    outside_git: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """T2: no command that a person or a seat is told to run is a usage error."""
    lines = commands(PAGE.read_text(encoding="utf-8"))
    assert {"hyper_pr.py open x", "hyper_pr.py land", "hyper_pr.py lore --decide"} <= set(lines)
    assert "python3 .agents/scripts/hyper_ledger.py change-files on" in lines, lines
    for path in CHANGED:
        text = path.read_text(encoding="utf-8")
        lines += commands(text, only_lines_with=("hyper_pr.py", "change-files"))
    bad = [line for line in sorted(set(lines)) if parse(line, capsys) != 0]
    assert bad == [], bad


def table_rows(text: str, heading: str) -> list[tuple[str, str]]:
    """(what you see, what you run) for each row of the first table after `heading`."""
    after = text.split(heading, 1)[1]
    rows = []
    started = False
    for line in after.splitlines():
        if line.startswith("|"):
            started = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and not set(cells[0]) <= {"-", " "} and cells[0] != "What you see":
                rows.append((cells[0], "|".join(cells[1:])))
        elif started:
            break
    return rows


def named(cell: str) -> set[str]:
    """The commands a cell names: `hyper_pr.py <verb> [option]` and the review verbs."""
    found = set()
    for span in SPAN.findall(cell):
        if span.startswith("hyper_pr.py "):
            words = re.sub(r"<[^>]*>", "x", span).split()
            assert words[1] in VERBS, span
            found.add(" ".join([words[1], *[w for w in words[2:] if w.startswith("--")]]))
        elif span.split()[0] in ("review-template", "apply-review"):
            found.add(span.split()[0])
        elif span in ("land", "lore", "abandon"):
            found.add(span)
    return found


def test_t3_the_page_has_a_row_for_every_state_and_each_names_a_real_command() -> None:
    """T3: each row says what to run, in commands that exist; the safe pair is stated first."""
    text = PAGE.read_text(encoding="utf-8")
    assert "When unsure, run `land`, then `lore`. Both are safe to repeat." in text
    rows = table_rows(text, "## When something goes wrong")
    assert len(rows) == 18, [r[0] for r in rows]
    for seen, run in rows:
        assert named(run) or "nothing" in run or "reject it in a lore pull request" in run, (
            seen,
            run,
        )
    by_state = {seen: named(run) for seen, run in rows}
    needs = {
        "You merged, and did not run `land`": {"land"},
        "`land` names a conflict after main moved": {"review-template", "apply-review", "open"},
        "Between the two pull requests, a record is marked as waiting": {"lore"},
        "Main moved after you started the lore branch": {"lore --decide"},
        "The lore pull request was refused for good": {"abandon", "lore"},
        "`abandon` of a lore branch refuses and lists decisions": {"abandon --drop-decisions"},
        "The lore pull request was merged, squashed or rebased": {"land"},
    }
    for state, wanted in needs.items():
        assert state in by_state, state
        assert wanted <= by_state[state], (state, wanted, by_state[state])
    every = set().union(*by_state.values())
    expected = {"land", "lore", "lore --decide", "abandon", "abandon --drop-decisions"}
    assert expected <= every and {"review-template", "apply-review"} <= every, every
