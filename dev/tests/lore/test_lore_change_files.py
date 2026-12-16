"""Lore change files (v0617 slice 04: T1 to T9).

T1 direct mode, T2 a branch's propose and stale, T3 links between new records, T4 every command
is in one of four sets, T5 the decisions' places, T6 note and lore-check, T7 no stale mark is
lost, T8 readers show what waits, T9 what still waits. Every repository is a throwaway one under
tmp_path; nothing here turns the mode on, or runs a gated verb, anywhere else.

The golden set in `golden/direct.json` was recorded from the tree before lore wrote change
files, and `HACF_GOLDEN_RECORD=1` records it again, which is only right when direct mode is
meant to change.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import hyper_lore
import pytest
import yaml
from conftest import FIXTURES_DIR, SCRIPTS_DIR, GitRepo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ledger"))

from test_change_files_direct import Recorder  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "golden" / "direct.json"
RECORD_ENV = "HACF_GOLDEN_RECORD"
BASE = FIXTURES_DIR / "lore" / "base"
GRAPH = "lore_hypergraph.yml"
LEDGER = "spec/compiled/architecture.yml"
MISSION = "missions/demo"
LORE = "hyper_lore.py"
GATES = "hyper_gates.py"
UPDATER = "hypergraph_updater.py"


# -- T1: direct mode --------------------------------------------------------------------------


class LoreRecorder(Recorder):
    """The ledger's recorder, which also hides approval nonces."""

    def text(self, value: str) -> str:
        """Replace what differs from run to run."""
        return re.sub(r"\b[0-9a-f]{32}\b", "<nonce>", super().text(value))


def seed_lore(repo: GitRepo) -> None:
    """Commit the lore fixture, a mission folder and a body file."""
    repo.git("config", "user.name", "Lore Tester")
    repo.git("config", "user.email", "lore@example.invalid")
    for name in ("lore", "src"):
        shutil.copytree(BASE / name, repo.path / name)
    (repo.path / "spec" / "compiled").mkdir(parents=True)
    shutil.copyfile(BASE / "ledger.yml", repo.path / LEDGER)
    shutil.copyfile(BASE / "graph.yml", repo.path / GRAPH)
    repo.write(f"{MISSION}/NOTES.md", "# Notes\n\n## Notes\n")
    repo.commit("fixture lore")


def _propose_args(repo: GitRepo, *extra: str, title: str = "Keep one writer") -> list[str]:
    body = repo.scratch / "body.md"
    body.write_text("# Keep one writer\n\nOne writer.\n", encoding="utf-8")
    head = ["propose", "--type", "decision", "--title", title, "--body-file", str(body)]
    return [*head, "--anchors-components", "alpha_engine", "--source", "S99", *extra]


def _golden_writes(rec: LoreRecorder) -> None:
    """propose, note and stale: a success and a refusal, with and without HACF_OUTBOX."""
    repo = rec.repo
    outbox = str(rec.outbox)
    rec.run("index", LORE, "index")
    rec.run("propose_ok", LORE, *_propose_args(repo, "--relates-to", "CANON-0001"))
    rec.run("propose_refused", LORE, *_propose_args(repo, title=""))
    rec.run("propose_change_link", LORE, *_propose_args(repo, "--relates-to", "change:a/000001-x"))
    rec.run("propose_missing_link", LORE, *_propose_args(repo, "--supersedes", "ADR-9999"))
    rec.run("propose_outbox", LORE, *_propose_args(repo), HACF_OUTBOX=outbox)
    rec.run("propose_outbox_refused", LORE, *_propose_args(repo, title=""), HACF_OUTBOX=outbox)
    note = ("note", "--mission", MISSION, "--text", "a note", "--agent", "hyper-execute")
    rec.run("note_ok", LORE, *note)
    rec.run("note_refused", LORE, "note", "--mission", "missions/none", "--text", "a note")
    rec.run("note_outbox", LORE, *note, HACF_OUTBOX=outbox)
    stale = ("stale", "--nodes", "beta_store", "--reason", "moved")
    rec.run("stale_ok", LORE, *stale)
    rec.run("stale_again", LORE, *stale)
    rec.run("stale_refused", LORE, "stale", "--reason", "moved")
    rec.run(
        "stale_own_files", LORE, "stale", "--files", ".agents/ledger/changes/x", "--reason", "r"
    )
    rec.run("stale_outbox", LORE, *stale, HACF_OUTBOX=outbox)


def _golden_reads(rec: LoreRecorder, prefix: str = "") -> None:
    """list, show, validate and lore-check, with and without HACF_OUTBOX."""
    outbox = str(rec.outbox)
    for env, tail in ((outbox, "_outbox"), ("", "")):
        for name, script, args in (
            ("list", LORE, ("list",)),
            ("list_json", LORE, ("list", "--json")),
            ("list_stale", LORE, ("list", "--stale")),
            ("list_refused", LORE, ("list", "--status", "NOPE")),
            ("show", LORE, ("show", "CANON-0001")),
            ("show_refused", LORE, ("show", "ADR-9999")),
            ("validate", LORE, ("validate",)),
            ("validate_refused", LORE, ("validate", "--graph", "nope.yml")),
            ("check", GATES, ("lore-check", "--slice", "S99", "--nodes", "beta_store")),
            ("check_json", GATES, ("lore-check", "--slice", "S99", "--json")),
            ("check_refused", GATES, ("lore-check",)),
        ):
            rec.run(f"{prefix}{name}{tail}", script, *args, HACF_OUTBOX=env)


def _golden_decisions(rec: LoreRecorder) -> None:
    """The commands main() now gates, each with what direct mode does today."""
    outbox = str(rec.outbox)
    rec.run("request_ok", LORE, "approval-request", "ADR-0001")
    rec.run("request_refused", LORE, "approval-request", "ADR-9999")
    rec.run("request_cancel", LORE, "approval-cancel", "ADR-0001")
    warrant = rec.repo.scratch / "warrant.txt"
    warrant.write_text("because\n", encoding="utf-8")
    gated = ("--nonce", "0" * 32, "--warrant-file", str(warrant))
    for verb in ("approve", "reject", "retire", "reopen"):
        rec.run(f"{verb}_refused", LORE, verb, "ADR-0001", *gated)
    rec.run("review_refused", LORE, "review", "CANON-0001", "--still-valid", *gated)
    rec.run("supersede_refused", LORE, "supersede", "CANON-0001", "--by", "CANON-0003", *gated)
    rec.run("apply_review_refused", LORE, "apply-review", "no-such-export.json")
    rec.run("sync", LORE, "sync")
    rec.run("resolve", LORE, "resolve-anchors")
    rec.run("resolve_outbox", LORE, "resolve-anchors", HACF_OUTBOX=outbox)
    rec.run("renumber_refused", LORE, "renumber", "ADR-9999", "ADR-9998")
    rec.run("import_refused", LORE, "import", "--adr-dirs", "docs/none")
    rec.run("init", LORE, "init")
    rec.run("apply_outbox_ok", LORE, "apply-outbox", outbox)
    rec.run("apply_outbox_refused", LORE, "apply-outbox", str(rec.tmp / "no-outbox"))


def _golden_updater(rec: LoreRecorder) -> None:
    """The updater's lore hook and its read-only preview, with and without HACF_OUTBOX."""
    repo = rec.repo
    repo.commit("the lore writes")
    repo.write("src/alpha.py", "# alpha, changed\n")
    diff = ("--from-diff", "HEAD", "--json")
    rec.run("hook_preview", UPDATER, *diff)
    rec.run("hook_outbox", UPDATER, *diff, "--apply", "--outbox", str(rec.outbox))
    rec.run("hook_apply", UPDATER, *diff, "--apply")
    rec.run("hook_positional", UPDATER, LEDGER, "beta_store")


def _golden_errors(rec: LoreRecorder) -> None:
    """A detached HEAD, a ledger that does not parse, no ledger, no graph, no repository."""
    repo = rec.repo
    note = ("note", "--mission", MISSION, "--text", "later")
    stale = ("stale", "--files", "src/alpha.py", "--reason", "r")
    repo.git("checkout", "-q", "--detach")
    rec.run("detached_stale", LORE, *stale)
    repo.git("checkout", "-q", "-")
    ledger = repo.path / LEDGER
    good = ledger.read_bytes()
    for label, content in (("broken", b"nodes: [unclosed\n"), ("absent", None)):
        ledger.write_bytes(content) if content is not None else ledger.unlink()
        rec.run(f"{label}_propose", LORE, *_propose_args(repo))
        rec.run(f"{label}_note", LORE, *note)
        rec.run(f"{label}_stale", LORE, *stale)
        rec.run(f"{label}_list", LORE, "list", "--json")
        rec.run(f"{label}_show", LORE, "show", "CANON-0001")
        rec.run(f"{label}_check", GATES, "lore-check", "--slice", "S99", "--json")
        rec.run(f"{label}_request", LORE, "approval-request", "ADR-0001")
        rec.run(f"{label}_sync", LORE, "sync")
        ledger.write_bytes(good)
    graph = repo.path / GRAPH
    graph.write_text("nodes: [unclosed\n", encoding="utf-8")
    rec.run("badgraph_stale", LORE, *stale)
    rec.run("badgraph_list", LORE, "list")
    rec.run("badgraph_check", GATES, "lore-check", "--slice", "S99")
    graph.unlink()
    _golden_reads(rec, "nograph_")
    rec.run("nograph_stale", LORE, *stale)
    rec.run("nograph_sync", LORE, "sync")
    rec.run("nograph_note", LORE, *note)
    rec.run("outside_stale", _OUTSIDE.format(args=list(stale)), str(rec.outside))
    rec.run("outside_note", _OUTSIDE.format(args=list(note)), str(rec.outside))
    rec.run("outside_sync", _OUTSIDE.format(args=["sync"]), str(rec.outside))


_OUTSIDE = """\
import os, sys
sys.path.insert(0, os.path.join(os.environ["HACF_SCRIPTS"]))
os.chdir(sys.argv[1])
import hyper_lore
sys.exit(hyper_lore.main({args!r}))
"""


def record_golden(repo: GitRepo, tmp_path: Path) -> dict[str, dict]:
    """Run every step and return what each did."""
    repo.env["HACF_SCRIPTS"] = str(SCRIPTS_DIR)
    seed_lore(repo)
    rec = LoreRecorder(repo, tmp_path)
    _golden_writes(rec)
    _golden_reads(rec)
    _golden_decisions(rec)
    _golden_updater(rec)
    _golden_errors(rec)
    return rec.steps


def test_direct_mode_matches_the_golden_set(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """T1: every step ends with the recorded exit code, output and files."""
    steps = record_golden(tmp_git_repo, tmp_path)
    if os.environ.get(RECORD_ENV) == "1":
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(steps, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"recorded {len(steps)} steps")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert sorted(steps) == sorted(golden)
    for name, step in steps.items():
        assert step == golden[name], name


# -- helpers for change files -----------------------------------------------------------------

CHANGES = ".agents/ledger/changes"
APPLIED = ".agents/ledger/lore-applied.txt"
LEDGER_SCRIPT = "hyper_ledger.py"
PERSON = {
    "HACF_OUTBOX": "",
    "HACF_AUTONOMOUS": "",
    "OPENRIG_SESSION_NAME": "",
    "HACF_SLICE": "",
    "HACF_RUN_ID": "",
}
ZERO_SHA = "0" * 64


def run(repo: GitRepo, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
    """Run a framework script in the repository as a person would."""
    argv = [sys.executable, str(SCRIPTS_DIR / script), *args]
    return repo.run(argv, **{**PERSON, **env})


def ok(repo: GitRepo, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
    """Run a script and assert it exits 0."""
    proc = run(repo, script, *args, **env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def branch_repo(repo: GitRepo, *, remote: bool = False, branch: str = "work") -> GitRepo:
    """Seed main with the lore fixture, turn change files on there and check out a branch."""
    seed_lore(repo)
    ok(repo, LORE, "index")
    repo.commit("index")
    if remote:
        repo.git("remote", "add", "origin", str(repo.scratch / "no-remote.git"))
    ok(repo, LEDGER_SCRIPT, "change-files", "on")
    repo.commit("change files on")
    if branch:
        repo.git("checkout", "-q", "-b", branch)
    return repo


def change_files(repo: GitRepo) -> list[str]:
    """Return the change files, relative to their folder."""
    folder = repo.path / CHANGES
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def entry(repo: GitRepo, name: str) -> dict:
    """Return one change file's document."""
    return json.loads((repo.path / CHANGES / name).read_text(encoding="utf-8"))


def new_files(repo: GitRepo, before: list[str]) -> list[str]:
    """Return the change files that were not there before."""
    return [name for name in change_files(repo) if name not in before]


def propose(repo: GitRepo, *extra: str, title: str = "Keep one writer") -> str:
    """Propose on the branch; return the change id."""
    before = change_files(repo)
    ok(repo, LORE, *_propose_args(repo, *extra, title=title))
    (name,) = new_files(repo, before)
    return name.removesuffix(".json")


def stale(repo: GitRepo, *args: str) -> str:
    """Mark stale on the branch; return the change id."""
    before = change_files(repo)
    ok(repo, LORE, "stale", *(args or ("--files", "src/alpha.py")), "--reason", "moved")
    (name,) = new_files(repo, before)
    return name.removesuffix(".json")


def lore_bytes(repo: GitRepo) -> dict[str, bytes]:
    """Return the graph and every file under lore/."""
    found = {GRAPH: (repo.path / GRAPH).read_bytes()}
    for path in sorted((repo.path / "lore").rglob("*")):
        if path.is_file():
            found[path.relative_to(repo.path).as_posix()] = path.read_bytes()
    return found


def tree(repo: GitRepo) -> dict[str, bytes]:
    """Return every file outside .git, and the repository's git config."""
    found = {".git/config": (repo.path / ".git" / "config").read_bytes()}
    for path in sorted(repo.path.rglob("*")):
        rel = path.relative_to(repo.path).as_posix()
        if path.is_file() and not rel.startswith(".git/"):
            found[rel] = path.read_bytes()
    return found


def check_rows(repo: GitRepo, slice_id: str = "S1", *args: str) -> dict[str, dict]:
    """Return lore-check's rows by id."""
    proc = ok(repo, GATES, "lore-check", "--slice", slice_id, "--json", *args)
    return {row["id"]: row for row in json.loads(proc.stdout)}


def has_conflict(repo: GitRepo) -> bool:
    """Return True when the ledger's show names an open conflict."""
    shown = ok(repo, LEDGER_SCRIPT, "show").stdout.splitlines()
    return any(line.startswith("conflict ") for line in shown)


def listed(repo: GitRepo, *args: str) -> tuple[dict[str, dict], str]:
    """Return list --json's rows by id, and its stderr."""
    proc = ok(repo, LORE, "list", "--json", *args)
    return {row["id"]: row for row in json.loads(proc.stdout)}, proc.stderr


def ledger_mark(repo: GitRepo) -> None:
    """Write one ledger change file."""
    ok(repo, LEDGER_SCRIPT, "mark", "--needs-review", "--ids", "beta_store")


def apply_lines(repo: GitRepo, *lines: str) -> None:
    """Write lore-applied.txt."""
    repo.write(APPLIED, "".join(f"{line}\n" for line in lines))


def waits(repo: GitRepo) -> str:
    """Return status's lore line."""
    lines = ok(repo, LEDGER_SCRIPT, "change-files", "status").stdout.splitlines()
    return next(line for line in lines if line.startswith("lore: "))


def put_in_ledger_applied(repo: GitRepo, *ids: str) -> None:
    """Add change ids, with their files' sha, to the ledger's applied list."""
    import hashlib

    path = repo.path / LEDGER
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for identifier in ids:
        raw = (repo.path / CHANGES / f"{identifier}.json").read_bytes()
        data["changes"]["applied"][identifier] = hashlib.sha256(raw).hexdigest()
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


# -- T2: propose and stale on a branch --------------------------------------------------------


def test_propose_and_stale_write_one_file_each_and_no_lore(tmp_git_repo: GitRepo) -> None:
    """T2: the graph and lore/ are untouched; the files follow the ledger's in one folder."""
    repo = branch_repo(tmp_git_repo)
    before = lore_bytes(repo)
    ledger_mark(repo)
    (first,) = change_files(repo)
    folder = first.split("/")[0]
    proc = ok(repo, LORE, *_propose_args(repo), HACF_SLICE="S1", HACF_RUN_ID="run-7")
    assert proc.stdout == (
        f"propose: recorded as change file {CHANGES}/{folder}/000002-propose.json; it gets its "
        f"id when the branch lands. Until then name it change:{folder}/000002-propose\n"
    )
    proc = ok(repo, LORE, "stale", "--nodes", "beta_store", "--reason", "moved")
    assert proc.stdout == (
        f"stale: recorded as change file {CHANGES}/{folder}/000003-stale.json "
        "(would mark stale: CANON-0002)\n"
    )
    assert lore_bytes(repo) == before
    assert change_files(repo) == [
        first,
        f"{folder}/000002-propose.json",
        f"{folder}/000003-stale.json",
    ]
    made = entry(repo, f"{folder}/000002-propose.json")
    assert sorted(made) == [
        "after", "args", "at", "base", "op", "saw", "schema", "seen", "settles", "slice", "tool",
    ]  # fmt: skip
    assert (made["tool"], made["op"], made["slice"]) == ("hyper_lore", "propose", "S1")
    assert (made["base"], made["saw"], made["settles"], made["after"]) == ({}, [], [], {})
    assert made["seen"] == {folder: 1}
    assert made["args"]["created_at"] == made["at"]
    assert made["args"]["run_id"] == "run-7"
    assert made["args"]["body"] == "# Keep one writer\n\nOne writer.\n"
    assert entry(repo, f"{folder}/000003-stale.json")["args"] == {
        "nodes": ["beta_store"],
        "files": [],
        "reason": "moved",
    }
    ledger_mark(repo)  # a ledger write numbers above the lore files
    assert change_files(repo)[-1] == f"{folder}/000004-mark.json"
    assert "open: " in ok(repo, LEDGER_SCRIPT, "change-files", "status").stdout
    assert not has_conflict(repo)


@pytest.mark.parametrize(
    "args", [("stale", "--reason", "r"), ("stale", "--nodes", "Bad Node", "--reason", "r")]
)
def test_a_bad_argument_leaves_no_file(tmp_git_repo: GitRepo, args: tuple) -> None:
    """T2: today's exit code, and nothing written."""
    repo = branch_repo(tmp_git_repo)
    before = tree(repo)
    assert run(repo, LORE, *args).returncode == 2
    assert run(repo, LORE, *_propose_args(repo, title="")).returncode == 2
    assert tree(repo) == before


def test_a_mark_that_names_only_change_files_is_not_written(tmp_git_repo: GitRepo) -> None:
    """MR 1: paths under the change folder are left out; a mark left empty is not written."""
    repo = branch_repo(tmp_git_repo)
    proc = ok(repo, LORE, "stale", "--files", f"{CHANGES}/a/000001-mark.json", "--reason", "r")
    assert proc.stdout == "stale: nothing to record (the files named are change files)\n"
    assert change_files(repo) == []
    identifier = stale(repo, "--files", f"./{CHANGES}/a/x.json,src/alpha.py")
    assert entry(repo, f"{identifier}.json")["args"]["files"] == ["src/alpha.py"]


def test_the_outbox_comes_before_the_mode(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """MR 1: under HACF_OUTBOX nothing changes."""
    repo = branch_repo(tmp_git_repo)
    outbox = str(tmp_path / "outbox")
    ok(repo, LORE, *_propose_args(repo), HACF_OUTBOX=outbox)
    ok(repo, LORE, "stale", "--nodes", "beta_store", "--reason", "r", HACF_OUTBOX=outbox)
    assert change_files(repo) == []
    assert sorted(os.listdir(outbox)) == ["000001-propose.json", "000002-stale.json"]


def test_an_older_ledger_refuses_writes_and_readers_still_show_marks(
    tmp_git_repo: GitRepo,
) -> None:
    """A clone whose ledger does not know the mode writes no lore, and hides no mark."""
    repo = branch_repo(tmp_git_repo)
    mark_id = stale(repo)
    path = repo.path / LEDGER
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    del data["changes"]
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    before = tree(repo)
    for args in (_propose_args(repo), ["stale", "--nodes", "beta_store", "--reason", "r"]):
        proc = run(repo, LORE, *args)
        assert proc.returncode == 5 and "this ledger does not know it" in proc.stderr
    assert run(repo, LORE, "sync").returncode == 5
    assert tree(repo) == before
    assert listed(repo)[0]["CANON-0001"]["pending_stale"] == [f"change:{mark_id}"]


@pytest.mark.parametrize("why", ["detached", "ignored"])
def test_a_refused_write_leaves_no_file_and_no_producer(tmp_git_repo: GitRepo, why: str) -> None:
    """A write that would not have its effect: exit 5, no file, the git config untouched."""
    repo = branch_repo(tmp_git_repo)
    if why == "detached":
        repo.git("checkout", "-q", "--detach")
    else:
        repo.write(".gitignore", f"{CHANGES}/\n")
    before = tree(repo)
    for args in (_propose_args(repo), ["stale", "--nodes", "beta_store", "--reason", "r"]):
        proc = run(repo, LORE, *args)
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert "Traceback" not in proc.stderr
    assert tree(repo) == before  # no change file, the graph and .git/config as they were


def test_a_mark_is_kept_when_the_graph_does_not_load(tmp_git_repo: GitRepo) -> None:
    """The mark is in its file, so the command exits 0 and says what it could not name."""
    repo = branch_repo(tmp_git_repo)
    (repo.path / GRAPH).write_bytes(b"\xff\xfe")
    proc = ok(repo, LORE, "stale", "--nodes", "beta_store", "--reason", "r")
    assert "stale: recorded as change file" in proc.stdout
    assert "no record is named" in proc.stderr
    assert len(change_files(repo)) == 1


# -- T3: links between new records ------------------------------------------------------------


def test_links_between_proposals(tmp_git_repo: GitRepo) -> None:
    """T3: a chain of two links; the references are kept as written."""
    repo = branch_repo(tmp_git_repo)
    one = propose(repo, title="One")
    two = propose(repo, "--relates-to", f"change:{one},CANON-0001", title="Two")
    three = propose(repo, "--supersedes", f"change:{two}", title="Three")
    assert entry(repo, f"{two}.json")["args"]["relates_to"] == [f"change:{one}", "CANON-0001"]
    assert entry(repo, f"{three}.json")["args"]["supersedes"] == [f"change:{two}"]


@pytest.mark.parametrize("target", ["missing", "a_mark", "a_ledger_file", "bad_id_beside"])
def test_a_bad_link_is_refused(tmp_git_repo: GitRepo, target: str) -> None:
    """T3: a target that is not there, or is no proposal, exits 2 and writes nothing."""
    repo = branch_repo(tmp_git_repo)
    one = propose(repo)
    ledger_mark(repo)
    links = {
        "missing": "change:nobody/000001-propose",
        "a_mark": f"change:{stale(repo)}",
        "a_ledger_file": f"change:{change_files(repo)[1].removesuffix('.json')}",
        "bad_id_beside": f"change:{one},nonsense",
    }
    before = tree(repo)
    proc = run(repo, LORE, *_propose_args(repo, "--relates-to", links[target]))
    assert proc.returncode == 2, proc.stderr
    assert tree(repo) == before


# -- T4: every command is in one set ----------------------------------------------------------

DECISIONS = {
    "approval-request", "approve", "reject", "retire", "reopen", "review", "supersede",
    "apply-review", "sync", "index", "resolve-anchors", "import", "init", "renumber",
    "apply-outbox",
}  # fmt: skip
CHANGE_FILE = {"propose", "stale"}
DIRECT = {
    "note", "approval-cancel", "review-page", "install-drivers", "merge-driver", "merge-generated",
}  # fmt: skip
READ_ONLY = {"validate", "show", "list", "consolidate", "graph", "preflight", "review-check"}


def test_every_command_is_in_one_of_four_sets() -> None:
    """T4: a command added later fails here until someone decides where it may run."""
    (subcommands,) = [
        action
        for action in hyper_lore.build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    sets = (DECISIONS, CHANGE_FILE, DIRECT, READ_ONLY)
    assert set(subcommands.choices) == set().union(*sets)
    assert sum(len(names) for names in sets) == len(set().union(*sets))  # disjoint
    product = (
        hyper_lore.DECISION_COMMANDS,
        hyper_lore.CHANGE_FILE_COMMANDS,
        hyper_lore.DIRECT_COMMANDS,
        hyper_lore.READ_COMMANDS,
    )
    assert tuple(map(set, product)) == sets


# -- T5: where decisions run ------------------------------------------------------------------


def decision_argv(repo: GitRepo) -> dict[str, list[str]]:
    """Return a full command line for each decision command."""
    warrant = repo.scratch / "warrant.txt"
    warrant.write_text("because\n", encoding="utf-8")
    gated = ["--nonce", "0" * 32, "--warrant-file", str(warrant)]
    argv = {
        "approval-request": ["ADR-0001"],
        "approve": ["ADR-0001", *gated],
        "reject": ["ADR-0001", *gated],
        "retire": ["CANON-0001", *gated],
        "reopen": ["ADR-0001", *gated],
        "review": ["CANON-0001", "--still-valid", *gated],
        "supersede": ["CANON-0001", "--by", "CANON-0003", *gated],
        "apply-review": [str(repo.scratch / "export.json")],
        "sync": [],
        "index": [],
        "resolve-anchors": [],
        "import": ["--adr-dirs", "docs"],
        "init": [],
        "renumber": ["ADR-0001", "ADR-0009"],
        "apply-outbox": [str(repo.scratch / "outbox")],
    }
    return {name: [name, *rest] for name, rest in argv.items()}


@pytest.mark.parametrize("place", ["branch", "detached", "remote_base", "remote_near_miss"])
def test_decisions_wait_until_the_branch_has_landed(tmp_git_repo: GitRepo, place: str) -> None:
    """T5: exit 5, one line, and no file changed."""
    remote = place.startswith("remote")
    branch = {"branch": "work", "remote_near_miss": "hacf/pr/lore-search-fix"}.get(place, "")
    repo = branch_repo(tmp_git_repo, remote=remote, branch=branch)
    if place == "detached":
        repo.git("checkout", "-q", "--detach")
    where = "a lore branch (hacf/pr/lore-<8 hex digits>)" if remote else "main"
    argv = decision_argv(repo)
    assert set(argv) == DECISIONS
    before = tree(repo)
    for name, args in argv.items():
        proc = run(repo, LORE, *args)
        assert proc.returncode == 5, (name, proc.stdout, proc.stderr)
        assert proc.stderr == (
            f"hyper_lore.py: {name}: lore decisions wait until this branch has landed; "
            f"they are made on {where}\n"
        ), name
        assert proc.stdout == ""
        assert tree(repo) == before, name


@pytest.mark.parametrize("remote", [False, True])
def test_a_decision_runs_in_its_place(tmp_git_repo: GitRepo, remote: bool) -> None:
    """T5: on the base without a remote, on a lore branch with one."""
    branch = "hacf/pr/lore-1234abcd" if remote else ""
    repo = branch_repo(tmp_git_repo, remote=remote, branch=branch)
    ok(repo, LORE, "approval-request", "ADR-0001")


def test_the_other_commands_work_on_a_branch(tmp_git_repo: GitRepo) -> None:
    """MR 3: cancel and the readers work everywhere."""
    repo = branch_repo(tmp_git_repo)
    for args in (("approval-cancel", "ADR-0001"), ("validate",), ("graph",), ("show", "ADR-0001")):
        ok(repo, LORE, *args)


# -- T6: note and lore-check ------------------------------------------------------------------


def test_note_writes_no_graph_on_a_branch(tmp_git_repo: GitRepo) -> None:
    """T6 (MR 4)."""
    repo = branch_repo(tmp_git_repo)
    (repo.path / GRAPH).unlink()
    ok(repo, LORE, "note", "--mission", MISSION, "--text", "a note")
    assert "a note" in (repo.path / MISSION / "NOTES.md").read_text(encoding="utf-8")
    assert not (repo.path / GRAPH).exists()


def test_lore_check_shows_the_two_new_kinds_of_row(tmp_git_repo: GitRepo) -> None:
    """T6: a waiting proposal of the slice, and a record a mark of this branch touches."""
    repo = branch_repo(tmp_git_repo)
    proposal = propose(repo, "--source", "S1", title="Mine")
    other_slice = propose(repo, "--source", "S2", title="Other")
    mark_id = stale(repo, "--nodes", "beta_store")
    rows = check_rows(repo)
    assert rows[f"change:{proposal}"] == {
        "id": f"change:{proposal}",
        "type": "decision",
        "status": "PENDING",
        "title": "Mine",
        "stale": False,
        "stale_reason": None,
        "pending_stale": [],
        "selected_by": ["change_file"],
    }
    assert f"change:{other_slice}" not in rows
    assert rows["CANON-0002"]["selected_by"] == ["pending_stale"]
    assert rows["CANON-0002"]["pending_stale"] == [f"change:{mark_id}"]
    assert rows["CANON-0002"]["stale"] is False
    text = ok(repo, GATES, "lore-check", "--slice", "S1").stdout
    assert (
        f"CANON-0002 CANON (pending_stale): Beta is append-only [pending stale: change:{mark_id}]"
    ) in text
    assert check_rows(repo, "S99")["ADR-0001"]["pending_stale"] == []


def test_another_producers_mark_counts_only_in_the_nodes_asked_for(
    tmp_git_repo: GitRepo,
) -> None:
    """T6: a mark from another branch, outside --nodes, selects nothing."""
    repo = branch_repo(tmp_git_repo, branch="other")
    stale(repo, "--nodes", "beta_store")
    repo.commit("a mark")
    repo.git("checkout", "-q", "-b", "work", "main")
    repo.git("merge", "-q", "--no-ff", "-m", "other", "other")
    assert "CANON-0002" not in check_rows(repo)
    assert "CANON-0002" in check_rows(repo, "S1", "--nodes", "beta_store")
    assert listed(repo)[0]["CANON-0002"]["pending_stale"]


def test_an_earlier_producer_name_is_still_this_branchs(tmp_git_repo: GitRepo) -> None:
    """T6: every producer name the branch has had counts."""
    repo = branch_repo(tmp_git_repo)
    stale(repo, "--nodes", "beta_store")
    repo.git("config", "--add", "branch.work.hacf-producer", "work-ffffff")
    assert "CANON-0002" in check_rows(repo)


# -- T7: no stale mark is lost ----------------------------------------------------------------


def test_stale_is_recorded_when_no_record_matches(tmp_git_repo: GitRepo) -> None:
    """T7: the updater changes a file that no record here names, and the mark is in a file."""
    repo = branch_repo(tmp_git_repo)
    repo.write("src/nobody.py", "# new\n")
    proc = ok(repo, UPDATER, "--from-diff", "HEAD", "--apply")
    (name,) = [n for n in change_files(repo) if n.endswith("-stale.json")]
    assert f"stale: recorded as change file {CHANGES}/{name}\n" in proc.stderr
    assert "lore: marked stale" not in proc.stderr
    assert entry(repo, name)["args"] == {
        "nodes": [],
        "files": ["src/nobody.py"],
        "reason": "impact",
    }


def test_stale_reaches_a_proposal_of_the_same_branch(tmp_git_repo: GitRepo) -> None:
    """T7: slice 1 proposes about a file, slice 2 changes it."""
    repo = branch_repo(tmp_git_repo)
    proposal = propose(repo, "--anchors-files", "src/alpha.py", "--source", "S1")
    repo.write("src/alpha.py", "# alpha, changed\n")
    proc = ok(repo, UPDATER, "--from-diff", "HEAD", "--apply", HACF_SLICE="S2")
    (name,) = [n for n in change_files(repo) if n.endswith("-stale.json")]
    assert "lore: marked stale: " in proc.stderr and "CANON-0001" in proc.stderr
    assert entry(repo, name)["slice"] == "S2"
    row = check_rows(repo)[f"change:{proposal}"]
    assert row["pending_stale"] == [f"change:{name.removesuffix('.json')}"]


@pytest.mark.parametrize("applied", [False, True])
def test_a_proposal_is_not_touched_by_a_mark_it_had_seen(
    tmp_git_repo: GitRepo, applied: bool
) -> None:
    """T7: with the mark unapplied in the ledger, and already in `applied`."""
    repo = branch_repo(tmp_git_repo)
    both = ("--nodes", "alpha_engine", "--files", "src/alpha.py")
    mark_id = stale(repo, *both)
    if applied:
        put_in_ledger_applied(repo, mark_id)
    proposal = propose(repo, "--anchors-files", "src/alpha.py", "--source", "S1")
    assert entry(repo, f"{proposal}.json")["seen"] == {mark_id.split("/")[0]: 1}
    assert check_rows(repo)[f"change:{proposal}"]["pending_stale"] == []
    # and as a record: the one that lore-applied.txt gives this proposal had seen it too
    apply_lines(repo, f"{proposal} {ZERO_SHA} ADR-0001")
    rows, _ = listed(repo)
    assert rows["ADR-0001"]["pending_stale"] == []
    assert rows["CANON-0001"]["pending_stale"] == [f"change:{mark_id}"]
    later = stale(repo, *both)
    assert listed(repo)[0]["ADR-0001"]["pending_stale"] == [f"change:{later}"]


@pytest.mark.parametrize(
    "stray_name", ["000500-notes.json", "999999-notes.json", "999999-stale.json", "000500-x\n.json"]
)
def test_a_stray_number_hides_no_mark(tmp_git_repo: GitRepo, stray_name: str) -> None:
    """T7: a stray file's number is in no proposal's `seen`, and ends no write."""
    repo = branch_repo(tmp_git_repo)
    ledger_mark(repo)
    folder = change_files(repo)[0].split("/")[0]
    repo.write(f"{CHANGES}/{folder}/{stray_name}", "{}\n")
    proposal = propose(repo, "--anchors-files", "src/alpha.py", "--source", "S1")
    mark_id = stale(repo)
    assert entry(repo, f"{proposal}.json")["seen"].get(mark_id.split("/")[0], 0) <= 1
    assert check_rows(repo)[f"change:{proposal}"]["pending_stale"] == [f"change:{mark_id}"]


@pytest.mark.parametrize(
    "content",
    [
        "{",
        '{"tool": "hyper_lore"}',
        '{"tool": "hyper_lore", "schema": "hacf.change/v1", "op": "stale", "args": []}',
    ],
)
def test_a_bad_lore_file_is_named_and_stops_nothing(tmp_git_repo: GitRepo, content: str) -> None:
    """A hand-made lore file ends no read and no write."""
    repo = branch_repo(tmp_git_repo)
    repo.write(f"{CHANGES}/hand/000001-stale.json", content)
    mark_id = stale(repo)
    proc = ok(repo, LORE, "list")
    assert f"pending stale: CANON-0001 (change:{mark_id})" in proc.stdout
    if content != "{":  # a file that names no tool is the replay's conflict
        assert "not a readable lore change file, ignored: hand/000001-stale" in proc.stderr


def test_a_path_that_is_no_utf8_keeps_its_mark(tmp_git_repo: GitRepo) -> None:
    """A changed file's name may hold any bytes; the replay leaves the lore file alone."""
    repo = branch_repo(tmp_git_repo)
    name = os.fsdecode(b"src/b\xff.py")
    repo.write(name, "# odd\n")
    mark_id = stale(repo, "--files", f"{name},src/alpha.py")
    stale_file = f"{mark_id}.json"
    assert entry(repo, stale_file)["args"]["files"] == [name, "src/alpha.py"]
    assert not has_conflict(repo)
    assert waits(repo) == "lore: 0 proposal(s) and 1 stale mark(s) wait"


def test_a_mark_the_hook_cannot_write_is_given_as_a_command(tmp_git_repo: GitRepo) -> None:
    """MR 1: the warning ends with the command that records the mark."""
    repo = branch_repo(tmp_git_repo)
    repo.git("checkout", "-q", "--detach")
    repo.write("src/no body.py", "# new\n")
    proc = ok(repo, UPDATER, "--from-diff", "HEAD", "--apply")
    assert proc.stderr.rstrip().endswith(
        "record the mark with: python3 .agents/scripts/hyper_lore.py stale --files "
        "'src/no body.py' --reason impact"
    )
    assert change_files(repo) == []


# -- T8: readers show what waits --------------------------------------------------------------


def test_a_waiting_mark_on_a_canon_record_shows_in_every_reader(tmp_git_repo: GitRepo) -> None:
    """T8 (G3): the stored stale stays false."""
    repo = branch_repo(tmp_git_repo)
    mark_id = stale(repo, "--nodes", "alpha_engine")
    marks = [f"change:{mark_id}"]
    count = "0 proposal(s) get their ids when they land"
    text = ok(repo, LORE, "list").stdout.splitlines()
    assert f"pending stale: CANON-0001 (change:{mark_id})" in text
    assert text[-1] == count
    assert next(line for line in text if line.startswith("CANON-0001 ")).split()[4] == "-"
    rows, err = listed(repo)
    assert rows["CANON-0001"]["pending_stale"] == marks and rows["CANON-0001"]["stale"] is False
    assert rows["CANON-0002"]["pending_stale"] == []
    assert err == f"{count}\n"
    assert "CANON-0001" in listed(repo, "--stale")[0]
    assert "CANON-0002" not in listed(repo, "--stale")[0]
    assert "CANON-0001" in ok(repo, LORE, "list", "--stale").stdout
    shown = yaml.safe_load(ok(repo, LORE, "show", "CANON-0001").stdout)
    assert shown["pending_stale"] == marks and shown["stale"] is False
    assert yaml.safe_load(ok(repo, LORE, "show", "CANON-0002").stdout)["pending_stale"] == []
    row = check_rows(repo)["CANON-0001"]
    assert row["pending_stale"] == marks and row["stale"] is False


def test_waiting_proposals_are_counted_without_a_graph(tmp_git_repo: GitRepo) -> None:
    """MR 6: both forms say how many wait when there is no graph."""
    repo = branch_repo(tmp_git_repo)
    propose(repo)
    (repo.path / GRAPH).unlink()
    count = "1 proposal(s) get their ids when they land"
    assert ok(repo, LORE, "list").stdout == (
        f"no lore graph (lore_hypergraph.yml missing)\n{count}\n"
    )
    proc = ok(repo, LORE, "list", "--json")
    assert json.loads(proc.stdout) == []
    assert count in proc.stderr.splitlines()


# -- T9: what still waits ---------------------------------------------------------------------


def test_only_lore_applied_says_what_no_longer_waits(tmp_git_repo: GitRepo) -> None:
    """T9 (G13): the ledger's applied list is never asked."""
    repo = branch_repo(tmp_git_repo)
    proposal = propose(repo)
    mark_id = stale(repo)
    count = "1 proposal(s) get their ids when they land"
    full = "lore: 1 proposal(s) and 1 stale mark(s) wait"
    for _ in range(2):  # before, and with both ids in the ledger's applied
        assert waits(repo) == full
        assert ok(repo, LORE, "list").stdout.splitlines()[-1] == count
        assert listed(repo)[0]["CANON-0001"]["pending_stale"]
        put_in_ledger_applied(repo, proposal, mark_id)
    apply_lines(repo, f"{proposal} {ZERO_SHA} refused: no", "", f"{mark_id} {ZERO_SHA} stale")
    assert waits(repo) == "lore: 0 proposal(s) and 0 stale mark(s) wait"
    rows, err = listed(repo)
    assert rows["CANON-0001"]["pending_stale"] == []
    assert err == "0 proposal(s) get their ids when they land\n"


@pytest.mark.parametrize(
    "line", ["{id}", "{id} abc stale", "{id} " + ZERO_SHA, "{id} " + ZERO_SHA + " done"]
)
def test_a_line_that_does_not_parse_is_named(tmp_git_repo: GitRepo, line: str) -> None:
    """T9: it counts for nothing."""
    repo = branch_repo(tmp_git_repo)
    mark_id = stale(repo)
    apply_lines(repo, line.format(id=mark_id))
    proc = ok(repo, LORE, "list")
    assert f"warning: {APPLIED}:1 does not parse and counts for nothing" in proc.stderr
    assert waits(repo) == "lore: 0 proposal(s) and 1 stale mark(s) wait"


def test_status_with_a_graph_that_does_not_load(tmp_git_repo: GitRepo) -> None:
    """T9: exit 4 and one line, run as a script."""
    repo = branch_repo(tmp_git_repo)
    stale(repo)
    (repo.path / GRAPH).write_text("nodes: [unclosed\n", encoding="utf-8")
    proc = run(repo, LEDGER_SCRIPT, "change-files", "status")
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr
    assert len(proc.stderr.strip().splitlines()) == 1
    assert "cannot tell what lore waits" in proc.stderr


LORE_STEP = "  lore still waits; land it first, then turn change files off\n"
BROKEN_STEP = (
    "  move each file that is not a valid change file out of .agents/ledger/changes/, "
    "then turn change files off\n"
)
NOT_CHANGE_FILES = {
    "another_tool": '{"tool": "x"}',
    "bare_lore": '{"tool": "hyper_lore"}',
    "malformed_lore": '{"tool": "hyper_lore", "schema": "hacf.change/v1", "op": "stale"}',
    "malformed_ledger": '{"tool": "hyper_ledger"}',
    "no_json": "{",
}


def refused_off(repo: GitRepo, stderr: str) -> None:
    """Assert off exits 5 with exactly this stderr and changes nothing."""
    before = tree(repo)
    proc = run(repo, LEDGER_SCRIPT, "change-files", "off")
    assert (proc.returncode, proc.stdout, proc.stderr) == (5, "", stderr)
    assert tree(repo) == before


def header(count: int) -> str:
    """Return the first line of off's refusal."""
    return f"refused: {count} change file(s) are not applied and 0 conflict(s) are open\n"


def test_off_is_refused_while_a_lore_file_is_not_applied(tmp_git_repo: GitRepo) -> None:
    """Off would strand a waiting lore file; the refusal says what to do next."""
    repo = branch_repo(tmp_git_repo, branch="")
    mark_id = stale(repo)
    refused_off(repo, f"{header(1)}  not applied: {mark_id}\n{LORE_STEP}")


@pytest.mark.parametrize("content", NOT_CHANGE_FILES.values(), ids=NOT_CHANGE_FILES.keys())
def test_off_names_a_file_that_is_no_change_file(tmp_git_repo: GitRepo, content: str) -> None:
    """Any unapplied file blocks off; moving a broken one away lets it through."""
    repo = branch_repo(tmp_git_repo, branch="")
    repo.write(f"{CHANGES}/hand/000001-stale.json", content)
    refused_off(repo, f"{header(1)}  not a valid change file: hand/000001-stale\n{BROKEN_STEP}")
    (repo.path / CHANGES / "hand" / "000001-stale.json").unlink()
    assert ok(repo, LEDGER_SCRIPT, "change-files", "off").stdout == "change files: off\n"


def test_off_names_both_kinds_each_with_its_step(tmp_git_repo: GitRepo) -> None:
    """A waiting lore file and a broken one are listed apart."""
    repo = branch_repo(tmp_git_repo, branch="")
    mark_id = stale(repo)
    repo.write(f"{CHANGES}/hand/000001-stale.json", NOT_CHANGE_FILES["another_tool"])
    refused_off(
        repo,
        f"{header(2)}  not applied: {mark_id}\n{LORE_STEP}"
        f"  not a valid change file: hand/000001-stale\n{BROKEN_STEP}",
    )
