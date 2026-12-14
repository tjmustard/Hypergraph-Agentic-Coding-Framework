"""Tests for lore consolidation's engine (slice 10): E1-E7 behind hyper_lore.LORE_CONSOLIDATE.

The switch is False in the repository; the tests turn it on with monkeypatch. Every test works in a
temp git repository built from the fixture tree, so nothing approves against this repository's
lore. The test that reads HACF's own graph is in dev/tests/private_records/ (P219).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import hyper_lore
import pytest
import test_lore_core as core
from conftest import FIXTURES_DIR
from test_lore_core import (
    PENDING,
    approve_with_ticket,
    findings,
    gated,
    graph_bytes,
    load,
    lore,
    node,
    request,
    save,
    ticket,
)

lore_repo = core.lore_repo  # the fixtures of test_lore_core, by name
_isolated = core._isolated
clock = core.clock

TABLE_HEADER = "| member | status at draft | carried forward as | dropped (why) |"
OFF_FIXTURE = Path(__file__).parent / "fixtures" / "consolidate" / "switch_off_graph.yml"


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the consolidation switch on for one test."""
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", True)


@pytest.fixture
def off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn the consolidation switch off for one test."""
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", False)


# -- builders -----------------------------------------------------------------------------------


def table(members: list[str]) -> str:
    """Return the carry-forward section for these members."""
    rows = "".join(f"| {m} | PROPOSED | kept in the new rule | nothing |\n" for m in members)
    return (
        f"\n## Supersedes and carries forward\n\n{TABLE_HEADER}\n| --- | --- | --- | --- |\n{rows}"
    )


def propose(
    capsys,
    repo,
    kind: str,
    title: str,
    *,
    supersedes: tuple[str, ...] = (),
    context: str | None = None,
    extra: str = "",
) -> str:
    """Propose one node through the CLI and return its id."""
    path = repo.path / f"body-{re.sub('[^a-z0-9]+', '-', title.lower())}.md"
    path.write_text(f"## Decision\n\n{title} words.\n{extra}", encoding="utf-8")
    args = ["propose", "--type", kind, "--title", title, "--body-file", str(path)]
    if supersedes:
        args += ["--supersedes", ",".join(supersedes)]
    if context:
        args += ["--context", context]
    code, out, err = lore(capsys, *args)
    assert code == 0, err
    return re.search(r"(ADR|STORY)-\d{4}", out).group()


def consolidated(capsys, repo, members: list[str], *, kind: str = "decision", **kw) -> str:
    """Propose a consolidated node over members, with a matching table."""
    return propose(
        capsys,
        repo,
        kind,
        kw.pop("title", "The consolidated rule"),
        supersedes=tuple(members),
        context=kw.pop("context", "consolidation"),
        extra=kw.pop("extra", table(members)),
    )


def body_path(repo, node_id: str) -> Path:
    """Return a node's body file."""
    return repo.path / node(repo, node_id)["pointer"]["path"]


def edit_node(repo, node_id: str, **fields) -> None:
    """Set top-level fields on one graph node."""
    data = load(repo)
    next(n for n in data["nodes"] if n["id"] == node_id).update(fields)
    save(repo, data)


def drafted(capsys, repo) -> tuple[str, str, str]:
    """Return (PROPOSED member, CANON member, stale CANON member), as decisions."""
    proposed = propose(capsys, repo, "decision", "Proposed member")
    canon = propose(capsys, repo, "decision", "Canon member")
    approve_with_ticket(capsys, repo, canon)
    stale = propose(capsys, repo, "decision", "Stale member")
    approve_with_ticket(capsys, repo, stale)
    edit_node(repo, stale, stale=True, stale_reason="the anchor moved")
    return proposed, canon, stale


def pending_exists(repo, node_id: str) -> bool:
    """Say whether a pending record is on disk."""
    return (repo.path / PENDING / f"{node_id}.json").exists()


# -- E1: the pure check -------------------------------------------------------------------------


def test_valid_node_has_no_problems(lore_repo, capsys) -> None:
    """A node that meets every E1 rule returns an empty list."""
    members = list(drafted(capsys, lore_repo))
    top = lore_repo.path
    new = consolidated(capsys, lore_repo, members)
    _, data = hyper_lore.read_graph(top)
    assert hyper_lore.consolidated_problems(data, node(lore_repo, new), top) == []


def _bad_type_mix(capsys, repo):
    story = propose(capsys, repo, "story", "A story member")
    decision = propose(capsys, repo, "decision", "A decision member")
    return consolidated(capsys, repo, [decision, story]), "type"


def _bad_origin(capsys, repo):
    member = propose(capsys, repo, "decision", "A member")
    new = consolidated(capsys, repo, [member])
    edit_node(repo, new, origin="design-choice")
    return new, "origin"


def _bad_context_with_table(capsys, repo):
    member = propose(capsys, repo, "decision", "A member")
    new = consolidated(capsys, repo, [member], context="other")
    return new, "context"


def _bad_no_table(capsys, repo):
    member = propose(capsys, repo, "decision", "A member")
    return consolidated(capsys, repo, [member], extra=""), "table"


def _bad_extra_table_row(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    two = propose(capsys, repo, "decision", "Member two")
    return consolidated(capsys, repo, [one], extra=table([one, two])), "table"


def _bad_missing_table_row(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    two = propose(capsys, repo, "decision", "Member two")
    return consolidated(capsys, repo, [one, two], extra=table([one])), "table"


def _bad_duplicate_table_row(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    return consolidated(capsys, repo, [one], extra=table([one, one])), "table"


def _bad_header(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    bad = table([one]).replace("carried forward as", "carried as")
    return consolidated(capsys, repo, [one], extra=bad), "table"


def _bad_other_consolidated(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    consolidated(capsys, repo, [one], title="The first consolidated rule")
    return consolidated(capsys, repo, [one], title="The second consolidated rule"), "another"


def _bad_dead_member(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    new = consolidated(capsys, repo, [one])
    edit_node(repo, one, status="REJECTED")
    return new, "not live"


def _bad_empty(capsys, repo):
    return consolidated(capsys, repo, [], extra=table([])), "supersedes"


def _bad_missing_member(capsys, repo):
    one = propose(capsys, repo, "decision", "Member one")
    new = consolidated(capsys, repo, [one])
    edit_node(repo, new, supersedes=[one, "ADR-9999"])
    return new, "ADR-9999"


BAD_CASES = [
    _bad_type_mix,
    _bad_origin,
    _bad_context_with_table,
    _bad_no_table,
    _bad_extra_table_row,
    _bad_missing_table_row,
    _bad_duplicate_table_row,
    _bad_header,
    _bad_other_consolidated,
    _bad_dead_member,
    _bad_empty,
    _bad_missing_member,
]


@pytest.mark.parametrize("build", BAD_CASES, ids=[b.__name__[5:] for b in BAD_CASES])
def test_each_structural_failure_refuses_the_request(lore_repo, capsys, on, build) -> None:
    """E1: a node that claims consolidation and fails a rule is refused, with its line."""
    new, word = build(capsys, lore_repo)
    top = lore_repo.path
    _, data = hyper_lore.read_graph(top)
    problems = hyper_lore.consolidated_problems(data, node(lore_repo, new), top)
    assert problems, "the check found nothing"
    assert all(line.startswith(f"{new}: ") for line in problems)
    before = graph_bytes(lore_repo)
    code, out, err = lore(capsys, "approval-request", new)
    assert code == 4, (code, out, err)
    assert word in err
    assert problems[0] in err
    assert not pending_exists(lore_repo, new)
    assert graph_bytes(lore_repo) == before


def test_an_ordinary_node_is_never_refused_or_affected(lore_repo, capsys, on) -> None:
    """A node that does not claim consolidation is approved exactly as today (R253)."""
    target = propose(capsys, lore_repo, "decision", "Plain target")
    newer = propose(capsys, lore_repo, "decision", "Plain newer", supersedes=(target,))
    code, out, err = lore(capsys, "approval-request", newer)
    assert code == 0, err
    assert "supersedes: none" in out
    assert "affects_bound" not in json.loads(
        (lore_repo.path / PENDING / f"{newer}.json").read_text(encoding="utf-8")
    )


# -- E3: user decisions are never members -------------------------------------------------------


def test_user_decision_member_is_refused_at_request(lore_repo, capsys, on) -> None:
    """E3 at the request: the problem line names the member and says it is a user decision."""
    member = propose(capsys, lore_repo, "decision", "Their own decision")
    new = consolidated(capsys, lore_repo, [member])
    edit_node(lore_repo, member, origin="user-decision")
    code, _, err = lore(capsys, "approval-request", new)
    assert code == 4
    assert f"{new}: member {member} is a user decision (never consolidated)" in err
    assert not pending_exists(lore_repo, new)


def test_promote_refuses_a_user_decision_target(lore_repo, capsys, on) -> None:
    """E3 in the engine: _promote, given a user-decision target, raises Refused, writes nothing."""
    member = propose(capsys, lore_repo, "decision", "Their own decision")
    new = consolidated(capsys, lore_repo, [member])
    edit_node(lore_repo, member, origin="user-decision")
    _, data = hyper_lore.read_graph(lore_repo.path)
    before = json.dumps(data, sort_keys=True)
    txn = hyper_lore._Txn()
    with pytest.raises(hyper_lore.Refused, match="user decision"):
        hyper_lore._promote(
            lore_repo.path,
            data,
            node(lore_repo, new),
            "body\n",
            {"approved_at": "2026-12-07T00:00:00+00:00", "approved_by": "x", "content_sha256": "0"},
            [member],
            txn,
        )
    assert json.dumps(data, sort_keys=True) == before
    assert not txn.undo


def test_listing_a_proposed_user_decision_is_not_flagged(lore_repo, capsys, on) -> None:
    """A non-consolidated node listing a PROPOSED user decision stays valid and moves nothing."""
    target = propose(capsys, lore_repo, "decision", "Their own decision")
    edit_node(lore_repo, target, origin="user-decision")
    newer = propose(capsys, lore_repo, "decision", "Plain newer", supersedes=(target,))
    code, report = findings(capsys)
    assert code == 0, report
    approve_with_ticket(capsys, lore_repo, newer)
    assert node(lore_repo, target)["status"] == "PROPOSED"


# -- E4: the supersede write --------------------------------------------------------------------


def test_approving_a_consolidated_node_supersedes_every_member(lore_repo, capsys, on) -> None:
    """PROPOSED, CANON and stale CANON members move; the stale one keeps its reason."""
    proposed, canon, stale = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon, stale])
    approve_with_ticket(capsys, lore_repo, new)
    assert node(lore_repo, new)["status"] == "CANON"
    for member, old in ((proposed, "PROPOSED"), (canon, "CANON"), (stale, "CANON")):
        got = node(lore_repo, member)
        assert got["status"] == "SUPERSEDED"
        assert got["superseded_by"] == new
        assert got["stale"] is False
        last = got["history"][-1]
        assert (last["from"], last["to"], last["ref"]) == (old, "SUPERSEDED", new)
    assert node(lore_repo, stale)["stale_reason"] == "the anchor moved"
    assert node(lore_repo, canon)["stale_reason"] is None
    assert node(lore_repo, proposed)["stale_reason"] is None
    assert findings(capsys)[0] == 0


def test_a_member_body_is_never_moved_or_edited(lore_repo, capsys, on) -> None:
    """No lore file is deleted or changed by superseding."""
    proposed, canon, stale = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon, stale])
    before = core.tree_bytes(lore_repo)
    approve_with_ticket(capsys, lore_repo, new)
    after = core.tree_bytes(lore_repo)
    assert {k: v for k, v in after.items() if k in before} == before
    assert set(after) - set(before) <= {f"lore/canon/{new}.md"}


def test_a_non_consolidated_node_leaves_a_proposed_target(lore_repo, capsys, on) -> None:
    """R253: with the switch on, an ordinary supersede touches CANON targets only."""
    proposed = propose(capsys, lore_repo, "decision", "Plain proposed target")
    canon = propose(capsys, lore_repo, "decision", "Plain canon target")
    approve_with_ticket(capsys, lore_repo, canon)
    newer = propose(capsys, lore_repo, "decision", "Plain newer", supersedes=(proposed, canon))
    before = node(lore_repo, proposed)
    approve_with_ticket(capsys, lore_repo, newer)
    assert node(lore_repo, proposed) == before
    assert node(lore_repo, canon)["status"] == "SUPERSEDED"


@pytest.mark.parametrize("switch", [False, True], ids=["off", "on"])
def test_an_ordinary_supersede_clears_stale_reason(lore_repo, capsys, monkeypatch, switch) -> None:
    """D10: stale_reason is kept for consolidated targets only."""
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", switch, raising=False)
    target = propose(capsys, lore_repo, "decision", "Stale target")
    approve_with_ticket(capsys, lore_repo, target)
    edit_node(lore_repo, target, stale=True, stale_reason="the anchor moved")
    newer = propose(capsys, lore_repo, "decision", "Plain newer", supersedes=(target,))
    approve_with_ticket(capsys, lore_repo, newer)
    got = node(lore_repo, target)
    assert got["status"] == "SUPERSEDED"
    assert got["stale_reason"] is None


# -- E2: bound targets --------------------------------------------------------------------------


def test_request_records_the_bound_targets(lore_repo, capsys, on) -> None:
    """The pending record binds each target's status and body sha; the output names them."""
    proposed, canon, stale = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon, stale])
    code, out, err = lore(capsys, "approval-request", new)
    assert code == 0, err
    record = json.loads((lore_repo.path / PENDING / f"{new}.json").read_text(encoding="utf-8"))
    assert record["affects"]["supersedes"] == [proposed, canon, stale]
    assert set(record["affects_bound"]) == {proposed, canon, stale}
    for member, status in ((proposed, "PROPOSED"), (canon, "CANON"), (stale, "CANON")):
        sha = core.sha(body_path(lore_repo, member).read_bytes())
        assert record["affects_bound"][member] == {"status": status, "sha": sha}
    assert f"supersedes: {proposed}, {canon}, {stale}" in out


def _edit_member_body(repo, new, members):
    path = body_path(repo, members[0])
    path.write_text(path.read_text(encoding="utf-8") + "\nA late edit.\n", encoding="utf-8")
    return members[0], "sha"


def _add_member(repo, new, members):
    edit_node(repo, new, supersedes=[*members, "CANON-0002"])
    return "CANON-0002", "added"


def _remove_member(repo, new, members):
    edit_node(repo, new, supersedes=members[1:])
    return members[0], "removed"


def _status_change(repo, new, members):
    edit_node(repo, members[0], status="REJECTED")
    return members[0], "status"


@pytest.mark.parametrize(
    "drift",
    [_edit_member_body, _add_member, _remove_member, _status_change],
    ids=["body-edit", "added", "removed", "status"],
)
def test_approve_refuses_after_a_member_drifts(lore_repo, capsys, on, drift) -> None:
    """E2: any change to the target list, a status or a sha refuses and writes nothing."""
    members = list(drafted(capsys, lore_repo))
    new = consolidated(capsys, lore_repo, members)
    nonce = request(capsys, lore_repo, new)
    target, kind = drift(lore_repo, new, members)
    ticket(lore_repo, "approve", new, nonce)
    graph_before = graph_bytes(lore_repo)
    tree_before = core.tree_bytes(lore_repo)
    code, out, err = gated(capsys, lore_repo, "approve", new, nonce)
    assert code == 4, (code, out, err)
    assert f"refused: {target} changed since the request ({kind}); nothing was written" in err
    assert graph_bytes(lore_repo) == graph_before
    assert core.tree_bytes(lore_repo) == tree_before


def test_an_unchanged_request_still_approves(lore_repo, capsys, on) -> None:
    """The binding does not refuse a request nothing drifted from."""
    members = list(drafted(capsys, lore_repo))
    new = consolidated(capsys, lore_repo, members)
    out = approve_with_ticket(capsys, lore_repo, new)
    assert f"approve: {new} PROPOSED -> CANON" in out


def test_batch_record_gains_consolidated_with_the_switch_on(lore_repo, capsys, on) -> None:
    """MR 5: review-page's batch record lists each consolidated-valid PROPOSED node."""
    proposed, canon, stale = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon, stale])
    record = _page_record(capsys, lore_repo)
    shas = {m: core.sha(body_path(lore_repo, m).read_bytes()) for m in (proposed, canon, stale)}
    assert record["consolidated"] == {
        new: {"supersedes": [proposed, canon, stale], "members": shas}
    }
    assert new in record["nodes"]


def test_batch_record_is_unchanged_with_the_switch_off(lore_repo, capsys, off) -> None:
    """With the switch off the record has no consolidated key."""
    members = list(drafted(capsys, lore_repo))
    consolidated(capsys, lore_repo, members)
    assert "consolidated" not in _page_record(capsys, lore_repo)


def _page_record(capsys, repo) -> dict:
    """Run review-page and return the batch record it wrote into the repository."""
    page = repo.scratch / "page.html"
    code, out, err = lore(capsys, "review-page", "--out", str(page))
    assert code == 0, (out, err)
    records = sorted((repo.path / ".agents" / "state" / "lore").rglob("review-*.json"))
    assert len(records) == 1, records
    return json.loads(records[0].read_text(encoding="utf-8"))


# -- E6: reopen ---------------------------------------------------------------------------------


def _superseded_member(capsys, repo) -> tuple[str, str]:
    """Return (a CANON-then-SUPERSEDED member, its consolidated node)."""
    canon = propose(capsys, repo, "decision", "Canon member")
    approve_with_ticket(capsys, repo, canon)
    new = consolidated(capsys, repo, [canon])
    approve_with_ticket(capsys, repo, new)
    assert node(repo, canon)["status"] == "SUPERSEDED"
    return canon, new


def test_reopen_returns_a_superseded_node_to_proposed(lore_repo, capsys, on) -> None:
    """E6: SUPERSEDED -> PROPOSED, superseded_by cleared, the method in ref."""
    canon, new = _superseded_member(capsys, lore_repo)
    nonce = request(capsys, lore_repo, canon)
    ticket(lore_repo, "reopen", canon, nonce)
    code, out, err = gated(capsys, lore_repo, "reopen", canon, nonce)
    assert code == 0, err
    got = node(lore_repo, canon)
    assert got["status"] == "PROPOSED"
    assert got["superseded_by"] is None
    last = got["history"][-1]
    assert (last["from"], last["to"]) == ("SUPERSEDED", "PROPOSED")
    assert last["ref"] == f"reopen nonce {nonce} (ticket)"
    assert node(lore_repo, new)["supersedes"] == [canon]
    assert findings(capsys)[0] == 0


def test_reopen_of_superseded_refuses_with_the_switch_off(lore_repo, capsys, off) -> None:
    """Switch off: reopen accepts REJECTED only, as at Start."""
    canon, _ = _superseded_member_off(capsys, lore_repo)
    before = graph_bytes(lore_repo)
    code, out, err = lore(capsys, "approval-request", canon)
    assert code != 0 and "no gated verb applies" in err
    assert graph_bytes(lore_repo) == before


def _superseded_member_off(capsys, repo) -> tuple[str, str]:
    """A SUPERSEDED node made the plain way (an ordinary supersede of a CANON target)."""
    canon = propose(capsys, repo, "decision", "Canon member")
    approve_with_ticket(capsys, repo, canon)
    newer = propose(capsys, repo, "decision", "Plain newer", supersedes=(canon,))
    approve_with_ticket(capsys, repo, newer)
    assert node(repo, canon)["status"] == "SUPERSEDED"
    return canon, newer


def test_transitions_accept_a_tuple_of_statuses(on) -> None:
    """_check_transition takes allowed statuses; every other verb keeps exactly one."""
    assert set(hyper_lore.TRANSITIONS["reopen"][0]) == {"REJECTED", "SUPERSEDED"}
    # OPR.99.0.31.3 MR 1: supersede takes a CANON or a RETIRED node.
    assert set(hyper_lore.TRANSITIONS["supersede"][0]) == {"CANON", "RETIRED"}
    for verb, (required, _) in hyper_lore.TRANSITIONS.items():
        if verb not in ("reopen", "supersede"):
            assert len(required) == 1, verb


def test_reapproving_a_reopened_ex_canon_node(lore_repo, capsys, on) -> None:
    """Q9: identical bytes re-approve and keep the canon file; an edited body refuses."""
    canon, _ = _superseded_member(capsys, lore_repo)
    canon_file = lore_repo.path / "lore" / "canon" / f"{canon}.md"
    kept = canon_file.read_bytes()
    nonce = request(capsys, lore_repo, canon)
    ticket(lore_repo, "reopen", canon, nonce)
    assert gated(capsys, lore_repo, "reopen", canon, nonce)[0] == 0
    approve_with_ticket(capsys, lore_repo, canon)
    assert node(lore_repo, canon)["status"] == "CANON"
    assert canon_file.read_bytes() == kept

    canon2, _ = _superseded_member_two(capsys, lore_repo)
    nonce = request(capsys, lore_repo, canon2)
    ticket(lore_repo, "reopen", canon2, nonce)
    assert gated(capsys, lore_repo, "reopen", canon2, nonce)[0] == 0
    path = body_path(lore_repo, canon2)
    path.write_text(path.read_text(encoding="utf-8") + "\nEdited.\n", encoding="utf-8")
    nonce = request(capsys, lore_repo, canon2)
    ticket(lore_repo, "approve", canon2, nonce)
    code, _, err = gated(capsys, lore_repo, "approve", canon2, nonce)
    assert code == 5 and "already exists with other content" in err
    assert node(lore_repo, canon2)["status"] == "PROPOSED"


def _superseded_member_two(capsys, repo) -> tuple[str, str]:
    canon = propose(capsys, repo, "decision", "Second canon member")
    approve_with_ticket(capsys, repo, canon)
    new = consolidated(capsys, repo, [canon], title="The second consolidated rule")
    approve_with_ticket(capsys, repo, new)
    return canon, new


# -- E7: lineage --------------------------------------------------------------------------------


def test_show_lists_the_members_of_a_consolidated_node(lore_repo, capsys, on) -> None:
    """Show <consolidated> ends with one members line; show <member> is unchanged."""
    proposed, canon, _ = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon])
    approve_with_ticket(capsys, lore_repo, new)
    code, out, _ = lore(capsys, "show", new)
    assert code == 0
    assert out.splitlines()[-1] == f"members: {proposed} (SUPERSEDED), {canon} (SUPERSEDED)"
    code, member_out, _ = lore(capsys, "show", proposed)
    assert "members:" not in member_out


def test_list_superseded_by(lore_repo, capsys, on) -> None:
    """List --superseded-by <ID> lists only the nodes that ID superseded, as text and JSON."""
    proposed, canon, _ = drafted(capsys, lore_repo)
    new = consolidated(capsys, lore_repo, [proposed, canon])
    approve_with_ticket(capsys, lore_repo, new)
    code, out, _ = lore(capsys, "list", "--superseded-by", new)
    assert code == 0
    assert [line.split()[0] for line in out.splitlines()] == sorted([proposed, canon])
    code, out, _ = lore(capsys, "list", "--superseded-by", new, "--json")
    assert sorted(row["id"] for row in json.loads(out)) == sorted([proposed, canon])
    code, out, _ = lore(capsys, "list", "--superseded-by", "ADR-9999", "--json")
    assert json.loads(out) == []


def test_list_superseded_by_refuses_with_the_switch_off(lore_repo, capsys, off) -> None:
    """Switch off: the option refuses with a fixed message and exit 2, and prints no node."""
    for extra in ([], ["--json"]):
        code, out, err = lore(capsys, "list", "--superseded-by", "ADR-0001", *extra)
        assert code == 2
        assert out == ""
        assert hyper_lore.CONSOLIDATE_OFF in err
    code, _, _ = lore(capsys, "list")  # a plain list is untouched
    assert code == 0


# -- validate -----------------------------------------------------------------------------------


def test_validate_warns_on_an_invalid_consolidated_draft(lore_repo, capsys, on) -> None:
    """MR 11: a PROPOSED consolidated draft that fails E1 is a warning, never an error."""
    member = propose(capsys, lore_repo, "decision", "A member")
    new = consolidated(capsys, lore_repo, [member], extra="")
    code, out, _ = lore(capsys, "validate", "--json")
    report = json.loads(out)
    assert code == 0
    assert any(
        f["rule"] == "consolidation_invalid" and f["node"] == new for f in report["warnings"]
    )
    assert not report["errors"]


def test_validate_adds_nothing_with_the_switch_off(lore_repo, capsys, off) -> None:
    """Switch off: validate reports no consolidation finding."""
    member = propose(capsys, lore_repo, "decision", "A member")
    consolidated(capsys, lore_repo, [member], extra="")
    code, out, _ = lore(capsys, "validate", "--json")
    assert code == 0
    assert "consolidation_invalid" not in out


# -- switch off = today -------------------------------------------------------------------------


def run_off_sequence(capsys, repo, monkeypatch) -> bytes:
    """Run the fixed sequence on the fixture graph; return the resulting graph bytes.

    Request and approve ADR-0001 (two CANON targets), propose and approve a node that names a
    PROPOSED target, then request and reject CANON-0003, and reopen it. Nonces and the clock are
    fixed so the bytes are the same on every run.
    """
    counter = iter(range(1, 100))
    monkeypatch.setattr(hyper_lore.secrets, "token_hex", lambda n=16: f"{next(counter):032x}")
    approve_with_ticket(capsys, repo, "ADR-0001")
    proposed = propose(capsys, repo, "story", "A story to supersede")
    newer = propose(capsys, repo, "story", "The newer story", supersedes=(proposed,))
    approve_with_ticket(capsys, repo, newer)
    approve_with_ticket(capsys, repo, "CANON-0003", verb="reject")
    approve_with_ticket(capsys, repo, "CANON-0003", verb="reopen")
    return graph_bytes(repo)


def test_switch_off_graph_bytes_equal_start(lore_repo, capsys, clock, monkeypatch) -> None:
    """The graph a fixed sequence writes with the switch off equals the bytes Start's code wrote.

    The fixture was generated from the code at this test's own commit, before the change.
    """
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", False)
    monkeypatch.setattr(hyper_lore, "LORE_DRAFT_WARRANT", False)
    got = run_off_sequence(capsys, lore_repo, monkeypatch)
    assert got == OFF_FIXTURE.read_bytes()


def test_the_switch_is_on_in_the_repository() -> None:
    """The release ships consolidation and drafted warrants on."""
    assert hyper_lore.LORE_CONSOLIDATE is True
    assert hyper_lore.LORE_DRAFT_WARRANT is True
    assert FIXTURES_DIR.exists()
