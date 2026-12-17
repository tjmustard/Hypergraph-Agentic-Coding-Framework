"""Each row of the pull-request page's "When something goes wrong" table is pinned (B77).

`dev/tests/skills/test_pull_request_text.py` says that every row names real commands and that a
few rows name the ones they must. This test pins all 18 rows: for each, the set of `hyper_pr`
commands it tells the reader to run, written out below. A verb dropped from one row, or added to
one, fails here and names the row. The page is read, never changed, and nothing runs.
"""

from __future__ import annotations

import re

from conftest import REPO_ROOT

PAGE = REPO_ROOT / "docs" / "PULL_REQUESTS.md"
HEADING = "## When something goes wrong"
SPAN = re.compile(r"`([^`\n]+)`")
REVIEW = ("review-template", "apply-review")

# What you see -> the commands the row runs, in the words the page uses: a verb, with its option.
ROWS = {
    "A pull request was refused or abandoned": {"abandon"},
    "You merged, and did not run `land`": {"land"},
    "`land` says commits or edits are in the way of local main": {"land"},
    "`land` was killed": {"land"},
    "`land` names a conflict after main moved": {"review-template", "apply-review", "open"},
    "Between the two pull requests, a record is marked as waiting": {"lore"},
    "`lore` was killed, or its push failed": {"lore"},
    "You decided on the lore branch and did not finish": {"lore"},
    "Main moved after you started the lore branch": {"lore --decide"},
    "A second code pull request landed while the lore one is open": {"lore"},
    "The lore pull request needs a newer main": {"lore"},
    "The lore pull request was refused for good": {"abandon", "lore"},
    "`abandon` of a lore branch refuses and lists decisions": {"abandon --drop-decisions"},
    "The code pull request was reverted while its lore waits": {"abandon", "lore"},
    "The lore pull request was merged, squashed or rebased": {"land"},
    "A decision was added after the lore pull request was squashed": {
        "abandon --drop-decisions",
        "lore",
        "lore --decide",
    },
    "Someone edited lore by hand on main": {"abandon", "lore"},
    "Two clones each made a lore branch": {"abandon", "lore"},
}


def rows_of(text: str) -> list[tuple[str, str]]:
    """(what you see, what you run) for each row of the first table after the heading."""
    after = text.split(HEADING, 1)[1]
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


def commands_of(cell: str) -> set[str]:
    """The `hyper_pr.py` verbs (with their `--` options) and review verbs that a cell names."""
    found = set()
    for span in SPAN.findall(cell):
        words = re.sub(r"<[^>]*>", "x", span).split()
        if words[0] == "hyper_pr.py":
            found.add(" ".join([words[1], *[w for w in words[2:] if w.startswith("--")]]))
        elif words[0] in REVIEW:
            found.add(words[0])
        elif span in ("land", "lore", "abandon"):  # "the command `land` printed"
            found.add(span)
    return found


def differences(text: str) -> list[str]:
    """Each row whose commands are not the pinned ones, and each row that is missing or extra."""
    got = {seen: commands_of(run) for seen, run in rows_of(text)}
    bad = [
        f"{seen}: has {sorted(got[seen])}, pinned {sorted(ROWS[seen])}"
        for seen in ROWS
        if seen in got and got[seen] != ROWS[seen]
    ]
    bad += [f"{seen}: not on the page" for seen in ROWS if seen not in got]
    bad += [f"{seen}: not pinned" for seen in got if seen not in ROWS]
    return bad


def test_every_row_of_the_table_runs_exactly_the_pinned_commands() -> None:
    """B77: the 18 rows, one by one, each with its pinned set."""
    text = PAGE.read_text(encoding="utf-8")
    assert len(rows_of(text)) == 18 and len(ROWS) == 18
    assert differences(text) == []


def test_a_page_with_one_verb_dropped_from_one_row_fails_the_pin() -> None:
    """MPAGEVERB: `abandon` taken out of the "two clones" row is named, and only that row."""
    text = PAGE.read_text(encoding="utf-8")
    row = "`hyper_pr.py abandon <lore branch>` in the second clone, then "
    assert text.count(row) == 1
    bad = differences(text.replace(row, ""))
    assert len(bad) == 1 and bad[0].startswith("Two clones each made a lore branch: "), bad


def test_a_page_with_a_verb_added_to_a_row_fails_the_pin() -> None:
    """The pin works both ways: a command added to a row is a difference too."""
    text = PAGE.read_text(encoding="utf-8")
    old = "| You merged, and did not run `land` | `hyper_pr.py land` |"
    assert text.count(old) == 1
    bad = differences(text.replace(old, old[:-1] + ", `hyper_pr.py lore` |"))
    assert len(bad) == 1 and bad[0].startswith("You merged, and did not run `land`: "), bad
