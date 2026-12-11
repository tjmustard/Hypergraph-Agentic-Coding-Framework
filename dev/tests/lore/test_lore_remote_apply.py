"""`apply-review --channel remote-batch` (v0612 slice 15): the apply behind the native prompt.

Synthetic projects live under `tmp_path`. Each batch is made by slice 14's `review-page --remote`,
its ticket by a copy of the shipped gate hook beside a stub holding the switch on, and the apply
runs in a child that sets `LORE_REMOTE_BATCH`. Nothing here reads this repository's lore.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import hyper_firewall
import hyper_gate_hook
import hyper_lore
import pytest
import yaml
from conftest import SCRIPTS_DIR
from test_lore_remote_page import host, list_remote, make, manifest_of
from test_lore_review_apply import (
    GRAPH,
    Host,
    add_node,
    consolidated_project,
    graph,
    graph_bytes,
    node,
)

__all__ = ["host"]
REMOTE = ".agents/state/lore/remote"
TICKETS = ".agents/state/lore/tickets"
DRAFT = "It records the rule the team already follows."
NO_TICKET = (
    "refused: no matching remote-batch ticket (the decisions file changed, or the prompt was "
    "not answered)"
)
CHOSEN = (
    ("ADR-0001", "approve", "it replaces the old rules", "own"),
    ("CANON-0003", "reject", DRAFT, "accepted_draft"),
    ("STORY-0001", "modify", "name the owner", "own"),
)


def driver(*, remote: bool = True, draft: bool = False, consolidate: bool = False) -> tuple:
    """The shipped script with the named switches set on, on the real clock (the hook's too)."""
    code = "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); "
    code += "import hyper_lore; "
    code += f"hyper_lore.LORE_REMOTE_BATCH = {remote}; hyper_lore.LORE_DRAFT_WARRANT = {draft}; "
    code += f"hyper_lore.LORE_CONSOLIDATE = {consolidate}; sys.exit(hyper_lore.main(sys.argv[2:]))"
    return (sys.executable, "-B", "-c", code, str(SCRIPTS_DIR))


def prepare(host: Host, chosen=CHOSEN, consolidate: bool = False) -> tuple[str, Path]:
    """Make the page for alpha and save the person's decisions; return (batch id, file)."""
    list_remote(host)
    drafts = host.tmp / "drafts.json"
    drafts.write_text(
        json.dumps({i: w for i, _, w, s in chosen if s == "accepted_draft"}), encoding="utf-8"
    )
    _, page, _, _ = make(
        host, "--drafts", str(drafts), script=driver(draft=True, consolidate=consolidate)
    )
    export = page.batch()
    data = {
        "schema": "hacf.lore-review-decisions/v1",
        "batch_id": export["batch_id"],
        "manifest_sha256": export["manifest_sha256"],
        "decisions": [
            dict(zip(("id", "decision", "warrant", "warrant_source"), c, strict=True))
            for c in chosen
        ],
    }
    path = host.a.path / REMOTE / f"{export['batch_id']}.decisions.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return export["batch_id"], path


def standard(host: Host) -> None:
    """Alpha as shipped by the fixture, with ADR-0001 an agent's: it supersedes two nodes."""
    set_node(host, "ADR-0001", origin="agent")
    host.a.commit("agent origin")


def args(batch_id: str, path: Path, verb: str = "apply-review") -> list[str]:
    rel = path.relative_to(path.parents[4]).as_posix()
    return [verb, "--channel", "remote-batch", "--batch", batch_id, "--decisions", rel]


def run(host: Host, argv: list[str], **switches) -> subprocess.CompletedProcess:
    return subprocess.run(
        [*driver(**switches), *argv],
        cwd=host.a.path,
        env=host.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def hook(host: Host, batch_id: str, path: Path) -> str:
    """Run the gate hook on the apply line, writing its ticket; return the prompt's reason."""
    folder = host.tmp / "hook"
    folder.mkdir(exist_ok=True)
    shutil.copy(SCRIPTS_DIR / "hyper_gate_hook.py", folder)
    (folder / "hyper_lore.py").write_text("LORE_REMOTE_BATCH = True\n", encoding="utf-8")
    line = " ".join(["python3 .agents/scripts/hyper_lore.py", *args(batch_id, path)])
    data = {
        "tool_input": {"command": line},
        "cwd": str(host.a.path),
        "permission_mode": "default",
    }
    done = subprocess.run(
        [sys.executable, "-B", str(folder / "hyper_gate_hook.py")],
        input=json.dumps(data),
        env=host.env | {"CLAUDE_PROJECT_DIR": str(host.a.path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


def tickets(host: Host) -> list[Path]:
    folder = host.a.path / TICKETS
    return sorted(folder.iterdir()) if folder.exists() else []


def ready(host: Host, **kw) -> tuple[str, Path]:
    batch_id, path = prepare(host, **kw)
    hook(host, batch_id, path)
    return batch_id, path


def assert_refused(host: Host, batch_id: str, path: Path, why: str, **switches) -> None:
    before = graph_bytes(host.a)
    done = run(host, args(batch_id, path), **switches)
    assert done.returncode in (2, 4), done.stdout + done.stderr
    assert why in done.stdout + done.stderr
    assert graph_bytes(host.a) == before


def validate(host: Host) -> None:
    done = run(host, ["validate"])
    assert done.returncode == 0, done.stdout + done.stderr


def set_node(host: Host, node_id: str, **fields) -> None:
    data = graph(host.a)
    next(n for n in data["nodes"] if n["id"] == node_id).update(fields)
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def append_body(host: Host, node_id: str) -> None:
    body = host.a.path / node(host.a, node_id)["pointer"]["path"]
    body.write_text(body.read_text(encoding="utf-8") + "more\n", encoding="utf-8")


def test_hook_reason_equals_the_pages_prompt_lines(host: Host) -> None:
    """Parity: header plus slice 14's prompt_lines for the chosen decisions, joined by newlines."""
    standard(host)
    list_remote(host)
    long_title = "Long  " + "t" * 150
    add_node(host.a, "ADR-0023", "decision", "PROPOSED", long_title, members=("CANON-0002",))
    host.a.commit("long")
    drafts = host.tmp / "drafts.json"
    drafts.write_text(json.dumps({"CANON-0003": DRAFT}), encoding="utf-8")
    _, page, _, _ = make(host, "--drafts", str(drafts), script=driver(draft=True))
    export = page.batch()
    for chosen in (
        CHOSEN,
        (("ADR-0023", "approve", "mine", "own"), ("CANON-0003", "clarify", "why", "own")),
        (("ADR-0001", "reject", "no", "own"),),
    ):
        data = {
            "schema": "hacf.lore-review-decisions/v1",
            "batch_id": export["batch_id"],
            "manifest_sha256": export["manifest_sha256"],
            "decisions": [
                dict(zip(("id", "decision", "warrant", "warrant_source"), c, strict=True))
                for c in reversed(chosen)
            ],
        }
        path = host.a.path / REMOTE / f"{export['batch_id']}.decisions.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        lines = [
            line.replace("{S}", "d" if source == "accepted_draft" else "o")
            for node_id, decision, _, source in sorted(chosen)
            for line in export["prompt_lines"][node_id][decision]
        ]
        expected = export["header"].replace("{N}", str(len(chosen))) + "\n".join(lines)
        assert hook(host, export["batch_id"], path) == expected


def test_apply_records_what_was_shown(host: Host) -> None:
    standard(host)
    batch_id, path = ready(host)
    shown = manifest_of(host, batch_id)["nodes"]["ADR-0001"]["effects"]
    done = run(host, args(batch_id, path))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "apply 3 decisions in 1 projects" in done.stdout
    assert node(host.a, "ADR-0001")["status"] == "CANON"
    assert node(host.a, "CANON-0001")["status"] == "SUPERSEDED"
    assert node(host.a, "CANON-0003")["status"] == "REJECTED"
    assert node(host.a, "STORY-0001")["status"] == "PROPOSED"
    common = {
        "channel": "remote-batch",
        "batch_id": batch_id,
        "batch_nodes": ["ADR-0001", "CANON-0003", "STORY-0001"],
    }
    approved = node(host.a, "ADR-0001")
    for record in (approved["approval"], approved["history"][-1]):
        assert {k: record[k] for k in common} == common
        assert record["warrant_source"] == "own" and "draft_sha256" not in record
        assert record["effects_shown"] == shown
    assert approved["approval"]["method"] == "apply-review"
    review = approved["history"][-1]["review"]
    assert set(review) == set(hyper_lore.REVIEW_RECORD_KEYS)
    assert (review["path"], review["warrant_source"]) == ("apply-review", "typed")
    rejected = node(host.a, "CANON-0003")["history"][-1]
    assert rejected["warrant_source"] == "accepted_draft"
    assert rejected["draft_sha256"] == hashlib.sha256(DRAFT.encode()).hexdigest()
    assert "effects_shown" not in rejected
    feedback = host.a.path / f".agents/state/lore/review-feedback/{batch_id}.md"
    assert "STORY-0001: modify: name the owner" in feedback.read_text(encoding="utf-8")
    assert tickets(host) == []
    validate(host)


def test_modify_attempts_the_feedback_row(host: Host) -> None:
    standard(host)
    batch_id, path = ready(host)
    assert run(host, args(batch_id, path)).returncode == 0
    (call,) = host.rig_calls()
    assert call[:4] == ["queue", "create", "--destination", "orch-lead@rig-a"]


def test_switch_off_refuses(host: Host) -> None:
    standard(host)
    batch_id, path = ready(host)
    assert_refused(host, batch_id, path, "remote batch approval is not enabled yet", remote=False)
    assert len(tickets(host)) == 1
    done = run(host, args(batch_id, path, "review-check"), remote=False)
    assert done.returncode == 2


def test_no_ticket_changed_file_and_expired_ticket(host: Host) -> None:
    standard(host)
    batch_id, path = prepare(host)
    assert_refused(host, batch_id, path, NO_TICKET)
    hook(host, batch_id, path)
    original = path.read_bytes()
    path.write_bytes(original + b"\n")
    assert_refused(host, batch_id, path, NO_TICKET)
    path.write_bytes(original)
    (ticket,) = tickets(host)
    stored = json.loads(ticket.read_text())
    stored.update(created_at="2020-01-01T00:00:00+00:00", expires_at="2020-01-01T00:05:00+00:00")
    ticket.write_text(json.dumps(stored))
    assert_refused(host, batch_id, path, "ticket expired, re-run")


def test_a_ticket_longer_than_300_s_is_no_ticket(host: Host) -> None:
    standard(host)
    batch_id, path = ready(host)
    (ticket,) = tickets(host)
    stored = json.loads(ticket.read_text())
    stored["expires_at"] = "2099-01-01T00:00:00+00:00"
    ticket.write_text(json.dumps(stored))
    assert_refused(host, batch_id, path, NO_TICKET)


def test_a_used_batch_refuses(host: Host) -> None:
    standard(host)
    batch_id, path = ready(host)
    assert run(host, args(batch_id, path)).returncode == 0
    hook(host, batch_id, path)
    assert_refused(host, batch_id, path, "already used")


def _changed_body(host):
    append_body(host, "STORY-0001")


def _added(host):
    set_node(host, "ADR-0001", supersedes=["CANON-0001", "CANON-0002", "ADR-0030"])


def _removed(host):
    set_node(host, "CANON-0002", status="RETIRED")


def _target_sha(host):
    append_body(host, "CANON-0001")


def _user_decision(host):
    set_node(host, "CANON-0001", origin="user-decision")


def _pending(host):
    done = run(host, ["approval-request", "STORY-0001"])
    assert done.returncode == 0, done.stderr


def _unlisted(host):
    list_remote(host, ("rig-b",), **{"rig-b": str(host.b.path)})


DRIFT = {
    "node-body": (_changed_body, "STORY-0001"),
    "effect-added": (_added, "ADR-0030"),
    "effect-removed": (_removed, "CANON-0002"),
    "effect-sha": (_target_sha, "CANON-0001"),
    "user-decision": (_user_decision, "user decision"),
    "pending": (_pending, "approval request is pending"),
    "unlisted": (_unlisted, "lore_review_remote"),
}


@pytest.mark.parametrize("case", sorted(DRIFT))
def test_drift_refuses_the_whole_batch(host: Host, case: str) -> None:
    standard(host)
    add_node(host.a, "ADR-0030", "decision", "CANON", "A later rule")
    host.a.commit("later")
    batch_id, path = ready(host)
    change, why = DRIFT[case]
    change(host)
    assert_refused(host, batch_id, path, why)
    assert len(tickets(host)) == 1  # refused before the ticket is used
    checked = run(host, args(batch_id, path, "review-check"))
    assert checked.returncode != 0 and "apply-review --channel" not in checked.stdout


def test_consolidated_member_drift_refuses(host: Host) -> None:
    consolidated_project(host.a)
    chosen = (("ADR-0013", "approve", "one rule is clearer", "own"),)
    batch_id, path = ready(host, chosen=chosen, consolidate=True)
    append_body(host, "ADR-0011")
    assert_refused(host, batch_id, path, "ADR-0011", consolidate=True)


def test_review_check_writes_nothing_and_prints_the_line(host: Host) -> None:
    standard(host)
    batch_id, path = prepare(host)

    def listing() -> dict:
        return {
            p.relative_to(host.a.path).as_posix(): p.read_bytes()
            for p in host.a.path.rglob("*")
            if p.is_file() and ".git" not in p.parts
        }

    before = listing()
    argv = args(batch_id, path, "review-check")
    done = run(host, argv)
    assert done.returncode == 0, done.stdout + done.stderr
    expected = " ".join(["python3 .agents/scripts/hyper_lore.py", *args(batch_id, path)])
    assert expected in done.stdout.splitlines()
    assert listing() == before


FORMS = [
    ["--channel", "remote-batch", "--batch", "b1", "--decisions", "d.json"],
    ["--channel=remote-batch", "--batch=b1", "--decisions=d.json"],
    ["--decisions", "d.json", "--batch", "b1", "--channel", "remote-batch"],
    ["--channel", "remote-batch", "--batch", "b1"],
    ["--channel", "remote-batch", "--decisions", "d.json"],
    ["--channel", "remote-batch", "--batch", "b1", "--decisions"],
    ["--channel", "remote-batch", "--batch", "-x", "--decisions", "d.json"],
    ["--channel", "remote-batch", "--batch", "b1", "--decisions", "d.json", "x.json"],
    ["--channel", "remote-batch", "--batch", "b1", "--decisions", "d.json", "--yes"],
    ["--chan", "remote-batch", "--batch", "b1", "--decisions", "d.json"],
    ["--channel", "remote-batch", "--bat", "b1", "--decisions", "d.json"],
    ["--channel", "other", "--batch", "b1", "--decisions", "d.json"],
]


@pytest.mark.parametrize("form", FORMS, ids=[" ".join(f) for f in FORMS])
def test_hook_and_argparse_agree(form: list[str]) -> None:
    """F33: what the hook accepts argparse accepts; what argparse rejects the hook denies."""
    line = " ".join(["python3 .agents/scripts/hyper_lore.py apply-review", *form])
    hooked = hyper_gate_hook._remote_args(line) is not None
    try:
        hyper_lore.parse_args(["apply-review", *form])
        parsed = True
    except SystemExit:
        parsed = False
    assert hooked == parsed


@pytest.mark.parametrize(
    "argv",
    [
        ["apply-review"],
        ["apply-review", "--channel", "terminal"],
        ["apply-review", "x.json", "--batch", "b1"],
        ["review-check"],
    ],
)
def test_terminal_form_needs_its_export_and_nothing_else(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        hyper_lore.parse_args(argv)
    assert raised.value.code == 2


@pytest.mark.parametrize("python", ["python3", "python"])
def test_the_ask_rules_cover_the_remote_form(python: str) -> None:
    """MR 6: a rendered `Bash(<prefix> *)` ask rule matches the line review-check prints."""
    line = f"{python} .agents/scripts/hyper_lore.py apply-review --channel remote-batch --batch b"
    rules = hyper_firewall.render_claude("")["permissions"]["ask"]
    assert any(line.startswith(rule[len("Bash(") : -len("*)")]) for rule in rules)


def test_old_records_and_the_new_key_validate(host: Host) -> None:
    standard(host)
    validate(host)  # records without effects_shown
    batch_id, path = ready(host)
    assert run(host, args(batch_id, path)).returncode == 0
    data = graph(host.a)
    target = next(n for n in data["nodes"] if n["id"] == "ADR-0001")
    target["approval"]["effects_shown"] = [{"id": "CANON-0001"}]
    (host.a.path / GRAPH).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    done = run(host, ["validate"])
    assert done.returncode == 1 and "effects_shown" in done.stdout + done.stderr


def test_t9_a_neutral_label_page_applies_and_stays_bound_to_its_project(host: Host) -> None:
    """T9 (v0615): the page says "this project"; a manifest made for another rig still refuses.

    The same batch, its manifest's `project` changed to another rig (and its hash and the
    decisions' manifest_sha256 recomputed so only the project differs), refuses with the existing
    message; restored byte for byte, it applies.
    """
    standard(host)
    batch_id, path = ready(host)
    page = (host.tmp / "remote.html").read_text(encoding="utf-8")
    assert f"<p>Lore for this project. Batch {batch_id}, made " in page
    assert '"project": "this project"' in page and "rig-a" not in page
    manifest_path = host.a.path / REMOTE / f"{batch_id}.manifest.json"
    original_manifest, original_decisions = manifest_path.read_bytes(), path.read_bytes()
    stored = json.loads(original_manifest)
    assert stored["project"] == "rig-a"
    changed = {**stored, "project": "other-rig"}
    core = {k: v for k, v in changed.items() if k not in ("page_sha256", "export_sha256")}
    canonical = json.dumps(core, sort_keys=True, separators=(",", ":"))
    decisions = json.loads(original_decisions)
    decisions["manifest_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
    manifest_path.write_text(json.dumps(changed, indent=2) + "\n", encoding="utf-8")
    path.write_text(json.dumps(decisions, indent=2), encoding="utf-8")
    assert_refused(host, batch_id, path, "the manifest was made for another project")
    manifest_path.write_bytes(original_manifest)
    path.write_bytes(original_decisions)
    hook(host, batch_id, path)
    done = run(host, args(batch_id, path))
    assert done.returncode == 0, done.stdout + done.stderr
    assert node(host.a, "ADR-0001")["status"] == "CANON"
