"""Change files on a real repository (v0617 slice 02: T2 to T5 and T9).

T2 the mode, T3 the commands, T4 routing, T5 the producer, T9 the engine, the slice scope and
the diff map. Every repository is a throwaway one under tmp_path; nothing here turns the mode
on anywhere else.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import hyper_changes as hc
import hyper_engine
import hyper_ledger
import hyper_openrig
import pytest
import yaml
from conftest import FIXTURES_DIR, SCRIPTS_DIR, GitRepo

LEDGER = "spec/compiled/architecture.yml"
CHANGES = ".agents/ledger/changes"
SCRIPT = str(SCRIPTS_DIR / "hyper_ledger.py")
UPDATER = str(SCRIPTS_DIR / "hypergraph_updater.py")
PERSON = {"HACF_OUTBOX": "", "HACF_AUTONOMOUS": "", "OPENRIG_SESSION_NAME": ""}


def run(repo: GitRepo, *args: str, script: str = SCRIPT, **env: str) -> subprocess.CompletedProcess:
    """Run a framework script in the repository as a person would."""
    return repo.run([sys.executable, script, *args], **{**PERSON, **env})


def ok(repo: GitRepo, *args: str, **env: str) -> subprocess.CompletedProcess:
    """Run hyper_ledger.py and assert it exits 0."""
    proc = run(repo, *args, **env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def seed(repo: GitRepo) -> Path:
    """Commit the sample ledger and its two source files; return the ledger."""
    data = yaml.safe_load((FIXTURES_DIR / "ledger_v2_sample.yml").read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in data["nodes"]}
    nodes["component_ledger"]["outputs"] = []  # so that ledger_validate can be removed
    path = repo.write(LEDGER, yaml.safe_dump(data, sort_keys=False))
    for rel in ("src/ledger.py", "src/ledger/validate.py"):
        repo.write(rel, f"# {rel}\n")
    repo.commit("seed")
    return path


def turn_on(repo: GitRepo, branch: str = "work") -> Path:
    """Seed main, turn change files on there, commit, and check out a work branch."""
    path = seed(repo)
    ok(repo, "change-files", "on")
    repo.commit("change files on")
    if branch:
        repo.git("checkout", "-q", "-b", branch)
    return path


def files(repo: GitRepo) -> list[str]:
    """Return the change files, relative to their folder."""
    folder = repo.path / CHANGES
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def read(path: Path) -> dict:
    """Return a ledger file as data."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def mark(repo: GitRepo, node: str = "ledger_validate") -> subprocess.CompletedProcess:
    """Mark a node dirty."""
    return run(repo, "mark", "--dirty", "--ids", node)


def add_conflict(repo: GitRepo, path: Path) -> None:
    """Put one open conflict into the ledger."""
    data = read(path)
    data["changes"]["open"]["x-1/000001-mark"] = {
        "kind": "conflict",
        "nodes": ["ledger_validate"],
        "reason": "changed on the base branch: ledger_validate",
    }
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


# -- T2: the mode -----------------------------------------------------------------------------


def set_changes(path: Path, section: object) -> None:
    """Replace the ledger's changes key (None removes it)."""
    data = read(path)
    data.pop("changes", None)
    if section is not None:
        data["changes"] = section
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def stray(repo: GitRepo, name: str = "x-1/000001-mark.json") -> Path:
    """Write a file under the change-files folder."""
    return repo.write(f"{CHANGES}/{name}", "{}\n")


def test_mode_is_direct_without_key_files_or_note(tmp_git_repo: GitRepo) -> None:
    """Mode is direct without key files or note."""
    path = seed(tmp_git_repo)
    assert hc.mode(hyper_ledger, path) == "direct"
    set_changes(path, {"enabled": False})
    assert hc.mode(hyper_ledger, path) == "direct"


def test_mode_enabled_is_changes(tmp_git_repo: GitRepo) -> None:
    """Mode enabled is changes."""
    path = seed(tmp_git_repo)
    set_changes(path, {"enabled": True})
    assert hc.mode(hyper_ledger, path) == "changes"


@pytest.mark.parametrize("section", [None, {"enabled": False, "applied": {}}])
@pytest.mark.parametrize("what", ["file", "note"])
def test_a_ledger_that_does_not_know_the_mode_is_refused(
    tmp_git_repo: GitRepo, section: object, what: str
) -> None:
    """A ledger that does not know the mode is refused."""
    path = seed(tmp_git_repo)
    set_changes(path, section)
    if what == "file":
        stray(tmp_git_repo)
    else:
        note = tmp_git_repo.path / ".git" / "hacf" / hc.NOTE_NAME
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("x\n", encoding="utf-8")
    before = path.read_bytes()
    proc = mark(tmp_git_repo)
    assert proc.returncode == 5 and hc.STALE_LEDGER in proc.stderr
    assert path.read_bytes() == before


def test_applied_files_do_not_count_after_off(tmp_git_repo: GitRepo) -> None:
    """Applied files do not count after off."""
    path = seed(tmp_git_repo)
    stray(tmp_git_repo)
    set_changes(path, {"enabled": False, "applied": {"x-1/000001-mark": "s"}})
    assert mark(tmp_git_repo).returncode == 0


def test_a_missing_ledger_with_change_files_is_refused(tmp_git_repo: GitRepo) -> None:
    """A missing ledger with change files is refused."""
    stray(tmp_git_repo)
    proc = mark(tmp_git_repo)
    assert proc.returncode == 5 and hc.STALE_LEDGER in proc.stderr
    proc = run(tmp_git_repo, "init")
    assert proc.returncode == 5 and not (tmp_git_repo.path / LEDGER).exists()


def test_a_copy_of_the_ledger_elsewhere_is_direct(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """A copy of the ledger elsewhere is direct."""
    path = turn_on(tmp_git_repo)
    copy = tmp_path / "copy.yml"
    copy.write_bytes(path.read_bytes())
    assert hc.mode(hyper_ledger, copy) == "direct"


def test_a_linked_worktree_with_an_older_ledger_is_refused(
    tmp_git_repo: GitRepo, tmp_path: Path
) -> None:
    """A linked worktree with an older ledger is refused."""
    repo = tmp_git_repo
    seed(repo)
    other = tmp_path / "linked"
    repo.git("worktree", "add", "-q", "-b", "older", str(other))
    ok(repo, "change-files", "on")
    linked = GitRepo(other, repo.scratch)
    before = (other / LEDGER).read_bytes()
    proc = mark(linked)
    assert proc.returncode == 5 and hc.STALE_LEDGER in proc.stderr
    assert (other / LEDGER).read_bytes() == before


# -- T3: on, off, status, check ---------------------------------------------------------------


def test_on_records_base_and_note_and_lists_branches_and_slices(tmp_git_repo: GitRepo) -> None:
    """On records base and note and lists branches and slices."""
    repo = tmp_git_repo
    path = seed(repo)
    repo.git("checkout", "-q", "-b", "other")
    repo.commit("ahead")
    repo.git("checkout", "-q", "main")
    repo.write(
        "missions/m/slices/01-a/SPEC.md",
        "---\nstatus: active\nhacf_touches: ['src/**']\n---\n\n# a\n",
    )
    repo.write("missions/m/slices/02-b/SPEC.md", "---\nstatus: active\nhacf_touches: null\n---\n")
    repo.write("missions/m/slices/03-c/SPEC.md", "---\nstatus: done\nhacf_touches: [x]\n---\n")
    proc = ok(repo, "change-files", "on")
    assert proc.stdout.splitlines() == [
        "change files: on (base main, remote none)",
        "branch not merged into main: other",
        f"missions/m/slices/01-a/SPEC.md: hacf_touches lacks {hc.CHANGES_GLOB}",
    ]
    assert read(path)["changes"] == {
        "enabled": True,
        "remote": None,
        "base": "main",
        "applied": {},
        "open": {},
    }
    assert (repo.path / ".git" / "hacf" / hc.NOTE_NAME).is_file()


def test_on_records_the_origin_remote(tmp_git_repo: GitRepo) -> None:
    """On records the origin remote."""
    path = seed(tmp_git_repo)
    tmp_git_repo.git("remote", "add", "origin", "../nowhere.git")
    ok(tmp_git_repo, "change-files", "on")
    assert read(path)["changes"]["remote"] == "origin"


@pytest.mark.parametrize(
    "env",
    [{"HACF_OUTBOX": "out"}, {"HACF_AUTONOMOUS": "1"}, {"OPENRIG_SESSION_NAME": "a@b"}],
)
def test_on_and_off_are_the_persons(tmp_git_repo: GitRepo, env: dict) -> None:
    """On and off are the persons."""
    path = seed(tmp_git_repo)
    before = path.read_bytes()
    proc = run(tmp_git_repo, "change-files", "on", **env)
    assert proc.returncode == 5 and path.read_bytes() == before
    ok(tmp_git_repo, "change-files", "on")
    before = path.read_bytes()
    proc = run(tmp_git_repo, "change-files", "off", **env)
    assert proc.returncode == 5 and path.read_bytes() == before


@pytest.mark.parametrize("case", ["detached", "v1", "invalid", "already"])
def test_on_refusals(tmp_git_repo: GitRepo, case: str) -> None:
    """On refusals."""
    repo = tmp_git_repo
    path = seed(repo)
    if case == "detached":
        repo.git("checkout", "-q", "--detach")
    elif case == "v1":
        data = read(path)
        data.pop("schema")
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    elif case == "invalid":
        data = read(path)
        data["nodes"][0]["status"] = "odd"
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    else:
        ok(repo, "change-files", "on")
    before = path.read_bytes()
    proc = run(repo, "change-files", "on")
    assert proc.returncode == 5 and path.read_bytes() == before, proc.stderr


def test_off_is_refused_with_unapplied_files_or_an_open_conflict(tmp_git_repo: GitRepo) -> None:
    """Off is refused with unapplied files or an open conflict."""
    repo = tmp_git_repo
    path = turn_on(repo)
    ok(repo, "mark", "--dirty", "--ids", "ledger_validate")
    proc = run(repo, "change-files", "off")
    assert proc.returncode == 5 and "not applied" in proc.stderr
    for name in files(repo):
        (repo.path / CHANGES / name).unlink()
    add_conflict(repo, path)
    proc = run(repo, "change-files", "off")
    assert proc.returncode == 5 and "conflict: x-1/000001-mark" in proc.stderr


def test_off_keeps_applied_removes_the_note_and_on_keeps_it(tmp_git_repo: GitRepo) -> None:
    """Off keeps applied removes the note and on keeps it."""
    repo = tmp_git_repo
    path = turn_on(repo, branch="")
    data = read(path)
    data["changes"]["applied"] = {"x-1/000001-mark": "s"}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    assert ok(repo, "change-files", "off").stdout == "change files: off\n"
    assert read(path)["changes"]["enabled"] is False
    assert not (repo.path / ".git" / "hacf" / hc.NOTE_NAME).exists()
    assert ok(repo, "change-files", "status").stdout == "change files: off\n"
    assert run(repo, "change-files", "off").returncode == 5
    ok(repo, "change-files", "on")
    assert read(path)["changes"]["applied"] == {"x-1/000001-mark": "s"}


@pytest.mark.parametrize("what", ["note", "file"])
def test_on_is_refused_where_the_ledger_does_not_know_the_mode(
    tmp_git_repo: GitRepo, what: str
) -> None:
    """Turning it on in an older copy would start a second, separate state."""
    repo = tmp_git_repo
    if what == "note":
        path = turn_on(repo, branch="")
        set_changes(path, None)  # an older copy of the ledger; the clone's note stays
    else:
        path = seed(repo)
        stray(repo)
    before = path.read_bytes()
    proc = run(repo, "change-files", "on")
    assert proc.returncode == 5 and hc.STALE_LEDGER in proc.stderr, proc.stderr
    assert path.read_bytes() == before


def test_off_drops_the_open_flags_and_the_node_stays_unclean(tmp_git_repo: GitRepo) -> None:
    """`on` again starts with no open item; the stored status still says what was flagged."""
    repo = tmp_git_repo
    path = turn_on(repo, branch="")
    data = read(path)
    data["changes"]["open"]["x-1/000001-mark"] = {
        "kind": "flag",
        "nodes": ["ledger_validate"],
        "reason": "dirty",
    }
    nodes = {node["id"]: node for node in data["nodes"]}
    nodes["ledger_validate"]["status"] = "dirty"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    ok(repo, "change-files", "off")
    assert read(path)["changes"]["open"] == {}
    ok(repo, "change-files", "on")
    data = read(path)
    assert data["changes"]["open"] == {}
    assert {n["id"]: n for n in data["nodes"]}["ledger_validate"]["status"] == "dirty"


def test_status_counts(tmp_git_repo: GitRepo) -> None:
    """change-files status counts applied, unapplied and open items."""
    repo = tmp_git_repo
    path = turn_on(repo)
    ok(repo, "mark", "--dirty", "--ids", "ledger_validate")
    add_conflict(repo, path)
    assert ok(repo, "change-files", "status").stdout.splitlines() == [
        "change files: on",
        "base: main",
        "applied: 0",
        "unapplied: 1",
        "open: 1",
        "lore: 0 proposal(s) and 0 stale mark(s) wait",
    ]


def test_check(tmp_git_repo: GitRepo) -> None:
    """change-files check names every file that is not committed as it is."""
    repo = tmp_git_repo
    assert seed(repo)
    assert ok(repo, "change-files", "check").stdout == "change files: off\n"
    ok(repo, "change-files", "on")
    repo.commit("on")
    repo.git("checkout", "-q", "-b", "work")
    ok(repo, "change-files", "check")
    for node in ("ledger_validate", "component_ledger", "sample_system", "orchestration_layer"):
        ok(repo, "mark", "--dirty", "--ids", node)
    one, two, three, four = (f"{CHANGES}/{name}" for name in files(repo))
    proc = run(repo, "change-files", "check")
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == [f"{p}: untracked" for p in (one, two, three, four)]
    repo.commit("the changes")
    ok(repo, "change-files", "check")
    (repo.path / one).write_text("{}\n", encoding="utf-8")
    (repo.path / two).unlink()
    (repo.path / three).write_text("{}\n", encoding="utf-8")
    repo.git("add", three)
    repo.write(f"{CHANGES}/notes.txt", "x\n")
    data = read(repo.path / LEDGER)
    raw = (repo.path / four).read_bytes()
    applied = hashlib.sha256(raw + b" ").hexdigest()
    data["changes"]["applied"][four[len(CHANGES) + 1 : -len(".json")]] = applied
    (repo.path / LEDGER).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    repo.write("missions/m/slices/01-a/SPEC.md", "---\nstatus: active\nhacf_touches: [x]\n---\n")
    proc = run(repo, "change-files", "check")
    assert proc.returncode == 1
    assert sorted(proc.stdout.splitlines()) == sorted(
        [
            f"{one}: modified",
            f"{two}: deleted",
            f"{three}: staged",
            f"{CHANGES}/notes.txt: untracked",
            f"{four}: differs from what was applied",
            f"missions/m/slices/01-a/SPEC.md: hacf_touches lacks {hc.CHANGES_GLOB}",
        ]
    )


def test_check_names_a_committed_file_that_is_not_a_change_file(tmp_git_repo: GitRepo) -> None:
    """Check names a committed file that is not a change file."""
    repo = tmp_git_repo
    turn_on(repo)
    repo.write(f"{CHANGES}/notes.txt", "x\n")
    repo.commit("notes")
    proc = run(repo, "change-files", "check")
    assert proc.stdout == f"{CHANGES}/notes.txt: not a change-file name\n"


# -- T4: routing ------------------------------------------------------------------------------


WRITES = {
    "ensure-node": ("ensure-node", "--id", "reporter", "--dimension", "Module"),
    "set-edges": ("set-edges", "--id", "component_ledger", "--add-depends-on", "sample_system"),
    "apply-review": ("apply-review", "--patch", "patch.json", "--slice", "S1"),
    "mark": ("mark", "--dirty", "--ids", "ledger_validate"),
    "remove-node": ("remove-node", "ledger_validate", "--reason", "gone"),
}


@pytest.mark.parametrize("op", sorted(WRITES))
def test_each_write_records_one_file_and_leaves_the_ledger(tmp_git_repo: GitRepo, op: str) -> None:
    """Each write records one file and leaves the ledger."""
    repo = tmp_git_repo
    path = turn_on(repo)
    repo.write("patch.json", json.dumps({"ledger_validate": {}}))
    before = path.read_bytes()
    proc = ok(repo, *WRITES[op])
    (name,) = files(repo)
    producer = name.split("/")[0]
    assert name == f"{producer}/000001-{op}.json"
    assert proc.stdout == (
        f"{op}: recorded as change file {CHANGES}/{name} (change files are on; the ledger is "
        "written when the branch lands)\n"
    )
    assert path.read_bytes() == before
    raw = (repo.path / CHANGES / name).read_text(encoding="utf-8")
    document = json.loads(raw)
    assert raw == json.dumps(document, indent=2, sort_keys=True) + "\n"
    assert sorted(document) == sorted(
        ["schema", "tool", "op", "args", "at", "slice", "base", "after", "saw", "settles", "commit"]
    )
    assert document["schema"] == "hacf.change/v1" and document["tool"] == "hyper_ledger"
    assert document["settles"] == [] and document["after"] == {}
    assert bool(document["commit"]) == (op == "remove-node")
    if op == "ensure-node":
        assert document["base"] == {"reporter": None}


BAD = {
    "unknown node": ("mark", "--clean", "--ids", "no_such_node"),
    "a cycle": ("set-edges", "--id", "component_ledger", "--add-depends-on", "component_ledger"),
    "inbound edges": ("remove-node", "component_ledger", "--reason", "x"),
    "bad id": ("mark", "--dirty", "--ids", "Bad-Id"),
}


@pytest.mark.parametrize("case", sorted(BAD))
def test_a_bad_write_fails_as_in_direct_mode_and_leaves_no_file(
    tmp_git_repo: GitRepo, case: str
) -> None:
    """A bad write fails as in direct mode and leaves no file."""
    repo = tmp_git_repo
    seed(repo)
    direct = run(repo, *BAD[case])
    ok(repo, "change-files", "on")
    routed = run(repo, *BAD[case])
    assert direct.returncode != 0
    assert (routed.returncode, routed.stderr, routed.stdout) == (
        direct.returncode,
        direct.stderr,
        direct.stdout,
    )
    assert files(repo) == []


def test_a_write_sees_the_branchs_earlier_writes(tmp_git_repo: GitRepo) -> None:
    """A write sees the branch's earlier writes."""
    repo = tmp_git_repo
    turn_on(repo)
    ok(repo, "ensure-node", "--id", "reporter", "--dimension", "Module")
    ok(repo, "set-edges", "--id", "reporter", "--add-depends-on", "component_ledger")
    ok(repo, "mark", "--needs-review", "--ids", "reporter")
    patch = repo.write("patch.json", json.dumps({"reporter": {}}))
    ok(repo, "apply-review", "--patch", str(patch), "--slice", "S1")
    last = json.loads((repo.path / CHANGES / files(repo)[-1]).read_text(encoding="utf-8"))
    assert [i.split("/")[1] for i in last["saw"]] == ["000001-ensure-node", "000003-mark"]


def test_a_review_on_a_conflicted_node_is_refused_and_names_it(tmp_git_repo: GitRepo) -> None:
    """A review on a conflicted node is refused and names it."""
    repo = tmp_git_repo
    path = turn_on(repo)
    add_conflict(repo, path)
    proc = run(repo, "mark", "--clean", "--ids", "ledger_validate")
    assert proc.returncode == 5 and "x-1/000001-mark: ledger_validate" in proc.stderr
    assert files(repo) == []


NEL = "\x85"  # a text that cannot be saved and read back


@pytest.mark.parametrize("case", ["description", "reason", "updater slice"])
def test_a_text_that_does_not_load_back_leaves_no_file(tmp_git_repo: GitRepo, case: str) -> None:
    """A write whose result cannot be saved fails as in direct mode."""
    repo = tmp_git_repo
    path = seed(repo)
    repo.write("src/ledger/validate.py", "# changed\n")
    text = repo.write("description.txt", f"a{NEL}b")
    script = SCRIPT
    args = ("ensure-node", "--id", "ledger_validate", "--description-file", str(text))
    if case == "reason":
        args = ("remove-node", "ledger_validate", "--reason", f"a{NEL}b")
    if case == "updater slice":
        script = UPDATER
        args = ("--from-diff", "HEAD", "--apply", "--slice", f"a{NEL}b")
    direct = run(repo, *args, script=script)
    assert direct.returncode == 5, direct.stdout + direct.stderr
    repo.git("checkout", "-q", "--", LEDGER)
    ok(repo, "change-files", "on")
    before = path.read_bytes()
    routed = run(repo, *args, script=script)
    assert routed.returncode == direct.returncode, routed.stdout + routed.stderr
    assert files(repo) == [] and path.read_bytes() == before


WAITING = """\
import fcntl, runpy, sys
from pathlib import Path
mark, script = sys.argv[1], sys.argv[2]
real = fcntl.flock

def flock(fd, operation):
    try:
        return real(fd, operation)
    except BlockingIOError:
        Path(mark).touch()  # this process now waits for the lock
        raise

fcntl.flock = flock
sys.argv = sys.argv[2:]
sys.path.insert(0, str(Path(script).parent))
runpy.run_path(script, run_name="__main__")
"""


@pytest.mark.parametrize("turned", ["on", "off"])
@pytest.mark.parametrize("writer", ["mark", "updater"])
def test_the_mode_is_read_again_under_the_lock(
    tmp_git_repo: GitRepo, tmp_path: Path, writer: str, turned: str
) -> None:
    """A write that waits for the lock ends on the side of the mode it finds there."""
    repo = tmp_git_repo
    path = seed(repo)
    if turned == "off":
        ok(repo, "change-files", "on")
        repo.commit("change files on")
    argv = [SCRIPT, "mark", "--dirty", "--ids", "ledger_validate"]
    if writer == "updater":
        argv = [UPDATER, LEDGER, "ledger_validate"]
    waiting = tmp_path / "waiting"
    with hyper_ledger.ledger_lock(path):
        proc = subprocess.Popen(
            [sys.executable, "-c", WAITING, str(waiting), *argv],
            cwd=repo.path,
            env={**repo.env, **PERSON},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 20
        while not waiting.exists():
            assert proc.poll() is None and time.monotonic() < deadline, "never waited"
            time.sleep(0.02)
        note = repo.path / ".git" / "hacf" / hc.NOTE_NAME
        if turned == "on":
            set_changes(path, {"enabled": True, "applied": {}, "open": {}, "base": "main"})
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("on\n", encoding="utf-8")
        else:
            set_changes(path, {"enabled": False, "applied": {}, "open": {}})
            note.unlink()
        changed = path.read_bytes()
    output = proc.communicate(timeout=60)[0]
    assert proc.returncode == 0, output
    if turned == "on":
        assert path.read_bytes() == changed and files(repo), output
    else:
        assert files(repo) == [] and path.read_bytes() != changed, output


def test_a_failing_git_log_stops_the_write(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """A landing order that cannot be read is never taken to be empty."""
    repo = tmp_git_repo
    turn_on(repo)
    stray(repo, "x-1/000001-mark.json")
    stray(repo, "y-1/000001-mark.json")
    wrapper = tmp_path / "bin" / "git"
    wrapper.parent.mkdir()
    wrapper.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  [ "$arg" = log ] && { echo "fatal: planted log failure" >&2; exit 128; }\n'
        "done\n"
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o700)
    before = files(repo)
    proc = run(
        repo,
        "mark", "--dirty", "--ids", "ledger_validate",
        PATH=f"{wrapper.parent}{os.pathsep}{os.environ['PATH']}",
    )  # fmt: skip
    assert proc.returncode == 5 and "planted log failure" in proc.stderr, proc.stdout + proc.stderr
    assert files(repo) == before


def test_two_processes_get_two_numbers(tmp_git_repo: GitRepo) -> None:
    """Two processes get two numbers."""
    repo = tmp_git_repo
    turn_on(repo)
    argv = [sys.executable, SCRIPT, "mark", "--dirty", "--ids", "ledger_validate"]
    running = [subprocess.Popen(argv, cwd=repo.path, env={**repo.env, **PERSON}) for _ in range(4)]
    assert [proc.wait(timeout=120) for proc in running] == [0, 0, 0, 0]
    assert [name.split("/")[1] for name in files(repo)] == [
        f"00000{n}-mark.json" for n in range(1, 5)
    ]


def test_an_ignored_folder_is_refused(tmp_git_repo: GitRepo) -> None:
    """An ignored folder is refused."""
    repo = tmp_git_repo
    turn_on(repo)
    repo.write(".git/info/exclude", ".agents/ledger/\n")
    repo.git("config", "--unset", "core.excludesFile")
    proc = mark(repo)
    assert proc.returncode == 5 and "ignores" in proc.stderr and files(repo) == []


def test_the_outbox_comes_before_the_mode(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """The outbox comes before the mode."""
    repo = tmp_git_repo
    turn_on(repo)
    proc = ok(repo, "mark", "--dirty", "--ids", "ledger_validate", HACF_OUTBOX=str(tmp_path / "o"))
    assert "outbox entry" in proc.stdout and files(repo) == []


@pytest.mark.parametrize("form", ["positional", "diff"])
def test_the_updater_records_marks(tmp_git_repo: GitRepo, form: str) -> None:
    """The updater records marks."""
    repo = tmp_git_repo
    path = turn_on(repo)
    before = path.read_bytes()
    if form == "positional":
        args = (LEDGER, "ledger_validate")
    else:
        repo.write("src/ledger/validate.py", "# changed\n")
        args = ("--from-diff", "HEAD", "--apply", "--slice", "OPR.1.1")
    proc = run(repo, *args, script=UPDATER)
    assert proc.returncode == 0, proc.stderr
    assert path.read_bytes() == before
    everything = [
        json.loads((repo.path / CHANGES / name).read_text(encoding="utf-8")) for name in files(repo)
    ]
    documents = [d for d in everything if d["tool"] == "hyper_ledger"]
    # and the updater's lore stale mark, recorded without a lore graph (v0617 slice 04)
    assert [d["op"] for d in everything if d["tool"] == "hyper_lore"] == ["stale"]
    # positional: the named node, then the rest of its radius; diff: both nodes own the file
    statuses = ["dirty", "needs_review"] if form == "positional" else ["dirty"]
    assert [d["args"]["status"] for d in documents] == statuses
    slice_id = None if form == "positional" else "OPR.1.1"
    assert [d["slice"] for d in documents] == [slice_id] * len(statuses)
    assert proc.stderr.count("mark: recorded as change file") == len(statuses)


@pytest.mark.parametrize(
    "command", [("migrate-v2",), ("repair-text",), ("apply-outbox", "."), ("init",)]
)
def test_commands_that_rewrite_the_ledger_are_refused(
    tmp_git_repo: GitRepo, command: tuple
) -> None:
    """Commands that rewrite the ledger are refused."""
    repo = tmp_git_repo
    path = turn_on(repo)
    before = path.read_bytes()
    proc = run(repo, *command)
    assert proc.returncode == 5 and "change files are on" in proc.stderr
    assert len(proc.stderr.strip().splitlines()) == 1 and path.read_bytes() == before
    if command[0] in ("migrate-v2", "repair-text"):
        ok(repo, *command, "--dry-run")


# -- T5: the producer -------------------------------------------------------------------------


def test_each_branch_has_its_own_folder(tmp_git_repo: GitRepo) -> None:
    """Each branch has its own folder."""
    repo = tmp_git_repo
    turn_on(repo, branch="")

    def write_on(*checkout: str) -> str:
        repo.git("checkout", "-q", *checkout)
        ok(repo, "mark", "--dirty", "--ids", "ledger_validate")
        (name,) = files(repo)
        (repo.path / CHANGES / name).unlink()
        return name.split("/")[0]

    folders = [write_on("-b", branch) for branch in ("feature/a-b", "feature/a_b", "feature/a.b")]
    assert len(set(folders)) == 3
    assert all(folder.startswith("feature-a-b-") for folder in folders)
    repo.git("branch", "-m", "feature/a.b", "renamed")
    assert write_on("renamed") == folders[2]
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-D", "feature/a-b")
    assert write_on("-b", "feature/a-b") != folders[0]


def test_a_detached_head_is_refused(tmp_git_repo: GitRepo) -> None:
    """A detached head is refused."""
    repo = tmp_git_repo
    turn_on(repo)
    repo.git("checkout", "-q", "--detach")
    proc = mark(repo)
    assert proc.returncode == 5 and "detached" in proc.stderr and files(repo) == []


# -- T9: the engine, the slice scope, the diff map --------------------------------------------


def engine_step(repo: GitRepo) -> dict:
    """Run the engine preflight's ledger step on the repository."""

    class Repo:
        top = repo.path

    class Report:
        pass

    config = {"topology": {"ledger": LEDGER}}
    (result,) = hyper_engine._check_ledger(Repo, config, {}, None, Report())
    return result


def test_the_engine_preflight_fails_its_ledger_step(tmp_git_repo: GitRepo) -> None:
    """The engine preflight fails its ledger step."""
    path = turn_on(tmp_git_repo)
    result = engine_step(tmp_git_repo)
    assert "engine runs are not supported there yet" in json.dumps(result)
    set_changes(path, None)
    stray(tmp_git_repo)
    assert "engine runs are not supported there yet" in json.dumps(engine_step(tmp_git_repo))


@pytest.mark.parametrize("on", [True, False])
def test_slice_create_adds_the_glob_to_a_scope_only(tmp_git_repo: GitRepo, on: bool) -> None:
    """Slice create adds the glob to a scope only."""
    repo = tmp_git_repo
    if on:
        turn_on(repo)
    else:
        seed(repo)
    scope = str(SCRIPTS_DIR / "hyper_scope.py")
    for args in (
        ("project", "init"),
        ("mission", "create", "--name", "release-1", "--intent", "x."),
    ):
        proc = run(repo, *args, script=scope)
        assert proc.returncode == 0, proc.stderr
    base = ("slice", "create", "--mission", "release-1", "--intent", "One.")
    scoped = []
    for extra in (("--name", "01-a", "--touches", "src/**"), ("--name", "02-b")):
        proc = run(repo, *base, *extra, script=scope)
        assert proc.returncode == 0, proc.stderr
        spec = repo.path / "missions/release-1/slices" / extra[1] / "SPEC.md"
        scoped.append(hyper_openrig.read_frontmatter(spec)["hacf_touches"])
    assert scoped == [["src/**", hc.CHANGES_GLOB] if on else ["src/**"], None]


def test_change_files_are_never_unmapped(tmp_git_repo: GitRepo) -> None:
    """Change files are never unmapped."""
    repo = tmp_git_repo
    turn_on(repo)
    ok(repo, "mark", "--dirty", "--ids", "ledger_validate")
    repo.write("src/nobody.py", "#\n")
    for script, args in ((SCRIPT, ("impact",)), (UPDATER, ())):
        proc = run(repo, *args, "--from-diff", "HEAD", script=script)
        assert proc.returncode == 0, proc.stderr
        assert 'unmapped: ["src/nobody.py"]' in proc.stdout
        assert CHANGES not in proc.stdout
    assert os.path.isdir(repo.path / CHANGES)


# -- audit iteration 2: names that git or Python cannot print as they are ----------------------


def odd_write(repo: GitRepo, rel: str, text: str = "{}\n") -> Path:
    """Write a file whose name may not be UTF-8; skip where the file system refuses it."""
    try:
        return repo.write(rel, text)
    except OSError as exc:
        pytest.skip(f"this file system refuses the name {rel!a}: {exc}")


def producer(repo: GitRepo, branch: str, name: str) -> None:
    """Give a branch a fixed producer name."""
    repo.git("config", f"branch.{branch}.hacf-producer", name)


def git_without_log(tmp_path: Path) -> str:
    """Return a PATH whose git fails every `log`."""
    wrapper = tmp_path / "bin" / "git"
    wrapper.parent.mkdir()
    wrapper.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        '  [ "$arg" = log ] && { echo "fatal: planted log failure" >&2; exit 128; }\n'
        "done\n"
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o700)
    return f"{wrapper.parent}{os.pathsep}{os.environ['PATH']}"


def test_check_names_an_odd_folder_and_a_name_with_a_line_break(tmp_git_repo: GitRepo) -> None:
    """Both names must match in full, and every path is printed escaped."""
    repo = tmp_git_repo
    turn_on(repo)
    for name in ('x"y/000001-mark.json', "x-1\n/000001-mark.json", "x-1/000001-mark.json\n"):
        odd_write(repo, f"{CHANGES}/{name}")
    repo.commit("odd names")
    proc = run(repo, "change-files", "check")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert sorted(proc.stdout.split("\n")[:-1]) == sorted(
        [
            f"{CHANGES}/x\\u0022y/000001-mark.json: folder is not a producer name",
            f"{CHANGES}/x-1\\u000a/000001-mark.json: folder is not a producer name",
            f"{CHANGES}/x-1/000001-mark.json\\u000a: not a change-file name",
        ]
    )


def test_one_unapplied_producer_and_a_failing_git_log_leave_no_file(
    tmp_git_repo: GitRepo, tmp_path: Path
) -> None:
    """The order for the second mark's view is read before the first file; one mark needs none."""
    repo = tmp_git_repo
    turn_on(repo)
    producer(repo, "work", "w-1")
    stray(repo, "x-1/000001-mark.json")
    path = git_without_log(tmp_path)
    proc = run(repo, LEDGER, "ledger_validate", script=UPDATER, PATH=path)
    assert proc.returncode == 5 and "planted log failure" in proc.stderr, proc.stdout + proc.stderr
    assert files(repo) == ["x-1/000001-mark.json"]
    proc = run(repo, "mark", "--dirty", "--ids", "ledger_validate", PATH=path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert files(repo) == ["w-1/000001-mark.json", "x-1/000001-mark.json"]


def test_a_second_file_that_cannot_be_made_takes_the_first_away(
    tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A command leaves all of its files or none."""
    repo = tmp_git_repo
    path = turn_on(repo)
    real, calls = os.link, []

    def link(source: object, target: object) -> None:
        calls.append(target)
        if len(calls) == 2:
            raise OSError("planted link failure")
        real(source, target)

    monkeypatch.setattr(hc.os, "link", link)
    entries = [
        ("mark", hyper_ledger.normalize_args("mark", {"status": status, "ids": [node]}), None)
        for status, node in (("dirty", "ledger_validate"), ("needs_review", "component_ledger"))
    ]
    with pytest.raises(OSError, match="planted link failure"):
        hc.record(hyper_ledger, path, lambda _seen: entries)
    assert len(calls) == 2 and files(repo) == []


def test_the_next_number_counts_only_change_file_names(tmp_git_repo: GitRepo) -> None:
    """A hand-made name with digits does not give the next write eight of them."""
    repo = tmp_git_repo
    path = turn_on(repo)
    producer(repo, "work", "w-1")
    stray(repo, "w-1/20261214-notes.json")
    ok(repo, "mark", "--dirty", "--ids", "ledger_validate")
    assert files(repo) == ["w-1/000001-mark.json", "w-1/20261214-notes.json"]
    seen = hc.view(hyper_ledger, repo.path, read(path))
    assert seen["changes"]["open"]["w-1/000001-mark"]["kind"] == "flag"


@pytest.mark.parametrize(
    ("highest", "args", "script"),
    [
        ("999999", ("mark", "--dirty", "--ids", "ledger_validate"), SCRIPT),
        ("999998", (LEDGER, "ledger_validate"), UPDATER),
    ],
)
def test_a_write_past_the_last_number_takes_a_new_producer(
    tmp_git_repo: GitRepo, highest: str, args: tuple, script: str
) -> None:
    """Past 999999 all of a command's files go into one new folder, from 000001."""
    repo = tmp_git_repo
    turn_on(repo)
    producer(repo, "work", "w-1")
    held = stray(repo, f"w-1/{highest}-mark.json").read_bytes()
    proc = run(repo, *args, script=script)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    new = [name for name in files(repo) if not name.startswith("w-1/")]
    assert [name for name in files(repo) if name.startswith("w-1/")] == [f"w-1/{highest}-mark.json"]
    assert (repo.path / CHANGES / "w-1" / f"{highest}-mark.json").read_bytes() == held
    (folder,) = {name.split("/")[0] for name in new}
    numbers = [name.split("/")[1][:6] for name in new]
    assert numbers == [f"{n:06d}" for n in range(1, len(new) + 1)]
    assert len(new) == (3 if script == UPDATER else 1)  # the updater: and its lore mark
    for name in new:
        document = json.loads((repo.path / CHANGES / name).read_text(encoding="utf-8"))
        assert document["after"]["w-1"] == int(highest)
    key = "branch.work.hacf-producer"
    assert repo.git("config", "--get", key).strip() == folder
    assert repo.git("config", "--get-all", key).split() == ["w-1", folder]


@pytest.mark.parametrize("script", [SCRIPT, UPDATER], ids=["impact", "updater"])
@pytest.mark.parametrize("on", [True, False], ids=["changes", "direct"])
def test_a_source_name_that_is_not_utf8_is_a_usage_error(
    tmp_git_repo: GitRepo, on: bool, script: str
) -> None:
    """Both diff forms name it escaped, and nothing is written."""
    repo = tmp_git_repo
    path = turn_on(repo) if on else seed(repo)
    odd_write(repo, "src/bad\udcff.py", "#\n")
    repo.write("src/ledger/validate.py", "# changed\n")
    before = path.read_bytes()
    args = ("impact",) if script == SCRIPT else ("--apply", "--slice", "OPR.1.1")
    proc = run(repo, *args, "--from-diff", "HEAD", script=script)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "src/bad\\udcff.py" in proc.stderr and "Traceback" not in proc.stderr
    assert path.read_bytes() == before and files(repo) == []


ODD = {
    "file name": "x-1/000001-mark\udcff.json",
    "folder name": "x-1\udcff/000001-mark.json",
    "quoted folder": 'first"x/000001-ensure-node.json',
}
ODD_LINES = {
    "file name": "x-1/000001-mark\\udcff.json: not a change-file name",
    "folder name": "x-1\\udcff/000001-mark.json: folder is not a producer name",
    "quoted folder": "first\\u0022x/000001-ensure-node.json: folder is not a producer name",
}


@pytest.mark.parametrize("case", sorted(ODD))
def test_an_odd_name_from_the_base_stops_nothing(
    tmp_git_repo: GitRepo, tmp_path: Path, case: str
) -> None:
    """Real commits and --no-ff merges; the odd file is read, listed, ordered, then deleted."""
    repo = tmp_git_repo
    path = turn_on(repo, "")
    start = repo.git("rev-parse", "HEAD").strip()

    def write(text: str) -> None:
        if case == "quoted folder":
            note = tmp_path / "description"
            note.write_text(text, encoding="utf-8")
            ok(repo, "ensure-node", "--id", "ledger_validate", "--description-file", str(note))
        else:
            ok(repo, "mark", "--dirty", "--ids", "ledger_validate")

    for branch, name in (("one", "x-1"), ("two", "s-1")):
        repo.git("checkout", "-q", "-b", branch, "main")
        producer(repo, branch, name)
        write(f"from branch {branch}")
        if branch == "one":
            made = repo.path / CHANGES / files(repo)[0]
            odd_write(repo, f"{CHANGES}/{ODD[case]}", made.read_text(encoding="utf-8"))
            made.unlink()
        repo.commit(branch)
        repo.git("checkout", "-q", "main")
    for branch in ("one", "two"):  # both written before either landed
        repo.git("merge", "-q", "--no-ff", "-m", f"land {branch}", branch)
    repo.git("checkout", "-q", "-b", "work")
    producer(repo, "work", "w-1")

    def commands() -> None:
        for args, script in (
            (("mark", "--dirty", "--ids", "ledger_validate"), SCRIPT),
            ((LEDGER, "ledger_validate"), UPDATER),
            (("impact", "--from-diff", start), SCRIPT),
        ):
            proc = run(repo, *args, script=script)
            assert proc.returncode == 0, proc.stdout + proc.stderr

    proc = run(repo, "change-files", "check")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [f"{CHANGES}/{ODD_LINES[case]}"]
    commands()
    seen = hc.view(hyper_ledger, repo.path, read(path))["changes"]
    if case == "file name":
        reason = seen["open"]["x-1/000001-mark\\udcff"]["reason"]
        assert reason == "unreadable: not a change-file name"
    elif case == "folder name":
        assert "x-1\\udcff/000001-mark" in seen["applied"]
    else:
        nodes = {n["id"]: n for n in hc.view(hyper_ledger, repo.path, read(path))["nodes"]}
        assert nodes["ledger_validate"]["description"] == "from branch one"
        assert seen["open"]["s-1/000001-ensure-node"]["kind"] == "conflict"
    repo.commit("writes on work")
    (repo.path / CHANGES / ODD[case]).unlink()
    repo.commit("delete the odd file")
    proc = run(repo, "change-files", "check")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    left = hc.view(hyper_ledger, repo.path, read(path))["changes"]["open"]
    assert [i for i, item in left.items() if item["kind"] == "conflict"] == []
    commands()


def test_check_lists_a_name_that_is_not_utf8(tmp_git_repo: GitRepo) -> None:
    """A committed file with such a name is one escaped line, not a traceback."""
    repo = tmp_git_repo
    turn_on(repo)
    odd_write(repo, f"{CHANGES}/{ODD['file name']}")
    repo.commit("odd name")
    proc = repo.run(
        [sys.executable, SCRIPT, "change-files", "check"],
        PYTHONIOENCODING="utf-8:strict",
        **PERSON,
    )
    assert proc.returncode == 1 and "Traceback" not in proc.stderr, proc.stderr
    assert proc.stdout.splitlines() == [f"{CHANGES}/{ODD_LINES['file name']}"]


def git_failing_diff(tmp_path: Path, message: str) -> str:
    """Return a PATH whose git fails every `diff` with these bytes (printf escapes)."""
    wrapper = tmp_path / "diff-bin" / "git"
    wrapper.parent.mkdir()
    wrapper.write_text(
        "#!/bin/sh\n"
        'for arg in "$@"; do\n'
        f"  [ \"$arg\" = diff ] && {{ printf '{message}\\n' >&2; exit 128; }}\n"
        "done\n"
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o700)
    return f"{wrapper.parent}{os.pathsep}{os.environ['PATH']}"


@pytest.mark.parametrize(
    ("message", "shown"),
    [
        # a translated message reads as it always did: letters, a no-break space, a tab
        (
            r"fatal: \303\274ber\302\240: \303\251t\303\251\n\tdatei",
            "fatal: über : été\n\tdatei",
        ),
        # a byte that is not UTF-8 and an escape character are shown safely
        (r"fatal: \303\274 \303\251 \377 \033[31m", "fatal: ü é � \\u001b[31m"),
    ],
    ids=["translated", "unprintable"],
)
def test_git_error_text_keeps_every_printable_letter(
    tmp_git_repo: GitRepo, tmp_path: Path, message: str, shown: str
) -> None:
    """Direct mode's --from-diff error (P374)."""
    repo = tmp_git_repo
    seed(repo)
    proc = run(
        repo,
        "impact",
        "--from-diff",
        "HEAD",
        PATH=git_failing_diff(tmp_path, message),
        PYTHONIOENCODING="utf-8",
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert proc.stderr.endswith(f"git diff HEAD failed: {shown}\n"), ascii(proc.stderr)
