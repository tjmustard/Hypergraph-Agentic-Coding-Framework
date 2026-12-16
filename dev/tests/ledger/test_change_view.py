"""The branch's view of the ledger (v0617 slice 03: T1 to T12).

T1 direct mode, T2 the whole flow on a branch, T3 a conflict and its settling, T4 the
refusals, T5 an unreadable file, T6 a second clone, T7 two branches and one node, T8 the
updater on a node that is new on the branch, T9 a stray file in the branch's own folder, T10
two producers that waited for each other, T11 the refusal of a review that would not close its
conflict, T12 a node whose printed id differs from the stored one. Every repository is a
throwaway one under tmp_path; nothing here turns the mode on anywhere else.

The golden set in `golden/view.json` adds to slice 02's `golden/direct.json` what that set
does not run: the code graph's component mapping, hyper_lore.py validate and the readers'
error paths. It was recorded from the tree before readers used the view, and
`HACF_GOLDEN_RECORD=1` records it again.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import hyper_changes as hc
import hyper_ledger
import pytest
import yaml
from conftest import FIXTURES_DIR, SCRIPTS_DIR, GitRepo
from test_change_files import (
    CHANGES,
    LEDGER,
    UPDATER,
    files,
    ok,
    producer,
    run,
    seed,
    stray,
    turn_on,
)
from test_change_files_direct import Recorder, _updater_and_reads, _writes

GOLDEN = Path(__file__).resolve().parent / "golden" / "view.json"
RECORD_ENV = "HACF_GOLDEN_RECORD"
LORE = str(SCRIPTS_DIR / "hyper_lore.py")
NODE = "ledger_validate"
NEWNODE = "newnode\n"

MAP_CODE = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hyper_codegraph
print(hyper_codegraph.map_components(Path.cwd(), sys.argv[2].split(",")))
"""

VIEW_CODE = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hyper_lore
view = hyper_lore.read_ledger_view(Path.cwd())
print(sorted(view.ids) if view.ids is not None else view.problem)
"""


# -- helpers ----------------------------------------------------------------------------------


def template(repo: GitRepo, *args: str) -> dict:
    """Return review-template's JSON."""
    return json.loads(ok(repo, "review-template", "--json", *args).stdout)


def listed(document: dict) -> dict[str, str]:
    """Return {node id: status} of a template."""
    return {node["id"]: node["status"] for node in document["nodes"]}


def show(repo: GitRepo) -> str:
    """Return show's output."""
    return ok(repo, "show").stdout


def status_of(repo: GitRepo, node: str) -> str:
    """Return the status show prints for a node."""
    for line in show(repo).splitlines():
        words = line.split()
        if words and words[0] == node:
            return words[2]
    raise AssertionError(f"show lists no {node}")


def patch_file(repo: GitRepo, patch: dict) -> str:
    """Write an apply-review patch outside the work tree."""
    path = repo.scratch / "patch.json"
    path.write_text(json.dumps(patch), encoding="utf-8")
    return str(path)


def review(repo: GitRepo, nodes: list[str], *extra: str, **env: str) -> subprocess.CompletedProcess:
    """Run apply-review with `{}` for each node."""
    patch = patch_file(repo, {node: {} for node in nodes})
    return run(repo, "apply-review", "--patch", patch, "--slice", "S1", *extra, **env)


def describe(repo: GitRepo, text: str, node: str = NODE) -> None:
    """Give a node a new description."""
    path = repo.scratch / "description.txt"
    path.write_text(text, encoding="utf-8")
    ok(repo, "ensure-node", "--id", node, "--description-file", str(path))


def switch(repo: GitRepo, branch: str) -> None:
    """Check out an existing branch."""
    repo.git("checkout", "-q", branch)


def merge(repo: GitRepo, branch: str) -> None:
    """Merge a branch into the checked-out one."""
    repo.git("merge", "-q", "--no-ff", "--no-edit", branch)


def conflict_on(repo: GitRepo, node: str = NODE) -> str:
    """Leave branch `a` with one open conflict on node; return the conflict's id.

    Branch `b` changes the node and lands first; `a` changed it too and then merges main.
    """
    repo.git("branch", "a")
    repo.git("checkout", "-q", "-b", "b")
    describe(repo, "What branch b says.", node)
    repo.commit("b describes")
    switch(repo, "main")
    merge(repo, "b")
    switch(repo, "a")
    describe(repo, "What branch a says.", node)
    repo.commit("a describes")
    merge(repo, "main")
    (conflict,) = template(repo)["conflicts"]
    return conflict["id"]


# -- T1: direct mode --------------------------------------------------------------------------


def _reader_steps(rec: Recorder) -> None:
    """The readers slice 02's set does not run, and every reader's error paths."""
    repo = rec.repo
    ledger = repo.path / LEDGER
    body = repo.scratch / "body.md"
    body.write_text("One writer keeps the ledger.\n", encoding="utf-8")
    rec.run("map", MAP_CODE, str(SCRIPTS_DIR), "src/ledger.py,src/nobody.py")
    rec.ledger("new_node", "ensure-node", "--id", "exporter", "--dimension", "Module")
    rec.run("lore_init", "hyper_lore.py", "init")
    rec.run(
        "lore_propose",
        "hyper_lore.py",
        "propose",
        "--type",
        "decision",
        "--title",
        "Keep one writer",
        "--body-file",
        str(body),
        "--anchors-components",
        "exporter",
        "--planned-components",
        "later_node",
    )
    rec.run("lore_validate", "hyper_lore.py", "validate")
    rec.ledger("remove_anchored", "remove-node", "exporter", "--reason", "not needed")
    rec.run("lore_validate_removed", "hyper_lore.py", "validate", "--json")
    rec.ledger("validate_strict", "validate", "--strict")
    rec.ledger("validate_against_ref", "validate", "--against-ref", "HEAD")
    rec.ledger("validate_against_file", "validate", "--against-file", str(ledger))
    rec.ledger("template_clean", "review-template", "--status", "clean")
    rec.ledger("template_bad_status", "review-template", "--status", "bogus")
    rec.ledger("impact_unknown", "impact", "--nodes", "no_such_node")
    rec.ledger("impact_bad_rev", "impact", "--from-diff", "no-such-rev")
    updater = "hypergraph_updater.py"
    rec.run("outbox_positional", updater, LEDGER, NODE, HACF_OUTBOX=str(rec.outbox))
    rec.run("outbox_diff", updater, "--from-diff", "HEAD", "--apply", "--outbox", str(rec.outbox))
    rec.run("unknown_positional", updater, LEDGER, "no_such_node", HACF_OUTBOX=str(rec.outbox))
    saved = ledger.read_bytes()
    for label, text in (("broken", b"nodes: [unclosed\n"), ("missing", None)):
        ledger.unlink()
        if text is not None:
            ledger.write_bytes(text)
        rec.ledger(f"{label}_show", "show")
        rec.ledger(f"{label}_validate", "validate")
        rec.ledger(f"{label}_validate_json", "validate", "--json")
        rec.ledger(f"{label}_impact", "impact", "--files", "src/ledger.py")
        rec.ledger(f"{label}_template", "review-template", "--json")
        rec.run(f"{label}_map", MAP_CODE, str(SCRIPTS_DIR), "src/ledger.py")
        rec.run(f"{label}_lore_validate", "hyper_lore.py", "validate")
        rec.run(f"{label}_updater", updater, LEDGER, NODE)
        rec.run(f"{label}_updater_diff", updater, "--from-diff", "HEAD", "--apply")
        ledger.write_bytes(saved)


def test_t1_direct_mode_matches_the_view_golden_set(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """With the mode off every reader prints and exits as it did before the view."""
    repo = tmp_git_repo
    data = yaml.safe_load((FIXTURES_DIR / "ledger_v2_sample.yml").read_text(encoding="utf-8"))
    repo.write(LEDGER, yaml.safe_dump(data, sort_keys=False))
    for rel in ("src/ledger.py", "src/ledger/validate.py", "README.md"):
        repo.write(rel, f"# {rel}\n")
    repo.commit("seed the ledger and its components")
    rec = Recorder(repo, tmp_path)
    _writes(rec)
    _updater_and_reads(rec)
    slice_02 = set(rec.steps)  # golden/direct.json pins these
    _reader_steps(rec)
    steps = {name: step for name, step in rec.steps.items() if name not in slice_02}
    if os.environ.get(RECORD_ENV) == "1":
        GOLDEN.write_text(json.dumps(steps, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"recorded {len(steps)} steps")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert sorted(steps) == sorted(golden)
    for name, step in steps.items():
        assert step == golden[name], name


# -- T2: the whole flow -----------------------------------------------------------------------


def test_t2_a_branch_sees_its_own_ledger_and_leaves_no_trace(tmp_git_repo: GitRepo) -> None:
    """Register, flag, review: the view follows and architecture.yml never changes."""
    repo = tmp_git_repo
    path = turn_on(repo)
    before = path.read_bytes()
    switch(repo, "main")
    first = show(repo)
    assert "change files: 0 not landed, 0 open conflict(s)" in first.splitlines()[1]
    switch(repo, "work")

    ok(repo, "ensure-node", "--id", "reporter", "--dimension", "Module", "--files", "src/r.py")
    repo.write("src/r.py", "# report\n")
    repo.commit("register reporter")
    repo.write("src/r.py", "# changed\n")
    repo.write("src/ledger/validate.py", "# changed\n")
    proc = run(repo, "--from-diff", "HEAD", "--apply", "--slice", "S1", script=UPDATER)
    assert proc.returncode == 0, proc.stderr
    flagged = {"reporter": "dirty", "component_ledger": "dirty", NODE: "dirty"}
    document = template(repo)
    assert listed(document) == flagged
    ledger_files = [name for name in files(repo) if not name.endswith("-stale.json")]
    assert len(files(repo)) == len(ledger_files) + 1  # the updater's lore mark
    assert document["conflicts"] == [] and document["unapplied"] == len(ledger_files)
    text = ok(repo, "review-template").stdout
    assert text.splitlines()[-1].startswith("3 node(s), 0 conflict(s); add --json")
    assert "change files: 3 not landed" not in text
    assert f"change files: {len(ledger_files)} not landed, 0 open conflict(s)" in show(repo)
    assert 'nodes: ["reporter"]' in ok(repo, "impact", "--files", "src/r.py").stdout
    assert "reporter" in ok(repo, "impact", "--nodes", "reporter").stdout
    diff = ok(repo, "impact", "--from-diff", "HEAD").stdout
    assert "reporter" in diff and "unmapped: []" in diff
    mapped = repo.run([sys.executable, "-c", MAP_CODE, str(SCRIPTS_DIR), "src/r.py"])
    assert "['reporter']" in mapped.stdout, mapped.stderr
    ids = repo.run([sys.executable, "-c", VIEW_CODE, str(SCRIPTS_DIR)])
    assert "'reporter'" in ids.stdout, ids.stderr
    ok(repo, "validate", "--against-ref", "main")

    proc = review(repo, list(flagged))
    assert proc.returncode == 0, proc.stderr
    assert [status_of(repo, node) for node in flagged] == ["clean"] * 3
    assert listed(template(repo)) == {}
    assert path.read_bytes() == before
    assert show(repo) != first

    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "work")
    switch(repo, "main")
    repo.git("branch", "-q", "-D", "work")
    assert files(repo) == []
    assert path.read_bytes() == before
    assert show(repo) == first


def test_the_view_stops_every_reader_on_a_ledger_that_does_not_know_the_mode(
    tmp_git_repo: GitRepo,
) -> None:
    """Slice 02's refusal applies to readers: none of them falls back to the bare ledger."""
    repo = tmp_git_repo
    path = seed(repo)
    stray(repo)
    for args in (("show",), ("validate",), ("impact", "--nodes", NODE), ("review-template",)):
        proc = run(repo, *args)
        assert proc.returncode == 5 and "this project uses change files" in proc.stderr, args
        assert proc.stdout == ""
    proc = run(repo, path.relative_to(repo.path).as_posix(), NODE, script=UPDATER)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    proc = run(repo, "--from-diff", "HEAD", "--apply", script=UPDATER)
    assert proc.returncode == 5 and proc.stdout == "", proc.stderr
    ids = repo.run([sys.executable, "-c", VIEW_CODE, str(SCRIPTS_DIR)])
    assert ids.stdout.strip() == "the ledger spec/compiled/architecture.yml does not load"
    mapped = repo.run([sys.executable, "-c", MAP_CODE, str(SCRIPTS_DIR), "src/ledger.py"])
    assert "components not mapped" in mapped.stdout and "([]," in mapped.stdout


# -- T3: a conflict and its settling ----------------------------------------------------------


def test_t3_a_conflict_is_shown_with_its_dropped_edit_and_settled_by_name(
    tmp_git_repo: GitRepo,
) -> None:
    """`{}` alone cannot close a conflict; naming it does."""
    repo = tmp_git_repo
    path = turn_on(repo, branch="")
    identifier = conflict_on(repo)
    before = path.read_bytes()

    document = template(repo)
    (conflict,) = document["conflicts"]
    assert conflict["id"] == identifier and conflict["id"].startswith("a-")
    assert conflict["nodes"] == [NODE]
    assert conflict["reason"] == f"changed on the base branch: {NODE}"
    assert conflict["op"] == "ensure-node" and conflict["slice"] is None
    assert conflict["dropped"]["description"] == "What branch a says."
    assert "name the conflict with --settles" in document["instructions"]
    assert document["unapplied"] == 2
    assert listed(document) == {NODE: "needs_review"}
    # the node stays in the list whatever --status says
    assert listed(template(repo, "--status", "dirty")) == {NODE: "needs_review"}
    lines = ok(repo, "review-template").stdout.splitlines()
    conflict_line = f"conflict {identifier} ({NODE}): changed on the base branch: {NODE}"
    assert conflict_line in lines
    assert lines[-1].startswith("1 node(s), 1 conflict(s); add --json")
    assert show(repo).splitlines()[1:3] == [
        "change files: 2 not landed, 1 open conflict(s)",
        conflict_line,
    ]
    plain = ok(repo, "validate")
    assert f"warning: node {NODE}: open conflict {identifier} " in plain.stdout
    assert "[open_conflict]" in plain.stdout
    assert run(repo, "validate", "--strict").returncode == 1
    report = json.loads(ok(repo, "validate", "--json").stdout)
    (warning,) = [w for w in report["warnings"] if w["rule"] == "open_conflict"]
    assert warning["node"] == NODE and warning["detail"] == identifier

    held = files(repo)
    proc = review(repo, [NODE])
    assert proc.returncode == 5 and identifier in proc.stderr
    assert "name them with --settles after you have compared them" in proc.stderr
    assert "(review-template --json shows the dropped edits)" in proc.stderr
    assert files(repo) == held

    proc = review(repo, [NODE], "--settles", identifier)
    assert proc.returncode == 0, proc.stderr
    document = template(repo)
    assert document["conflicts"] == [] and listed(document) == {}
    assert status_of(repo, NODE) == "clean"
    assert "open_conflict" not in ok(repo, "validate").stdout
    assert path.read_bytes() == before
    repo.commit("settle")
    switch(repo, "main")
    merge(repo, "a")
    assert template(repo)["conflicts"] == [] and status_of(repo, NODE) == "clean"


# -- T4: the refusals -------------------------------------------------------------------------


def test_t4_settles_is_refused_in_direct_mode(tmp_git_repo: GitRepo) -> None:
    """Direct mode has no conflicts to name."""
    repo = tmp_git_repo
    path = seed(repo)
    before = path.read_bytes()
    proc = review(repo, [NODE], "--settles", "x-1/000001-mark")
    assert proc.returncode == 2 and "change files are not on" in proc.stderr, proc.stderr
    assert path.read_bytes() == before and not (repo.path / CHANGES).exists()


@pytest.mark.parametrize(
    "case", ["not-open", "one-of-two", "empty-value", "missing-node", "outbox"]
)
def test_t4_each_refusal_leaves_no_file(tmp_git_repo: GitRepo, tmp_path: Path, case: str) -> None:
    """Every refusal of --settles exits with its code and writes nothing."""
    repo = tmp_git_repo
    turn_on(repo, branch="")
    identifier = conflict_on(repo)
    held = files(repo)
    env: dict[str, str] = {}
    nodes = [NODE]
    settles, code, words = identifier, 2, ""
    if case == "not-open":
        settles, words = "a-0/000009-mark", "a-0/000009-mark is not an open conflict"
    elif case == "one-of-two":
        settles, words = f"{identifier},a-0/000009-mark", "is not an open conflict"
    elif case == "empty-value":
        settles, words = "", "--settles needs"
    elif case == "missing-node":
        nodes, code, words = [], 5, NODE
    else:
        env = {"HACF_OUTBOX": str(tmp_path / "outbox")}
        words = "HACF_OUTBOX"
    proc = review(repo, nodes, "--settles", settles, **env)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert words in proc.stderr
    assert files(repo) == held
    assert not (tmp_path / "outbox").exists()


# -- T5: an unreadable file -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "identifier"),
    [
        ("x-1/000001-mark.json", "x-1/000001-mark"),
        ('x-1/000002-a,"b.json', "x-1/000002-a\\u002c\\u0022b"),
    ],
    ids=["plain", "odd"],
)
def test_t5_an_unreadable_file_is_a_conflict_that_an_empty_patch_settles(
    tmp_git_repo: GitRepo, name: str, identifier: str
) -> None:
    """The readers still work, and --settles takes the id as review-template prints it."""
    repo = tmp_git_repo
    turn_on(repo)
    repo.write(f"{CHANGES}/{name}", "not json")
    document = template(repo)
    (conflict,) = document["conflicts"]
    assert conflict["id"] == identifier and conflict["nodes"] == []
    assert conflict["reason"].startswith("unreadable: ")
    assert conflict["op"] is None and conflict["dropped"] is None
    text = ok(repo, "review-template").stdout.splitlines()
    assert text[0].startswith(f"conflict {identifier} (no node): unreadable: ")
    assert text[-1].startswith("0 node(s), 1 conflict(s); add --json")
    assert "change files: 1 not landed, 1 open conflict(s)" in show(repo)
    ok(repo, "impact", "--nodes", NODE)
    assert f"open conflict {identifier}" in ok(repo, "validate").stdout
    assert run(repo, "validate", "--strict").returncode == 1
    proc = run(repo, LEDGER, NODE, script=UPDATER)
    assert proc.returncode == 0, proc.stderr
    proc = review(repo, [], "--settles", conflict["id"])
    assert proc.returncode == 0, proc.stderr
    assert template(repo)["conflicts"] == []


def test_t5_a_settling_review_sorts_after_a_stray_file_in_its_own_folder(
    tmp_git_repo: GitRepo,
) -> None:
    """A stray high number in the branch's own folder cannot keep its conflict open."""
    repo = tmp_git_repo
    turn_on(repo)
    ok(repo, "mark", "--dirty", "--ids", NODE)
    producer = files(repo)[0].split("/")[0]
    repo.write(f"{CHANGES}/{producer}/000009-stray.json", "not json")
    (conflict,) = template(repo)["conflicts"]
    proc = review(repo, [], "--settles", conflict["id"])
    assert proc.returncode == 0, proc.stderr
    assert f"{producer}/000010-apply-review.json" in files(repo)
    assert template(repo)["conflicts"] == []


def test_a_dropped_edit_nested_too_deep_to_print_stops_nothing(tmp_git_repo: GitRepo) -> None:
    """A hand-made file whose arguments cannot be indented is shown without them."""
    repo = tmp_git_repo
    turn_on(repo)
    for depth in (990, 5000):
        document = {
            "schema": "hacf.change/v1", "tool": "hyper_ledger", "op": "mark",
            "args": {"status": "no-such-status", "ids": [NODE], "extra": "DEEP"},
            "at": "t", "slice": None, "base": {}, "after": {}, "saw": [], "settles": [],
            "commit": None,
        }  # fmt: skip
        text = json.dumps(document).replace('"DEEP"', "[" * depth + "]" * depth)
        repo.write(f"{CHANGES}/x-1/000001-mark.json", text)
        assert len(template(repo)["conflicts"]) == 1
        ok(repo, "review-template")
        ok(repo, "show")


# -- T6: a second clone -----------------------------------------------------------------------


def test_t6_a_second_clone_with_an_older_ledger_copy_reads_the_same(
    tmp_git_repo: GitRepo, tmp_path: Path
) -> None:
    """The same ledger and files give the same show and review-template in any clone."""
    repo = tmp_git_repo
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    repo.git("remote", "add", "origin", str(bare))
    path = turn_on(repo, branch="")
    older = path.read_bytes()  # the ledger as it was when change files were turned on
    conflict_on(repo)
    repo.git("push", "-q", "origin", "main", "a")

    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--branch", "a", str(bare), str(clone)], check=True)
    second = GitRepo(clone, repo.scratch)
    second.write(LEDGER, older.decode("utf-8"))
    assert show(second) == show(repo)
    assert ok(second, "review-template", "--json").stdout == (
        ok(repo, "review-template", "--json").stdout
    )
    assert template(second)["conflicts"]


# -- T7: two branches, one node ---------------------------------------------------------------


def test_t7_an_older_review_leaves_a_flag_it_never_saw(tmp_git_repo: GitRepo) -> None:
    """Branch x lands its flag unreviewed; y's older review does not close it."""
    repo = tmp_git_repo
    turn_on(repo, branch="")
    repo.git("branch", "y")
    repo.git("checkout", "-q", "-b", "x")
    ok(repo, "mark", "--dirty", "--ids", NODE)
    repo.commit("x flags")
    switch(repo, "y")
    ok(repo, "mark", "--dirty", "--ids", NODE)
    assert review(repo, [NODE]).returncode == 0
    assert status_of(repo, NODE) == "clean"
    repo.commit("y flags and reviews")
    switch(repo, "main")
    merge(repo, "x")
    switch(repo, "y")
    merge(repo, "main")
    assert status_of(repo, NODE) == "needs_review"
    assert listed(template(repo)) == {NODE: "needs_review"}
    switch(repo, "main")
    merge(repo, "y")
    assert listed(template(repo)) == {NODE: "needs_review"}


# -- T8: the updater on a node that is new on the branch --------------------------------------


def marks(repo: GitRepo) -> list[dict]:
    """Return the branch's `mark` change files."""
    return [
        json.loads((repo.path / CHANGES / name).read_text(encoding="utf-8"))
        for name in files(repo)
        if name.endswith("-mark.json")
    ]


def new_node_on_a_branch(repo: GitRepo) -> None:
    """On a branch, register a node that owns a new file, commit, then change the file."""
    turn_on(repo)
    ok(repo, "ensure-node", "--id", "newcomer", "--dimension", "Module", "--files", "src/new.py")
    repo.write("src/new.py", "# new\n")
    repo.commit("a new node")
    repo.write("src/new.py", "# changed\n")


def test_apply_flags_a_node_that_is_new_on_the_branch(tmp_git_repo: GitRepo) -> None:
    """--apply maps the changed paths on the view, not on the bare ledger."""
    repo = tmp_git_repo
    new_node_on_a_branch(repo)
    assert review(repo, ["newcomer"]).returncode == 0
    proc = run(repo, "--from-diff", "HEAD", "--apply", "--slice", "S1", script=UPDATER)
    assert proc.returncode == 0, proc.stderr
    assert "nothing written" not in proc.stderr
    (document,) = marks(repo)
    assert document["args"]["ids"] == ["newcomer"] and document["slice"] == "S1"
    assert listed(template(repo)) == {"newcomer": "dirty"}


def test_a_node_new_on_the_branch_can_be_flagged_by_its_id(tmp_git_repo: GitRepo) -> None:
    """The positional form finds it on the view too."""
    repo = tmp_git_repo
    new_node_on_a_branch(repo)
    assert review(repo, ["newcomer"]).returncode == 0
    proc = run(repo, LEDGER, "newcomer", script=UPDATER)
    assert proc.returncode == 0, proc.stderr
    assert marks(repo)[-1]["args"]["ids"] == ["newcomer"]
    assert listed(template(repo)) == {"newcomer": "dirty"}


@pytest.mark.parametrize("form", ["positional", "diff"])
def test_the_outbox_entry_names_a_node_new_on_the_branch(
    tmp_git_repo: GitRepo, tmp_path: Path, form: str
) -> None:
    """With HACF_OUTBOX set the entry goes to the outbox and names the node."""
    repo = tmp_git_repo
    new_node_on_a_branch(repo)
    held = files(repo)
    outbox = tmp_path / "outbox"
    args = (LEDGER, "newcomer") if form == "positional" else ("--from-diff", "HEAD", "--apply")
    proc = run(repo, *args, script=UPDATER, HACF_OUTBOX=str(outbox))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (entry,) = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(outbox.iterdir())]
    assert entry["args"]["ids"] == ["newcomer"]
    assert files(repo) == held


# -- T9: a stray file in the branch's own folder ----------------------------------------------


@pytest.mark.parametrize("name", ["20261214-notes", "999999-x", "999999-mark", "999998-x"])
def test_t9_a_stray_file_neither_keeps_a_conflict_open_nor_ends_the_writes(
    tmp_git_repo: GitRepo, name: str
) -> None:
    """Settling closes the conflict, and every kind of write works after it."""
    repo = tmp_git_repo
    turn_on(repo)
    ok(repo, "mark", "--dirty", "--ids", NODE)
    folder = files(repo)[0].split("/")[0]
    repo.write(f"{CHANGES}/{folder}/{name}.json", "not json")
    (conflict,) = template(repo)["conflicts"]
    proc = review(repo, [], "--settles", conflict["id"])
    assert proc.returncode == 0, proc.stderr
    assert template(repo)["conflicts"] == []

    ok(repo, "mark", "--dirty", "--ids", NODE)
    held = len(files(repo))
    proc = run(repo, LEDGER, NODE, script=UPDATER)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(files(repo)) == held + 3  # two ledger marks and the lore mark
    proc = review(repo, list(listed(template(repo))))
    assert proc.returncode == 0, proc.stderr
    assert status_of(repo, NODE) == "clean"
    assert template(repo)["conflicts"] == []


# -- T10: two producers that waited for each other --------------------------------------------


@pytest.mark.parametrize("which", ["one", "both"])
@pytest.mark.parametrize(("a", "b"), [("a-1", "b-1"), ("b-1", "a-1")], ids=["a-first", "b-first"])
def test_t10_a_count_past_a_stray_file_cannot_keep_a_conflict_open(
    tmp_git_repo: GitRepo, a: str, b: str, which: str
) -> None:
    """Branch b counted a's stray; a's next file must not wait for b while b waits for a."""
    repo = tmp_git_repo
    turn_on(repo, branch="a")
    producer(repo, "a", a)
    producer(repo, "b", b)
    ok(repo, "mark", "--dirty", "--ids", NODE)
    repo.write(f"{CHANGES}/{a}/000500-notes.json", "not json")
    repo.commit("a marks, with a stray file")
    repo.git("checkout", "-q", "-b", "b")
    describe(repo, "What branch b says.")
    repo.commit("b describes")
    switch(repo, "a")
    describe(repo, "What branch a says.")
    repo.commit("a describes")
    merge(repo, "b")

    stray_id = f"{a}/000500-notes"
    conflicts = {item["id"]: item["nodes"] for item in template(repo)["conflicts"]}
    (edit,) = [identifier for identifier, nodes in conflicts.items() if nodes == [NODE]]
    assert sorted(conflicts) == sorted([stray_id, edit])
    named, left = ([edit], [stray_id]) if which == "one" else ([edit, stray_id], [])
    proc = review(repo, [NODE], "--settles", ",".join(named))
    assert proc.returncode == 0, proc.stderr
    assert [item["id"] for item in template(repo)["conflicts"]] == left

    ok(repo, "mark", "--dirty", "--ids", NODE)
    proc = review(repo, [NODE])
    assert proc.returncode == 0, proc.stderr
    assert status_of(repo, NODE) == "clean"
    assert [item["id"] for item in template(repo)["conflicts"]] == left


# -- T11: a review that would not close its conflict ------------------------------------------


def waiting_file(repo: GitRepo, name: str, other: str) -> None:
    """Write a readable change file of producer name that waits for producer other."""
    document = {
        "schema": "hacf.change/v1", "tool": "hyper_ledger", "op": "mark",
        "args": {"status": "dirty", "ids": ["ghost"]}, "at": "t", "slice": None,
        "base": {}, "after": {other: 1}, "saw": [], "settles": [], "commit": None,
    }  # fmt: skip
    repo.write(f"{CHANGES}/{name}/000001-mark.json", json.dumps(document))


def test_t11_a_review_that_would_not_close_its_conflict_is_refused(
    tmp_git_repo: GitRepo,
) -> None:
    """Exit 0 from --settles means closed: else no file and no new producer name."""
    repo = tmp_git_repo
    turn_on(repo)
    producer(repo, "work", "a-0")
    waiting_file(repo, "x-1", "y-1")
    waiting_file(repo, "y-1", "x-1")
    config = repo.path / ".git" / "config"
    target = "x-1/000001-mark!"
    assert target in [item["id"] for item in template(repo)["conflicts"]]

    def refused(*settles: str) -> None:
        before, held = config.read_bytes(), files(repo)
        proc = review(repo, [], "--settles", ",".join(settles))
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert f"refused: this review would not close {target}" in proc.stderr
        assert "delete it and commit that, then run this again" in proc.stderr
        assert config.read_bytes() == before and files(repo) == held

    refused(target)
    repo.write(f"{CHANGES}/a-0/20261214-notes.json", "not json")  # now a new folder is needed
    refused(target, "a-0/20261214-notes")

    (repo.path / CHANGES / "y-1" / "000001-mark.json").unlink()
    proc = review(repo, [], "--settles", target)
    assert proc.returncode == 0, proc.stderr
    assert target not in [item["id"] for item in template(repo)["conflicts"]]


# -- T12: a node whose printed id differs from the stored one ---------------------------------


def open_now(repo: GitRepo) -> dict:
    """Return the view's open items, flags and conflicts."""
    return hc.load_view(hyper_ledger, repo.path / LEDGER)[1]["changes"]["open"]


def clean_nodes(repo: GitRepo) -> dict[str, str]:
    """Return the nodes whose status is clean (the template also lists conflicted nodes)."""
    found = listed(template(repo, "--status", "clean"))
    return {node: status for node, status in found.items() if status == "clean"}


def test_t12_a_new_node_with_a_line_break_is_not_clean_until_reviewed(
    tmp_git_repo: GitRepo,
) -> None:
    """Its flag names the printed id; the view and the review both find it."""
    repo = tmp_git_repo
    turn_on(repo)
    ok(
        repo, "ensure-node", "--id", NEWNODE, "--dimension", "Module",
        "--files", "src/ledger.py", "--allow-shared",
    )  # fmt: skip
    assert NEWNODE not in clean_nodes(repo)
    proc = review(repo, [NEWNODE])
    assert proc.returncode == 0, proc.stderr
    assert NEWNODE in clean_nodes(repo)
    assert open_now(repo) == {}


def test_t12_a_conflict_on_such_a_node_is_never_clean_and_is_settled(
    tmp_git_repo: GitRepo,
) -> None:
    """Two branches describe the node; after --settles nothing is open."""
    repo = tmp_git_repo
    turn_on(repo, branch="")
    ok(
        repo, "ensure-node", "--id", NEWNODE, "--dimension", "Module",
        "--files", "src/ledger.py", "--allow-shared",
    )  # fmt: skip
    assert review(repo, [NEWNODE]).returncode == 0  # reviewed, so its stored status is clean
    repo.commit("a node with a line break in its id")
    identifier = conflict_on(repo, NEWNODE)
    assert NEWNODE not in clean_nodes(repo)
    proc = review(repo, [NEWNODE], "--settles", identifier)
    assert proc.returncode == 0, proc.stderr
    assert template(repo)["conflicts"] == []
    assert NEWNODE in clean_nodes(repo)
    assert open_now(repo) == {}
