"""Tests of a remote job's payload: tree, archive, ledger extra, history (OPR.99.0.24.2).

Every repository is synthetic and built under tmp_path; nothing here reaches a runner.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path

import pytest

LEDGER = "spec/compiled/architecture.yml"
BUNDLE = ".hacf-runner/history.bundle"
TABLE = "[tool.hacf.runners.history]\n"
DECLARED = TABLE + 'refs = ["refs/tags/v*"]\npublished = "refs/remotes/origin/public/main"\n'
# A release export profile that publishes everything, as far as the payload reads it.
EXPORT = 'releases:\n  - version: "0.0.1"\nexclude: []\n'
# Built from fragments so this file holds no home root.
# The published repository's main, as a clone of it or HACF's own checkout tracks it.
PUBLISHED_MAIN = "refs/remotes/origin/main"
HOME_LITERAL = "/" + "home/" + "someone/notes"


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run git in `root` with a fixed identity and no host configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="a",
        GIT_AUTHOR_EMAIL="a@example.com",
        GIT_COMMITTER_NAME="a",
        GIT_COMMITTER_EMAIL="a@example.com",
    )
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, env=env, check=False
    )
    if check:
        assert done.returncode == 0, done.stderr
    return done


def write(root: Path, rel: str, text: str) -> Path:
    """Write one file of the repository."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def commit(root: Path, message: str, **files: str) -> str:
    """Write the files (`__` in a name is `/`), stage everything, commit; return the sha."""
    for name, text in files.items():
        write(root, name.replace("__", "/"), text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with one commit."""
    root = tmp_path / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    commit(root, "one", **{"a.txt": "alpha\n", "dir__b.txt": "beta\n"})
    return root


@pytest.fixture
def work(tmp_path: Path) -> Path:
    """The caller's private temp dir."""
    path = tmp_path / "work"
    path.mkdir()
    return path


def objects(root: Path) -> list[str]:
    """Every loose object and pack file under the repository's object dir."""
    base = root / ".git" / "objects"
    return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file())


def snapshot(root: Path) -> tuple[list[str], bytes, str]:
    """What a payload must not change: the objects, the index bytes and the refs."""
    index = root / ".git" / "index"
    refs = git(root, "for-each-ref").stdout
    return objects(root), index.read_bytes() if index.exists() else b"", refs


def members(path: Path) -> dict[str, tarfile.TarInfo]:
    """Members."""
    with tarfile.open(path) as tar:
        return {m.name: m for m in tar.getmembers()}


def content(path: Path, name: str) -> bytes:
    """Content."""
    with tarfile.open(path) as tar:
        return tar.extractfile(name).read()


def refusal(tool, call, *args) -> str:
    """Refusal."""
    with pytest.raises(tool.Refused) as caught:
        call(*args)
    return str(caught.value)


def publish(root: Path) -> None:
    """Make HEAD the published ref."""
    git(root, "update-ref", "refs/remotes/origin/public/main", "HEAD")


# ----------------------------------------------------------------------------------- the source


def test_source_root_is_the_work_tree_top_or_none(tool, repo, tmp_path) -> None:
    """Source root is the work tree top or none."""
    assert tool.source_root(repo / "dir") == repo.resolve()
    outside = tmp_path / "plain"
    outside.mkdir()
    assert tool.source_root(outside) is None
    assert tool.source_root(repo / ".git") is None


def test_inherited_git_variables_do_not_move_the_source(tool, repo, work, monkeypatch) -> None:
    """Inherited git variables do not move the source."""
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.setenv(name, str(work / "elsewhere"))
    assert tool.source_root(repo) == repo.resolve()
    tree, _ = tool.payload_tree(repo, work)
    assert tree == git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()


# ------------------------------------------------------------------------------------- the tree


def test_a_clean_head_ships_its_tree_and_writes_nothing(tool, repo, work) -> None:
    """A clean head ships its tree and writes nothing."""
    before = snapshot(repo)
    tree, head = tool.payload_tree(repo, work)
    assert head == git(repo, "rev-parse", "HEAD").stdout.strip()
    assert tree == git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    assert snapshot(repo) == before


def test_a_staged_change_ships_the_index_and_adds_no_object(tool, repo, work) -> None:
    """A staged change ships the index and adds no object."""
    write(repo, "a.txt", "alpha staged\n")
    write(repo, "dir/new/c.txt", "gamma\n")
    git(repo, "add", "-A")
    before = snapshot(repo)
    count = git(repo, "count-objects", "-v").stdout
    payload = tool.build_payload(repo, work)
    # The object-count proof: the same loose objects and packs, the same index and refs.
    assert snapshot(repo) == before
    assert git(repo, "count-objects", "-v").stdout == count
    assert payload.tree != git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    assert payload.sha == git(repo, "rev-parse", "HEAD").stdout.strip()
    assert content(payload.path, "a.txt") == b"alpha staged\n"
    assert content(payload.path, "dir/new/c.txt") == b"gamma\n"
    # The new tree is in the caller's temp dir only.
    assert git(repo, "cat-file", "-e", payload.tree, check=False).returncode != 0
    # The repository still writes its own tree afterwards.
    git(repo, "commit", "-q", "-m", "two")
    assert git(repo, "rev-parse", "HEAD^{tree}").stdout.strip() == payload.tree


def test_an_empty_repo_with_a_staged_file_has_no_sha(tool, tmp_path, work) -> None:
    """An empty repo with a staged file has no sha."""
    root = tmp_path / "young"
    root.mkdir()
    git(root, "init", "-q")
    write(root, "only.txt", "one\n")
    git(root, "add", "only.txt")
    before = snapshot(root)
    payload = tool.build_payload(root, work)
    assert payload.sha is None
    assert payload.repo == "young"
    assert content(payload.path, "only.txt") == b"one\n"
    assert snapshot(root) == before


@pytest.mark.parametrize(
    "change",
    [
        lambda root: write(root, "a.txt", "changed\n"),
        lambda root: write(root, "secret-name.txt", "new\n"),
        lambda root: (root / "a.txt").unlink(),
    ],
    ids=["unstaged", "untracked", "deleted"],
)
def test_an_unstaged_or_untracked_path_refuses_without_naming_it(tool, repo, work, change) -> None:
    """An unstaged or untracked path refuses without naming it."""
    change(repo)
    reason = refusal(tool, tool.payload_tree, repo, work)
    assert reason == "unstaged change or untracked file (1 paths); stage them or commit"


def test_a_staged_rename_is_not_miscounted(tool, repo, work) -> None:
    """A staged rename is not miscounted."""
    git(repo, "mv", "a.txt", "z.txt")
    payload = tool.build_payload(repo, work)
    assert "z.txt" in members(payload.path)
    assert "a.txt" not in members(payload.path)


def test_an_ignored_file_is_neither_shipped_nor_refused(tool, repo, work) -> None:
    """An ignored file is neither shipped nor refused."""
    commit(repo, "ignore", **{".gitignore": "*.log\n"})
    write(repo, "noise.log", "x\n")
    payload = tool.build_payload(repo, work)
    assert "noise.log" not in members(payload.path)


def test_the_private_test_records_never_ship(tool, repo, work) -> None:
    """The private test records never ship."""
    commit(
        repo,
        "private",
        **{
            "dev__tests__private_records__x.py": "x = 1\n",
            "dev__tests__fixtures__recorded-raw__y": "y\n",
            "dev__tests__kept.py": "z = 1\n",
        },
    )
    payload = tool.build_payload(repo, work)
    names = members(payload.path)
    assert "dev/tests/kept.py" in names
    assert not [n for n in names if "private_records" in n or "recorded-raw" in n]
    assert payload.files == len(names)


# ------------------------------------------------------------------------------ the ledger extra


def test_the_ledger_ships_as_a_checked_extra_for_hacf_only(tool, repo, work, tmp_path) -> None:
    """The ledger ships as a checked extra for hacf only."""
    commit(repo, "ignore", **{".gitignore": "spec/compiled/*\n"})
    write(repo, LEDGER, "nodes: []\n")
    other = tool.build_payload(repo, work)
    assert other.extra_sha is None
    assert LEDGER not in members(other.path)

    commit(repo, "hacf", **{"dev__release_export.yml": EXPORT})
    second = tmp_path / "second"
    second.mkdir()
    before = snapshot(repo)
    payload = tool.build_payload(repo, second)
    names = members(payload.path)
    assert payload.extra_sha == hashlib.sha256(b"nodes: []\n").hexdigest()
    assert content(payload.path, LEDGER) == b"nodes: []\n"
    for directory in ("spec", "spec/compiled"):
        assert names[directory].isdir() and names[directory].mtime == 0
    assert (names[LEDGER].mode, names[LEDGER].mtime) == (0o644, 0)
    assert payload.files == len(names)
    assert snapshot(repo) == before


def test_a_tracked_spec_dir_gets_no_second_member(tool, repo, work) -> None:
    """A tracked spec dir gets no second member."""
    commit(
        repo,
        "hacf",
        **{
            ".gitignore": "spec/compiled/*\n",
            "dev__release_export.yml": EXPORT,
            "spec__README.md": "s\n",
        },
    )
    write(repo, LEDGER, "nodes: []\n")
    payload = tool.build_payload(repo, work)
    with tarfile.open(payload.path) as tar:
        names = tar.getnames()
    assert names.count("spec") == 1
    assert names.count("spec/compiled") == 1


def test_a_ledger_that_is_a_link_refuses(tool, repo, work, tmp_path) -> None:
    """A ledger that is a link refuses."""
    commit(repo, "hacf", **{".gitignore": "spec/compiled/*\n", "dev__release_export.yml": EXPORT})
    outside = tmp_path / "outside.yml"
    outside.write_text("private: 1\n")
    (repo / "spec" / "compiled").mkdir(parents=True)
    (repo / LEDGER).symlink_to(outside)
    reason = refusal(tool, tool.build_payload, repo, work)
    assert reason == f"{LEDGER} is not a plain file in the work tree"


@pytest.mark.parametrize("name", [".hacf-runner/x", ".HACF-Runner/x", ".hacf-runner"])
def test_the_reserved_path_refuses(tool, repo, work, name) -> None:
    """The reserved path refuses."""
    write(repo, name, "x\n")
    git(repo, "add", "-A")
    reason = refusal(tool, tool.build_payload, repo, work)
    assert reason == "the tree uses the reserved path .hacf-runner/"


# --------------------------------------------------------------------------- the export profile

# P196: the rows of the latest release (0.0.2) decide; the last two do not cover it.
EXCLUDES = """\
releases:
  - version: "0.0.1"
  - version: "0.0.2"
exclude:
  - path: missions/
    reason: r
    versions: all
  - path: NOTES.md
    reason: r
    versions: ">=0.0.2"
  - path: deep/only/file
    reason: r
    versions: "0.0.2"
  - path: kept/
    reason: r
    versions: "<=0.0.1"
  - path: also[1].txt
    reason: r
    versions: "0.0.1"
"""
PRIVATE_TREE = {
    "missions__m__SPEC.md": "private\n",
    "NOTES.md": "private\n",
    "deep__only__file": "private\n",
    "kept__f": "published\n",
    "also[1].txt": "published\n",
    "sub__NOTES.md": "published\n",
}


def test_a_profiled_tree_ships_only_what_the_export_publishes(tool, repo, work) -> None:
    """A profiled tree ships only what the export publishes."""
    commit(repo, "hacf", **PRIVATE_TREE, **{"dev__release_export.yml": EXCLUDES})
    payload = tool.build_payload(repo, work)
    shipped = {name for name, member in members(payload.path).items() if not member.isdir()}
    assert shipped == {
        "a.txt",
        "dir/b.txt",
        "dev/release_export.yml",
        "kept/f",
        "also[1].txt",
        "sub/NOTES.md",
    }
    # No empty directory stands where an excluded tree was.
    assert not [n for n in members(payload.path) if n.split("/")[0] in ("missions", "deep")]


def test_a_tree_without_a_profile_keeps_everything(tool, repo, work) -> None:
    """A tree without a profile keeps everything."""
    commit(repo, "plain", **PRIVATE_TREE)
    names = members(tool.build_payload(repo, work).path)
    assert {"missions/m/SPEC.md", "NOTES.md", "deep/only/file", "kept/f"} <= set(names)


def test_the_profile_is_read_from_the_shipped_tree(tool, repo, work) -> None:
    """The profile is read from the shipped tree."""
    commit(repo, "hacf", **PRIVATE_TREE, **{"dev__release_export.yml": EXPORT})
    write(repo, "dev/release_export.yml", EXCLUDES)
    git(repo, "add", "-A")  # the index excludes; HEAD still publishes everything
    assert "NOTES.md" not in members(tool.build_payload(repo, work).path)


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "schema: x\n",
        "releases: []\nexclude: []\n",
        'releases:\n  - version: "0.0.1"\n',
        EXPORT.replace("exclude: []", "exclude:\n  - path: x\n"),
        EXPORT.replace("exclude: []", "exclude:\n  - path: 3\n    versions: all\n"),
        EXPORT.replace('"0.0.1"', "1"),
    ],
    ids=["no-yaml", "no-keys", "no-release", "no-exclude", "no-selector", "no-path", "no-version"],
)
def test_a_profile_that_cannot_be_read_refuses(tool, repo, work, text) -> None:
    """What is private is then unknown, so nothing ships."""
    commit(repo, "hacf", **{"dev__release_export.yml": text})
    reason = refusal(tool, tool.build_payload, repo, work)
    assert reason == "dev/release_export.yml: its exclude rows cannot be read"


def test_this_repositorys_profile_gives_the_exports_exclude_rows(tool, repo, work) -> None:
    """This repositorys profile gives the exports exclude rows."""
    from conftest import REPO_ROOT

    text = (REPO_ROOT / "dev" / "release_export.yml").read_text(encoding="utf-8")
    commit(repo, "real", **{"dev__release_export.yml": text})
    tree = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    paths = tool._export_excludes(repo, tree, tool._payload_env())
    assert {"missions/", "lore/", "SPEC.md", "dev/tests/private_records/"} <= set(paths)
    assert "dev/tests/engine/test_executors.py" not in paths  # a row for <=0.6.2 only


# ------------------------------------------------------------------------- the history bundle


def test_without_the_table_there_is_no_bundle(tool, repo, work) -> None:
    """Without the table there is no bundle."""
    commit(repo, "toml", **{"pyproject.toml": '[project]\nname = "p"\n'})
    payload = tool.build_payload(repo, work)
    assert (payload.history_sha, payload.history_blobs) == (None, None)
    assert BUNDLE not in members(payload.path)
    assert tool.history_bundle(repo, payload.tree, work) is None


def history_repo(root: Path) -> dict[str, str]:
    """Two published commits, an annotated and a light tag, and the declaration at HEAD."""
    first = commit(root, "old", **{"old.txt": "only in history\n"})
    git(root, "tag", "-a", "v1", "-m", "v1")
    (root / "old.txt").unlink()
    second = commit(root, "declare", **{"pyproject.toml": DECLARED})
    git(root, "tag", "v2")
    git(root, "tag", "other")
    publish(root)
    commit(root, "after publishing", **{"later.txt": "later\n"})
    return {"first": first, "second": second}


def test_published_tags_make_a_bundle_a_fresh_repo_can_fetch(tool, repo, work, tmp_path) -> None:
    """Published tags make a bundle a fresh repo can fetch."""
    shas = history_repo(repo)
    before = snapshot(repo)
    payload = tool.build_payload(repo, work)
    assert snapshot(repo) == before
    bundle = work / "history.bundle"
    assert payload.history_sha == hashlib.sha256(bundle.read_bytes()).hexdigest()
    names = members(payload.path)
    assert names[".hacf-runner"].isdir()
    assert (names[BUNDLE].mode, names[BUNDLE].mtime) == (0o644, 0)
    assert content(payload.path, BUNDLE) == bundle.read_bytes()
    assert payload.files == len(names)

    fresh = tmp_path / "fresh"
    fresh.mkdir()
    git(fresh, "init", "-q", "-b", "payload")
    commit(fresh, "payload", **{"x": "x\n"})
    git(fresh, "bundle", "verify", "-q", str(bundle))
    git(fresh, "fetch", "-q", "--no-write-fetch-head", str(bundle), "refs/tags/*:refs/tags/*")
    assert git(fresh, "tag").stdout.split() == ["v1", "v2"]
    assert git(fresh, "cat-file", "-t", "v1").stdout.strip() == "tag"  # still annotated
    assert git(fresh, "rev-parse", "v1^{commit}").stdout.strip() == shas["first"]
    assert git(fresh, "merge-base", "--is-ancestor", "v1", "v2", check=False).returncode == 0
    assert git(fresh, "show", "v1:old.txt").stdout == "only in history\n"

    with tarfile.open(payload.history_blobs) as tar:
        blobs = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
    assert blobs["old.txt"] == b"only in history\n"
    assert "later.txt" not in blobs


def test_history_bundle_returns_the_path_sha_and_commit_count(tool, repo, work) -> None:
    """History bundle returns the path sha and commit count."""
    history_repo(repo)
    tree = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    path, sha, commits = tool.history_bundle(repo, tree, work)
    assert path == work / "history.bundle"
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert commits == 3  # the fixture's first commit, "old" and "declare"


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (
            lambda root: git(root, "update-ref", "-d", "refs/remotes/origin/public/main"),
            "history: refs/remotes/origin/public/main not found",
        ),
        (
            lambda root: git(root, "tag", "v3"),
            "history: refs/tags/v3 is not on refs/remotes/origin/public/main",
        ),
        (
            lambda root: git(root, "tag", "-d", "v1", "v2"),
            "history: no ref matches",
        ),
        (
            lambda root: git(root, "tag", "v-tree", "HEAD^{tree}"),
            "history: refs/tags/v-tree is not on refs/remotes/origin/public/main",
        ),
    ],
    ids=["no-published", "off-published", "no-match", "not-a-commit"],
)
def test_the_published_check_refuses(tool, repo, work, setup, reason) -> None:
    """The published check refuses."""
    history_repo(repo)
    setup(repo)
    assert refusal(tool, tool.build_payload, repo, work) == reason


def test_a_replace_ref_cannot_pass_the_published_check(tool, repo, work) -> None:
    """A replace ref cannot pass the published check."""
    history_repo(repo)
    git(repo, "tag", "v3")  # HEAD is not published
    published = git(repo, "rev-parse", "refs/remotes/origin/public/main").stdout.strip()
    git(repo, "replace", published, git(repo, "rev-parse", "HEAD").stdout.strip())
    reason = refusal(tool, tool.build_payload, repo, work)
    assert reason == "history: refs/tags/v3 is not on refs/remotes/origin/public/main"


@pytest.mark.parametrize(
    ("text", "what"),
    [
        (TABLE + 'published = "refs/x"\n', "refs: expected a non-empty list of strings"),
        (TABLE + 'refs = []\npublished = "refs/x"\n', "refs: expected a non-empty list of strings"),
        (TABLE + 'refs = "refs/tags/v*"\npublished = "refs/x"\n',
         "refs: expected a non-empty list of strings"),
        (TABLE + 'refs = ["a"]\n', "published: expected a full ref name"),
        (TABLE + 'refs = ["a"]\npublished = "main"\n', "published: expected a full ref name"),
        (DECLARED + 'extra = "x"\n', "extra: unknown key"),
        (TABLE + "refs = [\n", "not valid TOML"),
    ],
)  # fmt: skip
def test_a_malformed_table_refuses(tool, repo, work, text, what) -> None:
    """A malformed table refuses."""
    commit(repo, "bad", **{"pyproject.toml": text})
    reason = refusal(tool, tool.build_payload, repo, work)
    assert reason == f"pyproject.toml: tool.hacf.runners.history: {what}"


def test_the_declaration_is_read_from_the_shipped_tree(tool, repo, work) -> None:
    """The declaration is read from the shipped tree."""
    history_repo(repo)
    write(repo, "pyproject.toml", "[project]\n")
    git(repo, "add", "-A")  # the index drops the table; HEAD still has it
    assert tool.build_payload(repo, work).history_sha is None


MINI_CASES = {
    "plain": DECLARED,
    "multi-line": (
        "# top\n[project]\nname = 'p'\n\n[tool.hacf.runners.history]  # why\n"
        "refs = [\n  'refs/tags/v*',  # tags\n  \"refs/hacf-history/*\",\n]\n"
        'published = "refs/remotes/origin/public/main" # the public branch\n'
        "\n[tool.other]\nrefs = 1\n"
    ),
    "absent": '[project]\nname = "p"\n[tool.hacf.runners.other]\nrefs = ["x"]\n',
}


@pytest.mark.parametrize("name", MINI_CASES)
def test_the_toml_fallback_reads_the_table_as_tomllib_does(tool, name) -> None:
    """Python 3.10 has no tomllib; its reader of the one table must give the same table."""
    expected = {
        "plain": {"refs": ["refs/tags/v*"], "published": "refs/remotes/origin/public/main"},
        "multi-line": {
            "refs": ["refs/tags/v*", "refs/hacf-history/*"],
            "published": "refs/remotes/origin/public/main",
        },
        "absent": None,
    }[name]
    assert tool._mini_toml_table(MINI_CASES[name], "tool.hacf.runners.history") == expected
    assert tool._toml_table(MINI_CASES[name], "tool.hacf.runners.history") == expected


@pytest.mark.parametrize(
    "body", ["refs = [\n", "refs = 3\n", 'refs = ["a" "b"]\n', "refs\n", 'a = "x" y\n']
)
def test_the_toml_fallback_rejects_what_it_cannot_read(tool, body) -> None:
    """The toml fallback rejects what it cannot read."""
    with pytest.raises(ValueError):
        tool._mini_toml_table(TABLE + body, "tool.hacf.runners.history")


def test_this_repository_declares_its_public_history(tool) -> None:
    """This repository declares its public history."""
    from conftest import REPO_ROOT

    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert tool._toml_table(text, "tool.hacf.runners.history") == {
        "refs": ["refs/tags/v*"],
        "published": "refs/remotes/origin/main",
    }


def test_this_repositorys_own_declaration_bundles_its_tags(tool, repo, work) -> None:
    """The declaration in this repository's pyproject.toml bundles tags on its published ref."""
    from conftest import REPO_ROOT

    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    table = tool._toml_table(text, "tool.hacf.runners.history")
    declared = TABLE + f"refs = {json.dumps(table['refs'])}\n"
    declared += f"published = {json.dumps(table['published'])}\n"
    commit(repo, "old", **{"old.txt": "only in history\n"})
    git(repo, "tag", "-a", "v1", "-m", "v1")
    commit(repo, "declare", **{"pyproject.toml": declared})
    git(repo, "tag", "-a", "v2", "-m", "v2")
    tree = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    git(repo, "update-ref", PUBLISHED_MAIN, "HEAD")
    bundle, _sha, commits = tool.history_bundle(repo, tree, work)
    assert bundle.is_file() and commits == 3  # the fixture's first commit, "old" and "declare"
    # The published ref at an unrelated commit refuses, naming that ref.
    unrelated = git(repo, "commit-tree", "-m", "x", "4b825dc642cb6eb9a060e54bf8d69288fbee4904")
    git(repo, "update-ref", PUBLISHED_MAIN, unrelated.stdout.strip())
    reason = refusal(tool, tool.history_bundle, repo, tree, work)
    assert reason.startswith("history: refs/tags/v")
    assert reason.endswith(f" is not on {PUBLISHED_MAIN}")


# ------------------------------------------------------------------------------------- the scan


@pytest.fixture
def digests(tmp_path, monkeypatch) -> Path:
    """A synthetic digest file, found through HACF_EXPORT_DIGESTS."""
    path = tmp_path / "digests"
    literal = b"zz-synthetic-private"
    path.write_text(
        f"window {hashlib.sha256(literal).hexdigest()} {len(literal)} syn-private strict\n"
    )
    monkeypatch.setenv("HACF_EXPORT_DIGESTS", str(path))
    return path


def test_the_scan_of_a_clean_payload_is_clean_and_base(tool, repo, work, digests) -> None:
    """The scan of a clean payload is clean and base."""
    report = tool.scan_payload(tool.build_payload(repo, work), repo)
    assert report == {"result": "clean", "profile": "base", "files": 2, "labels": []}


def test_a_literal_only_in_history_is_a_hit(tool, repo, work, digests) -> None:
    """A literal only in history is a hit."""
    commit(repo, "old", **{"old.txt": HOME_LITERAL + "\n"})
    (repo / "old.txt").unlink()
    commit(repo, "declare", **{"pyproject.toml": DECLARED})
    git(repo, "tag", "v1")
    commit(repo, "tag the old one", **{"x": "x\n"})
    git(repo, "tag", "-f", "v0", "HEAD~2")
    publish(repo)
    payload = tool.build_payload(repo, work)
    assert "old.txt" not in members(payload.path)
    report = tool.scan_payload(payload, repo)
    assert (report["result"], report["labels"]) == ("hit", ["home-dir"])
    assert HOME_LITERAL not in json.dumps(report)


def test_the_profile_is_passed_only_when_it_ships(tool, repo, work, digests, tmp_path) -> None:
    """The profile is passed only when it ships."""
    assert tool.scan_payload(tool.build_payload(repo, work), repo)["profile"] == "base"
    profile = (
        'required_digest_labels: []\nreleases:\n  - version: "0.0.1"\n'
        "exclude: []\nallowlist: []\n"
        "scan:\n  strict:\n"
        '    - label: home-dir\n      literal: "\\x2Fhome/"\n'
        '    - label: users-dir\n      literal: "\\x2FUsers/"\n'
        "  strict_keys: []\n  email_allowlist: []\n  advisory: []\n"
    )
    commit(repo, "hacf", **{"dev__release_export.yml": profile})
    second = tmp_path / "second"
    second.mkdir()
    report = tool.scan_payload(tool.build_payload(repo, second), repo)
    assert (report["result"], report["profile"]) == ("clean", "hacf")


@pytest.mark.parametrize(
    "script",
    [
        None,  # no scanner beside the tool
        "print('not json')",
        "import sys; sys.exit(2)",
        'import sys; print(\'{"result": "clean", "labels": []}\'); sys.exit(1)',
        "raise SystemExit(0)",
    ],
    ids=["missing", "not-json", "usage", "mismatch", "empty"],
)
def test_a_scanner_that_cannot_answer_is_unknown(tool, repo, work, tmp_path, script) -> None:
    """A scanner that cannot answer is unknown."""
    payload = tool.build_payload(repo, work)
    kit = tmp_path / "kit"
    kit.mkdir()
    if script is not None:
        (kit / "hacf-payload-scan.py").write_text(script + "\n")
    tool.__file__ = str(kit / "hacf-host.py")
    report = tool.scan_payload(payload, repo)
    assert report == {"result": "unknown", "profile": "base", "files": 0, "labels": []}
