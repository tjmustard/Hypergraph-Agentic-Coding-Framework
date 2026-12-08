"""Tests for the read-only verbs `consolidate plan` and `consolidate check` (slice 11).

The graphs are synthetic, in temp git repositories built from test_lore_core's fixture tree.
"""

from __future__ import annotations

import json
from pathlib import Path

import hyper_lore
import pytest
import test_lore_consolidate as engine
import test_lore_core as core
from test_lore_consolidate import consolidated, drafted, edit_node, propose, table
from test_lore_core import PENDING, approve_with_ticket, load, lore, request, save

lore_repo = core.lore_repo
_isolated = core._isolated
clock = core.clock


def graph(repo, *specs: dict) -> None:
    """Write a synthetic graph: each spec is the fields of one node."""
    data = load(repo)
    data["nodes"] = [
        {
            "id": spec["id"],
            "type": spec.get("type", "decision"),
            "status": spec.get("status", "PROPOSED"),
            "origin": spec.get("origin", "agent"),
            "context": spec.get("context"),
            "title": spec["id"],
            "anchors": {"components": spec.get("components", []), "files": [], "symbols": []},
            "supersedes": spec.get("supersedes", []),
            "relates_to": spec.get("relates_to", []),
        }
        for spec in specs
    ]
    save(repo, data)


def adr(number: int, *components: str, **fields) -> dict:
    """Adr."""
    return {"id": f"ADR-{number:04d}", "components": list(components), **fields}


def ids(*numbers: int) -> list[str]:
    """Ids."""
    return [f"ADR-{n:04d}" for n in numbers]


def pend(repo, node_id: str, expires: str = "2999-01-01T00:00:00+00:00") -> Path:
    """Pend."""
    path = repo.path / PENDING / f"{node_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema": hyper_lore.PENDING_SCHEMA,
                "id": node_id,
                "nonce": "0" * 32,
                "content_sha256": "0" * 64,
                "created_at": "2000-01-01T00:00:00+00:00",
                "expires_at": expires,
            }
        ),
        encoding="utf-8",
    )
    return path


def plan(capsys, *args: str) -> dict:
    """Plan."""
    code, out, err = lore(capsys, "consolidate", "plan", "--json", *args)
    assert code == 0, err
    return json.loads(out)


def members(result: dict) -> list[list[str]]:
    """Members."""
    return [group["members"] for group in result["groups"]]


def files(repo) -> dict[str, bytes]:
    """Files."""
    return {
        str(path.relative_to(repo.path)): path.read_bytes()
        for path in repo.path.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(repo.path).parts
    }


# -- plan ---------------------------------------------------------------------------------------

CHAINS = (
    adr(1, "alpha"),
    adr(2, supersedes=ids(1)),
    adr(3, supersedes=ids(2)),
    adr(4, "alpha"),
    adr(5, "alpha", origin="user-decision"),
    adr(6, status="REJECTED"),
)
MIXED = (
    adr(1, "alpha", "beta"),
    adr(2, "alpha"),
    {"id": "STORY-0001", "type": "story", "components": ["alpha"]},
    {"id": "STORY-0002", "type": "story", "components": ["alpha"], "status": "CANON"},
    adr(3, "gamma"),
    adr(4),
)
CONSOLIDATED = (
    adr(1, "alpha"),
    adr(2, "alpha"),
    adr(3, "alpha", context="consolidation", supersedes=ids(1, 2)),
    adr(4, "alpha"),
    adr(5, "alpha", status="SUPERSEDED"),
)


@pytest.mark.parametrize("specs", [CHAINS, MIXED, CONSOLIDATED], ids=["chains", "mixed", "cons"])
def test_every_live_node_appears_exactly_once(lore_repo, capsys, specs) -> None:
    """Every live node appears exactly once."""
    graph(lore_repo, *specs)
    result = plan(capsys)
    seen = [m for group in members(result) for m in group]
    seen += result["ungrouped"] + [entry["id"] for entry in result["apart"]]
    live = [s["id"] for s in specs if s.get("status", "PROPOSED") in ("PROPOSED", "CANON")]
    assert sorted(seen) == sorted(live)
    assert result["coverage"]["live"] == len(live)


def test_a_supersede_chain_groups_before_components(lore_repo, capsys) -> None:
    """A supersede chain groups before components."""
    graph(lore_repo, *CHAINS)
    result = plan(capsys)
    assert result["groups"] == [
        {"kind": "chain", "component": None, "type": "decision", "members": ids(1, 2, 3)}
    ]
    assert result["ungrouped"] == ids(4)


def test_there_is_no_default_group_size(lore_repo, capsys) -> None:
    """There is no default group size."""
    graph(lore_repo, *(adr(n, "alpha") for n in range(1, 16)))
    assert [len(g) for g in members(plan(capsys))] == [15]
    assert [len(g) for g in members(plan(capsys, "--max", "6"))] == [6, 6, 3]


@pytest.mark.parametrize("value", ["1", "0", "-3", "x"])
def test_max_below_two_is_a_usage_error(lore_repo, capsys, value) -> None:
    """Max below two is a usage error."""
    code, out, _ = lore(capsys, "consolidate", "plan", "--max", value)
    assert (code, out) == (2, "")


def test_the_component_with_more_ungrouped_nodes_takes_a_shared_node(lore_repo, capsys) -> None:
    """The component with more ungrouped nodes takes a shared node."""
    graph(lore_repo, adr(1, "alpha", "zeta"), adr(2, "alpha"), adr(3, "zeta"), adr(4, "zeta"))
    result = plan(capsys)
    assert [(g["component"], g["members"]) for g in result["groups"]] == [("zeta", ids(1, 3, 4))]
    assert result["ungrouped"] == ids(2)


def test_equal_counts_are_decided_by_component_name(lore_repo, capsys) -> None:
    """Equal counts are decided by component name."""
    graph(lore_repo, adr(1, "zeta", "alpha"), adr(2, "zeta"), adr(3, "alpha"))
    result = plan(capsys)
    assert [(g["component"], g["members"]) for g in result["groups"]] == [("alpha", ids(1, 3))]
    assert result["ungrouped"] == ids(2)


def test_counts_are_of_the_nodes_still_ungrouped(lore_repo, capsys) -> None:
    """After "big" takes ids 1-4, "late" (3 left) goes before "mid" (2 left)."""
    graph(
        lore_repo,
        adr(1, "big"),
        adr(2, "big"),
        adr(3, "big", "mid"),
        adr(4, "big", "mid"),
        adr(5, "big"),
        adr(6, "mid"),
        adr(7, "mid", "late"),
        adr(8, "late"),
        adr(9, "late"),
    )
    assert [(g["component"], g["members"]) for g in plan(capsys)["groups"]] == [
        ("big", ids(1, 2, 3, 4, 5)),
        ("late", ids(7, 8, 9)),
    ]


def test_stories_and_decisions_are_never_mixed(lore_repo, capsys) -> None:
    """Stories and decisions are never mixed."""
    graph(
        lore_repo,
        adr(1, "alpha"),
        {"id": "STORY-0001", "type": "story", "components": ["alpha"], "supersedes": ids(1)},
    )
    result = plan(capsys)
    assert result["groups"] == []
    assert result["ungrouped"] == ["ADR-0001", "STORY-0001"]


def test_related_members_come_first_inside_a_group(lore_repo, capsys) -> None:
    """Related members come first inside a group."""
    graph(lore_repo, adr(1, "alpha"), adr(2, "alpha"), adr(3, "alpha", relates_to=ids(2)))
    assert members(plan(capsys)) == [ids(2, 3, 1)]


def test_relates_to_never_forms_a_group(lore_repo, capsys) -> None:
    """Relates to never forms a group."""
    graph(lore_repo, adr(1), adr(2, relates_to=ids(1)))
    assert plan(capsys)["groups"] == []


def test_nodes_listed_apart_carry_their_reasons(lore_repo, capsys) -> None:
    """Nodes listed apart carry their reasons."""
    graph(lore_repo, *CONSOLIDATED, adr(6, "alpha", origin="user-decision"), adr(7, "alpha"))
    pend(lore_repo, "ADR-0007")
    result = plan(capsys)
    assert result["apart"] == [
        {"id": "ADR-0001", "reason": "already consolidated by ADR-0003"},
        {"id": "ADR-0002", "reason": "already consolidated by ADR-0003"},
        {"id": "ADR-0006", "reason": "listed apart: user decision"},
        {"id": "ADR-0007", "reason": "busy"},
    ]
    assert members(result) == [ids(3, 4)]


def test_unanchored_nodes_are_counted(lore_repo, capsys) -> None:
    """Unanchored nodes are counted."""
    graph(lore_repo, *(adr(n, "alpha") for n in range(1, 6)), *(adr(n) for n in range(6, 11)))
    code, out, _ = lore(capsys, "consolidate", "plan")
    assert code == 0
    assert out.splitlines()[-1] == "coverage: 5 of 10 live nodes anchor a component; 5 have none"
    assert plan(capsys)["coverage"] == {"anchored": 5, "live": 10, "unanchored": 5}


def test_text_is_deterministic_and_matches_json(lore_repo, capsys) -> None:
    """Text is deterministic and matches json."""
    graph(lore_repo, *MIXED, adr(5, "alpha", origin="user-decision"))
    first = lore(capsys, "consolidate", "plan")[1]
    assert lore(capsys, "consolidate", "plan")[1] == first
    assert first.splitlines() == [
        "group 1 (decision, 2 nodes, by component alpha): ADR-0001 ADR-0002",
        "group 2 (story, 2 nodes, by component alpha): STORY-0001 STORY-0002",
        "ungrouped: ADR-0003 ADR-0004",
        "apart:",
        "  ADR-0005 (listed apart: user decision)",
        "coverage: 6 of 7 live nodes anchor a component; 1 have none",
    ]
    result = plan(capsys)
    assert members(result) == [ids(1, 2), ["STORY-0001", "STORY-0002"]]
    assert result["ungrouped"] == ids(3, 4)
    assert result["apart"] == [{"id": "ADR-0005", "reason": "listed apart: user decision"}]


def test_plan_and_check_write_nothing(lore_repo, capsys) -> None:
    """Not even an expired pending record is removed."""
    graph(lore_repo, *CONSOLIDATED)
    expired = pend(lore_repo, "ADR-0004", expires="2000-01-02T00:00:00+00:00")
    before = files(lore_repo)
    assert "ADR-0004" in [m for g in members(plan(capsys)) for m in g]
    lore(capsys, "consolidate", "check")
    assert files(lore_repo) == before
    assert expired.exists()


@pytest.mark.parametrize("switch", [False, True])
def test_both_verbs_run_with_the_switch_off_or_on(lore_repo, capsys, monkeypatch, switch) -> None:
    """Both verbs run with the switch off or on."""
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", switch)
    new = consolidated(capsys, lore_repo, list(drafted(capsys, lore_repo)))
    assert lore(capsys, "consolidate", "plan")[0] == 0
    assert lore(capsys, "consolidate", "check", new)[0] == 0


# -- check --------------------------------------------------------------------------------------


def test_a_clean_node_exits_0(lore_repo, capsys) -> None:
    """One PROPOSED, one CANON and one stale member; named and by default."""
    new = consolidated(capsys, lore_repo, list(drafted(capsys, lore_repo)))
    assert lore(capsys, "consolidate", "check", new)[:2] == (0, "")
    assert lore(capsys, "consolidate", "check")[:2] == (0, "")


E1_FAILURES = [value for name, value in sorted(vars(engine).items()) if name.startswith("_bad_")]


@pytest.mark.parametrize("build", E1_FAILURES, ids=lambda f: f.__name__[5:])
def test_each_structural_failure_is_one_line_per_problem(lore_repo, capsys, build) -> None:
    """Each structural failure is one line per problem."""
    new, expected = build(capsys, lore_repo)
    _, data = hyper_lore.read_graph(lore_repo.path)
    node = hyper_lore.node_map(data)[new]
    code, out, _ = lore(capsys, "consolidate", "check", new)
    lines = out.splitlines()
    assert code == 1
    assert all(line.startswith(f"{new}: ") for line in lines)
    assert any(expected in line for line in lines), lines
    if node.get("context") == "consolidation":
        assert lines == hyper_lore.consolidated_problems(data, node, lore_repo.path)


def test_a_shared_member_names_both_nodes(lore_repo, capsys) -> None:
    """A shared member names both nodes."""
    one = propose(capsys, lore_repo, "decision", "Member one")
    first = consolidated(capsys, lore_repo, [one], title="First rule")
    second = consolidated(capsys, lore_repo, [one], title="Second rule")
    code, out, _ = lore(capsys, "consolidate", "check")
    assert code == 1
    assert out.splitlines() == [
        f"{first}: member {one} is already in {second}, another consolidated node",
        f"{second}: member {one} is already in {first}, another consolidated node",
    ]


def test_a_member_with_a_pending_request_is_a_problem(lore_repo, capsys) -> None:
    """A member with a pending request is a problem."""
    one = propose(capsys, lore_repo, "decision", "Member one")
    new = consolidated(capsys, lore_repo, [one])
    request(capsys, lore_repo, one)
    code, out, _ = lore(capsys, "consolidate", "check", new)
    assert (code, out) == (1, f"{new}: member {one} has a pending approval request\n")


def test_an_unknown_or_ordinary_id_is_one_line(lore_repo, capsys) -> None:
    """An unknown or ordinary id is one line."""
    one = propose(capsys, lore_repo, "decision", "Ordinary", extra=table([]))
    code, out, _ = lore(capsys, "consolidate", "check", "ADR-9999", one)
    assert code == 1
    assert out.splitlines() == [
        "ADR-9999: no such lore node",
        f"{one}: not a consolidated node (context is None, not consolidation)",
    ]


def test_the_default_set_is_the_proposed_consolidation_nodes(lore_repo, capsys) -> None:
    """The default set is the proposed consolidation nodes."""
    one = propose(capsys, lore_repo, "decision", "Member one")
    new = consolidated(capsys, lore_repo, [one], extra="")
    assert lore(capsys, "consolidate", "check")[0] == 1
    edit_node(lore_repo, new, status="REJECTED")
    assert lore(capsys, "consolidate", "check")[:2] == (0, "")


def test_a_bare_check_leaves_an_approved_node_alone(
    lore_repo, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P227: a CANON consolidated node (its members now SUPERSEDED) is checked only when named."""
    monkeypatch.setattr(hyper_lore, "LORE_CONSOLIDATE", True)
    one = propose(capsys, lore_repo, "decision", "Member one")
    done = consolidated(capsys, lore_repo, [one], title="The approved rule")
    approve_with_ticket(capsys, lore_repo, done)
    two = propose(capsys, lore_repo, "decision", "Member two")
    consolidated(capsys, lore_repo, [two], title="The drafted rule")
    assert lore(capsys, "consolidate", "check")[:2] == (0, "")
    code, out, _ = lore(capsys, "consolidate", "check", done)
    assert code == 1
    assert f"{done}: status is CANON, not PROPOSED" in out.splitlines()
