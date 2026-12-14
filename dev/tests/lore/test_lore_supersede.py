"""The supersede verb and the back-link at approve (OPR.99.0.31.3, B30's carried half).

`supersede <old> --by <new>` moves a CANON or RETIRED record to SUPERSEDED under a CANON
successor that already lists it, through the same person gate as retire (terminal only).
Approving a record that a CANON record already supersedes gives it that back-link, except a
user decision (E3). Every graph is synthetic (ids ADR-9001 to ADR-9004) and lives in a temp git
repository under tmp_path; nothing reads this project's own lore.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
from datetime import timedelta

import hyper_gate_hook
import hyper_lore
import pytest
import yaml
from conftest import GitRepo

GRAPH = "lore_hypergraph.yml"
PENDING = ".agents/state/lore/pending"
TICKETS = ".agents/state/lore/tickets"
APPROVER = "Lore Tester <lore@example.invalid>"
AT = "2026-10-21T12:00:00+00:00"
HACF_ENV = ("HACF_OUTBOX", "HACF_AUTONOMOUS", "HACF_SLICE", "HACF_RUN_ID")
OLD, NEW, OTHER, LATER = "ADR-9001", "ADR-9002", "ADR-9003", "ADR-9004"
WARRANT = "The user said: the newer record replaces this one."


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep outer git, merge and engine variables away; never give the CLI a TTY in-process."""
    for key in list(os.environ):
        if key.startswith(("GIT_", "GITHEAD_")) or key in HACF_ENV:
            monkeypatch.delenv(key)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


@pytest.fixture
def repo(tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """A temp git repository with a git identity and the working directory inside it."""
    tmp_git_repo.write(".gitignore", ".agents/state/\n")
    tmp_git_repo.git("config", "user.name", "Lore Tester")
    tmp_git_repo.git("config", "user.email", "lore@example.invalid")
    for key, value in tmp_git_repo.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(tmp_git_repo.path)
    return tmp_git_repo


def sha(data: bytes) -> str:
    """The sha256 hex digest of data."""
    return hashlib.sha256(data).hexdigest()


def entry(old: str | None, new: str, by: str = APPROVER, warrant: str | None = None) -> dict:
    """One history entry."""
    return {"at": AT, "from": old, "to": new, "by": by, "warrant": warrant, "ref": None}


def node(repo: GitRepo, nid: str, status: str, **fields: object) -> dict:
    """A schema-valid node of `status`; every status that has held CANON has its canon file."""
    body = f"# {nid}\n\nSynthetic.\n".encode()
    binding = status in ("CANON", "RETIRED", "SUPERSEDED")
    rel = f"lore/ADRs/{nid}-synthetic.md"
    repo.write(rel, body.decode())
    if binding:
        repo.write(f"lore/canon/{nid}.md", body.decode())
    warrant = f"approved {nid}"
    history = [entry(None, "PROPOSED", by="agent")]
    if binding:
        history.append(entry("PROPOSED", "CANON", warrant=warrant))
    if status in ("RETIRED", "SUPERSEDED"):
        history.append(entry("CANON", status))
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


def graph(repo: GitRepo) -> dict:
    """The graph's nodes by id."""
    data = yaml.safe_load((repo.path / GRAPH).read_text(encoding="utf-8"))
    return {n["id"]: n for n in data["nodes"]}


def lore(capsys: pytest.CaptureFixture, *args: str) -> tuple[int, str, str]:
    """Run hyper_lore.main in-process; return (exit code, stdout, stderr)."""
    capsys.readouterr()
    code = hyper_lore.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def request(capsys, repo: GitRepo, nid: str, *extra: str) -> str:
    """Run approval-request and return the nonce of the pending record."""
    code, out, err = lore(capsys, "approval-request", nid, *extra)
    assert code == 0, err
    return pending(repo, nid)["nonce"]


def pending(repo: GitRepo, nid: str) -> dict:
    """The pending record of nid."""
    return json.loads((repo.path / PENDING / f"{nid}.json").read_text(encoding="utf-8"))


def ticket(repo: GitRepo, verb: str, nid: str, nonce: str) -> None:
    """Write a hook ticket (the documented hacf.lore-ticket/v1 format)."""
    now = hyper_lore._now()
    body = {
        "schema": "hacf.lore-ticket/v1",
        "verb": verb,
        "id": nid,
        "nonce": nonce,
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=120)).isoformat(),
    }
    target = repo.path / TICKETS / f"{verb}-{nid}-{nonce[:6]}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(body), encoding="utf-8")


def warrant_file(repo: GitRepo, text: str = WARRANT) -> str:
    """Write a warrant file outside the work tree and return its path."""
    path = repo.scratch / "warrant.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def approve(capsys, repo: GitRepo, nid: str) -> tuple[str, tuple[int, str, str]]:
    """Request, ticket and approve one node; return (nonce, result)."""
    nonce = request(capsys, repo, nid)
    ticket(repo, "approve", nid, nonce)
    args = ("approve", nid, "--nonce", nonce, "--warrant-file", warrant_file(repo))
    return nonce, lore(capsys, *args)


def supersede(capsys, repo: GitRepo, nid: str, by: str, nonce: str, with_ticket: bool = True):
    """Run supersede <nid> --by <by> (with a matching ticket unless told otherwise)."""
    if with_ticket:
        ticket(repo, "supersede", nid, nonce)
    args = ("supersede", nid, "--by", by, "--nonce", nonce, "--warrant-file", warrant_file(repo))
    return lore(capsys, *args)


def lore_bytes(repo: GitRepo) -> dict[str, bytes]:
    """Every byte of the graph and lore/ (what a refusal must leave as it was)."""
    files = {GRAPH: (repo.path / GRAPH).read_bytes()}
    for path in sorted((repo.path / "lore").rglob("*")):
        if path.is_file():
            files[path.relative_to(repo.path).as_posix()] = path.read_bytes()
    return files


def validate(capsys) -> tuple[int, str]:
    """Run validate; return (exit code, stdout)."""
    code, out, _ = lore(capsys, "validate")
    return code, out


# ---- T1, T2: the back-link at approve (MR 6) -----------------------------------------------------


def test_t1_approve_of_a_record_a_canon_record_supersedes_gets_the_back_link(repo, capsys):
    """CANON Y lists PROPOSED X: approving X makes it SUPERSEDED under Y, approval recorded."""
    save(repo, node(repo, OLD, "PROPOSED"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD)
    assert pending(repo, OLD)["affects"]["superseded_by_canon"] == [NEW]
    ticket(repo, "approve", OLD, nonce)
    code, out, err = lore(
        capsys, "approve", OLD, "--nonce", nonce, "--warrant-file", warrant_file(repo)
    )
    assert code == 0, err
    assert f"{OLD} PROPOSED -> SUPERSEDED" in out
    x = graph(repo)[OLD]
    assert (x["status"], x["superseded_by"]) == ("SUPERSEDED", NEW)
    assert x["approval"]["nonce"] == nonce and x["approval"]["warrant"] == WARRANT
    assert (repo.path / f"lore/canon/{OLD}.md").is_file()
    last = x["history"][-1]
    assert (last["from"], last["to"], last["warrant"]) == ("PROPOSED", "SUPERSEDED", WARRANT)
    assert last["ref"] == f"approve nonce {nonce} (already superseded by {NEW})"
    assert graph(repo)[NEW]["status"] == "CANON"
    code, out = validate(capsys)
    assert code == 0 and "notice:" not in out, out


def test_t1_the_first_canon_successor_in_id_order_wins(repo, capsys):
    """Two CANON records list X: the back-link names the lower id."""
    save(
        repo,
        node(repo, OLD, "PROPOSED"),
        node(repo, LATER, "CANON", supersedes=[OLD]),
        node(repo, NEW, "CANON", supersedes=[OLD]),
    )
    _, (code, _, err) = approve(capsys, repo, OLD)
    assert code == 0, err
    assert graph(repo)[OLD]["superseded_by"] == NEW


def test_t1_a_proposed_lister_gives_no_back_link(repo, capsys):
    """Only a CANON lister counts: a PROPOSED Y listing X leaves today's approve unchanged."""
    save(repo, node(repo, OLD, "PROPOSED"), node(repo, NEW, "PROPOSED", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD)
    assert "superseded_by_canon" not in pending(repo, OLD)["affects"]
    ticket(repo, "approve", OLD, nonce)
    code, _, err = lore(
        capsys, "approve", OLD, "--nonce", nonce, "--warrant-file", warrant_file(repo)
    )
    assert code == 0, err
    assert (graph(repo)[OLD]["status"], graph(repo)[OLD]["superseded_by"]) == ("CANON", None)


def test_t2_a_user_decision_is_never_superseded_at_approve(repo, capsys):
    """E3: X is a user decision, so it becomes CANON and the validate notice still reports it."""
    save(
        repo,
        node(repo, OLD, "PROPOSED", origin="user-decision"),
        node(repo, NEW, "CANON", supersedes=[OLD]),
    )
    nonce = request(capsys, repo, OLD)
    assert "superseded_by_canon" not in pending(repo, OLD)["affects"]
    ticket(repo, "approve", OLD, nonce)
    code, out, err = lore(
        capsys, "approve", OLD, "--nonce", nonce, "--warrant-file", warrant_file(repo)
    )
    assert code == 0, err
    assert f"{OLD} PROPOSED -> CANON" in out
    x = graph(repo)[OLD]
    assert (x["status"], x["superseded_by"]) == ("CANON", None)
    assert x["history"][-1]["ref"] == f"approve nonce {nonce}"
    code, out = validate(capsys)
    assert code == 0
    assert (
        f"notice: {OLD} is CANON while CANON {NEW} supersedes it, "
        f"and {OLD} has no superseded_by link (read-only report)"
    ) in out


@pytest.mark.parametrize("reopened_from", [NEW, OTHER, None])
def test_t8_no_back_link_to_the_record_it_was_reopened_from(repo, capsys, reopened_from):
    """T8 (P332): X superseded by Y and then reopened is the person's choice: approve -> CANON.

    Controls: never superseded (None), or reopened from another record (OTHER): Y back-links.
    """
    old = node(repo, OLD, "PROPOSED")
    if reopened_from is not None:
        old = node(repo, OLD, "CANON")
        reopen = [
            {**entry("CANON", "SUPERSEDED"), "ref": reopened_from},
            {**entry("SUPERSEDED", "PROPOSED", warrant="bring it back"), "ref": "reopen nonce n"},
        ]
        old.update(status="PROPOSED", history=old["history"] + reopen)
    save(repo, old, node(repo, NEW, "CANON", supersedes=[OLD]), node(repo, OTHER, "CANON"))
    nonce = request(capsys, repo, OLD)
    record = pending(repo, OLD)
    _, tail = hyper_gate_hook._frame("approve", OLD, record, "warrant")
    ticket(repo, "approve", OLD, nonce)
    code, _, err = lore(
        capsys, "approve", OLD, "--nonce", nonce, "--warrant-file", warrant_file(repo)
    )
    assert code == 0, err
    x = graph(repo)[OLD]
    if reopened_from == NEW:
        assert not record["affects"].get("superseded_by_canon")
        assert "already superseded by" not in tail
        assert (x["status"], x["superseded_by"]) == ("CANON", None)
    else:
        assert record["affects"]["superseded_by_canon"] == [NEW]
        assert tail.endswith(f"; already superseded by: {NEW}")
        assert (x["status"], x["superseded_by"]) == ("SUPERSEDED", NEW)


# ---- T6, MR 7: approve's existing target move is unchanged --------------------------------------


def test_t6_approve_still_supersedes_its_canon_targets(repo, capsys):
    """PROPOSED A lists CANON B: approving A moves B to SUPERSEDED under A, as before."""
    save(repo, node(repo, NEW, "PROPOSED", supersedes=[OLD]), node(repo, OLD, "CANON"))
    nonce, (code, out, err) = approve(capsys, repo, NEW)
    assert code == 0, err
    assert f"{NEW} PROPOSED -> CANON" in out
    nodes = graph(repo)
    assert nodes[NEW]["status"] == "CANON"
    assert (nodes[OLD]["status"], nodes[OLD]["superseded_by"]) == ("SUPERSEDED", NEW)
    assert nodes[OLD]["history"][-1]["ref"] == NEW
    assert validate(capsys)[0] == 0


# ---- T3: the verb (MR 1-3) -----------------------------------------------------------------------


@pytest.mark.parametrize("was", ["CANON", "RETIRED"])
def test_t3_supersede_moves_the_record_under_its_successor(repo, capsys, was):
    """A CANON or RETIRED X under CANON Y that lists it: request, ticket, supersede."""
    save(repo, node(repo, OLD, was), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    record = pending(repo, OLD)
    assert record["supersede_by"] == NEW
    new_body = (repo.path / f"lore/ADRs/{NEW}-synthetic.md").read_bytes()
    assert record["affects_bound"] == {NEW: {"status": "CANON", "sha": sha(new_body)}}
    before_new = graph(repo)[NEW]
    code, out, err = supersede(capsys, repo, OLD, NEW, nonce)
    assert code == 0, err
    assert f"supersede: {OLD} {was} -> SUPERSEDED" in out
    nodes = graph(repo)
    x = nodes[OLD]
    assert (x["status"], x["superseded_by"], x["stale"]) == ("SUPERSEDED", NEW, False)
    assert x["history"][-1] == {
        "at": x["history"][-1]["at"],
        "from": was,
        "to": "SUPERSEDED",
        "by": APPROVER,
        "warrant": WARRANT,
        "ref": f"supersede nonce {nonce} (by {NEW})",
        "warrant_source": "own",  # recorded as every gated verb records it (LORE_DRAFT_WARRANT)
    }
    assert nodes[NEW] == before_new  # the verb never adds a supersedes entry or touches Y
    assert not (repo.path / PENDING / f"{OLD}.json").exists()
    assert list((repo.path / TICKETS).iterdir()) == []
    assert (repo.path / f"lore/canon/{OLD}.md").is_file()
    assert validate(capsys)[0] == 0


def test_t3_supersede_clears_the_notice(repo, capsys):
    """The B30 shape a validate notice reports is gone once the verb ran."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    assert "notice:" in validate(capsys)[1]
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    assert supersede(capsys, repo, OLD, NEW, nonce)[0] == 0
    code, out = validate(capsys)
    assert code == 0 and "notice:" not in out


def test_t3_supersede_regenerates_the_index(repo, capsys):
    """MAP.md and CANON.md are regenerated as every gated write does."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    assert lore(capsys, "index")[0] == 0
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    assert supersede(capsys, repo, OLD, NEW, nonce)[0] == 0
    canon = (repo.path / "lore/CANON.md").read_text(encoding="utf-8")
    assert OLD not in canon and NEW in canon


# ---- T4: refusals, each with its message and nothing written ------------------------------------


def test_t4_no_ticket_and_no_tty(repo, capsys):
    """No ticket and no TTY: exit 4 (R6)."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    before = lore_bytes(repo)
    code, _, err = supersede(capsys, repo, OLD, NEW, nonce, with_ticket=False)
    assert code == 4
    assert f"refused: supersede {OLD} needs a matching hook ticket or a TTY confirmation" in err
    assert lore_bytes(repo) == before


def test_t4_by_differs_from_the_request(repo, capsys):
    """--by must name the successor the request was made for."""
    save(
        repo,
        node(repo, OLD, "CANON"),
        node(repo, NEW, "CANON", supersedes=[OLD]),
        node(repo, OTHER, "CANON", supersedes=[OLD]),
    )
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    before = lore_bytes(repo)
    code, _, err = supersede(capsys, repo, OLD, OTHER, nonce)
    assert code == 4
    assert f"refused: the pending request for {OLD} was not made for --supersede-by {OTHER}" in err
    assert lore_bytes(repo) == before


def test_t4_a_plain_request_does_not_serve_supersede(repo, capsys):
    """A request made without --supersede-by never authorises the verb."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD)
    before = lore_bytes(repo)
    code, _, err = supersede(capsys, repo, OLD, NEW, nonce)
    assert code == 4
    assert f"refused: the pending request for {OLD} was not made for --supersede-by {NEW}" in err
    assert lore_bytes(repo) == before


@pytest.mark.parametrize(
    "case",
    ["successor-proposed", "successor-retired", "successor-missing", "not-listed"],
)
def test_t4_the_successor_must_be_canon_and_list_the_record(repo, capsys, case):
    """At the request: Y must exist, be CANON and list X in supersedes."""
    lists = [] if case == "not-listed" else [OLD]
    status = {"successor-proposed": "PROPOSED", "successor-retired": "RETIRED"}.get(case, "CANON")
    nodes = [node(repo, OLD, "CANON")]
    if case != "successor-missing":
        nodes.append(node(repo, NEW, status, supersedes=lists))
    save(repo, *nodes)
    before = lore_bytes(repo)
    code, _, err = lore(capsys, "approval-request", OLD, "--supersede-by", NEW)
    assert code == 4
    assert f"refused: {NEW} must be CANON and list {OLD} in supersedes" in err
    assert lore_bytes(repo) == before
    assert not (repo.path / PENDING / f"{OLD}.json").exists()


@pytest.mark.parametrize("change", ["status", "unlisted"])
def test_t4_the_successor_drifts_after_the_request(repo, capsys, change):
    """Y stops being CANON or stops listing X between the request and the verb."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    if change == "status":
        save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "RETIRED", supersedes=[OLD]))
    else:
        save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON"))
    before = lore_bytes(repo)
    code, _, err = supersede(capsys, repo, OLD, NEW, nonce)
    assert code == 4
    assert "refused:" in err and NEW in err
    assert lore_bytes(repo) == before


def test_t4_the_record_is_proposed(repo, capsys):
    """A PROPOSED record is approved or rejected, never superseded by this verb."""
    save(repo, node(repo, OLD, "PROPOSED"), node(repo, NEW, "CANON", supersedes=[OLD]))
    before = lore_bytes(repo)
    code, _, err = lore(capsys, "approval-request", OLD, "--supersede-by", NEW)
    assert code == 4
    assert f"refused: {OLD} is PROPOSED; supersede needs a CANON or RETIRED node" in err
    assert lore_bytes(repo) == before


def test_t4_the_record_is_a_user_decision(repo, capsys):
    """E3: a user decision is never superseded."""
    save(
        repo,
        node(repo, OLD, "CANON", origin="user-decision"),
        node(repo, NEW, "CANON", supersedes=[OLD]),
    )
    before = lore_bytes(repo)
    code, _, err = lore(capsys, "approval-request", OLD, "--supersede-by", NEW)
    assert code == 4
    assert f"refused: {OLD} is a user decision; it is never superseded (E3)" in err
    assert lore_bytes(repo) == before


def test_t4_the_successor_body_changed_after_the_request(repo, capsys):
    """The request bound the successor's body sha; a change refuses."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    repo.write(f"lore/ADRs/{NEW}-synthetic.md", "# changed\n")
    before = lore_bytes(repo)
    code, _, err = supersede(capsys, repo, OLD, NEW, nonce)
    assert code == 4
    assert f"refused: {NEW} changed since the request (sha); nothing was written" in err
    assert lore_bytes(repo) == before


@pytest.mark.parametrize("verb", ["approve", "retire"])
def test_t4_a_supersede_request_serves_no_other_verb(repo, capsys, verb):
    """--supersede-by binds the request to supersede: approve and retire are refused."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    ticket(repo, verb, OLD, nonce)
    before = lore_bytes(repo)
    code, _, err = lore(capsys, verb, OLD, "--nonce", nonce, "--warrant-file", warrant_file(repo))
    assert code == 4 and "refused" in err
    if verb == "retire":
        assert f"refused: the pending request for {OLD} was made for supersede --by {NEW}" in err
    assert lore_bytes(repo) == before


def test_t4_supersede_refused_under_autonomy(repo, capsys, monkeypatch):
    """HACF_AUTONOMOUS=1 refuses it, as every gated verb."""
    save(repo, node(repo, OLD, "CANON"), node(repo, NEW, "CANON", supersedes=[OLD]))
    nonce = request(capsys, repo, OLD, "--supersede-by", NEW)
    monkeypatch.setenv("HACF_AUTONOMOUS", "1")
    before = lore_bytes(repo)
    assert supersede(capsys, repo, OLD, NEW, nonce)[0] == 4
    assert lore_bytes(repo) == before


# ---- T7: terminal only (MR 5) --------------------------------------------------------------------


def test_t7_no_remote_or_batch_path_offers_the_verb():
    """The review page, apply-review, the remote page and the remote hook never carry it."""
    assert "supersede" not in hyper_lore.PAGE_CHOICES
    assert "supersede" not in hyper_lore.DECISIONS
    assert "supersede" not in hyper_lore.REVIEW_STATUS
    assert "supersede" not in dict(hyper_lore.REMOTE_CHOICES)
    assert "supersede" not in hyper_gate_hook.REMOTE_LETTERS
    assert "supersede" not in hyper_gate_hook.PERSON_ONLY


def test_t7_usage_text_names_the_gate(capsys):
    """The verb's help says what it does, that it is gated and terminal only."""
    code, out, _ = lore(capsys, "supersede", "--help")
    text = " ".join(out.split())
    assert code == 0
    assert "CANON|RETIRED -> SUPERSEDED under a CANON successor that lists it" in text
    assert "(gated; terminal only)" in text
    assert "--by NEW" in text


def test_t3_module_docstring_names_the_verb():
    """The module docstring's CLI list names the verb and the request option."""
    assert "supersede <ID> --by <NEW>" in (hyper_lore.__doc__ or "")
    assert "--supersede-by" in (hyper_lore.__doc__ or "")
