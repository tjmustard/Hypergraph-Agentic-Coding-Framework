"""`hyper_scans.py secrets` and the B64 fix (v0618 slice 02, OPR.99.0.33.2: T1 to T7).

Every key shape here is built from fragments, so no credential literal sits in this file. A test
that scans a repository builds it under `tmp_path`, with its own git settings. The pull-request
cases use slice 06's fixture (`dev/tests/pr/conftest.py`).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import hyper_engine as he
import pytest
from conftest import REPO_ROOT

# The fixture of v0617's pull-request slices: `world` is a project, a bare remote and a host clone.
from pr.conftest import world  # noqa: F401
from pr.test_check import (
    ADVICE,
    check,
    checked,
    commit_file,
    good,
    reasons,
    run_check,
    says,
    shown,
    then,
)

SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_scans.py"
# What `str.splitlines` splits at, other than `\n` itself.
BREAKS = {
    "cr": "\r",
    "vt": "\x0b",
    "ff": "\x0c",
    "fs": "\x1c",
    "gs": "\x1d",
    "rs": "\x1e",
    "nel": "\x85",
    "ls": " ",
    "ps": " ",
}


def aws() -> str:
    """The shape of an AWS key id, from pieces."""
    return "AK" + "IA" + "Q" * 16


def pem() -> str:
    """The shape of a PEM private-key header, from pieces."""
    return "-----BEGIN " + "RSA PRIVATE" + " KEY-----"


def pypi(n: int = 85) -> str:
    """The shape of a PyPI API token with `n` characters after the prefix, from pieces."""
    return "py" + "pi-" + "A" * n


def scans():
    """The module under test; imported late, so that a missing module fails each test alone."""
    import hyper_scans

    return hyper_scans


def diff_of(*added: str, path: str = "a.txt") -> str:
    """A `-U0` diff that adds the lines, in the form `credential_hits` reads."""
    body = "".join(f"+{line}\n" for line in added)
    return f"--- a/{path}\n+++ b/{path}\n@@ -0,0 +1,{len(added)} @@\n{body}"


# ---- T1: B64, one case for each character ---------------------------------------------------


@pytest.mark.parametrize("name", sorted(BREAKS))
def test_t1_the_engine_finds_a_shape_after_any_line_break_character(name: str) -> None:
    """T1: `credential_hits` finds the shape whatever line-break character comes before it."""
    char = BREAKS[name]
    plain = he.credential_hits(diff_of(f"key = {aws()}"))
    assert plain == ["a.txt:1: an AWS access key id"]
    assert he.credential_hits(diff_of(f"x{char}key = {aws()}")) == plain
    assert he.credential_hits(diff_of(f"{char}key = {aws()}")) == plain
    # the line after it is still the next line
    assert he.credential_hits(diff_of(f"a{char}b", aws())) == ["a.txt:2: an AWS access key id"]


def test_t1_a_trailing_carriage_return_is_not_part_of_the_line() -> None:
    """A CRLF file's line ends at its newline; the walker drops its carriage return."""
    walked = list(scans().added_lines(diff_of("one\r", "two")))
    assert walked == [("a.txt", 1, "one"), ("a.txt", 2, "two")]


def test_t1_the_check_stops_on_a_shape_after_any_line_break_character(world) -> None:  # noqa: F811
    """T1: `hyper_pr.py check` stops for each character, naming the file and line, never the key."""
    checked(world)
    name = good(world)

    def edit() -> None:
        for key, char in BREAKS.items():
            commit_file(world, f"src/{key}.txt", f"# note\nx{char}key = {aws()}\n", f"add {key}")

    then(world, name, edit)
    world.git("checkout", "-q", "main")
    out = run_check(world, name)
    for key in BREAKS:
        sentence = f"credential shape: src/{key}.txt:2: an AWS access key id"
        assert says(out, sentence, "stop"), (key, out)
    assert aws() not in out


# ---- T2: the core set is the base's ---------------------------------------------------------

CORE = (
    ("an AWS access key id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a PEM private-key header", r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    ("an Anthropic key", r"sk-ant-[A-Za-z0-9_-]{8,}"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,})"),
)


def test_t2_the_core_set_is_the_bases_unchanged() -> None:
    """T2: each label and pattern string, pinned as text, in the module and in the engine."""
    module = scans()
    assert tuple((label, rx.pattern) for label, rx in module.CORE_SHAPES) == CORE
    assert tuple((label, rx.pattern) for label, rx in he.CREDENTIAL_SHAPES) == CORE
    assert he.CREDENTIAL_SHAPES is module.CORE_SHAPES
    assert module.SETS["core"] is module.CORE_SHAPES
    assert module.SETS["wide"] is module.WIDE_SHAPES
    assert module.WIDE_SHAPES[: len(CORE)] == module.CORE_SHAPES


# ---- T3: the wide rows ----------------------------------------------------------------------


def labels(text: str, shapes) -> list[str]:
    """The labels of the shapes that find something in `text`."""
    return [label for label, rx in shapes if rx.search(text)]


def test_t3_the_wide_set_is_the_core_set_and_the_pypi_row_only() -> None:
    """FILL-1 kept one row: no row is written that the issuers' table does not hold."""
    module = scans()
    extra = module.WIDE_SHAPES[len(module.CORE_SHAPES) :]
    assert [label for label, _ in extra] == ["PyPI API token"]


def test_t3_pypi_hits_at_85_characters_and_not_at_84() -> None:
    """The page: `pypi-` and not fewer than 85 characters; 84 is a near miss."""
    wide = scans().WIDE_SHAPES
    assert labels(f"token = {pypi(85)}", wide) == ["PyPI API token"]
    assert labels(f"token = {pypi(200)}", wide) == ["PyPI API token"]
    assert labels(f"token = {pypi(84)}", wide) == []
    assert labels(pypi(85).replace("A", "_", 3), wide) == ["PyPI API token"]  # `_` is in the page


@pytest.mark.parametrize(
    "text",
    [
        "pip install pypi-server",
        "my" + pypi(85),
        "sk-learn",
    ],
)
def test_t3_prose_and_a_missing_boundary_are_not_a_hit(text: str) -> None:
    """A prefix in prose, a longer word and `sk-learn` do not match; so the wide set is quiet."""
    wide = scans().WIDE_SHAPES
    assert labels(text, wide) == []


def test_t3_the_core_set_does_not_see_a_pypi_token() -> None:
    """A token is a wide shape only."""
    assert labels(pypi(), scans().CORE_SHAPES) == []
    assert he.credential_hits(diff_of(pypi())) == []


def test_t3_the_row_names_its_page_and_the_date_read() -> None:
    """The comment beside the pattern holds the issuer's URL and the date (F12)."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "https://docs.pypi.org/api/secrets/" in text
    assert "2026-12-16" in text


# ---- T4: --tree, the modes, the exit codes --------------------------------------------------


def git(top: Path, *args: str, data: bytes | None = None) -> str:
    """Run git in `top` with the settings of this test only."""
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(top.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(top.parent / "gitconfig"),
        "GIT_AUTHOR_NAME": "HACF Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "HACF Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
    done = subprocess.run(
        ["git", *args], cwd=top, env=env, input=data, capture_output=True, check=True
    )
    return done.stdout.decode("utf-8", "replace")


def make_repo(tmp_path: Path) -> Path:
    """A repository with one commit and no key in it."""
    (tmp_path / "gitconfig").write_text("", encoding="utf-8")
    top = tmp_path / "repo"
    top.mkdir()
    git(top, "init", "-q", "-b", "main")
    (top / "README.md").write_text("# project\n", encoding="utf-8")
    git(top, "add", "README.md")
    git(top, "commit", "-q", "-m", "initial")
    return top


def run_scan(top: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """`hyper_scans.py <args>` in `top`."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=top,
        env={"PATH": os.environ["PATH"], "HOME": str(top.parent), "GIT_CONFIG_NOSYSTEM": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def listing(top: Path) -> dict[str, int]:
    """Every file under `top` outside `.git`, with its size: a scan must not add one."""
    return {
        p.relative_to(top).as_posix(): p.stat().st_size
        for p in sorted(top.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(top).parts
    }


def plant(top: Path) -> None:
    """Commit a shape in a binary blob, in a `-diff` file, and in a plain text file."""
    (top / ".gitattributes").write_text("*.leak -diff\n", encoding="utf-8")
    (top / "blob.bin").write_bytes(b"\x00\x01\x02 " + aws().encode() + b"\n\xff\xfe\n")
    (top / "hidden.leak").write_text(f"# one\nk = {pypi()}\n", encoding="utf-8")
    (top / "plain.txt").write_text(f"a\r\n\x0c{pem()}\n", encoding="utf-8")
    git(top, "add", "-A")


def test_t4_tree_head_finds_a_shape_in_a_binary_blob_and_a_diff_attribute_file(
    tmp_path: Path,
) -> None:
    """T4: `--tree head` reads blobs by object id; no file is skipped for being binary."""
    top = make_repo(tmp_path)
    plant(top)
    git(top, "commit", "-q", "-m", "planted")
    before = listing(top)
    done = run_scan(top, "secrets", "--tree", "head")
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "blob.bin:1: an AWS access key id",
        "hidden.leak:2: PyPI API token",
        "plain.txt:2: a PEM private-key header",
    ]
    for secret in (aws(), pypi(), pem()):
        assert secret not in done.stdout + done.stderr
    assert listing(top) == before


def test_t4_tree_worktree_reads_the_same_paths_from_disk(tmp_path: Path) -> None:
    """`--tree worktree`: the tracked paths as they are on disk; a deleted one is skipped."""
    top = make_repo(tmp_path)
    plant(top)
    git(top, "commit", "-q", "-m", "planted")
    (top / "extra.txt").write_text("x\n", encoding="utf-8")
    git(top, "add", "extra.txt")
    git(top, "commit", "-q", "-m", "extra")
    (top / "extra.txt").unlink()  # tracked, gone from disk
    (top / "plain.txt").write_text("clean now\n", encoding="utf-8")  # fixed on disk only
    done = run_scan(top, "secrets", "--tree", "worktree")
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "blob.bin:1: an AWS access key id",
        "hidden.leak:2: PyPI API token",
    ]
    head = run_scan(top, "secrets", "--tree", "head")
    assert "plain.txt:2: a PEM private-key header" in head.stdout


def test_t4_the_core_set_leaves_a_wide_row_alone(tmp_path: Path) -> None:
    """`--set core` does not look for the PyPI shape; the default is `wide`."""
    top = make_repo(tmp_path)
    (top / "only.txt").write_text(f"k = {pypi()}\n", encoding="utf-8")
    git(top, "add", "only.txt")
    git(top, "commit", "-q", "-m", "pypi")
    assert run_scan(top, "secrets", "--tree", "head", "--set", "core").returncode == 0
    assert run_scan(top, "secrets", "--tree", "head", "--set", "wide").returncode == 1
    assert run_scan(top, "secrets", "--tree", "head").returncode == 1


def test_t4_staged_and_range_read_added_lines_and_a_diff_attribute_cannot_hide_one(
    tmp_path: Path,
) -> None:
    """`--staged` and `--range` use the walker, with `--text` so `-diff` hides nothing."""
    top = make_repo(tmp_path)
    base = git(top, "rev-parse", "HEAD").strip()
    plant(top)
    staged = run_scan(top, "secrets", "--staged")
    assert staged.returncode == 1, staged.stdout + staged.stderr
    assert "hidden.leak:2: PyPI API token" in staged.stdout.splitlines()
    assert "plain.txt:2: a PEM private-key header" in staged.stdout.splitlines()
    git(top, "commit", "-q", "-m", "planted")
    ranged = run_scan(top, "secrets", "--range", f"{base}..HEAD", "--json")
    assert ranged.returncode == 1, ranged.stdout + ranged.stderr
    found = json.loads(ranged.stdout)
    assert {(h["file"], h["line"], h["label"]) for h in found["hits"]} == {
        ("blob.bin", 1, "an AWS access key id"),
        ("hidden.leak", 2, "PyPI API token"),
        ("plain.txt", 2, "a PEM private-key header"),
    }
    for secret in (aws(), pypi(), pem()):
        assert secret not in ranged.stdout + ranged.stderr
    assert run_scan(top, "secrets", "--range", "HEAD..HEAD").returncode == 0


def test_t4_exit_codes(tmp_path: Path) -> None:
    """0 clean, 1 found, 2 usage, 3 cannot tell (not a repository, a ref that is not there)."""
    top = make_repo(tmp_path)
    assert run_scan(top, "secrets", "--tree", "head").returncode == 0
    assert run_scan(top, "secrets", "--tree", "head", "--json").stdout.count('"hits": []') == 1
    assert run_scan(top, "secrets").returncode == 2
    assert run_scan(top, "secrets", "--tree", "elsewhere").returncode == 2
    assert run_scan(top, "secrets", "--tree", "head", "--set", "huge").returncode == 2
    assert run_scan(top, "nothing").returncode == 2
    assert run_scan(top, "secrets", "--range", "nope..alsonope").returncode == 3
    bare = tmp_path / "not-a-repo"
    bare.mkdir()
    assert run_scan(bare, "secrets", "--tree", "head").returncode == 3


def test_t4_a_name_with_control_characters_is_printed_safely(tmp_path: Path) -> None:
    """A file name is data: nothing in it can move the cursor or hide the label."""
    top = make_repo(tmp_path)
    name = "odd\x1b[2Jname .txt"
    (top / name).write_text(f"k = {aws()}\n", encoding="utf-8")
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "odd")
    done = run_scan(top, "secrets", "--tree", "head")
    assert done.returncode == 1
    (line,) = done.stdout.splitlines()
    assert "\x1b" not in line and " " not in line
    assert line.endswith(":1: an AWS access key id")


# ---- T5: the setting in `check` -------------------------------------------------------------


def wide_branch(world) -> str:  # noqa: F811
    """A branch that adds a PyPI-shaped token (and nothing a core shape finds)."""
    name = good(world)

    def edit() -> None:
        commit_file(world, "src/token.txt", f"# note\nt = {pypi()}\n", "add a token")

    return then(world, name, edit)


SETTING = "scans:\n  secrets: {}\n"


def test_t5_wide_at_the_merge_base_is_a_stop(world) -> None:  # noqa: F811
    """T5: `scans.secrets: wide` at the base adds the wide shapes to the credential `stop`."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", SETTING.format("wide"), "the base turns it on")
    name = wide_branch(world)
    out = run_check(world, name)
    assert says(out, "credential shape: src/token.txt:2: PyPI API token", "stop"), out
    assert pypi() not in out


@pytest.mark.parametrize("text", [None, "scans:\n  secrets: core\n", "scans: {}\n", "scans:\n"])
def test_t5_core_a_missing_key_and_an_empty_scans_keep_the_core_set(world, text) -> None:  # noqa: F811
    """`core`, no key and `scans: {}` all keep the core set: the token is not a finding."""
    checked(world)
    if text:
        world.host_commit(".agents/local/hacf.yml", text, "the base's setting")
    name = wide_branch(world)
    out = run_check(world, name)
    assert not says(out, "credential shape"), out
    assert not says(out, "scans"), out


def test_t5_set_only_on_the_branch_does_not_count(world) -> None:  # noqa: F811
    """The base's file is read, so a branch cannot turn the wider set on or off for itself."""
    checked(world)
    name = good(world)

    def edit() -> None:
        commit_file(world, ".agents/local/hacf.yml", SETTING.format("wide"), "turn it on here")
        commit_file(world, "src/token.txt", f"# note\nt = {pypi()}\n", "add a token")

    then(world, name, edit)
    out = run_check(world, name)
    assert not says(out, "credential shape"), out


def test_t5_a_branch_cannot_turn_the_wide_set_off(world) -> None:  # noqa: F811
    """The base says `wide`; the branch's own `core` changes nothing."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", SETTING.format("wide"), "the base turns it on")
    name = good(world)

    def edit() -> None:
        commit_file(world, ".agents/local/hacf.yml", SETTING.format("core"), "turn it off here")
        commit_file(world, "src/token.txt", f"# note\nt = {pypi()}\n", "add a token")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "credential shape: src/token.txt:2: PyPI API token", "stop"), out


def test_t5_another_value_is_one_ask_row_naming_it_and_the_core_set_stays(world) -> None:  # noqa: F811
    """F13: `scans.secrets: maybe` is one `ask`, never off and never exit 2."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", SETTING.format("maybe"), "a value we do not know")
    name = wide_branch(world)
    done = check(world, name)
    assert done.returncode == 0, shown(done)
    asks = [line for line in reasons(done.stdout, "ask") if "scans.secrets" in line]
    assert len(asks) == 1 and "maybe" in asks[0], done.stdout
    assert ADVICE in done.stdout
    assert not says(done.stdout, "credential shape"), done.stdout


# ---- T6: US1, golden outputs recorded at Start ---------------------------------------------


def test_t6_credential_hits_gives_what_it_gave_at_the_start() -> None:
    """T6: `credential_hits` on the fixtures, equal to the output at v0618 slice 02's Start."""
    anthropic, github = "sk-" + "ant-" + "api03" + "x" * 20, "gh" + "p_" + "A" * 36
    body = f"+++ b/a.txt\n@@ -0,0 +4,2 @@\n+key {anthropic}\n+token {github}\n+++ /dev/null\n"
    assert he.credential_hits(body) == ["a.txt:4: an Anthropic key", "a.txt:5: a GitHub token"]
    assert he.credential_hits("+++ b/a.txt\n@@ -1 +1 @@\n-sk-ant-" + "x" * 20 + "\n") == []
    quoted = '+++ "b/\\303\\274 \\"q\\\\.txt"\n@@ -0,0 +1 @@\n+k = ' + aws() + "\n"
    assert he.credential_hits(quoted) == ['ü "q\\.txt:1: an AWS access key id']
    nameless = "+++ /dev/null\n@@ -0,0 +1 @@\n+k = " + aws() + "\n"
    assert he.credential_hits(nameless) == ["(unreadable path):1: an AWS access key id"]
    two = f"+++ b/x\n@@ -0,0 +1,3 @@\n+{aws()}\n+ok\n+{pem()} {aws()}\n"
    assert he.credential_hits(two) == [
        "x:1: an AWS access key id",
        "x:3: an AWS access key id",
        "x:3: a PEM private-key header",
    ]
    assert he.credential_hits("") == []
    with_crlf = f"+++ b/x\r\n@@ -0,0 +1 @@\r\n+{aws()}\r\n"
    assert he.credential_hits(with_crlf) == ["x:1: an AWS access key id"]


def test_t6_a_branch_with_a_core_shape_is_reported_as_before(world) -> None:  # noqa: F811
    """`check` on its existing fixture: the same stop row and verdict, with no `scans:` key."""
    checked(world)
    name = good(world)

    def edit() -> None:
        commit_file(world, "src/leak.txt", f"# note\nkey = {aws()}\n", "add src/leak.txt")

    then(world, name, edit)
    out = run_check(world, name)
    assert "verdict: stop" in out
    assert reasons(out, "stop") == ["credential shape: src/leak.txt:2: an AWS access key id"]
    assert aws() not in out


# ---- T7: the gates --------------------------------------------------------------------------


def test_t7_check_sh_leg_5_runs_the_tree_scan_in_the_same_leg() -> None:
    """T7: leg 5 runs `hyper_scans.py secrets --tree worktree`; no sixth leg appears."""
    text = (REPO_ROOT / "dev" / "scripts" / "check.sh").read_text(encoding="utf-8")
    assert "hyper_scans.py" in text and "secrets --tree worktree" in text
    assert re.search(r"\[[0-9]/5\]", text)
    assert "[6/" not in text and "/6]" not in text
    assert text.index("release_export.py") < text.index("hyper_scans.py")


def test_t7_the_release_gate_has_the_secrets_step_after_openrig_contract() -> None:
    """Steps 1-11 keep their names and numbers; `secrets` is the twelfth (`licences` follows it)."""
    sys.path.insert(0, str(REPO_ROOT / "dev"))
    try:
        import release_export as rx
    finally:
        sys.path.remove(str(REPO_ROOT / "dev"))
    names = [name for name, _ in rx.STEPS]
    assert names[:11] == [
        "scan",
        "shape",
        "links",
        "messages",
        "clone",
        "check.sh",
        "ruff",
        "install-plain",
        "install-codegraph",
        "codegraph-live",
        "openrig-contract",
    ]
    assert names[11:] == ["secrets", "licences", "sbom"]


def gate_step(clone: Path | None):
    """Run the gate's `secrets` step on a clone; the outcome (the step reads only `run.clone`)."""
    sys.path.insert(0, str(REPO_ROOT / "dev"))
    try:
        import release_export as rx
    finally:
        sys.path.remove(str(REPO_ROOT / "dev"))
    out = rx.StepOutcome(12, "secrets")
    rx.step_secrets(SimpleNamespace(clone=clone), out)
    return out


def test_t7_the_gate_step_passes_a_clean_export_and_fails_on_a_hit(tmp_path: Path) -> None:
    """The step scans HEAD: PASS when clean; FAIL on a hit, with no value in its log."""
    top = make_repo(tmp_path)
    clean = gate_step(top)
    assert (clean.verdict, clean.exit_code) == ("PASS", "0"), clean
    (top / "leak.txt").write_text(f"k = {pypi()}\n", encoding="utf-8")
    git(top, "add", "leak.txt")
    git(top, "commit", "-q", "-m", "a token")
    found = gate_step(top)
    assert (found.verdict, found.exit_code) == ("FAIL", "1"), found
    assert "leak.txt:1: PyPI API token" in "\n".join(found.log)
    assert pypi() not in "\n".join(found.log) + found.note


def test_t7_the_gate_step_fails_when_it_cannot_tell(tmp_path: Path) -> None:
    """Not a repository, or no clone at all: a FAIL, never a pass."""
    bare = tmp_path / "plain"
    bare.mkdir()
    assert gate_step(bare).verdict == "FAIL"
    assert gate_step(None).verdict == "FAIL"


def test_b85_an_added_line_that_reads_like_a_file_header_is_not_one(tmp_path: Path) -> None:
    """An added `++ text` is `+++ text` in the diff; it must not rename the file (B85)."""
    walked = list(scans().added_lines(diff_of("++ not-a-name", f"next {aws()}")))
    assert walked == [("a.txt", 1, "++ not-a-name"), ("a.txt", 2, f"next {aws()}")]
    top = make_repo(tmp_path)
    (top / "e.txt").write_text(f"++ {aws()}\nnext {aws()}\n", encoding="utf-8")
    git(top, "add", "e.txt")
    done = run_scan(top, "secrets", "--staged")
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "e.txt:1: an AWS access key id",
        "e.txt:2: an AWS access key id",
    ]
    assert aws() not in done.stdout + done.stderr


def test_b85_a_header_is_read_after_a_hunk_ends_and_a_removed_line_is_no_header() -> None:
    """Two files and two hunks: the counts end each hunk, a `-` line moves no line number."""
    diff = (
        "diff --git a/one b/one\n--- a/one\n+++ b/one\n"
        "@@ -2 +2,2 @@\n-old\n+new\n+++ looks-like-a-header\n"
        "@@ -9,0 +11 @@\n+later\n"
        "diff --git a/two b/two\n--- a/two\n+++ b/two\n"
        "@@ -1 +1 @@\n--- removed\n+kept\n\\ No newline at end of file\n"
    )
    assert list(scans().added_lines(diff)) == [
        ("one", 2, "new"),
        ("one", 3, "++ looks-like-a-header"),
        ("one", 11, "later"),
        ("two", 1, "kept"),
    ]


def test_f3_the_no_newline_marker_between_a_removal_and_an_addition_ends_no_hunk() -> None:
    """`-old`, the marker, `+new`, `+key`: the marker is no context line (F3)."""
    diff = (
        "diff --git a/n.txt b/n.txt\n--- a/n.txt\n+++ b/n.txt\n"
        "@@ -1 +1,2 @@\n-old\n\\ No newline at end of file\n+new\n"
        f"+key = {aws()}\n"
    )
    assert list(scans().added_lines(diff)) == [("n.txt", 1, "new"), ("n.txt", 2, f"key = {aws()}")]
    assert he.credential_hits(diff) == ["n.txt:2: an AWS access key id"]


def test_f3_a_file_edited_after_a_last_line_with_no_newline_still_has_its_key_found(
    tmp_path: Path,
) -> None:
    """The common real case, through `secrets --staged`: the key is on the new last line (F3)."""
    top = make_repo(tmp_path)
    (top / "n.txt").write_bytes(b"last line, no newline")
    git(top, "add", "n.txt")
    git(top, "commit", "-q", "-m", "no newline")
    (top / "n.txt").write_text(f"last line, now ended\nkey = {aws()}\n", encoding="utf-8")
    git(top, "add", "n.txt")
    done = run_scan(top, "secrets", "--staged")
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == ["n.txt:2: an AWS access key id"]
    assert aws() not in done.stdout + done.stderr
