"""`hyper_scans.py home-paths` and its one source (v0618 slice 03, OPR.99.0.33.3: T8, matcher).

The hook's own cases (T1 to T7) are in `dev/tests/test_pre_commit.py`. Every home path here is built
at run time from the user's name and `$HOME`, or from a stand-in name, so no tracked file holds one.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import pwd
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_scans.py"
PAYLOAD_SCAN = REPO_ROOT / "openrig" / "hacf" / "bin" / "hacf-payload-scan.py"
RELEASE_EXPORT = REPO_ROOT / "dev" / "release_export.py"
LABEL = "this machine's home path"
ROOT_A = "/" + "home/"
ROOT_B = "/" + "Users/"


def scans():
    """The module under test; imported late, so that a missing function fails each test alone."""
    import hyper_scans

    return hyper_scans


def me() -> str:
    """The login name of the user running the tests."""
    return pwd.getpwuid(os.getuid()).pw_name


def diff_of(*added: str, path: str = "a.txt") -> str:
    """A `-U0` diff that adds the lines."""
    body = "".join(f"+{line}\n" for line in added)
    return f"--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{len(added)} @@\n{body}"


def hits_in(*added: str, login: str | None = "stand-in", homes: tuple[str, ...] = ()):
    """The (file, line, label) hits of a stand-in user on the added lines."""
    shapes = scans().home_shapes(login, homes)
    return scans().diff_hits(diff_of(*added), shapes)


def run_cli(cwd: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    """Run `hyper_scans.py home-paths` in `cwd`."""
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "home-paths", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **env},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


# ---- what counts (Q1 A) ---------------------------------------------------------------------


@pytest.mark.parametrize("root", [ROOT_A, ROOT_B])
@pytest.mark.parametrize("tail", ["", "/x", " and", '"', ":", "'", ")", "\t"])
def test_a_root_and_the_login_name_is_a_hit_when_a_non_name_character_or_the_end_follows(
    root: str, tail: str
) -> None:
    """The root and the user's name, then the end of the line or a character outside a name."""
    assert hits_in(f"p = {root}stand-in{tail}") == [("a.txt", 1, LABEL)]


@pytest.mark.parametrize("tail", ["x", "9", "_", "-x", ".txt", "."])
def test_the_name_followed_by_a_name_character_is_not_a_hit(tail: str) -> None:
    """`<user>x` is another user's name; so is a name that goes on with `.`, `-` or `_`."""
    assert hits_in(f"p = {ROOT_A}stand-in{tail}") == []


def test_another_user_and_the_bare_root_are_not_hits() -> None:
    """Another user's root, the root alone and the name without its root are not hits."""
    assert hits_in(f"p = {ROOT_A}someone-else/x", ROOT_A, ROOT_B, "stand-in/x") == []
    assert hits_in(f"p = {ROOT_A}other-stand-in/x") == []


def test_the_name_is_matched_as_written_and_as_a_literal() -> None:
    """Case as written; a name with a regex character is a literal."""
    assert hits_in(f"p = {ROOT_A}Stand-In/x") == []
    assert hits_in(f"p = {ROOT_A}a.b/x", login="a.b") == [("a.txt", 1, LABEL)]
    assert hits_in(f"p = {ROOT_A}axb/x", login="a.b") == []


def test_home_is_a_hit_when_it_is_absolute_and_not_the_root() -> None:
    """`$HOME` counts as written; a trailing slash is dropped; `/` and a relative path never."""
    home = "/" + "srv/people/stand-in"
    assert hits_in(f"p = {home}/x", login=None, homes=(home,)) == [("a.txt", 1, LABEL)]
    assert hits_in(f"p = {home}/x", login=None, homes=(home + "/",)) == [("a.txt", 1, LABEL)]
    assert hits_in(f"p = {home}x", login=None, homes=(home,)) == []
    assert hits_in("p = /x", "q = //", login=None, homes=("/", "//", "", "relative/dir")) == []
    assert scans().home_shapes(None, ("/", "", "relative/dir")) == ()


def test_each_hit_names_its_line_and_the_added_lines_only() -> None:
    """A hit is reported at its own line number, once for each added line that holds it."""
    out = hits_in("fine", f"p = {ROOT_A}stand-in/x", "fine", f"{ROOT_B}stand-in")
    assert out == [("a.txt", 2, LABEL), ("a.txt", 4, LABEL)]


def test_a_line_break_character_before_the_path_does_not_hide_it() -> None:
    """The walker splits at a newline only (B64), so a form feed before the path is no cut."""
    assert hits_in(f"x\x0c{ROOT_A}stand-in/y") == [("a.txt", 1, LABEL)]


def test_b85_an_added_line_that_reads_like_a_file_header_keeps_the_file_name() -> None:
    """`++ <text>` is `+++ <text>` in a diff; the next hit is still in the real file (B85, MR 5)."""
    shapes = scans().home_shapes("stand-in", ())
    out = scans().diff_hits(
        diff_of(f"++ {ROOT_A}stand-in/x", f"next {ROOT_A}stand-in/y", path="e.txt"), shapes
    )
    assert out == [("e.txt", 1, LABEL), ("e.txt", 2, LABEL)]


def test_relative_home_names_no_place(monkeypatch) -> None:
    """N3: a HOME that is not absolute adds nothing, not its path resolved against the cwd."""
    monkeypatch.setenv("HOME", "relative/dir")
    assert scans().this_machine()[1] == ()
    monkeypatch.setenv("HOME", "")
    assert scans().this_machine()[1] == ()


# ---- the command ----------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_git_repo):
    """A throwaway repository with one commit."""
    return tmp_git_repo


def mine(tail: str = "/x") -> str:
    """This user's home path, from the login name at run time."""
    return ROOT_A + me() + tail


def test_staged_exit_codes_and_the_report_never_hold_the_text(repo) -> None:
    """0 when clean, 1 with a hit; the report names file and line and not the path."""
    repo.write("a/b.txt", "fine\n")
    repo.git("add", "a/b.txt")
    assert run_cli(repo.path, "--staged").returncode == 0
    repo.write("a/b.txt", f"fine\nq = {mine()}\n")
    repo.git("add", "a/b.txt")
    done = run_cli(repo.path, "--staged")
    assert done.returncode == 1
    assert done.stdout == f"a/b.txt:2: {LABEL}\n"
    assert mine("") not in done.stdout + done.stderr
    as_json = run_cli(repo.path, "--staged", "--json")
    assert as_json.returncode == 1
    assert json.loads(as_json.stdout)["hits"] == [{"file": "a/b.txt", "line": 2, "label": LABEL}]
    assert mine("") not in as_json.stdout + as_json.stderr


def test_the_users_home_variable_is_a_hit_too(repo) -> None:
    """`$HOME` as the process has it: a path that is not under a home root still counts."""
    home = "/" + "srv/people/stand-in"
    repo.write("a.txt", f"q = {home}/f\n")
    repo.git("add", "a.txt")
    done = run_cli(repo.path, "--staged", HOME=home)
    assert (done.returncode, done.stdout) == (1, f"a.txt:1: {LABEL}\n")
    assert home not in done.stdout + done.stderr
    assert run_cli(repo.path, "--staged", HOME="/").returncode == 0


def test_range_and_tree_modes(repo) -> None:
    """`--range`, `--tree head` and `--tree worktree` find the same file and line."""
    base = repo.git("rev-parse", "HEAD").strip()
    repo.write("a/b.txt", f"fine\nq = {mine()}\n")
    head = repo.commit("add", "a/b.txt")
    want = f"a/b.txt:2: {LABEL}\n"
    for mode in (["--range", f"{base}..{head}"], ["--tree", "head"], ["--tree", "worktree"]):
        done = run_cli(repo.path, *mode)
        assert (done.returncode, done.stdout) == (1, want), mode
        assert mine("") not in done.stdout + done.stderr


def test_a_moved_file_with_no_edit_adds_no_line_even_with_renames_off(repo) -> None:
    """`-M` is explicit, so `diff.renames=false` does not turn a move into an added file."""
    repo.write("old/a.txt", f"q = {mine()}\n")
    repo.commit("add the file", "old/a.txt")
    repo.git("config", "diff.renames", "false")
    repo.git("mv", "old/a.txt", "new.txt")
    assert run_cli(repo.path, "--staged").returncode == 0
    repo.write("new.txt", f"q = {mine()}\nr = {mine('/y')}\n")
    repo.git("add", "new.txt")
    done = run_cli(repo.path, "--staged")
    assert (done.returncode, done.stdout) == (1, f"new.txt:2: {LABEL}\n")


def test_the_allow_list_is_literal_prefixes_of_the_path(repo) -> None:
    """`hacf.homePathAllow fixtures/` excuses `fixtures/a.json`, not `fixturesx/a.json`."""
    repo.git("config", "--add", "hacf.homePathAllow", "fixtures/")
    repo.git("config", "--add", "hacf.homePathAllow", "")
    for name in ("fixtures/a.json", "fixturesx/a.json"):
        repo.write(name, f"{mine()}\n")
    repo.git("add", "fixtures/a.json", "fixturesx/a.json")
    done = run_cli(repo.path, "--staged")
    assert (done.returncode, done.stdout) == (1, f"fixturesx/a.json:1: {LABEL}\n")


def test_cannot_tell_is_exit_3_and_usage_is_exit_2(tmp_path: Path) -> None:
    """Outside a repository the scan cannot tell; with no mode it is a usage error."""
    outside = tmp_path / "plain"
    outside.mkdir()
    env = {"GIT_CEILING_DIRECTORIES": str(tmp_path)}
    done = run_cli(outside, "--staged", **env)
    assert done.returncode == 3
    assert "cannot tell" in done.stderr
    assert run_cli(outside, **env).returncode == 2
    assert run_cli(outside, "--range", "nodots", **env).returncode in (2, 3)


def test_no_login_and_no_home_is_cannot_tell(repo, monkeypatch) -> None:
    """With nothing to match against the scan says so and does not report a clean tree."""
    module = scans()
    monkeypatch.setattr(module, "this_machine", lambda: (None, ()))
    repo.write("a.txt", "x\n")
    repo.git("add", "a.txt")
    monkeypatch.chdir(repo.path)
    assert module.main(["home-paths", "--staged"]) == 3


# ---- T8: one source -------------------------------------------------------------------------


def literal_of(path: Path, name: str) -> dict[str, str]:
    """The dict assigned to `name` in a file, folded by `ast`; the file is never run."""

    def fold(node: ast.expr) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return fold(node.left) + fold(node.right)
        raise AssertionError(f"{path.name}: {name} holds something other than joined strings")

    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            return {fold(k): fold(v) for k, v in zip(node.value.keys, node.value.values)}
    raise AssertionError(f"{path.name} has no {name}")


def test_t8_home_roots_is_the_one_source() -> None:
    """T8: `HOME_ROOTS` equals the release tool's literals and the payload scan's, in order."""
    roots = scans().HOME_ROOTS
    assert roots == (ROOT_A, ROOT_B)
    spec = importlib.util.spec_from_file_location("release_export_under_test", RELEASE_EXPORT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(spec.name, None)
    assert tuple(module.TOOL_LITERALS.values()) == roots
    assert list(module.TOOL_LITERALS) == ["home-dir", "users-dir"]
    payload = literal_of(PAYLOAD_SCAN, "TOOL_LITERALS")
    assert tuple(payload.values()) == roots
    assert list(payload) == ["home-dir", "users-dir"]


def test_t8_the_release_tool_holds_no_literal_root_of_its_own() -> None:
    """The tool builds its literals from `HOME_ROOTS`, so it holds neither root as one string."""
    text = RELEASE_EXPORT.read_text(encoding="utf-8")
    assert "HOME_ROOTS" in text
    assert f'"{ROOT_A}"' not in text
    assert f'"{ROOT_B}"' not in text


def test_f3_the_no_newline_marker_between_a_removal_and_an_addition_keeps_the_hit() -> None:
    """`-old`, the marker, `+new`, `+<path>`: the hit on the last added line is found (F3)."""
    diff = (
        "--- a/n.txt\n+++ b/n.txt\n@@ -1 +1,2 @@\n-old\n\\ No newline at end of file\n+new\n"
        f"+p = {ROOT_A}stand-in/x\n"
    )
    shapes = scans().home_shapes("stand-in", ())
    assert scans().diff_hits(diff, shapes) == [("n.txt", 2, LABEL)]
