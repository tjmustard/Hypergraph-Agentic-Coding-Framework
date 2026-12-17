"""Tests for .agents/scripts/pre-commit: the forbidden-path rules, the origin gate and the lint."""

from __future__ import annotations

import hashlib
import os
import pwd
import shutil

import pytest
import yaml
from conftest import REPO_ROOT, GitRepo

HOOK = REPO_ROOT / ".agents" / "scripts" / "pre-commit"
SCANS = REPO_ROOT / ".agents" / "scripts" / "hyper_scans.py"
REAL_RUFF = REPO_ROOT / ".venv" / "bin" / "ruff"
LINT_ERROR = "import os\n"  # F401: unused import
CLEAN = "VALUE = 1\n"
SKIP_WARNING = (
    "⚠️  ruff not found (.venv/bin/ruff or PATH) — skipping lint check. "
    "HACF never downloads ruff at commit time."
)


def run_hook(repo, **env):
    """Run the repository's pre-commit hook the way git does: from the work tree root."""
    return repo.run(["bash", str(HOOK)], **env)


def require_real_ruff():
    """Skip the calling test when this repository has no .venv/bin/ruff to wrap."""
    if not (REAL_RUFF.is_file() and os.access(REAL_RUFF, os.X_OK)):
        pytest.skip(f"{REAL_RUFF} does not exist; run `uv sync` in the HACF dev repo first")


def write_script(path, body):
    """Write an executable bash script at path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    path.chmod(0o755)


def add_venv_ruff(repo):
    """Create .venv/bin/ruff in repo as a two-line wrapper around this project's ruff."""
    require_real_ruff()
    write_script(repo.path / ".venv" / "bin" / "ruff", f'exec "{REAL_RUFF}" "$@"\n')


@pytest.fixture
def lint_repo(tmp_git_repo):
    """Return tmp_git_repo with this project's pyproject.toml committed and a .venv/bin/ruff.

    The pyproject.toml carries the ruff configuration; no uv.lock is copied, because the
    hook never runs uv. The .venv/bin/ruff wrapper execs this repository's own ruff.
    """
    shutil.copyfile(REPO_ROOT / "pyproject.toml", tmp_git_repo.path / "pyproject.toml")
    tmp_git_repo.commit("add the project files", "pyproject.toml")
    add_venv_ruff(tmp_git_repo)
    return tmp_git_repo


@pytest.fixture
def shims(tmp_path):
    """Return (shim dir, log file): `uv` and `uvx` shims that log their argv and exit 0."""
    shim_dir = tmp_path / "shims"
    log = tmp_path / "shim.log"
    log.write_text("", encoding="utf-8")
    for name in ("uv", "uvx"):
        write_script(shim_dir / name, f'echo "{name} $*" >> "{log}"\nexit 0\n')
    return shim_dir, log


def shim_path(shim_dir):
    """Return a PATH whose first entry is shim_dir, followed by the inherited PATH."""
    return os.pathsep.join([str(shim_dir), os.environ.get("PATH", "")])


def tree_hashes(root):
    """Return the sorted (relative path, sha256) of every file under root."""
    return sorted(
        (str(path.relative_to(root)), hashlib.sha256(path.read_bytes()).hexdigest())
        for path in root.rglob("*")
        if path.is_file()
    )


def test_pre_commit_staged_only(lint_repo):
    """An unstaged file with a lint error is ignored; once it is staged, the hook fails."""
    lint_repo.write("legacy.py", LINT_ERROR)
    lint_repo.commit("committed lint debt is not re-linted", "legacy.py")
    lint_repo.write("bad.py", LINT_ERROR)
    lint_repo.write("dir with space/good.py", CLEAN)
    lint_repo.git("add", "dir with space/good.py")

    proc = run_hook(lint_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "1 staged file(s)" in proc.stdout

    lint_repo.git("add", "bad.py")
    proc = run_hook(lint_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed" in proc.stdout
    assert "bad.py" in proc.stdout
    assert "legacy.py" not in proc.stdout


def test_pre_commit_format_check_staged(lint_repo):
    """A staged file that ruff format would change fails the format check."""
    lint_repo.write("ugly.py", "VALUE = {'a':1}\n")
    lint_repo.git("add", "ugly.py")
    proc = run_hook(lint_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Format check failed" in proc.stdout


def test_pre_commit_no_python_staged(tmp_git_repo):
    """With no staged *.py file the hook passes without running ruff."""
    tmp_git_repo.write("bad.py", LINT_ERROR)
    tmp_git_repo.write("notes.md", "# Notes\n")
    tmp_git_repo.git("add", "notes.md")
    proc = run_hook(tmp_git_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ruff" not in proc.stdout


def test_pre_commit_blocks_spec_process(tmp_git_repo):
    """A staged spec/process/ file is blocked."""
    tmp_git_repo.write("spec/process/x.md", "# Process notes\n")
    tmp_git_repo.git("add", "spec/process/x.md")
    proc = run_hook(tmp_git_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" in proc.stdout
    assert "spec/process/x.md" in proc.stdout


def test_pre_commit_allows_spec_handoffs(tmp_git_repo):
    """A staged spec/handoffs/ file is allowed (D9)."""
    tmp_git_repo.write("spec/handoffs/x.md", "# Handoff\n")
    tmp_git_repo.git("add", "spec/handoffs/x.md")
    proc = run_hook(tmp_git_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" not in proc.stdout


def test_pre_commit_uses_venv_ruff(lint_repo, shims):
    """Test A: .venv/bin/ruff lints staged files; uv and uvx are never called."""
    shim_dir, log = shims
    lint_repo.write("bad.py", LINT_ERROR)
    lint_repo.git("add", "bad.py")
    proc = run_hook(lint_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed" in proc.stdout
    assert ".venv/bin/ruff" in proc.stdout

    lint_repo.git("rm", "-q", "--cached", "bad.py")
    lint_repo.write("good.py", CLEAN)
    lint_repo.git("add", "good.py")
    proc = run_hook(lint_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Lint passed" in proc.stdout
    assert log.read_text(encoding="utf-8") == ""


def test_pre_commit_uses_path_ruff(tmp_git_repo, shims):
    """Test B: without .venv, a ruff on PATH is used; .venv is not created."""
    require_real_ruff()
    shim_dir, log = shims
    write_script(shim_dir / "ruff", f'exec "{REAL_RUFF}" "$@"\n')
    shutil.copyfile(REPO_ROOT / "pyproject.toml", tmp_git_repo.path / "pyproject.toml")
    tmp_git_repo.commit("add the project files", "pyproject.toml")
    tmp_git_repo.write("bad.py", LINT_ERROR)
    tmp_git_repo.git("add", "bad.py")
    proc = run_hook(tmp_git_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed. Run: ruff check" in proc.stdout
    assert "using ruff" in proc.stdout
    assert not (tmp_git_repo.path / ".venv").exists()
    assert log.read_text(encoding="utf-8") == ""


def test_pre_commit_skips_without_ruff(tmp_git_repo, shims):
    """Test C: with uv but no uv.lock, .venv or ruff, the hook warns once and passes."""
    shim_dir, log = shims
    tool_dirs = {os.path.dirname(shutil.which(tool)) for tool in ("git", "bash")}
    path_dirs = [str(shim_dir), *sorted(tool_dirs)]
    for directory in path_dirs:
        assert not os.path.exists(os.path.join(directory, "ruff")), directory
    tmp_git_repo.write("bad.py", LINT_ERROR)
    tmp_git_repo.git("add", "bad.py")
    proc = run_hook(tmp_git_repo, PATH=os.pathsep.join(path_dirs))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [SKIP_WARNING]
    assert not (tmp_git_repo.path / ".venv").exists()
    assert not (tmp_git_repo.path / "uv.lock").exists()
    assert log.read_text(encoding="utf-8") == ""


def test_pre_commit_leaves_venv_and_lock_untouched(lint_repo, shims):
    """Test D: a passing run changes neither uv.lock nor any file under .venv."""
    shim_dir, log = shims
    lock = lint_repo.write("uv.lock", "# any content\n")
    venv = lint_repo.path / ".venv"
    lock_before = hashlib.sha256(lock.read_bytes()).hexdigest()
    venv_before = tree_hashes(venv)
    lint_repo.write("good.py", CLEAN)
    lint_repo.git("add", "good.py")
    proc = run_hook(lint_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert hashlib.sha256(lock.read_bytes()).hexdigest() == lock_before
    assert tree_hashes(venv) == venv_before
    assert log.read_text(encoding="utf-8") == ""


def test_pre_commit_reports_ruff_failure(tmp_git_repo, shims):
    """Test E: ruff exiting 2 is reported as a tool failure, not a lint failure."""
    shim_dir, _log = shims
    write_script(tmp_git_repo.path / ".venv" / "bin" / "ruff", "exit 2\n")
    tmp_git_repo.write("good.py", CLEAN)
    tmp_git_repo.git("add", "good.py")
    proc = run_hook(tmp_git_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "ruff could not run (exit 2)" in proc.stdout
    assert "Lint failed" not in proc.stdout


# ---------------------------------------------------------------------------
# OPR.0.6.1.8 (E4, US-016): the project's ruff exclusions and the hacf.lint switch
# ---------------------------------------------------------------------------

EXCLUDING_PYPROJECT = '[tool.ruff]\nextend-exclude = ["docs/prd"]\n'  # no force-exclude
LINT_SKIPPED = "⚠️  lint skipped (git config hacf.lint=false)"


@pytest.fixture
def excluding_repo(tmp_git_repo):
    """Return tmp_git_repo with a root ruff config excluding docs/prd, and a .venv/bin/ruff."""
    tmp_git_repo.write("pyproject.toml", EXCLUDING_PYPROJECT)
    tmp_git_repo.commit("add the ruff config", "pyproject.toml")
    add_venv_ruff(tmp_git_repo)
    return tmp_git_repo


def stage(repo, rel, text):
    """Write rel in repo and stage it."""
    repo.write(rel, text)
    repo.git("add", rel)


def test_pre_commit_honours_extend_exclude(excluding_repo):
    """(a) A staged F401 file under an extend-excluded dir passes; one under src/ fails."""
    stage(excluding_repo, "docs/prd/bad.py", LINT_ERROR)
    proc = run_hook(excluding_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Lint failed" not in proc.stdout

    stage(excluding_repo, "src/bad.py", LINT_ERROR)
    proc = run_hook(excluding_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed" in proc.stdout
    assert "src/bad.py" in proc.stdout
    assert "docs/prd/bad.py" not in proc.stdout


def test_pre_commit_format_check_honours_extend_exclude(excluding_repo):
    """(b) A staged format-only violation under an extend-excluded dir passes."""
    stage(excluding_repo, "docs/prd/ugly.py", "VALUE = {'a':1}\n")
    proc = run_hook(excluding_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Format check failed" not in proc.stdout


def test_pre_commit_lint_switch_off(tmp_git_repo, shims):
    """(c) hacf.lint=false skips ruff with one line; spec/process/ is still blocked."""
    shim_dir, log = shims
    ruff_shim = tmp_git_repo.path / ".venv" / "bin" / "ruff"
    write_script(ruff_shim, f'echo "ruff $*" >> "{log}"\nexit 1\n')
    tmp_git_repo.git("config", "hacf.lint", "false")
    stage(tmp_git_repo, "bad.py", LINT_ERROR)
    proc = run_hook(tmp_git_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [LINT_SKIPPED]
    assert log.read_text(encoding="utf-8") == ""

    stage(tmp_git_repo, "spec/process/x.md", "# Process notes\n")
    proc = run_hook(tmp_git_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" in proc.stdout
    assert LINT_SKIPPED not in proc.stdout
    assert log.read_text(encoding="utf-8") == ""


@pytest.mark.parametrize("value", [None, "true", "no", "0"])
def test_pre_commit_lint_switch_on(lint_repo, value):
    """(d) hacf.lint unset, true or any value other than false keeps the lint on."""
    if value is not None:
        lint_repo.git("config", "hacf.lint", value)
    stage(lint_repo, "bad.py", LINT_ERROR)
    proc = run_hook(lint_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed" in proc.stdout
    assert LINT_SKIPPED not in proc.stdout


def test_pre_commit_nested_config_with_own_exclude(excluding_repo):
    """(e) Task 1 variant D: a nested config with exclude = ["*"] is excluded (`ruff check .`)."""
    excluding_repo.write("docs/prd/ref/pyproject.toml", "[tool.ruff]\nline-length = 88\n")
    excluding_repo.write("docs/prd/ref/.ruff.toml", 'exclude = ["*"]\n')
    stage(excluding_repo, "docs/prd/ref/bad.py", LINT_ERROR)
    proc = run_hook(excluding_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Lint failed" not in proc.stdout


def test_pre_commit_known_limit_k11_nested_config_is_linted(excluding_repo):
    """(e) Task 1 variant B, known limit K11 (R19): a bare nested ruff config is still linted.

    `ruff check .` prunes docs/prd, but for an explicit path ruff takes the nested config's
    (empty) exclusions. If this starts passing, K11 is closed: update the CHANGELOG known issue.
    """
    excluding_repo.write("docs/prd/ref/pyproject.toml", "[tool.ruff]\nline-length = 88\n")
    stage(excluding_repo, "docs/prd/ref/bad.py", LINT_ERROR)
    proc = run_hook(excluding_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "docs/prd/ref/bad.py" in proc.stdout


# ---------------------------------------------------------------------------
# OPR.99.0.17.3: the NUL-safe path block and hacf.forbiddenPath
# ---------------------------------------------------------------------------


def assert_blocked(proc):
    """The hook refused the commit with its path-block message."""
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" in proc.stdout


def assert_passes(proc):
    """The hook let the commit through."""
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" not in proc.stdout


@pytest.mark.parametrize(
    "rel",
    [
        "spec/process/\u00e9.md",
        "spec/process/a b.md",
        "spec/process/a\nb.md",
        "spec/process/tab\there.md",
        'spec/process/quo"te.md',
        "spec/process/*.md",
    ],
    ids=["non-ascii", "space", "newline", "tab", "quote", "star"],
)
def test_pre_commit_blocks_any_name_under_spec_process(tmp_git_repo, rel):
    """US-005: the characters of a name never hide it from the path block."""
    stage(tmp_git_repo, rel, "# Process notes\n")
    proc = run_hook(tmp_git_repo)
    assert_blocked(proc)
    assert "git restore --staged -- " in proc.stdout


def test_pre_commit_unstage_hint_is_quoted(tmp_git_repo):
    """The hint's quoted path unstages exactly the refused file when run in a shell."""
    stage(tmp_git_repo, "spec/process/a b.md", "# Process notes\n")
    proc = run_hook(tmp_git_repo)
    assert_blocked(proc)
    hint = proc.stdout.split("running: ", 1)[1].splitlines()[0]
    unstage = tmp_git_repo.run(["bash", "-c", hint])
    assert unstage.returncode == 0, unstage.stderr
    assert tmp_git_repo.git("diff", "--cached", "--name-only") == ""


def test_pre_commit_blocks_a_modified_forbidden_file(tmp_git_repo):
    """A modification of an already tracked forbidden file is refused."""
    tmp_git_repo.write("spec/process/x.md", "one\n")
    tmp_git_repo.commit("tracked before the hook", "spec/process/x.md")
    stage(tmp_git_repo, "spec/process/x.md", "two\n")
    assert_blocked(run_hook(tmp_git_repo))


def test_pre_commit_blocks_a_type_change(tmp_git_repo):
    """A tracked forbidden file turned into a symlink is refused."""
    path = tmp_git_repo.write("spec/process/x.md", "one\n")
    tmp_git_repo.commit("tracked before the hook", "spec/process/x.md")
    path.unlink()
    path.symlink_to("../../README.md")
    tmp_git_repo.git("add", "spec/process/x.md")
    assert tmp_git_repo.git("diff", "--cached", "--name-status").startswith("T")
    assert_blocked(run_hook(tmp_git_repo))


def test_pre_commit_blocks_a_rename_into_spec_process(tmp_git_repo):
    """A rename's new path is checked."""
    tmp_git_repo.write("docs/x.md", "# Some notes\n")
    tmp_git_repo.commit("notes", "docs/x.md")
    (tmp_git_repo.path / "spec" / "process").mkdir(parents=True)
    tmp_git_repo.git("mv", "docs/x.md", "spec/process/x.md")
    assert tmp_git_repo.git("diff", "--cached", "--name-status", "-M").startswith("R")
    proc = run_hook(tmp_git_repo)
    assert_blocked(proc)
    assert "spec/process/x.md" in proc.stdout


def test_pre_commit_passes_a_rename_out_of_spec_process(tmp_git_repo):
    """A rename's old path is never checked."""
    tmp_git_repo.write("spec/process/x.md", "# Some notes\n")
    tmp_git_repo.commit("tracked before the hook", "spec/process/x.md")
    (tmp_git_repo.path / "docs").mkdir()
    tmp_git_repo.git("mv", "spec/process/x.md", "docs/x.md")
    assert tmp_git_repo.git("diff", "--cached", "--name-status", "-M").startswith("R")
    assert_passes(run_hook(tmp_git_repo))


def test_pre_commit_passes_a_deletion_in_spec_process(tmp_git_repo):
    """Removing a forbidden file is the fix, so a deletion is never refused."""
    tmp_git_repo.write("spec/process/x.md", "# Some notes\n")
    tmp_git_repo.commit("tracked before the hook", "spec/process/x.md")
    tmp_git_repo.git("rm", "-q", "spec/process/x.md")
    assert_passes(run_hook(tmp_git_repo))


def test_pre_commit_passes_an_ordinary_file(tmp_git_repo):
    """A file outside every forbidden prefix passes."""
    stage(tmp_git_repo, "docs/a b \u00e9.md", "# Notes\n")
    assert_passes(run_hook(tmp_git_repo))


def test_pre_commit_forbidden_path_config(tmp_git_repo):
    """Each hacf.forbiddenPath value refuses its prefix; spec/process/ stays built in."""
    tmp_git_repo.git("config", "--add", "hacf.forbiddenPath", "private/")
    tmp_git_repo.git("config", "--add", "hacf.forbiddenPath", "my notes/")
    stage(tmp_git_repo, "public/x", "x\n")
    assert_passes(run_hook(tmp_git_repo))
    for rel in ("private/x", "my notes/y", "spec/process/z"):
        stage(tmp_git_repo, rel, "x\n")
        proc = run_hook(tmp_git_repo)
        assert_blocked(proc)
        tmp_git_repo.git("rm", "-q", "--cached", "--", rel)
        assert_passes(run_hook(tmp_git_repo))


@pytest.mark.parametrize(
    ("prefix", "refused", "allowed"),
    [("a*", "a*/x", "ab/x"), ("b?", "b?/x", "bc/x"), ("[c]/", "[c]/x", "c/x")],
)
def test_pre_commit_prefix_is_literal(tmp_git_repo, prefix, refused, allowed):
    """A prefix's glob characters match only themselves."""
    tmp_git_repo.git("config", "--add", "hacf.forbiddenPath", prefix)
    stage(tmp_git_repo, allowed, "x\n")
    assert_passes(run_hook(tmp_git_repo))
    tmp_git_repo.git("--literal-pathspecs", "add", "--", str(tmp_git_repo.write(refused, "x\n")))
    assert_blocked(run_hook(tmp_git_repo))


def test_pre_commit_ignores_an_empty_prefix(tmp_git_repo):
    """An empty hacf.forbiddenPath value forbids nothing."""
    tmp_git_repo.git("config", "--add", "hacf.forbiddenPath", "")
    stage(tmp_git_repo, "docs/x.md", "x\n")
    assert_passes(run_hook(tmp_git_repo))


def git_shim(tmp_path, body):
    """Return a PATH whose `git` runs body first, then the real git."""
    shim_dir = tmp_path / "git-shim"
    write_script(shim_dir / "git", f'{body}\nexec "{shutil.which("git")}" "$@"\n')
    return shim_path(shim_dir)


@pytest.mark.parametrize(
    ("records", "blocked"),
    [
        (r"C100\0src/a\0spec/process/a\0", True),
        (r"C100\0spec/process/a\0src/a\0", False),
        (r"R087\0src/a\0src/b\0A\0spec/process/a\0", True),
        (r"D\0spec/process/a\0A\0src/a\0", False),
    ],
    ids=["copy-into", "copy-out", "record-after-a-rename", "record-after-a-deletion"],
)
def test_pre_commit_reads_name_status_records(tmp_git_repo, tmp_path, records, blocked):
    """R and C records hold two paths, checked on the new one; every other record holds one."""
    body = f'if [[ " $* " == *" --name-status "* ]]; then printf \'{records}\'; exit 0; fi'
    proc = run_hook(tmp_git_repo, PATH=git_shim(tmp_path, body))
    (assert_blocked if blocked else assert_passes)(proc)


@pytest.mark.parametrize("failing", ["--name-status", "hacf.forbiddenPath"])
def test_pre_commit_fails_closed_when_git_fails(tmp_git_repo, tmp_path, failing):
    """A git that cannot list the staged paths or the prefixes blocks the commit."""
    stage(tmp_git_repo, "docs/x.md", "x\n")
    body = f'if [[ " $* " == *" {failing} "* ]]; then exit 128; fi'
    proc = run_hook(tmp_git_repo, PATH=git_shim(tmp_path, body))
    assert proc.returncode != 0, proc.stdout + proc.stderr


# ---------------------------------------------------------------------------
# OPR.99.0.17.3: the lore origin gate on a staged graph
# ---------------------------------------------------------------------------

GRAPH = "lore_hypergraph.yml"
SCRIPTS = REPO_ROOT / ".agents" / "scripts"


def add_lore_scripts(repo):
    """Copy the lore engine and its sibling modules into the scratch repository, untracked."""
    target = repo.path / ".agents" / "scripts"
    target.mkdir(parents=True, exist_ok=True)
    for source in SCRIPTS.glob("*.py"):
        shutil.copyfile(source, target / source.name)


def lore_node(repo, node_id, origin):
    """Write a synthetic body file and return a PROPOSED decision node pointing at it."""
    rel = f"lore/ADRs/{node_id}-synthetic.md"
    body = f"Synthetic body of {node_id}.\n"
    repo.write(rel, body)
    at = "2026-01-01T00:00:00+00:00"
    return {
        "id": node_id,
        "type": "decision",
        "title": f"Synthetic {node_id}",
        "status": "PROPOSED",
        "origin": origin,
        "context": None,
        "pointer": {"path": rel},
        "content_sha256": hashlib.sha256(body.encode()).hexdigest(),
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
            "created_at": at,
            "source": None,
            "session_id": None,
            "run_id": None,
        },
        "approval": None,
        "history": [
            {
                "at": at,
                "from": None,
                "to": "PROPOSED",
                "by": "test",
                "warrant": None,
                "ref": "synthetic",
            }
        ],
    }


def graph_text(*nodes):
    """Return the YAML text of a synthetic graph."""
    counters = {"ADR": 99, "STORY": 0, "CANON": 0}
    data = {"schema": "hacf.lore/v1", "id_counters": counters, "nodes": list(nodes)}
    return yaml.safe_dump(data, sort_keys=False)


@pytest.fixture
def lore_repo(tmp_git_repo):
    """Return a repository with the lore engine and one committed user decision."""
    add_lore_scripts(tmp_git_repo)
    node = lore_node(tmp_git_repo, "ADR-0001", "user-decision")
    tmp_git_repo.write(GRAPH, graph_text(node))
    tmp_git_repo.commit("a committed user decision", GRAPH, "lore")
    return tmp_git_repo, node


def test_pre_commit_origin_gate_refuses_a_new_user_decision(lore_repo, tmp_path):
    """A staged graph adding a user decision is refused, and the temp copy is removed."""
    repo, old = lore_repo
    stage(repo, GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "user-decision")))
    tmpdir = tmp_path / "hook-tmp"
    tmpdir.mkdir()
    proc = run_hook(repo, TMPDIR=str(tmpdir))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "COMMIT BLOCKED" in proc.stdout
    assert "[origin_gate]" in proc.stdout and "ADR-0002" in proc.stdout
    assert list(tmpdir.iterdir()) == []
    assert not list((repo.path / ".agents").rglob("__pycache__"))


def test_pre_commit_origin_gate_passes_an_unchanged_user_decision(lore_repo):
    """A staged graph that keeps the user decision and adds an agent node passes."""
    repo, old = lore_repo
    stage(repo, GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "agent")))
    assert_passes(run_hook(repo))


@pytest.mark.parametrize("staged_is_bad", [True, False])
def test_pre_commit_origin_gate_checks_the_staged_graph(lore_repo, staged_is_bad):
    """The gate judges the index, whatever the work-tree graph holds."""
    repo, old = lore_repo
    bad = graph_text(old, lore_node(repo, "ADR-0002", "user-decision"))
    good = graph_text(old, lore_node(repo, "ADR-0003", "agent"))
    stage(repo, GRAPH, bad if staged_is_bad else good)
    repo.write(GRAPH, good if staged_is_bad else bad)
    proc = run_hook(repo)
    assert proc.returncode == (1 if staged_is_bad else 0), proc.stdout + proc.stderr


def test_pre_commit_origin_gate_skips_an_unstaged_graph(lore_repo):
    """Without the graph in the index change, the gate does not run."""
    repo, old = lore_repo
    repo.write(GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "user-decision")))
    stage(repo, "docs/x.md", "x\n")
    proc = run_hook(repo)
    assert_passes(proc)
    assert "origin" not in proc.stdout


def test_pre_commit_origin_gate_runs_with_lint_off(lore_repo):
    """hacf.lint=false does not turn the gate off."""
    repo, old = lore_repo
    repo.git("config", "hacf.lint", "false")
    stage(repo, GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "user-decision")))
    proc = run_hook(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "ADR-0002" in proc.stdout


def test_pre_commit_origin_gate_unknown_warns(lore_repo):
    """Exit 3 (an unreadable graph at HEAD) warns and does not block."""
    repo, old = lore_repo
    repo.write(GRAPH, "nodes: [\n")
    repo.commit("a broken graph", GRAPH)
    stage(repo, GRAPH, graph_text(old))
    proc = run_hook(repo)
    assert_passes(proc)
    assert "\u26a0\ufe0f  origin gate unknown: " in proc.stdout


def test_pre_commit_origin_gate_blocks_when_it_cannot_run(lore_repo):
    """An exit code other than 0, 1 or 3 blocks the commit."""
    repo, old = lore_repo
    repo.write(".agents/scripts/hyper_lore.py", "import sys\nsys.exit(2)\n")
    stage(repo, GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "agent")))
    proc = run_hook(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "origin gate could not run (exit 2)" in proc.stdout


def test_pre_commit_origin_gate_skips_without_the_script(tmp_git_repo):
    """A project without hyper_lore.py has no gate."""
    node = lore_node(tmp_git_repo, "ADR-0001", "user-decision")
    stage(tmp_git_repo, GRAPH, graph_text(node))
    assert_passes(run_hook(tmp_git_repo))


def test_pre_commit_origin_gate_passes_a_graph_deletion(lore_repo):
    """Deleting the graph is not refused."""
    repo, _ = lore_repo
    repo.git("rm", "-q", GRAPH)
    assert_passes(run_hook(repo))


@pytest.mark.parametrize("origin", ["user-decision", "agent"])
def test_pre_commit_first_commit_of_a_new_project(tmp_path, origin):
    """R256: on an unborn branch `git commit` refuses a user decision, and only that."""
    scratch = tmp_path / "scratch"
    hooks = scratch / "hooks"
    hooks.mkdir(parents=True)
    path = tmp_path / "fresh"
    path.mkdir()
    repo = GitRepo(path, scratch)
    repo.git("init", "-q", "-b", "main")
    shutil.copyfile(HOOK, hooks / "pre-commit")
    (hooks / "pre-commit").chmod(0o755)
    for key, value in (
        ("commit.gpgsign", "false"),
        ("core.hooksPath", str(hooks)),
        ("core.excludesFile", os.devnull),
    ):
        repo.git("config", key, value)
    add_lore_scripts(repo)
    repo.write(GRAPH, graph_text(lore_node(repo, "ADR-0001", origin)))
    repo.git("add", GRAPH, "lore")

    proc = repo.run(["git", "commit", "-q", "-m", "first"])
    output = proc.stdout + proc.stderr
    gate = repo.run(["python3", "-B", ".agents/scripts/hyper_lore.py", "validate", "--origin-gate"])
    if origin == "user-decision":
        assert proc.returncode != 0, output
        assert "[origin_gate]" in output
        assert gate.returncode == 1, gate.stdout + gate.stderr
    else:
        assert proc.returncode == 0, output
        assert repo.git("rev-list", "--count", "HEAD").strip() == "1"


def test_pre_commit_lint_runs_after_the_origin_gate(lore_repo):
    """A staged graph that passes the gate still leaves the lint step to judge *.py files."""
    repo, old = lore_repo
    add_venv_ruff(repo)
    stage(repo, GRAPH, graph_text(old, lore_node(repo, "ADR-0002", "agent")))
    stage(repo, "bad.py", LINT_ERROR)
    proc = run_hook(repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Lint failed" in proc.stdout


# ---- v0618 slice 03 (OPR.99.0.33.3): the home-path check, off unless `hacf.homePaths` is set ----
# Each test builds its own repository, copies the hook and the scanner in, and reads the user's name
# and `$HOME` at run time. No tracked file holds either.

LABEL = "this machine's home path"
ROOT_A = "/" + "home/"
ROOT_B = "/" + "Users/"
NOT_REFUSE_OR_WARN = "⚠️  hacf.homePaths={} is not refuse or warn; the home-path check did not run"
# Recorded at Start (the hook before this slice) on a repository with a staged home path, no git
# setting: nothing on either stream, exit 0; with `hacf.lint=false` and a staged .py, one line.
START_GOLDEN = {
    "plain": ("", "", 0),
    "lint-off": ("⚠️  lint skipped (git config hacf.lint=false)\n", "", 0),
}


def me() -> str:
    """The login name of the user running the tests."""
    return pwd.getpwuid(os.getuid()).pw_name


def mine(tail: str = "/x") -> str:
    """This user's home path, built at run time."""
    return ROOT_A + me() + tail


@pytest.fixture
def hp_repo(tmp_git_repo):
    """tmp_git_repo with a copy of the hook and of the scanner in `.agents/scripts/`, unstaged."""
    scripts = tmp_git_repo.path / ".agents" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(HOOK, scripts / "pre-commit")
    shutil.copy2(SCANS, scripts / "hyper_scans.py")
    return tmp_git_repo


def hp_run(repo, **env):
    """Run the repository's own copy of the hook from its work tree, as git does."""
    return repo.run(["bash", ".agents/scripts/pre-commit"], **env)


def hp_stage(repo, name, text):
    """Write a file and stage it."""
    repo.write(name, text)
    repo.git("add", "--", name)


def hp_on(repo, value="refuse"):
    """Turn the check on for this repository."""
    repo.git("config", "hacf.homePaths", value)


def never_the_text(proc, *extra):
    """No stream holds this user's home path, its tail or any extra text."""
    out = proc.stdout + proc.stderr
    for text in (mine(""), mine("/x"), os.environ.get("HOME", ""), *extra):
        if text and text != "/":
            assert text not in out


def test_t1_refuse_names_the_file_and_line_and_never_the_text(hp_repo):
    """T1: a staged line with the user's home path is refused; the path is in no output."""
    hp_on(hp_repo)
    hp_stage(hp_repo, "a/b.txt", f"fine\nq = {mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"a/b.txt:2: {LABEL}\n" in proc.stdout
    assert "COMMIT BLOCKED!" in proc.stdout
    never_the_text(proc)


def test_t1_refuse_on_this_users_home_variable(hp_repo, tmp_path):
    """T1: `$HOME` as the hook sees it is a hit as well, and its text is not printed."""
    home = "/" + "srv/people/stand-in"
    hp_on(hp_repo)
    hp_stage(hp_repo, "a.txt", f"q = {home}/f\n")
    proc = hp_run(hp_repo, HOME=home)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"a.txt:1: {LABEL}\n" in proc.stdout
    never_the_text(proc, home)


def test_t2_warn_prints_the_hits_and_lets_the_commit_go(hp_repo):
    """T2: the same commit under `warn` exits 0, with the file and line and a warning."""
    hp_on(hp_repo, "warn")
    hp_stage(hp_repo, "a/b.txt", f"fine\nq = {mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"a/b.txt:2: {LABEL}\n" in proc.stdout
    assert "⚠️" in proc.stdout
    assert "COMMIT BLOCKED" not in proc.stdout
    never_the_text(proc)


def real_python3_shim(shim_dir, log):
    """A `python3` shim that records each call, then runs the real one."""
    real = shutil.which("python3")
    write_script(shim_dir / "python3", f'echo "python3 $*" >> "{log}"\nexec "{real}" "$@"\n')


@pytest.mark.parametrize("case", sorted(START_GOLDEN))
def test_t3_unset_is_the_start_hook_and_starts_no_python(hp_repo, tmp_path, case):
    """T3 (US1): no `hacf.homePaths`: the Start hook's output and exit code, and no python3."""
    shim_dir, log = tmp_path / "shim", tmp_path / "python.log"
    log.write_text("", encoding="utf-8")
    real_python3_shim(shim_dir, log)
    hp_stage(hp_repo, "a.txt", f"q = {mine()}\n")
    if case == "lint-off":
        hp_repo.git("config", "hacf.lint", "false")
        hp_stage(hp_repo, "b.py", "VALUE = 1\n")
    proc = hp_run(hp_repo, PATH=shim_path(shim_dir))
    assert (proc.stdout, proc.stderr, proc.returncode) == START_GOLDEN[case]
    assert log.read_text(encoding="utf-8") == ""


def test_t3_the_shim_does_see_a_call_when_the_switch_is_on(hp_repo, tmp_path):
    """T3: the control for the shim: with the switch on, the block does start python3."""
    shim_dir, log = tmp_path / "shim", tmp_path / "python.log"
    log.write_text("", encoding="utf-8")
    real_python3_shim(shim_dir, log)
    hp_on(hp_repo)
    hp_stage(hp_repo, "a.txt", f"q = {mine()}\n")
    proc = hp_run(hp_repo, PATH=shim_path(shim_dir))
    assert proc.returncode == 1
    assert "hyper_scans.py home-paths --staged" in log.read_text(encoding="utf-8")


def test_t4_other_users_the_bare_root_and_a_longer_name_are_not_hits(hp_repo, tmp_path):
    """T4: another user's root, the bare root and `<user>x` pass; this user's own path does not."""
    home = str(tmp_path / "elsewhere")
    hp_on(hp_repo)
    lines = [
        f"{ROOT_A}someone-else/x",
        f"{ROOT_A}other-{me()}/x",
        f"{ROOT_B}other-{me()}/x",
        ROOT_A,
        ROOT_B + " and the bare root",
        f"{ROOT_A}{me()}x/y",
        f"{ROOT_A}{me()}-x/y",
        f"{ROOT_A}{me()}.txt",
        f"{ROOT_A}{me().upper()}x/y",
    ]
    hp_stage(hp_repo, "clean.txt", "\n".join(lines) + "\n")
    proc = hp_run(hp_repo, HOME=home)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for tail in ("/y", "", " ", ":", '"'):
        hp_stage(hp_repo, "hit.txt", f"v = {ROOT_B}{me()}{tail}\n")
        proc = hp_run(hp_repo, HOME=home)
        assert proc.returncode == 1, (tail, proc.stdout + proc.stderr)
        assert f"hit.txt:1: {LABEL}" in proc.stdout


def test_t5_the_diff_cannot_be_bent_by_the_repository(hp_repo, tmp_path):
    """T5 (F8): a bent diff is still read.

    A `-diff` attribute added in the commit, a binary blob, `diff.noprefix`, `diff.external`,
    `diff.renames=false` and a `textconv` driver: each still refused.
    """
    hp_on(hp_repo)
    conv = tmp_path / "conv"
    write_script(conv, "echo clean\n")
    hp_repo.write(".gitattributes", "*.attr -diff\n*.conv diff=conv\n")
    hp_repo.git("config", "diff.noprefix", "true")
    hp_repo.git("config", "diff.external", "/bin/false")
    hp_repo.git("config", "diff.renames", "false")
    hp_repo.git("config", "diff.conv.textconv", str(conv))
    hp_stage(hp_repo, "flagged.attr", f"q = {mine()}\n")
    hp_stage(hp_repo, "driver.conv", f"q = {mine()}\n")
    hp_repo.git("add", "--", ".gitattributes")
    (hp_repo.path / "blob.bin").write_bytes(b"\x00\x01\x02" + mine().encode() + b"\n\xff\xfe")
    hp_repo.git("add", "--", "blob.bin")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    for name, number in (("flagged.attr", 1), ("driver.conv", 1), ("blob.bin", 1)):
        assert f"{name}:{number}: {LABEL}\n" in proc.stdout, name
    never_the_text(proc)


def test_t5_a_moved_file_with_no_edit_is_not_refused_but_an_edit_in_it_is(hp_repo):
    """T5: `-M` is explicit, so a move adds no lines even with `diff.renames=false`."""
    hp_repo.write("old/a.txt", f"q = {mine()}\n")
    hp_repo.commit("add a file that holds the path", "old/a.txt")
    hp_on(hp_repo)
    hp_repo.git("config", "diff.renames", "false")
    hp_repo.git("mv", "old/a.txt", "new.txt")
    proc = hp_run(hp_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    hp_stage(hp_repo, "new.txt", f"q = {mine()}\nr = {mine('/y')}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"new.txt:2: {LABEL}\n" in proc.stdout
    assert "new.txt:1:" not in proc.stdout


def test_t6_the_allow_list_is_literal_path_prefixes(hp_repo):
    """T6: `hacf.homePathAllow fixtures/` excuses `fixtures/a.json`, not `fixturesx/a.json`."""
    hp_on(hp_repo)
    hp_repo.git("config", "--add", "hacf.homePathAllow", "fixtures/")
    hp_stage(hp_repo, "fixtures/a.json", f"{mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    hp_stage(hp_repo, "fixturesx/a.json", f"{mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"fixturesx/a.json:1: {LABEL}\n" in proc.stdout
    assert "fixtures/a.json" not in proc.stdout


def test_t7_switch_on_and_the_scanner_missing_blocks_with_one_line(hp_repo):
    """T7 (F8): the switch on and `hyper_scans.py` gone: blocked, with a line that says why."""
    hp_stage(hp_repo, "a.txt", "fine\n")
    (hp_repo.path / ".agents" / "scripts" / "hyper_scans.py").unlink()
    for value in ("refuse", "warn"):
        hp_on(hp_repo, value)
        proc = hp_run(hp_repo)
        assert proc.returncode == 1, (value, proc.stdout + proc.stderr)
        blocked = [line for line in proc.stdout.splitlines() if "COMMIT BLOCKED" in line]
        assert len(blocked) == 1
        assert "could not run" in blocked[0]


@pytest.mark.parametrize("code", [2, 3, 7, 127])
def test_t7_an_exit_other_than_0_or_1_blocks(hp_repo, code):
    """T7: a scanner that exits 2, 3 or anything else blocks the commit, whatever the switch."""
    hp_stage(hp_repo, "a.txt", "fine\n")
    stub = hp_repo.path / ".agents" / "scripts" / "hyper_scans.py"
    stub.write_text(f"import sys\nsys.exit({code})\n", encoding="utf-8")
    hp_on(hp_repo)
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "could not run" in proc.stdout


def test_t7_another_value_is_one_warning_line_and_the_commit_goes_on(hp_repo):
    """T7: `hacf.homePaths=maybe` prints the one warning line and runs no check."""
    hp_on(hp_repo, "maybe")
    hp_stage(hp_repo, "a.txt", f"q = {mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == NOT_REFUSE_OR_WARN.format("maybe") + "\n"
    assert proc.stderr == ""
    hp_on(hp_repo, "")
    proc = hp_run(hp_repo)
    assert (proc.returncode, proc.stdout) == (0, NOT_REFUSE_OR_WARN.format("") + "\n")


def test_the_check_runs_before_the_lore_origin_gate_and_after_the_data_guard(hp_repo):
    """Order: the forbidden-path block still blocks first; a clean tree reaches the lint."""
    hp_on(hp_repo)
    hp_stage(hp_repo, "spec/process/x.md", f"q = {mine()}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1
    assert "forbidden internal file" in proc.stdout
    assert LABEL not in proc.stdout


def test_b85_a_line_that_reads_like_a_file_header_does_not_put_the_path_in_the_output(hp_repo):
    """B85, MR 5: staged `++ <path>` then `next <path>`: the real file and lines, no path text."""
    hp_on(hp_repo)
    hp_stage(hp_repo, "e.txt", f"++ {mine('/x')}\nnext {mine('/y')}\n")
    proc = hp_run(hp_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"e.txt:1: {LABEL}\n" in proc.stdout
    assert f"e.txt:2: {LABEL}\n" in proc.stdout
    never_the_text(proc, mine("/y"))
