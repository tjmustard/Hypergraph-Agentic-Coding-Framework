"""Tests for the drafted warrant (slice 08): frozen draft, warrant_source, the record schema.

Everything is behind hyper_lore.LORE_DRAFT_WARRANT (False in the repository); the tests turn it on
with monkeypatch. Every test works in a temp git repository from the fixture tree, so nothing
approves against this repository's lore.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import hyper_lore
import pytest
import test_lore_core as core
from test_lore_core import (
    GRAPH,
    PENDING,
    gated,
    graph_bytes,
    load,
    lore,
    node,
    request,
    save,
    ticket,
    warrant,
)

lore_repo = core.lore_repo  # the fixtures of test_lore_core, by name
_isolated = core._isolated

NODE = "CANON-0003"  # PROPOSED, title "Gamma waits"
DRAFT = "The rule keeps the gate one node at a time so a person reads each warrant."
SWITCH_OFF = "drafted warrants are not enabled yet"


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the drafted warrant switch on for one test."""
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", True)


@pytest.fixture
def off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the drafted warrant switch off for one test."""
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", False)


def sha_text(text: str) -> str:
    """Return the sha256 hex digest of text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def draft_file(repo, text: str = DRAFT) -> str:
    """Write a draft file outside the work tree and return its path."""
    path = repo.scratch / "draft.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def pending(repo, node_id: str = NODE) -> dict:
    """Return the pending record of a node."""
    return json.loads((repo.path / PENDING / f"{node_id}.json").read_text(encoding="utf-8"))


def pending_exists(repo, node_id: str = NODE) -> bool:
    """Say whether a pending record is on disk."""
    return (repo.path / PENDING / f"{node_id}.json").exists()


def request_draft(capsys, repo, text: str = DRAFT) -> str:
    """Run approval-request with a draft and return the nonce."""
    code, out, err = lore(capsys, "approval-request", NODE, "--draft-file", draft_file(repo, text))
    assert code == 0, err
    return pending(repo)["nonce"]


def header(source: str, text: str) -> str:
    """Return a warrant file's text: the source header line, then the warrant."""
    return f"warrant_source: {source}\n{text}\n"


def approve(capsys, repo, nonce: str, text: str, verb: str = "approve"):
    """Ticket and run one gated verb with the given warrant file text."""
    ticket(repo, verb, NODE, nonce)
    return gated(capsys, repo, verb, NODE, nonce, warrant(repo, text))


# -- approval-request --draft-file ------------------------------------------------------------


def test_draft_is_frozen_into_the_pending_record(lore_repo, capsys, on) -> None:
    """The record holds the draft and its sha, and the command prints both after the nonce."""
    code, out, err = lore(
        capsys, "approval-request", NODE, "--draft-file", draft_file(lore_repo, f"  {DRAFT}\n")
    )
    assert code == 0, err
    record = pending(lore_repo)
    assert record["draft"] == DRAFT
    assert record["draft_sha256"] == sha_text(DRAFT)
    lines = out.splitlines()
    nonce_at = next(i for i, line in enumerate(lines) if line.startswith("nonce: "))
    assert lines[nonce_at + 1] == f"draft: {DRAFT}"
    assert lines[nonce_at + 2] == f"draft_sha256: {sha_text(DRAFT)}"


def test_request_without_a_draft_is_today_s_record(lore_repo, capsys, on) -> None:
    """No flag, no new keys and no new output lines."""
    code, out, err = lore(capsys, "approval-request", NODE)
    assert code == 0, err
    assert "draft" not in pending(lore_repo)
    assert "draft_sha256" not in pending(lore_repo)
    assert "draft" not in out


def test_draft_file_refused_while_the_switch_is_off(lore_repo, capsys, off) -> None:
    """With the switch off the flag refuses and writes no pending record."""
    code, _, err = lore(capsys, "approval-request", NODE, "--draft-file", draft_file(lore_repo))
    assert code == 2
    assert SWITCH_OFF in err
    assert not pending_exists(lore_repo)


@pytest.mark.parametrize(
    "text",
    [
        "x" * 201,
        "First sentence.\nSecond sentence.",
        "",
        "  \n ",
        "Gamma waits",
        "  gamma   WAITS ",
        f"Approved: {NODE} Gamma waits",
        f"approved:   {NODE}",
    ],
    ids=["201", "two-lines", "empty", "blank", "title", "title-spaced", "approved", "approved-id"],
)
def test_bad_drafts_refuse_and_write_nothing(lore_repo, capsys, on, text) -> None:
    """A draft that is not one 1-200 character reason refuses with exit 2."""
    saved = graph_bytes(lore_repo)
    code, _, err = lore(
        capsys, "approval-request", NODE, "--draft-file", draft_file(lore_repo, text)
    )
    assert code == 2, err
    assert not pending_exists(lore_repo)
    assert graph_bytes(lore_repo) == saved


def test_a_200_character_draft_is_accepted(lore_repo, capsys, on) -> None:
    """The limit is 200 characters, inclusive."""
    text = "y" * 200
    request_draft(capsys, lore_repo, text)
    assert pending(lore_repo)["draft"] == text


def test_a_missing_draft_file_refuses(lore_repo, capsys, on) -> None:
    """An unreadable draft file is a usage error, nothing written."""
    code, _, err = lore(
        capsys,
        "approval-request",
        NODE,
        "--draft-file",
        str(lore_repo.scratch / "none.md"),
    )
    assert code == 2, err
    assert not pending_exists(lore_repo)


# -- the warrant and its source -----------------------------------------------------------------


def test_accepted_draft_records_source_and_sha(lore_repo, capsys, on) -> None:
    """Approve with the exact draft: the approval and the history entry carry the source."""
    nonce = request_draft(capsys, lore_repo)
    code, _, err = approve(capsys, lore_repo, nonce, header("accepted_draft", DRAFT))
    assert code == 0, err
    current = node(lore_repo, NODE)
    approval = current["approval"]
    assert approval["warrant"] == DRAFT
    assert approval["warrant_source"] == "accepted_draft"
    assert approval["draft_sha256"] == sha_text(DRAFT)
    last = current["history"][-1]
    assert last["warrant_source"] == "accepted_draft"
    assert last["draft_sha256"] == sha_text(DRAFT)
    assert last["warrant"] == DRAFT


def test_accepted_draft_changed_by_one_byte_refuses(lore_repo, capsys, on) -> None:
    """accepted_draft must equal the frozen draft exactly."""
    nonce = request_draft(capsys, lore_repo)
    saved = graph_bytes(lore_repo)
    for text in (
        DRAFT[:-1] + "!",
        DRAFT.replace("one node", "one  node"),
        DRAFT.replace("rule", "Rule", 1),
    ):
        code, _, err = approve(capsys, lore_repo, nonce, header("accepted_draft", text))
        assert code == 2, (text, err)
        assert "an accepted draft must equal the drafted warrant exactly" in err
        assert graph_bytes(lore_repo) == saved


def test_accepted_draft_without_a_frozen_draft_refuses(lore_repo, capsys, on) -> None:
    """A request made without --draft-file has no draft to accept."""
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, header("accepted_draft", DRAFT))
    assert code == 2
    assert "an accepted draft must equal the drafted warrant exactly" in err


@pytest.mark.parametrize(
    "text",
    [DRAFT, f"  {DRAFT.upper()}  ", DRAFT.replace(" ", "  ")],
    ids=["same", "case", "spaces"],
)
def test_own_equal_to_the_draft_refuses(lore_repo, capsys, on, text) -> None:
    """The draft's text, however spaced or cased, cannot be recorded as the person's own."""
    nonce = request_draft(capsys, lore_repo)
    saved = graph_bytes(lore_repo)
    for body in (header("own", text), text + "\n"):  # an explicit own header, and none
        code, _, err = approve(capsys, lore_repo, nonce, body)
        assert code == 2, err
        assert 'record it as accepted_draft only on the person\'s "use draft"' in err
        assert graph_bytes(lore_repo) == saved


def test_own_with_other_text_records_own_and_no_draft_sha(lore_repo, capsys, on) -> None:
    """The person's own words are recorded as own, even after a draft was frozen."""
    nonce = request_draft(capsys, lore_repo)
    code, _, err = approve(capsys, lore_repo, nonce, header("own", "I read it and it holds."))
    assert code == 0, err
    current = node(lore_repo, NODE)
    assert current["approval"]["warrant_source"] == "own"
    assert "draft_sha256" not in current["approval"]
    assert current["history"][-1]["warrant_source"] == "own"
    assert "draft_sha256" not in current["history"][-1]


def test_a_file_without_a_header_is_own(lore_repo, capsys, on) -> None:
    """No header line means own."""
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, "I read it and it holds.")
    assert code == 0, err
    assert node(lore_repo, NODE)["approval"]["warrant_source"] == "own"


def test_an_unknown_header_value_refuses(lore_repo, capsys, on) -> None:
    """A first line that starts warrant_source: with any other value refuses."""
    nonce = request(capsys, lore_repo, NODE)
    saved = graph_bytes(lore_repo)
    code, _, err = approve(capsys, lore_repo, nonce, header("page_example", "Because it holds."))
    assert code == 2, err
    assert graph_bytes(lore_repo) == saved


def test_the_example_warrant_refuses_when_on_and_passes_when_off(
    lore_repo, capsys, monkeypatch
) -> None:
    """'Approved: <id> <title>' names the node, not why; off, today's rule lets it through."""
    shape = f"Approved: {NODE} Gamma waits"
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", True)
    nonce = request(capsys, lore_repo, NODE)
    saved = graph_bytes(lore_repo)
    for text in (shape, f"approved:  {NODE}", f"Approved: {NODE}: because it is fine"):
        code, _, err = approve(capsys, lore_repo, nonce, text)
        assert code == 2, (text, err)
        assert "the warrant names the node, not why it should be CANON" in err
        assert graph_bytes(lore_repo) == saved
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", False)
    code, _, err = approve(capsys, lore_repo, nonce, shape)
    assert code == 0, err
    assert node(lore_repo, NODE)["approval"]["warrant"] == shape


def test_other_verbs_record_the_source_too(lore_repo, capsys, on) -> None:
    """Reject writes warrant_source into the history entry."""
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, "Not now; the scope is wrong.", "reject")
    assert code == 0, err
    last = node(lore_repo, NODE)["history"][-1]
    assert last["to"] == "REJECTED" and last["warrant_source"] == "own"


def test_switch_off_records_exactly_today_s_keys(lore_repo, capsys, off) -> None:
    """With the switch off nothing new is written to the approval or history record."""
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, "The user said: this holds.")
    assert code == 0, err
    current = node(lore_repo, NODE)
    assert set(current["approval"]) == set(hyper_lore.APPROVAL_KEYS)
    assert set(current["history"][-1]) == set(hyper_lore.HISTORY_KEYS)


def test_a_header_line_is_just_text_while_the_switch_is_off(lore_repo, capsys, off) -> None:
    """Off, the engine reads the whole file as the warrant, as at Start."""
    text = header("own", "Because it holds.").strip()
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, text)
    assert code == 0, err
    assert node(lore_repo, NODE)["approval"]["warrant"] == text


# -- validate: the optional keys ---------------------------------------------------------------


def _validate(capsys) -> tuple[int, str]:
    code, out, err = lore(capsys, "validate")
    return code, out + err


def _approved(lore_repo, capsys) -> None:
    nonce = request(capsys, lore_repo, NODE)
    code, _, err = approve(capsys, lore_repo, nonce, "Because the fixture says so.")
    assert code == 0, err


def _mutate(lore_repo, change) -> None:
    data = load(lore_repo)
    change(next(n for n in data["nodes"] if n["id"] == NODE))
    save(lore_repo, data)


def test_validate_accepts_the_optional_keys_in_both_switch_states(lore_repo, capsys) -> None:
    """The optional keys validate with the switch off (MR 6); an unknown key still fails."""
    _approved(lore_repo, capsys)
    assert _validate(capsys)[0] == 0
    _mutate(lore_repo, lambda n: n["approval"].update(warrant_source="own"))
    assert _validate(capsys)[0] == 0
    _mutate(
        lore_repo,
        lambda n: n["approval"].update(
            warrant_source="accepted_draft",
            draft_sha256="a" * 64,
            channel="terminal",
            batch_id="batch-1",
            batch_nodes=[NODE],
        ),
    )
    assert _validate(capsys)[0] == 0, _validate(capsys)[1]
    _mutate(lore_repo, lambda n: n["approval"].update(surprise="x"))
    code, text = _validate(capsys)
    assert code == 1 and "approval" in text


def test_validate_history_accepts_the_optional_keys(lore_repo, capsys) -> None:
    """The same optional set is allowed on a history entry."""
    _approved(lore_repo, capsys)
    _mutate(lore_repo, lambda n: n["history"][-1].update(warrant_source="own"))
    assert _validate(capsys)[0] == 0
    _mutate(lore_repo, lambda n: n["history"][-1].update(surprise="x"))
    assert _validate(capsys)[0] == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"draft_sha256": "a" * 64},
        {"warrant_source": "own", "draft_sha256": "a" * 64},
        {"warrant_source": "accepted_draft", "draft_sha256": "xyz"},
        {"warrant_source": "example"},
        {"channel": "pigeon"},
        {"batch_id": "has space"},
        {"batch_nodes": "CANON-0003"},
        {"batch_nodes": ["nonsense"]},
    ],
    ids=[
        "sha-alone",
        "sha-with-own",
        "sha-not-hex",
        "bulk-word",
        "channel",
        "batch-id",
        "nodes-string",
        "nodes-bad-id",
    ],
)
def test_validate_rejects_bad_optional_values(lore_repo, capsys, extra) -> None:
    """Each optional key has its own value rule."""
    _approved(lore_repo, capsys)
    _mutate(lore_repo, lambda n: n["approval"].update(extra))
    code, text = _validate(capsys)
    assert code == 1, text


def test_validate_accepts_page_example(lore_repo, capsys) -> None:
    """page_example is a valid warrant_source on a record (slice 15 writes it)."""
    _approved(lore_repo, capsys)
    _mutate(lore_repo, lambda n: n["approval"].update(warrant_source="page_example"))
    assert _validate(capsys)[0] == 0


# -- show and list --json -----------------------------------------------------------------------


def test_show_and_list_print_the_source_when_on(lore_repo, capsys, on) -> None:
    """The show and list --json commands carry warrant_source, and channel when there is one."""
    nonce = request_draft(capsys, lore_repo)
    code, _, err = approve(capsys, lore_repo, nonce, header("accepted_draft", DRAFT))
    assert code == 0, err
    _mutate(lore_repo, lambda n: n["approval"].update(channel="terminal"))
    code, out, _ = lore(capsys, "show", NODE)
    assert code == 0 and "warrant_source: accepted_draft" in out and "channel: terminal" in out
    code, out, _ = lore(capsys, "list", "--json")
    row = next(r for r in json.loads(out) if r["id"] == NODE)
    assert row["warrant_source"] == "accepted_draft" and row["channel"] == "terminal"
    other = next(r for r in json.loads(out) if r["id"] != NODE and r.get("approval") is None)
    assert "warrant_source" not in other


def test_the_old_bulk_vocabulary_maps_read_only(lore_repo, capsys, on) -> None:
    """The word example reads as page_example, typed as own, and never as accepted_draft."""
    _approved(lore_repo, capsys)
    review = {
        "batch_id": "b1",
        "decision": "approve",
        "path": "x",
        "export_sha256": "e",
        "note": "n",
    }
    for old, new in (("example", "page_example"), ("typed", "own")):

        def change(n, old=old):
            n["approval"]["method"] = hyper_lore.APPLY_METHOD
            n["approval"].pop("warrant_source", None)
            n["history"][-1]["review"] = {**review, "warrant_source": old}

        _mutate(lore_repo, change)
        code, out, _ = lore(capsys, "list", "--json")
        row = next(r for r in json.loads(out) if r["id"] == NODE)
        assert row["warrant_source"] == new
        assert row["warrant_source"] != "accepted_draft"
    saved = graph_bytes(lore_repo)
    lore(capsys, "show", NODE)
    assert graph_bytes(lore_repo) == saved


def test_show_is_unchanged_while_the_switch_is_off(lore_repo, capsys, off) -> None:
    """Off, show and list add no key."""
    _approved(lore_repo, capsys)
    code, out, _ = lore(capsys, "show", NODE)
    assert "warrant_source" not in out
    code, out, _ = lore(capsys, "list", "--json")
    assert all("warrant_source" not in row for row in json.loads(out))


def test_the_switch_is_on_in_the_repository() -> None:
    """The release ships the switch on, after the person approved."""
    assert hyper_lore.LORE_DRAFT_WARRANT is True
    assert GRAPH == "lore_hypergraph.yml"
    assert Path(hyper_lore.__file__).name == "hyper_lore.py"
