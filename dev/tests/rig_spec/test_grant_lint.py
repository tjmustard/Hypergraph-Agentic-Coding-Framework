"""openrig/hacf/bin/grant-lint.py checks each per-run grant against its queue row (OPR.99.0.17.4).

It is a consistency check; it cannot prove that a person answered. No network and no real `rig`:
a fake `rig` on a temp PATH answers only the read verbs the lint uses, with the lint's own flags,
and logs every call. The row shapes were recorded from `rig queue show <id> --full --json`
(field names and types only); every value here is synthetic.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
KIT = REPO_ROOT / "openrig" / "hacf"
LINT = KIT / "bin" / "grant-lint.py"
ADVISOR = "advisor-lead@kernel"
ROW = "qitem-20990101000000-aaaaaaaaaaaaaaaa"
ROW2 = "qitem-20990101000000-bbbbbbbbbbbbbbbb"
SECRET = "SYNTHETIC-BODY-MARKER"

FAKE_RIG = """#!{python}
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
with open(os.path.join(d, "argv.log"), "a") as f:
    f.write(json.dumps(argv) + "\\n")
if argv[:2] == ["queue", "show"] and argv[3:] == ["--full", "--json"]:
    path = os.path.join(d, argv[2] + ".json")
    if os.path.exists(path):
        sys.stdout.write(open(path).read())
        sys.exit(0)
    sys.stderr.write("not found\\n")
    sys.exit(1)
if argv == ["ps", "--nodes", "--rig", "kernel", "--json"]:
    path = os.path.join(d, "ps.json")
    sys.stdout.write(open(path).read() if os.path.exists(path) else "[]")
    sys.exit(0)
if argv == ["whoami", "--json"]:
    print('{{"identity": {{"rigName": "hacf"}}}}')
    sys.exit(0)
sys.exit(97)
"""


def _row(row_id: str = ROW, **over) -> dict:
    """A synthetic row in the recorded `queue show --full --json` shape."""
    row = {
        "qitemId": row_id,
        "state": "done",
        "sourceSession": "orch-lead@hacf",
        "destinationSession": "someone@external",
        "tags": [],
        "body": "synthetic body",
        "answers": [],
        "answersFrom": "this-daemon",
        "humanAnswers": None,
    }
    row.update(over)
    return row


def _answer(text: str) -> list:
    return [
        {
            "at": "2099-01-01T00:00:00.000Z",
            "by": "someone@external",
            "episode": None,
            "qitemId": ROW,
            "recordedIdentity": {"principal": "synthetic", "provenance": "synthetic"},
            "text": text,
        }
    ]


def _relay(body: str, **over) -> dict:
    fields = {"sourceSession": ADVISOR, "tags": ["tj-answer"], "body": body}
    fields.update(over)
    return _row(**fields)


class Rig:
    """A fake `rig` on a temp PATH, and a run record beside it."""

    def __init__(self, tmp_path: Path, advisor: str | None = ADVISOR) -> None:
        """Write the fake `rig`; by default a running advisor.lead seat is listed."""
        self.dir = tmp_path / "fakebin"
        self.dir.mkdir()
        script = self.dir / "rig"
        script.write_text(FAKE_RIG.format(python=sys.executable))
        script.chmod(0o755)
        self.record = tmp_path / "current-run.md"
        self.env = {
            "HOME": str(tmp_path),
            "PATH": os.pathsep.join([str(self.dir), "/usr/bin", "/bin"]),
            "LC_ALL": "C.UTF-8",
        }
        if advisor:
            self.ps(advisor)

    def ps(self, session: str, status: str = "running", logical: str = "advisor.lead") -> None:
        """Set the one kernel node the fake `rig ps` lists."""
        node = {"logicalId": logical, "canonicalSessionName": session, "sessionStatus": status}
        (self.dir / "ps.json").write_text(json.dumps([node]))

    def add(self, row: dict) -> None:
        """Serve this row from `queue show`."""
        (self.dir / (row["qitemId"] + ".json")).write_text(json.dumps(row))

    def grants(self, *lines: str) -> Path:
        """Write a run record whose grants section holds these lines."""
        text = ["# Current run", "- Feature: demo", "", "## Per-run grants", *lines, ""]
        text += ["## Environment", '- NOT_A_GRANT=1 "x"']
        self.record.write_text("\n".join(text) + "\n")
        return self.record

    def run(self, *args: str, lint: Path = LINT) -> subprocess.CompletedProcess:
        """Run the lint with these arguments."""
        return subprocess.run(
            [sys.executable, "-B", str(lint), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def lint(self, *lines: str, lint: Path = LINT) -> dict:
        """Lint these grant lines; return the --json document with the exit code."""
        result = self.run(str(self.grants(*lines)), "--json", lint=lint)
        doc = json.loads(result.stdout)
        doc["exit"] = result.returncode
        return doc

    def calls(self) -> list:
        """Every argv the fake `rig` received."""
        log = self.dir / "argv.log"
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    """A fake rig with a running advisor."""
    return Rig(tmp_path)


def _grant(quote: str = "go ahead", row: str = ROW) -> str:
    return f'- autonomous run: "{quote}" (row {row})'


def _assert_ok(doc: dict, row: str = ROW) -> None:
    assert doc["exit"] == 0, doc
    assert [(x["row"], x["ok"], x["reason"]) for x in doc["lines"]] == [
        (row, True, f"matches its row {row}")
    ]


def _assert_fail(doc: dict, reason: str) -> None:
    assert doc["exit"] == 1, doc
    assert [(x["ok"], x["reason"]) for x in doc["lines"]] == [(False, reason)]


MISMATCH = f"fail: quoted choice not in row {ROW}'s recorded answer"


def test_valid_human_answers_row(rig: Rig) -> None:
    """A quote in a humanAnswers value passes."""
    rig.add(_row(humanAnswers={"range": "go ahead"}))
    _assert_ok(rig.lint(_grant()))


def test_valid_answers_row(rig: Rig) -> None:
    """A quote inside an answers value passes."""
    rig.add(_row(answers=_answer("yes, go ahead today")))
    _assert_ok(rig.lint(_grant()))


@pytest.mark.parametrize("state", ["pending", "in-progress", "blocked", "done", "handed-off"])
def test_recorded_answer_counts_in_every_state(rig: Rig, state: str) -> None:
    """P113: a row with a recorded answer counts."""
    rig.add(_row(state=state, answers=_answer("go ahead")))
    _assert_ok(rig.lint(_grant()))


def test_answer_dict_keys_are_not_leaves(rig: Rig) -> None:
    """Only values are searched, never keys."""
    rig.add(_row(humanAnswers={"go ahead": "no"}))
    _assert_fail(rig.lint(_grant()), MISMATCH)


def test_valid_relay_body_row(rig: Rig) -> None:
    """A quote in a relay row's body passes."""
    rig.add(_relay('relayed: "go ahead"'))
    _assert_ok(rig.lint(_grant()))


@pytest.mark.parametrize("state", ["done", "handed-off"])
def test_relay_body_counts_when_closed(rig: Rig, state: str) -> None:
    """P113: a done or handed-off relay row counts."""
    rig.add(_relay("go ahead", state=state))
    _assert_ok(rig.lint(_grant()))


@pytest.mark.parametrize(
    "state", ["pending", "in-progress", "blocked", "failed", "denied", "canceled", None]
)
def test_relay_body_never_counts_in_another_state(rig: Rig, state: str | None) -> None:
    """P113: only a done or handed-off relay row counts."""
    rig.add(_relay("go ahead", state=state))
    _assert_fail(rig.lint(_grant()), f"fail: relay row {ROW} is {state or 'unknown'}, not final")


@pytest.mark.parametrize("tag", ["hacf:answer", "tj-answer"])
def test_relay_answer_tags(rig: Rig, tag: str) -> None:
    """The routing's answer tag and tj-answer both mark a relay row."""
    rig.add(_relay("go ahead", tags=["rig:hacf", tag]))
    _assert_ok(rig.lint(_grant()))


def test_relay_body_from_non_relay_source_fails(rig: Rig) -> None:
    """The same row from another source fails."""
    rig.add(_relay("go ahead", sourceSession="orch-lead@hacf"))
    _assert_fail(rig.lint(_grant()), MISMATCH)


@pytest.mark.parametrize("tags", [[], ["question-for-tj"], ["hacf:question"], None])
def test_relay_body_without_answer_tag_fails(rig: Rig, tags: list | None) -> None:
    """The same row without an answer tag fails."""
    rig.add(_relay("go ahead", tags=tags))
    _assert_fail(rig.lint(_grant()), MISMATCH)


@pytest.mark.parametrize(
    "node",
    [
        {"status": "exited"},
        {"logical": "operator.agent"},
        None,
    ],
)
def test_discover_without_a_running_advisor_has_no_relay(tmp_path: Path, node) -> None:
    """No running advisor, no relay."""
    rig = Rig(tmp_path, advisor=None)
    if node is not None:
        rig.ps(ADVISOR, **node)
    rig.add(_relay("go ahead"))
    _assert_fail(rig.lint(_grant()), MISMATCH)


def test_discover_follows_the_running_advisor_address(tmp_path: Path) -> None:
    """No address is built in: the relay is whatever session the running advisor has."""
    rig = Rig(tmp_path, advisor="other-advisor@kernel")
    rig.add(_relay("go ahead"))
    _assert_fail(rig.lint(_grant()), MISMATCH)
    rig.add(_relay("go ahead", sourceSession="other-advisor@kernel"))
    _assert_ok(rig.lint(_grant()))


def _kit_copy(tmp_path: Path, overrides: str) -> Path:
    kit = tmp_path / "kit"
    shutil.copytree(KIT, kit, ignore=shutil.ignore_patterns("__pycache__"))
    (kit / "overrides.yml").write_text(overrides)
    return kit / "bin" / "grant-lint.py"


def test_routing_override_session_and_answer_tag(rig: Rig, tmp_path: Path) -> None:
    """An override sets the relay and the tag."""
    lint = _kit_copy(
        tmp_path,
        "schema: hacf.seat-overrides/v2\n"
        "routing:\n"
        '  question: {destination: {session: "relay@demo"}}\n'
        '  tags: {question: "q", update: "u", answer: "demo:answer", extra: []}\n',
    )
    rig.add(_relay("go ahead", sourceSession="relay@demo", tags=["demo:answer"]))
    _assert_ok(rig.lint(_grant(), lint=lint))
    rig.add(_relay("go ahead", tags=["demo:answer"]))  # the advisor is not the relay here
    _assert_fail(rig.lint(_grant(), lint=lint), MISMATCH)


def test_unresolvable_routing_has_no_relay(rig: Rig, tmp_path: Path) -> None:
    """A config seat-config.py refuses gives no relay."""
    lint = _kit_copy(tmp_path, "schema: hacf.seat-overrides/v2\nrouting: [broken]\n")
    rig.add(_relay("go ahead"))
    _assert_fail(rig.lint(_grant(), lint=lint), MISMATCH)


def test_unresolved_row(rig: Rig) -> None:
    """A row `queue show` refuses fails."""
    _assert_fail(rig.lint(_grant()), f"fail: row {ROW} unresolved")


@pytest.mark.parametrize(
    "text", ["not json", "[]", "null", json.dumps(_row(ROW2, answers=_answer("go ahead")))]
)
def test_row_output_that_is_not_that_row_is_unresolved(rig: Rig, text: str) -> None:
    """Anything but that row's JSON fails."""
    (rig.dir / (ROW + ".json")).write_text(text)
    _assert_fail(rig.lint(_grant()), f"fail: row {ROW} unresolved")


def test_missing_rig_is_unresolved(rig: Rig) -> None:
    """No `rig` on PATH fails the line."""
    (rig.dir / "rig").unlink()
    rig.env["PATH"] = str(rig.dir)
    _assert_fail(rig.lint(_grant()), f"fail: row {ROW} unresolved")


def test_unanswered_row(rig: Rig) -> None:
    """A row without the quote fails."""
    rig.add(_row())
    _assert_fail(rig.lint(_grant()), MISMATCH)


@pytest.mark.parametrize("quote", ["go ahead!", "Go ahead", "go  ahead", "go ahead́"])
def test_quote_differing_by_one_character(rig: Rig, quote: str) -> None:
    """The match is byte for byte."""
    rig.add(_row(answers=_answer("go ahead")))
    _assert_fail(rig.lint(_grant(quote)), MISMATCH)


def test_every_quoted_span_must_match(rig: Rig) -> None:
    """All quoted spans must match."""
    rig.add(_row(answers=_answer("go ahead"), humanAnswers={"range": "twice"}))
    _assert_ok(rig.lint(f'- run: "go ahead" and "twice" row {ROW}'))
    _assert_fail(rig.lint(f'- run: "go ahead" and "thrice" row {ROW}'), MISMATCH)


def test_spans_are_not_mixed_between_answer_and_body(rig: Rig) -> None:
    """All spans come from one source."""
    rig.add(_relay("twice", answers=_answer("go ahead")))
    _assert_fail(rig.lint(f'- run: "go ahead" and "twice" row {ROW}'), MISMATCH)


@pytest.mark.parametrize(
    "line, reason",
    [
        (f"- run (row {ROW})", "fail: no quoted choice"),
        (f"- run: 'go ahead' (row {ROW})", "fail: no quoted choice"),
        (f'- run: "" (row {ROW})', "fail: no quoted choice"),
        (f'- run: " " (row {ROW})', "fail: no quoted choice"),
        (f'- run: "go ahead" "x (row {ROW})', "fail: no quoted choice"),
        ('- run: "go ahead"', "fail: no row id"),
        (f'- run: "go ahead" ({ROW})', "fail: no row id"),
        ('- run: "go ahead" (row q-123)', "fail: no row id"),
        (f'- run: "go ahead row {ROW}"', "fail: no row id"),
        (f'- run: "go ahead" (row {ROW}) SPENT', "fail: spent"),
        (f'- SPENT run: "go ahead" (row {ROW})', "fail: spent"),
        (f'- run: "go ahead" (row {ROW}, row {ROW2})', "fail: more than one row id"),
        (f'* run: "go ahead" (row {ROW})', "fail: not a '- ' grant line"),
        ('  and also "anything else"', "fail: not a '- ' grant line"),
    ],
)
def test_malformed_and_spent_lines(rig: Rig, line: str, reason: str) -> None:
    """Each malformed or spent line fails with its reason."""
    rig.add(_row(answers=_answer("go ahead")))
    _assert_fail(rig.lint(line), reason)


def test_two_grants_one_bad_fails_only_that_one(rig: Rig) -> None:
    """Only the bad line is reported as failing."""
    rig.add(_row(answers=_answer("go ahead")))
    rig.add(_row(ROW2))
    doc = rig.lint(_grant(), "", _grant(row=ROW2))
    assert doc["exit"] == 1
    assert [(x["row"], x["ok"]) for x in doc["lines"]] == [(ROW, True), (ROW2, False)]
    assert doc["lines"][0]["text"] == _grant()
    result = rig.run(str(rig.record))
    failures = [x for x in result.stdout.splitlines() if "fail:" in x]
    assert failures == [f"line 7: fail: quoted choice not in row {ROW2}'s recorded answer"]


@pytest.mark.parametrize(
    "text",
    [
        "# Current run\n- Feature: demo\n",
        "# Current run\n## Per-run grants\n\n   \n## Environment\n- A=1\n",
    ],
)
def test_no_grants_section_passes(rig: Rig, text: str) -> None:
    """An absent or blank section passes and calls nothing."""
    rig.record.write_text(text)
    result = rig.run(str(rig.record))
    assert (result.returncode, result.stdout) == (0, "")
    assert json.loads(rig.run(str(rig.record), "--json").stdout) == {"lines": []}
    assert rig.calls() == []


def test_section_is_read_as_brief_reads_it(rig: Rig) -> None:
    """A repeated heading's lines are copied by brief.sh, so they are linted too."""
    rig.record.write_text("## Per-run grants\n## Per-run grants\n- no row here\n## Other\n- x\n")
    result = rig.run(str(rig.record))
    assert result.returncode == 1
    assert result.stdout.splitlines() == ["line 3: fail: no row id"]


@pytest.mark.parametrize("args", [[], ["/no/such/record"], ["--nope"], ["a", "b"]])
def test_usage_and_unreadable_record_exit_2(rig: Rig, args: list) -> None:
    """Usage errors and unreadable records exit 2."""
    assert rig.run(*args).returncode == 2


def test_undecodable_record_exits_2(rig: Rig) -> None:
    """A record that is not UTF-8 exits 2."""
    rig.record.write_bytes(b"## Per-run grants\n- \xff\n")
    result = rig.run(str(rig.record))
    assert (result.returncode, result.stdout) == (2, "")


def test_calls_only_read_verbs_and_prints_no_row_or_grant_text(rig: Rig) -> None:
    """Read verbs only; no text echoed."""
    rig.add(_relay(SECRET, state="pending"))
    result = rig.run(str(rig.grants(_grant("go ahead"))))
    assert result.returncode == 1
    out = result.stdout + result.stderr
    assert SECRET not in out and "go ahead" not in out
    calls = rig.calls()
    assert calls and all(c[:2] == ["queue", "show"] or c[0] == "ps" for c in calls), calls


@pytest.mark.parametrize("banned", ["verified", "proved", "the person answered"])
def test_wording(rig: Rig, banned: str) -> None:
    """The output says what it checks and nothing stronger."""
    rig.add(_row(answers=_answer("go ahead")))
    rig.add(_row(ROW2))
    help_text = rig.run("--help")
    run = rig.run(str(rig.grants(_grant(), _grant(row=ROW2))))
    assert help_text.returncode == 0
    assert "consistency check; it cannot prove that a person answered" in " ".join(
        help_text.stdout.split()
    )
    assert "matches its row" in run.stdout
    assert banned not in (help_text.stdout + run.stdout + run.stderr).lower()


# ----------------------------------------------------------------- R258 (2): the shipped template

LEAD = KIT / "agents" / "hacf" / "guidance" / "lead.md"
KINDS = (
    "the autonomous-run rule",
    "pre-approved spec-required waivers",
    "mechanical Replans",
    "the lore copy-aside",
    "private read of <subject>",
)


def _template() -> str:
    """The grant template lead.md prints: the first backticked `- <the grant> ...` line."""
    found = [
        part
        for part in LEAD.read_text(encoding="utf-8").split("`")
        if part.startswith("- <the grant>")
    ]
    assert found, "lead.md carries no grant template"
    return found[0]


def test_the_shipped_template_names_its_kinds_and_spent() -> None:
    """MR 9b: lead.md lists the five kinds, the private read among them, and the SPENT mark."""
    text = LEAD.read_text(encoding="utf-8")
    assert "five kinds" in text and "private read" in text and "`SPENT`" in text
    assert _template() == '- <the grant> — "<their words>" (row <qitem-id>)'


def test_the_grant_list_holds_the_five_kinds() -> None:
    """K3: the bullet list names all five kinds in order, the private read last."""
    text = LEAD.read_text(encoding="utf-8")
    after = text.split("The kinds a person has granted before:", 1)[1].lstrip("\n")
    block = after.split("\n\n", 1)[0]
    bullets = [line for line in block.splitlines() if line.startswith("- ")]
    leads = (
        "- **the autonomous-run rule** ",
        "- **pre-approved spec-required waivers** ",
        "- **mechanical Replans** ",
        "- **the lore copy-aside** ",
    )
    assert len(bullets) == 5, bullets
    assert all(b.startswith(lead) for b, lead in zip(bullets, leads)), bullets
    assert "private read" in bullets[4], bullets[4]


def test_a_grant_of_each_kind_written_from_the_template_passes(rig: Rig) -> None:
    """MR 9b: one grant per kind, written exactly from the template, with a fake row's answer."""
    rig.add(_row(answers=_answer("go ahead today")))
    lines = [
        _template()
        .replace("<the grant>", kind)
        .replace("<their words>", "go ahead today")
        .replace("<qitem-id>", ROW)
        for kind in KINDS
    ]
    doc = rig.lint(*lines)
    assert doc["exit"] == 0, doc
    assert [x["ok"] for x in doc["lines"]] == [True] * 5


def test_the_old_template_form_fails_with_no_row_id(rig: Rig) -> None:
    """MR 9b: `(<row id>)` without the word `row` is what the lint refused."""
    rig.add(_row(answers=_answer("go ahead today")))
    old = f'- the grant — "go ahead today" ({ROW})'
    _assert_fail(rig.lint(old), "fail: no row id")


# ------------------------------------------- OPR.99.0.22.8 (K1): content reads of other rigs


def test_dispatch_limits_content_reads_of_other_rigs_up_front() -> None:
    """MR 3: the paragraph sits after the Exit 75 bullet and before "Dispatching a slice"."""
    text = LEAD.read_text(encoding="utf-8")
    section = text.split("\n## How you dispatch\n", 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    exit_75 = flat.index('Exit 75 means "busy, retry"')
    dispatching = flat.index("### Dispatching a slice")
    for phrase in (
        "content-read limit up front",
        "metadata only",
        "no wildcard over the rigs, `~/.hacf/` or the specs roots",
    ):
        assert phrase in flat, phrase
        assert exit_75 < flat.index(phrase) < dispatching, phrase
