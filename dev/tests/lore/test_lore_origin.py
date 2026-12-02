"""The lore-origin gate: import refusal, `validate --origin-gate`, and the merge driver's report.

Every graph here is synthetic and lives in a temp git repository under tmp_path.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
from pathlib import Path

import hyper_lore
import pytest
import yaml
from conftest import FIXTURES_DIR, GitRepo

GRAPH = "lore_hypergraph.yml"
ADR_FIXTURES = FIXTURES_DIR / "lore" / "adr"
HACF_ENV = ("HACF_OUTBOX", "HACF_AUTONOMOUS", "HACF_SLICE", "HACF_RUN_ID")
REFUSAL = (
    "origin user-decision cannot be imported; "
    "a person makes a decision binding with the approval verbs"
)
OTHER_ORIGINS = tuple(o for o in hyper_lore.ORIGINS if o != "user-decision")
ARRIVES = "user-decision node {} arrives from the other side; validate --origin-gate will refuse it"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep outer git, merge and engine variables away; never give the CLI a TTY in-process."""
    for key in list(os.environ):
        if key.startswith(("GIT_", "GITHEAD_")) or key in HACF_ENV:
            monkeypatch.delenv(key)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


@pytest.fixture
def repo(tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """Return a temp git repository with the working directory inside it."""
    tmp_git_repo.write(".gitignore", ".agents/state/\n")
    for key, value in tmp_git_repo.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_git_repo.path)
    return tmp_git_repo


def lore(capsys: pytest.CaptureFixture, *args: str) -> tuple[int, str, str]:
    """Run hyper_lore.main in-process; return (exit code, stdout, stderr)."""
    capsys.readouterr()
    code = hyper_lore.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def sha(data: bytes) -> str:
    """Return the sha256 hex digest of data."""
    return hashlib.sha256(data).hexdigest()


def body_rel(node_id: str) -> str:
    """Return the body path of a synthetic decision."""
    return f"lore/ADRs/{node_id}-synthetic.md"


def make_node(repo: GitRepo, node_id: str, origin: str, text: str = "Body.\n") -> dict:
    """Write a body file and return a schema-valid PROPOSED decision node pointing at it."""
    rel = body_rel(node_id)
    repo.write(rel, text)
    return {
        "id": node_id,
        "type": "decision",
        "title": f"Synthetic {node_id}",
        "status": "PROPOSED",
        "origin": origin,
        "context": None,
        "pointer": {"path": rel},
        "content_sha256": sha(text.encode()),
        "anchors": {"components": [], "files": [], "symbols": []},
        "planned": {"components": [], "files": []},
        "relates_to": [],
        "supersedes": [],
        "superseded_by": None,
        "stale": False,
        "stale_reason": None,
        "legacy": None,
        "provenance": {
            "created_by": "test",
            "created_at": "2026-01-01T00:00:00+00:00",
            "source": None,
            "session_id": None,
            "run_id": None,
        },
        "approval": None,
        "history": [
            {
                "at": "2026-01-01T00:00:00+00:00",
                "from": None,
                "to": "PROPOSED",
                "by": "test",
                "warrant": None,
                "ref": "synthetic",
            }
        ],
    }


def graph_text(*nodes: dict) -> str:
    """Return the YAML text of a graph holding the nodes."""
    return yaml.safe_dump(
        {
            "schema": "hacf.lore/v1",
            "id_counters": {"ADR": 99, "STORY": 0, "CANON": 0},
            "nodes": list(nodes),
        },
        sort_keys=False,
    )


def save(repo: GitRepo, *nodes: dict) -> None:
    """Write a graph holding the nodes."""
    repo.write(GRAPH, graph_text(*nodes))


def gate(capsys, *args: str) -> tuple[int, str, str]:
    """Run validate --origin-gate."""
    return lore(capsys, "validate", "--origin-gate", *args)


def gate_lines(out: str) -> list[str]:
    """Return the output lines the origin gate itself reported."""
    return [line for line in out.splitlines() if "[origin_gate]" in line]


@pytest.fixture
def decided(repo: GitRepo) -> tuple[GitRepo, dict]:
    """Return a repository whose HEAD holds one user-decision node, and that node."""
    node = make_node(repo, "ADR-0001", "user-decision")
    save(repo, node)
    repo.commit("a committed user decision")
    return repo, node


# ---------------------------------------------------------------------------
# import
# ---------------------------------------------------------------------------


def draft(repo: GitRepo, node_id: str, origin: str) -> str:
    """Write a lore draft with the origin and return its path."""
    rel = body_rel(node_id)
    repo.write(
        rel,
        f"---\nhacf_lore_draft: 1\nid: {node_id}\ntype: decision\n"
        f"title: Draft {node_id}\norigin: {origin}\n---\n\nBody.\n",
    )
    return rel


@pytest.mark.parametrize("origin", hyper_lore.ORIGINS)
def test_import_refuses_only_user_decision(repo: GitRepo, capsys, origin: str) -> None:
    """Of every origin, only user-decision is refused, leaving the graph bytes alone."""
    assert lore(capsys, "init")[0] == 0
    before = (repo.path / GRAPH).read_bytes()
    code, out, err = lore(capsys, "import", "--drafts", draft(repo, "ADR-0001", origin))
    if origin == "user-decision":
        assert code == 1, out + err
        assert REFUSAL in err
        assert (repo.path / GRAPH).read_bytes() == before
    else:
        assert code == 0, err
        data = yaml.safe_load((repo.path / GRAPH).read_text(encoding="utf-8"))
        assert [n["origin"] for n in data["nodes"]] == [origin]


def test_import_refusal_writes_nothing_of_a_batch(repo: GitRepo, capsys) -> None:
    """One refused draft stops the whole batch."""
    good = draft(repo, "ADR-0001", "agent")
    bad = draft(repo, "ADR-0002", "user-decision")
    code, out, err = lore(capsys, "import", "--drafts", good, bad)
    assert code == 1, out + err
    assert REFUSAL in err
    assert not (repo.path / GRAPH).exists()


def test_import_refusal_names_every_refused_draft(repo: GitRepo, capsys) -> None:
    """A batch refusal names each refused draft and no other."""
    rels = [draft(repo, "ADR-0001", "user-decision"), draft(repo, "ADR-0002", "agent")]
    rels.append(draft(repo, "ADR-0003", "user-decision"))
    code, out, err = lore(capsys, "import", "--drafts", *rels)
    assert code == 1, out + err
    assert [line.strip() for line in err.splitlines()[1:]] == [
        f"{rels[0]}: {REFUSAL}",
        f"{rels[2]}: {REFUSAL}",
    ]
    assert not (repo.path / GRAPH).exists()


def test_import_adr_dirs_keeps_origin_import(repo: GitRepo, capsys) -> None:
    """The docs/adr importer still writes origin import."""
    shutil.copytree(ADR_FIXTURES / "core", repo.path / "docs" / "adr")
    repo.commit("legacy ADRs")
    code, _, err = lore(capsys, "import", "--adr-dirs", "docs/adr")
    assert code == 0, err
    data = yaml.safe_load((repo.path / GRAPH).read_text(encoding="utf-8"))
    assert data["nodes"] and {n["origin"] for n in data["nodes"]} == {"import"}


# ---------------------------------------------------------------------------
# validate --origin-gate
# ---------------------------------------------------------------------------


def test_gate_passes_an_unchanged_user_decision(decided, capsys) -> None:
    """A user decision equal to HEAD's passes."""
    code, out, err = gate(capsys)
    assert code == 0, out + err
    assert gate_lines(out) == []


def test_gate_refuses_a_new_user_decision(decided, capsys) -> None:
    """A user decision HEAD lacks fails."""
    repo, old = decided
    save(repo, old, make_node(repo, "ADR-0002", "user-decision"))
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0002" in gate_lines(out)[0]


@pytest.mark.parametrize("change", ["body file", "recorded sha", "both"])
def test_gate_refuses_a_changed_body(decided, capsys, change: str) -> None:
    """A changed body file, recorded sha, or both, fails."""
    repo, node = decided
    text = "Another body.\n"
    if change in ("body file", "both"):
        repo.write(node["pointer"]["path"], text)
    if change in ("recorded sha", "both"):
        save(repo, {**node, "content_sha256": sha(text.encode())})
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0001" in gate_lines(out)[0]


def test_gate_refuses_a_missing_body_file(decided, capsys) -> None:
    """A user decision without its body file fails."""
    repo, node = decided
    (repo.path / node["pointer"]["path"]).unlink()
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1


def test_gate_refuses_agent_changed_to_user_decision(repo: GitRepo, capsys) -> None:
    """Changing an origin to user-decision fails."""
    node = make_node(repo, "ADR-0001", "agent")
    save(repo, node)
    repo.commit("an agent proposal")
    save(repo, {**node, "origin": "user-decision"})
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0001" in gate_lines(out)[0]


def test_gate_refuses_a_duplicate_id_that_hides_a_new_body(decided, capsys) -> None:
    """A second node reusing an allowed id fails."""
    repo, node = decided
    forged = {**make_node(repo, "ADR-0002", "user-decision", "Forged.\n"), "id": "ADR-0001"}
    save(repo, node, forged)
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1


def test_gate_head_without_a_graph_allows_none(repo: GitRepo, capsys) -> None:
    """A HEAD with no graph allows no user decision."""
    repo.commit("no graph yet")
    save(repo, make_node(repo, "ADR-0001", "user-decision"))
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1


def test_gate_passes_a_graph_without_user_decisions(repo: GitRepo, capsys) -> None:
    """Other origins are not the gate's business."""
    repo.commit("no graph yet")
    save(repo, make_node(repo, "ADR-0001", "agent"))
    code, out, err = gate(capsys)
    assert code == 0, out + err


def assert_unknown(result: tuple[int, str, str]) -> None:
    """The gate could not tell: exit 3 and the reason on one line."""
    code, out, err = result
    assert code == 3, out + err
    assert "origin gate: unknown (" in out


def test_gate_outside_a_git_work_tree_is_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Outside git the gate exits 3."""
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(plain)
    assert_unknown(gate(capsys))


def test_gate_unknown_in_json_is_not_ok(decided, capsys) -> None:
    """--json reports not ok, with the reason on stderr and exit 3."""
    code, out, err = gate(capsys, "--json", "--against", "no-such-rev")
    assert code == 3, out + err
    assert json.loads(out)["ok"] is False
    assert "origin gate: unknown (" in err


@pytest.mark.parametrize("option", [(), ("--against", "HEAD")])
def test_gate_on_an_unborn_branch_allows_none(repo: GitRepo, capsys, option) -> None:
    """R256: an unborn HEAD is "no graph", so every user decision is an error."""
    repo.git("checkout", "-q", "--orphan", "unborn")
    save(repo, make_node(repo, "ADR-0001", "user-decision"))
    code, out, _ = gate(capsys, *option)
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0001" in gate_lines(out)[0]


def test_gate_on_an_unborn_branch_passes_without_user_decisions(repo: GitRepo, capsys) -> None:
    """R256: an unborn HEAD with no user decision passes."""
    repo.git("checkout", "-q", "--orphan", "unborn")
    save(repo, make_node(repo, "ADR-0001", "agent"))
    code, out, err = gate(capsys)
    assert code == 0, out + err


@pytest.mark.parametrize("rev", ["no-such-rev", "main-typo"])
def test_gate_on_an_unborn_branch_with_a_named_bad_rev_is_unknown(
    repo: GitRepo, capsys, rev: str
) -> None:
    """R256: only the default HEAD reads as "no graph"; a named unreadable rev is unknown."""
    repo.git("checkout", "-q", "--orphan", "unborn")
    save(repo, make_node(repo, "ADR-0001", "user-decision"))
    assert_unknown(gate(capsys, "--against", rev))


def with_status(node: dict, status: str) -> dict:
    """Return the node carrying the status, with a history that reaches it."""
    if status == "PROPOSED":
        return node
    step = {**node["history"][0], "from": "PROPOSED", "to": status}
    return {**node, "status": status, "history": [*node["history"], step]}


@pytest.mark.parametrize("live", ["PROPOSED", "CANON"])
@pytest.mark.parametrize("dead", ["REJECTED", "RETIRED", "SUPERSEDED"])
def test_gate_refuses_a_revived_user_decision(repo: GitRepo, capsys, dead: str, live: str) -> None:
    """R256: a dead user decision that is live again is an error."""
    node = make_node(repo, "ADR-0001", "user-decision")
    save(repo, with_status(node, dead))
    repo.commit("a dead user decision")
    save(repo, with_status(node, live))
    code, out, _ = gate(capsys)
    assert code == 1, out
    assert len(gate_lines(out)) == 1
    assert f"user-decision node ADR-0001 re-binds a {dead} node" in gate_lines(out)[0]


@pytest.mark.parametrize(
    ("before", "after"),
    [("PROPOSED", "CANON"), ("REJECTED", "REJECTED"), ("CANON", "RETIRED")],
)
def test_gate_allows_approval_and_dead_user_decisions(
    repo: GitRepo, capsys, before: str, after: str
) -> None:
    """R256: approving a user decision, or leaving it dead, is not a revival."""
    node = make_node(repo, "ADR-0001", "user-decision")
    save(repo, with_status(node, before))
    repo.commit("a user decision")
    save(repo, with_status(node, after))
    _, out, _ = gate(capsys)
    assert gate_lines(out) == []


@pytest.mark.parametrize("rev", ["no-such-rev", "--output=x", "HEAD:.gitignore"])
def test_gate_with_a_bad_rev_is_unknown(decided, capsys, rev: str) -> None:
    """A rev naming no commit exits 3 and is never read as an option."""
    repo, _ = decided
    assert_unknown(gate(capsys, f"--against={rev}"))
    assert not (repo.path / "x").exists()


def test_gate_with_an_unreadable_head_graph_is_unknown(decided, capsys) -> None:
    """A graph at HEAD that does not parse exits 3."""
    repo, node = decided
    repo.write(GRAPH, "nodes: [\n")
    repo.commit("a broken graph")
    save(repo, node)
    assert_unknown(gate(capsys))


def test_gate_with_a_missing_head_blob_is_unknown(decided, capsys) -> None:
    """A graph blob git cannot read exits 3, not 'no graph'."""
    repo, _ = decided
    blob = repo.git("rev-parse", f"HEAD:{GRAPH}").strip()
    (repo.path / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    assert_unknown(gate(capsys))


def test_gate_against_another_rev(decided, capsys) -> None:
    """--against chooses the compared rev."""
    repo, old = decided
    first = repo.git("rev-parse", "HEAD").strip()
    save(repo, old, make_node(repo, "ADR-0002", "user-decision"))
    repo.commit("a second decision")
    assert gate(capsys)[0] == 0
    code, out, _ = gate(capsys, "--against", first)
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0002" in gate_lines(out)[0]


def test_gate_graph_option_checks_that_file_read_only(decided, capsys) -> None:
    """--graph checks the named file and writes nothing."""
    repo, old = decided
    staged = repo.scratch / "staged.yml"
    staged.write_text(
        graph_text(old, make_node(repo, "ADR-0002", "user-decision")), encoding="utf-8"
    )
    before = (repo.path / GRAPH).read_bytes(), staged.read_bytes()
    assert gate(capsys)[0] == 0
    code, out, _ = gate(capsys, "--graph", str(staged))
    assert code == 1, out
    assert len(gate_lines(out)) == 1 and "ADR-0002" in gate_lines(out)[0]
    assert ((repo.path / GRAPH).read_bytes(), staged.read_bytes()) == before


def test_gate_graph_option_with_a_missing_file_fails(decided, capsys) -> None:
    """A --graph file that cannot be read is a usage error."""
    repo, _ = decided
    code, out, err = gate(capsys, "--graph", str(repo.scratch / "absent.yml"))
    assert code == 2, out + err
    assert "absent.yml" in err


@pytest.mark.parametrize("option", [("--against", "HEAD"), ("--graph", GRAPH)])
def test_gate_options_need_the_gate_flag(decided, capsys, option) -> None:
    """--against and --graph are refused without --origin-gate."""
    code, _, err = lore(capsys, "validate", *option)
    assert code == 2
    assert "--origin-gate" in err


def test_plain_validate_is_not_stricter(decided, capsys) -> None:
    """Without the flag, a new user decision still validates."""
    repo, old = decided
    save(repo, old, make_node(repo, "ADR-0002", "user-decision"))
    code, out, err = lore(capsys, "validate")
    assert code == 0, out + err
    assert gate_lines(out) == []


# ---------------------------------------------------------------------------
# merge driver
# ---------------------------------------------------------------------------


def drive(repo: GitRepo, capsys, base: str, ours: str, theirs: str) -> tuple[int, str, str]:
    """Run merge-driver over three graph texts; return (code, stderr, merged text)."""
    paths = []
    for label, text in (("base", base), ("ours", ours), ("theirs", theirs)):
        path = repo.scratch / f"{label}.yml"
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    code, _, err = lore(capsys, "merge-driver", *map(str, paths), GRAPH)
    return code, err, paths[1].read_text(encoding="utf-8")


def test_merge_driver_reports_an_arriving_user_decision(repo: GitRepo, capsys) -> None:
    """An arriving user decision is named and merged."""
    kept = make_node(repo, "ADR-0001", "user-decision")
    new = make_node(repo, "ADR-0002", "user-decision")
    other = make_node(repo, "ADR-0003", "agent")
    code, err, merged = drive(
        repo, capsys, graph_text(kept), graph_text(kept), graph_text(kept, new, other)
    )
    assert code == 0, err
    assert err.splitlines() == [ARRIVES.format("ADR-0002")]
    assert [n["id"] for n in yaml.safe_load(merged)["nodes"]] == [
        "ADR-0001",
        "ADR-0002",
        "ADR-0003",
    ]


@pytest.mark.parametrize("field", ["origin", "body"])
def test_merge_driver_reports_a_changed_user_decision(repo: GitRepo, capsys, field: str) -> None:
    """A changed origin or body is named and merged."""
    node = make_node(repo, "ADR-0001", "user-decision")
    ours = {**node, "origin": "agent"} if field == "origin" else node
    theirs = node if field == "origin" else {**node, "content_sha256": sha(b"other")}
    code, err, merged = drive(repo, capsys, graph_text(ours), graph_text(ours), graph_text(theirs))
    assert code == 0, err
    assert err.splitlines() == [ARRIVES.format("ADR-0001")]
    assert yaml.safe_load(merged)["nodes"] == [theirs]


def test_merge_driver_is_quiet_about_our_own_user_decision(repo: GitRepo, capsys) -> None:
    """Our own unchanged user decision is not named."""
    node = make_node(repo, "ADR-0001", "user-decision")
    other = make_node(repo, "ADR-0002", "agent")
    code, err, _ = drive(repo, capsys, graph_text(node), graph_text(node), graph_text(node, other))
    assert code == 0, err
    assert err == ""
