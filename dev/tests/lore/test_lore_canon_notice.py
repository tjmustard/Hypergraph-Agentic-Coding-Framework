"""`validate` reports a CANON record that a CANON record supersedes, as a notice (B30, R417).

Output only: no exit code, `ok`, finding, `--strict` result or `--origin-gate` output changes.
Every graph is synthetic (ids ADR-9001 to ADR-9003) and lives in a temp git repository under
tmp_path; nothing reads this project's own lore.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys

import hyper_lore
import pytest
import yaml
from conftest import GitRepo

GRAPH = "lore_hypergraph.yml"
APPROVER = "Lore Tester <lore@example.invalid>"
AT = "2026-10-21T12:00:00+00:00"
HACF_ENV = ("HACF_OUTBOX", "HACF_AUTONOMOUS", "HACF_SLICE", "HACF_RUN_ID")
OLD, NEW, DRAFT = "ADR-9001", "ADR-9002", "ADR-9003"


def notice(old: str = OLD, new: str = NEW) -> str:
    """The notice line for CANON `old` that CANON `new` supersedes."""
    return (
        f"notice: {old} is CANON while CANON {new} supersedes it, "
        f"and {old} has no superseded_by link (read-only report)"
    )


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep outer git, merge and engine variables away; never give the CLI a TTY in-process."""
    for key in list(os.environ):
        if key.startswith(("GIT_", "GITHEAD_")) or key in HACF_ENV:
            monkeypatch.delenv(key)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


@pytest.fixture
def repo(tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """A temp git repository with the working directory inside it."""
    tmp_git_repo.write(".gitignore", ".agents/state/\n")
    for key, value in tmp_git_repo.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_git_repo.path)
    return tmp_git_repo


def sha(data: bytes) -> str:
    """The sha256 hex digest of data."""
    return hashlib.sha256(data).hexdigest()


def node(repo: GitRepo, nid: str, status: str, **fields: object) -> dict:
    """A schema-valid node of `status` (CANON ones carry an approval and their canon file)."""
    body = f"# {nid}\n\nSynthetic.\n".encode()
    binding = status in ("CANON", "SUPERSEDED")
    rel = f"lore/ADRs/{nid}-synthetic.md"
    repo.write(rel, body.decode())
    if status == "CANON":
        repo.write(f"lore/canon/{nid}.md", body.decode())
    warrant = f"approved {nid}"
    history = [
        {"at": AT, "from": None, "to": "PROPOSED", "by": "agent", "warrant": None, "ref": None}
    ]
    if binding:
        history.append(
            {
                "at": AT,
                "from": "PROPOSED",
                "to": "CANON",
                "by": APPROVER,
                "warrant": warrant,
                "ref": None,
            }
        )
    if status == "SUPERSEDED":
        history.append(
            {
                "at": AT,
                "from": "CANON",
                "to": "SUPERSEDED",
                "by": APPROVER,
                "warrant": None,
                "ref": None,
            }
        )
    approval = (
        {
            "approved_by": APPROVER,
            "approved_at": AT,
            "warrant": warrant,
            "warrant_sha256": sha(warrant.encode()),
            "method": "tty-confirm",
            "content_sha256": sha(body),
            "nonce": "b" * 32,
        }
        if binding
        else None
    )
    base = {
        "id": nid,
        "type": "decision",
        "title": f"Synthetic {nid}",
        "status": status,
        "origin": "agent",
        "context": None,
        "pointer": {"path": rel},
        "content_sha256": sha(body),
        "anchors": {"components": [], "files": [], "symbols": []},
        "planned": {"components": [], "files": []},
        "relates_to": [],
        "supersedes": [],
        "superseded_by": None,
        "stale": False,
        "stale_reason": None,
        "legacy": None,
        "provenance": {
            "created_by": "agent",
            "created_at": AT,
            "source": None,
            "session_id": None,
            "run_id": None,
        },
        "approval": approval,
        "history": history,
    }
    return {**base, **fields}


def save(repo: GitRepo, *nodes: dict) -> None:
    """Write a graph holding the nodes."""
    doc = {"schema": "hacf.lore/v1", "id_counters": {"ADR": 9999, "STORY": 0, "CANON": 0}}
    repo.write(GRAPH, yaml.safe_dump({**doc, "nodes": list(nodes)}, sort_keys=False))


def b30(repo: GitRepo, back_link: bool = False) -> None:
    """The B30 shape: CANON 9002 supersedes CANON 9001, and a PROPOSED 9003 also does."""
    if back_link:
        old = node(repo, OLD, "SUPERSEDED", superseded_by=NEW)
    else:
        old = node(repo, OLD, "CANON")
    save(
        repo,
        old,
        node(repo, NEW, "CANON", supersedes=[OLD]),
        node(repo, DRAFT, "PROPOSED", supersedes=[OLD]),
    )


def lore(capsys: pytest.CaptureFixture, *args: str) -> tuple[int, str, str]:
    """Run hyper_lore.main in-process; return (exit code, stdout, stderr)."""
    capsys.readouterr()
    code = hyper_lore.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


# ---- the function -------------------------------------------------------------------------------


def test_the_function_names_each_canon_pair_sorted() -> None:
    """One line per (X, Y); only CANON targets without a back-link; sorted by (X, Y)."""
    data = {
        "nodes": [
            {"id": "ADR-9002", "status": "CANON", "supersedes": ["ADR-9001", "ADR-9004"]},
            {"id": "ADR-9001", "status": "CANON", "superseded_by": None},
            {"id": "ADR-9004", "status": "CANON", "superseded_by": ""},
            {"id": "ADR-9005", "status": "CANON", "supersedes": ["ADR-9004"]},
            {"id": "ADR-9003", "status": "PROPOSED", "supersedes": ["ADR-9001"]},
            {"id": "ADR-9006", "status": "CANON", "supersedes": ["ADR-9007", "ADR-9099"]},
            {"id": "ADR-9007", "status": "SUPERSEDED", "superseded_by": "ADR-9006"},
            {"id": "ADR-9008", "status": "CANON", "supersedes": ["ADR-9009"]},
            {"id": "ADR-9009", "status": "CANON", "superseded_by": "ADR-9008"},
        ]
    }
    assert hyper_lore.canon_supersede_notices(data) == [
        notice("ADR-9001", "ADR-9002"),
        notice("ADR-9004", "ADR-9002"),
        notice("ADR-9004", "ADR-9005"),
    ]


def test_the_function_is_quiet_on_an_empty_or_odd_graph() -> None:
    """No graph, no nodes, a non-list `supersedes` or a non-dict node: no line and no error."""
    assert hyper_lore.canon_supersede_notices(None) == []
    assert hyper_lore.canon_supersede_notices({"nodes": []}) == []
    odd = {"nodes": [{"id": "ADR-9002", "status": "CANON", "supersedes": "ADR-9001"}, 7, None]}
    assert hyper_lore.canon_supersede_notices(odd) == []


# ---- validate ---------------------------------------------------------------------------------


def test_text_validate_prints_the_one_notice_and_stays_ok(repo: GitRepo, capsys) -> None:
    """The B30 shape: exactly one notice, before the status line; exit 0; the status is ok."""
    b30(repo)
    code, out, err = lore(capsys, "validate")
    lines = out.splitlines()
    assert code == 0, out + err
    assert lines.count(notice()) == 1 and sum(x.startswith("notice:") for x in lines) == 1
    assert lines[-1] == "validate: ok"
    assert lines.index(notice()) == len(lines) - 2  # just before the closing status line


def test_strict_validate_keeps_its_exit_and_status(repo: GitRepo, capsys) -> None:
    """`--strict` is ok with the notice when nothing else warns."""
    b30(repo)
    code, out, _ = lore(capsys, "validate", "--strict")
    assert code == 0, out
    assert notice() in out.splitlines() and out.splitlines()[-1] == "validate --strict: ok"


def test_json_validate_adds_notices_and_keeps_ok(repo: GitRepo, capsys) -> None:
    """JSON gets `notices`, and `ok`, `errors` and `warnings` are what they were."""
    b30(repo)
    code, out, _ = lore(capsys, "validate", "--json")
    report = json.loads(out)
    assert code == 0 and report["ok"] is True
    assert report["notices"] == [notice()]
    assert report["errors"] == [] and report["warnings"] == []


def test_a_back_link_silences_the_notice(repo: GitRepo, capsys) -> None:
    """With `superseded_by` set (and the node SUPERSEDED) there is no notice and no key."""
    b30(repo, back_link=True)
    code, out, _ = lore(capsys, "validate")
    assert code == 0 and "notice:" not in out
    code, out, _ = lore(capsys, "validate", "--json")
    assert code == 0 and "notices" not in json.loads(out)


def test_a_proposed_superseder_gives_no_notice(repo: GitRepo, capsys) -> None:
    """Only a CANON superseder counts: 9003 is PROPOSED, so 9001 with only 9003 has none."""
    save(
        repo,
        node(repo, OLD, "CANON"),
        node(repo, DRAFT, "PROPOSED", supersedes=[OLD]),
    )
    code, out, _ = lore(capsys, "validate")
    assert code == 0 and "notice:" not in out


@pytest.mark.parametrize("flags", [[], ["--strict"], ["--json"], ["--json", "--strict"]])
def test_the_notice_changes_nothing_but_its_own_output(
    repo: GitRepo, capsys, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """Output only: with the function silenced, the exit code and every other line are equal."""
    b30(repo)
    code, out, err = lore(capsys, "validate", *flags)
    with monkeypatch.context() as quiet:
        quiet.setattr(hyper_lore, "canon_supersede_notices", lambda data: [], raising=False)
        base_code, base_out, base_err = lore(capsys, "validate", *flags)
    assert (code, err) == (base_code, base_err)
    if "--json" in flags:
        report, base = json.loads(out), json.loads(base_out)
        assert report.pop("notices") == [notice()]
        assert report == base
    else:
        assert [line for line in out.splitlines() if line != notice()] == base_out.splitlines()


def test_a_failing_graph_fails_the_same_with_the_notice(repo: GitRepo, capsys) -> None:
    """An error is still an error (exit 1, ok false); the notice rides along."""
    b30(repo)
    text = (repo.path / GRAPH).read_text(encoding="utf-8")
    broken = text.replace(
        "content_sha256: " + sha(b"# ADR-9003\n\nSynthetic.\n"), "content_sha256: bad"
    )
    (repo.path / GRAPH).write_text(broken, encoding="utf-8")
    code, out, _ = lore(capsys, "validate", "--json")
    report = json.loads(out)
    assert code == 1 and report["ok"] is False and report["errors"]
    assert report["notices"] == [notice()]


# ---- --origin-gate prints nothing new (MR 3) ---------------------------------------------------


@pytest.mark.parametrize("flags", [[], ["--strict"]])
def test_origin_gate_output_is_unchanged(
    repo: GitRepo, capsys, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """R417: no notice line and no `notices` key under --origin-gate, text or JSON."""
    b30(repo)
    repo.commit("graph")
    code, out, err = lore(capsys, "validate", "--origin-gate", *flags)
    assert "notice" not in out and "notice" not in err
    with monkeypatch.context() as quiet:
        quiet.setattr(hyper_lore, "canon_supersede_notices", lambda data: [], raising=False)
        base = lore(capsys, "validate", "--origin-gate", *flags)
    assert (code, out, err) == base
    assert code == 0, out + err


def test_origin_gate_with_a_graph_file_prints_no_notice(repo: GitRepo, capsys) -> None:
    """`--origin-gate --graph FILE` keeps its exit and prints no notice."""
    b30(repo)
    repo.commit("graph")
    code, out, err = lore(capsys, "validate", "--origin-gate", "--graph", str(repo.path / GRAPH))
    assert "notice" not in out + err
    assert code == 0, out + err
