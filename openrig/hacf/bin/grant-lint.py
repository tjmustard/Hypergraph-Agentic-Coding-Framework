#!/usr/bin/env python3
"""grant-lint.py: check every per-run grant of a run record against its queue row.

    grant-lint.py <run-record> [--json]

This is a consistency check; it cannot prove that a person answered. A seat can write a queue
answer or a relay row too, so a line that passes only matches its row. It is not a security
boundary.

Every non-blank line under `## Per-run grants` (read as bin/brief.sh copies it) is one grant:
a `- ` line that carries `row <qitem-id>` and the person's words in straight double quotes.
Several quoted spans must all match. A line holding the token SPENT is a spent grant.

A line passes when `rig queue show <id> --full --json` resolves the row and every quoted span
appears byte for byte either

  - in a string value under the row's humanAnswers or answers, in any state; or
  - in the row's body, when the row is a routing relay's: its sourceSession is the question
    destination that this kit's `seat-config.py resolve --section routing` gives (under
    discover, the running advisor.lead seat on the kernel rig), its tags hold the routing's
    answer tag or tj-answer, and its state is done or handed-off.

The body is read only when all three relay conditions hold. This tool runs `rig` with read
verbs only and writes nothing.

Exit 0 when every line passes, or the section is absent or blank. Exit 1 when a line fails,
with one line per failure. Exit 2 on a usage error or an unreadable record. --json prints
{"lines": [{"text", "row", "ok", "reason"}]}.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

HEADING = "## Per-run grants"
QUOTED = re.compile(r'"([^"]*)"')
ROW_ID = re.compile(r"(?<![\w-])row (qitem-[A-Za-z0-9_-]+)")
SPENT = re.compile(r"\bSPENT\b")
FINAL_STATES = ("done", "handed-off")  # any other row's body can still change
DEFAULT_ANSWER_TAG = "hacf:answer"
RELAY_TAG = "tj-answer"
TIMEOUT = 60  # seconds, for each command


def grant_lines(text: str) -> list[tuple[int, str]]:
    """The (file line number, line) of each non-blank line in the grants section.

    The same lines bin/brief.sh's awk copies: split on newline only, from an exact heading
    to the next `## ` heading.
    """
    out, on = [], False
    for number, line in enumerate(text.split("\n"), 1):
        if line == HEADING:
            on = True
        elif on and line.startswith("## "):
            break
        elif on and line.strip(" \t\r\f\v"):
            out.append((number, line))
    return out


def run_json(argv: list[str]):
    """The command's stdout as JSON, or None when it cannot run, fails or prints no JSON."""
    try:
        done = subprocess.run(argv, capture_output=True, timeout=TIMEOUT, check=False)
        if done.returncode != 0:
            return None
        return json.loads(done.stdout.decode("utf-8"))
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        return None


@lru_cache(maxsize=None)
def relay() -> tuple[str, str] | None:
    """(relay session, answer tag) from this kit's routing; None when there is no relay."""
    resolver = Path(__file__).resolve().parent / "seat-config.py"
    doc = run_json(
        [sys.executable, "-B", str(resolver), "resolve", "--section", "routing", "--json"]
    )
    try:
        routing = doc["routing"]
        destination = routing["question.destination"]["value"]
        tag = (routing.get("tags") or {}).get("value", {}).get("answer") or DEFAULT_ANSWER_TAG
        session = destination.get("session")
        if not session and destination.get("rule") == "discover":
            session = advisor()
    except (KeyError, TypeError, AttributeError):
        return None
    return (session, tag) if isinstance(session, str) and session else None


def advisor() -> str | None:
    """The address of the one running advisor.lead seat on the kernel rig, if there is one."""
    nodes = run_json(["rig", "ps", "--nodes", "--rig", "kernel", "--json"])
    if not isinstance(nodes, list):
        return None
    found = [
        n.get("canonicalSessionName")
        for n in nodes
        if isinstance(n, dict)
        and n.get("logicalId") == "advisor.lead"
        and n.get("sessionStatus") == "running"
    ]
    return found[0] if len(found) == 1 else None


def string_leaves(value):
    """Every string value (never a key) nested in a JSON value."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def check_row(row_id: str, quotes: list[str]) -> str | None:
    """None when every quote matches the row, else the failure reason."""
    row = run_json(["rig", "queue", "show", row_id, "--full", "--json"])
    if not isinstance(row, dict) or row.get("qitemId") != row_id:
        return f"fail: row {row_id} unresolved"
    leaves = list(string_leaves([row.get("humanAnswers"), row.get("answers")]))
    if all(any(quote in leaf for leaf in leaves) for quote in quotes):
        return None
    mismatch = f"fail: quoted choice not in row {row_id}'s recorded answer"
    found = relay()
    tags = row.get("tags")
    if found is None or row.get("sourceSession") != found[0]:
        return mismatch
    if not isinstance(tags, list) or not (found[1] in tags or RELAY_TAG in tags):
        return mismatch
    state = row.get("state")
    if state not in FINAL_STATES:
        return f"fail: relay row {row_id} is {state or 'unknown'}, not final"
    body = row.get("body")
    if isinstance(body, str) and all(quote in body for quote in quotes):
        return None
    return mismatch


def check_line(line: str) -> tuple[str | None, str | None]:
    """(row id or None, failure reason or None) for one grant line."""
    if not line.startswith("- "):
        return None, "fail: not a '- ' grant line"
    # a row id is looked for outside the person's words
    ids = list(dict.fromkeys(ROW_ID.findall(QUOTED.sub(" ", line))))
    row_id = ids[0] if ids else None
    quotes = QUOTED.findall(line)
    if row_id is None:
        return None, "fail: no row id"
    if line.count('"') % 2 or not quotes or not all(q.strip() for q in quotes):
        return row_id, "fail: no quoted choice"
    if SPENT.search(line):
        return row_id, "fail: spent"
    if len(ids) > 1:
        return row_id, "fail: more than one row id"
    return row_id, check_row(row_id, quotes)


def main(argv: list[str]) -> int:
    """Run the CLI and return its exit code."""
    parser = argparse.ArgumentParser(
        prog="grant-lint.py",
        description="Check each per-run grant against its queue row. A consistency check; "
        "it cannot prove that a person answered.",
    )
    parser.add_argument("record", metavar="run-record")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)  # argparse exits 2 with the usage line
    try:
        text = Path(args.record).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"grant-lint.py: cannot read {args.record}: {type(error).__name__}\n")
        return 2
    results = []
    for number, line in grant_lines(text):
        row_id, reason = check_line(line)
        ok = reason is None
        results.append(
            {
                "number": number,
                "text": line,
                "row": row_id,
                "ok": ok,
                "reason": f"matches its row {row_id}" if ok else reason,
            }
        )
    if args.json:
        keys = ("text", "row", "ok", "reason")
        print(json.dumps({"lines": [{k: r[k] for k in keys} for r in results]}, indent=2))
    else:
        for r in results:  # a line is named by its number: a failing grant is never echoed
            print(f"line {r['number']}: {r['reason']}")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
