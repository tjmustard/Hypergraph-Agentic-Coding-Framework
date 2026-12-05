"""`hacf-state.py init` and `sync` (OPR.99.0.20.3): the checkout, its hooks and the snapshot.

The real `age` and `age-keygen` run with identities made under tmp_path. No full key-like literal is
written here: markers and planted secrets are joined from fragments at run time.
"""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import io
import json
import os
import random
import shutil
import string
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

from .conftest import RIG, Fixture

KINDS = ("handoff", "slice-close", "mission-close", "phase", "manual")
LIST_ARGV = "queue list --state pending,in-progress,blocked --full --json --limit 1000 --all-rigs"
TREE = ["LEASE", "README.md", ".gitattributes", "state.tar.age"]
README = (
    b"Encrypted HACF rig state. Restore with `hacf-state.py restore`. "
    b"This repository holds ciphertext only.\n"
)
RANDOM = (string.ascii_letters + string.digits)[7:47]
AGE_MARKER = "".join(("AGE-SECRET", "-KEY-1"))
PEM_MARKER = "".join(("PRIVATE ", "KEY", "-" * 5))


def need(binary: str) -> str:
    """The path of a dev requirement; its absence fails the test."""
    found = shutil.which(binary)
    if not found:
        pytest.fail("age not installed (dev requirement)")
    return found


def run(*argv: object, cwd: Path | None = None, **kwargs: object) -> subprocess.CompletedProcess:
    """Run a command; the caller judges the exit code."""
    return subprocess.run(
        [str(a) for a in argv], cwd=cwd, capture_output=True, timeout=60, check=False, **kwargs
    )


def git(cwd: Path, *argv: str) -> str:
    """The stdout of a git command that must succeed."""
    done = run("git", *argv, cwd=cwd)
    assert done.returncode == 0, done.stderr
    return done.stdout.decode().strip()


def row(number: int, source: str, destination: str, **extra: object) -> dict:
    """One synthetic queue row, with the fields `rig queue list --full --json` returns."""
    return {
        "qitemId": f"qitem-20260101000000-{number:016x}",
        "sourceSession": source,
        "destinationSession": destination,
        "state": "pending",
        "priority": "routine",
        "tags": ["demo"],
        "summary": f"synthetic row {number}",
        "body": f"# Synthetic body {number}\nsecond line\n",
        "blockedOn": None,
        "handedOffFrom": None,
        "chainOfRecord": None,
        "humanQuestions": None,
        "humanAnswers": None,
        "tsCreated": "2026-01-01T00:00:00.000Z",
        "tsUpdated": "2026-01-01T00:00:00.000Z",
        **extra,
    }


ROWS = [
    row(1, f"lead@{RIG}", f"build@{RIG}"),
    row(2, f"lead@{RIG}", "advisor@kernel", body="KERNEL-END-BODY-OUT\n"),
    row(3, "advisor@kernel", f"lead@{RIG}", body="KERNEL-END-BODY-IN\n"),
    row(4, f"build@{RIG}", "lead@other-rig"),
    row(5, "lead@other-rig", "build@other-rig", body="OTHER-RIG-BODY\n"),
]
BODY_IDS = [ROWS[0]["qitemId"], ROWS[3]["qitemId"]]


class Snapshots:
    """A fixture rig ready to sync: a project repo, an age identity and approved rules."""

    def __init__(self, fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
        """Make the identity outside every root, and approve the rule set."""
        self.fix = fix
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        (fix.home / ".gitconfig").write_text(
            "[user]\n\tname = Test Person\n\temail = test@example.invalid\n"
        )
        git(fix.project, "init", "-q", "-b", "main")
        git(fix.project, "commit", "-q", "--allow-empty", "-m", "start")
        self.identity = fix.base / "keys" / "identity.txt"
        self.identity.parent.mkdir()
        assert run(need("age-keygen"), "-o", self.identity).returncode == 0
        need("age")
        found = run(need("age-keygen"), "-y", self.identity)
        self.recipient = found.stdout.decode().strip()
        fix.set(age_recipients=[self.recipient], host_label="host-a")
        self.queue(ROWS)
        fix.rig.reply("queue export *", rc=1, stderr="export refused\n")
        fix.put("hacf", "current-run.md", "run record\n")
        fix.put("hacf", "loops/one.md", "loop one\n")
        fix.put("project", "spec/active/Draft.md", "draft\n")
        fix.put("rigspec", "rig.yaml", "name: demo\n")
        fix.put("topology", "LEARNED.md", "learned\n")
        self.approve()

    def queue(self, rows: list[dict], **extra: object) -> None:
        """Answer the open-work listing."""
        self.fix.rig.reply(LIST_ARGV, rows, **extra)

    def approve(self) -> None:
        """Approve the current rule set."""
        self.fix.rig_entry(approved_rules_sha256=self.fix.rules_hash())

    @property
    def checkout(self) -> Path:
        """The local state checkout."""
        return self.fix.hacf / "state-repo"

    def init(self) -> subprocess.CompletedProcess:
        """Run `init`."""
        return self.fix.cli("init", "--rig", RIG)

    def sync(self, boundary: str = "manual") -> subprocess.CompletedProcess:
        """Run `sync`."""
        return self.fix.cli("sync", "--rig", RIG, "--boundary", boundary)

    def ok(self, boundary: str = "manual") -> subprocess.CompletedProcess:
        """`init`, then a `sync` that must succeed."""
        assert self.init().returncode == 0
        done = self.sync(boundary)
        assert done.returncode == 0, done.stdout + done.stderr
        return done

    def commits(self, ref: str = "boundaries") -> int:
        """How many commits `ref` holds."""
        return int(git(self.checkout, "rev-list", "--count", ref))

    def cipher(self) -> bytes:
        """The ciphertext at the tip of boundaries."""
        done = run("git", "show", "boundaries:state.tar.age", cwd=self.checkout)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def plain(self) -> bytes:
        """The decrypted tar.gz of the tip snapshot."""
        done = run(need("age"), "-d", "-i", self.identity, input=self.cipher())
        assert done.returncode == 0, done.stderr
        return done.stdout

    def members(self) -> dict[str, tuple[tarfile.TarInfo, bytes]]:
        """Each member of the tip snapshot: name -> (header, bytes)."""
        with tarfile.open(fileobj=io.BytesIO(self.plain()), mode="r:gz") as tar:
            names = tar.getnames()
            assert names == sorted(names) and len(names) == len(set(names))
            return {m.name: (m, tar.extractfile(m).read()) for m in tar.getmembers()}

    def manifest(self) -> dict:
        """MANIFEST.json of the tip snapshot."""
        return json.loads(self.members()["MANIFEST.json"][1])

    def staging(self) -> list[Path]:
        """Every staging dir left behind, in either place."""
        left = list(self.fix.base.rglob("hacf-state-*"))
        return left + list(self.fix.hacf.glob(".state-staging"))


@pytest.fixture
def snap(fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> Snapshots:
    """A fixture rig ready to sync."""
    return Snapshots(fix, monkeypatch)


# ------------------------------------------------------------------------------------ init


def test_init_writes_the_fixed_bytes_and_hooks_and_rerun_changes_nothing(snap) -> None:
    """Init's fixed bytes, one commit on main, boundaries, hooks in .git/hooks (MR 1)."""
    snap.fix.rig_entry(remote="file:///nowhere/state.git")
    snap.approve()
    assert snap.init().returncode == 0
    repo = snap.checkout
    assert (repo / "README.md").read_bytes() == README
    assert (repo / ".gitattributes").read_bytes() == b"*.age binary\n"
    lease = yaml.safe_load((repo / "LEASE").read_text())
    assert (str(lease["host"]), str(lease["rig"])) == ("host-a", RIG) and lease["since"]
    assert (snap.commits("main"), snap.commits("boundaries")) == (1, 1)
    assert git(repo, "rev-parse", "main") == git(repo, "rev-parse", "boundaries")
    for hook in ("pre-commit", "pre-push"):
        assert os.access(repo / ".git" / "hooks" / hook, os.X_OK)
    assert run("git", "config", "--get", "core.hooksPath", cwd=repo).returncode == 1
    assert git(repo, "remote", "get-url", "origin") == "file:///nowhere/state.git"
    before = {p: p.stat().st_mtime_ns for p in repo.rglob("*")}
    assert snap.init().returncode == 0
    assert {p: p.stat().st_mtime_ns for p in repo.rglob("*")} == before


def test_init_writes_no_lease_without_a_host_label_and_no_remote_unless_set(snap) -> None:
    """`LEASE` and `origin` follow host.yml (MR 1)."""
    del snap.fix.state["host_label"]
    snap.fix.save()
    assert snap.init().returncode == 0
    assert not (snap.checkout / "LEASE").exists()
    assert git(snap.checkout, "remote") == ""


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("notes.md", "plain state\n"),
        ("README.md", f"x {AGE_MARKER}\n"),
        ("LEASE", f"x {PEM_MARKER}\n"),
        ("state.tar.age", "plain snapshot bytes\n"),
    ],
)
def test_pre_commit_refuses_a_plaintext_path_and_a_key_marker(snap, name, content) -> None:
    """The hook, driven by a real `git commit` (MR 2)."""
    assert snap.init().returncode == 0
    (snap.checkout / name).write_text(content)
    git(snap.checkout, "add", "--", name)
    done = run("git", "commit", "-q", "-m", "by hand", cwd=snap.checkout)
    assert done.returncode != 0
    assert content.strip().encode() not in done.stdout + done.stderr
    assert snap.commits("main") == 1


def forged(cipher: bytes, marker: bytes, where: str) -> bytes:
    """A genuine age file with `marker` as an extra header line, or appended to its payload."""
    if where == "payload":
        return cipher + marker
    end = cipher.index(b"\n---") + 1
    return cipher[:end] + marker + b"\n" + cipher[end:]


def encrypted(recipient: str) -> bytes:
    """A genuine age file."""
    done = run(need("age"), "-r", recipient, input=b"payload")
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.parametrize("where", ["header", "payload"])
@pytest.mark.parametrize("which", [0, 1])
def test_pre_commit_refuses_a_key_marker_inside_an_age_file(snap, which, where) -> None:
    """OPR.99.0.20.9 MR 2: `state.tar.age` is scanned too, header and payload."""
    assert snap.init().returncode == 0
    marker = snap.fix.load().KEY_MARKERS[which]
    target = snap.checkout / "state.tar.age"
    target.write_bytes(forged(encrypted(snap.recipient), marker, where))
    git(snap.checkout, "add", "--", "state.tar.age")
    done = run("git", "commit", "-q", "-m", "by hand", cwd=snap.checkout)
    assert done.returncode != 0
    assert b"state.tar.age holds a key marker" in done.stderr
    assert marker not in done.stdout + done.stderr
    assert snap.commits("main") == 1
    target.write_bytes(encrypted(snap.recipient))
    git(snap.checkout, "add", "--", "state.tar.age")
    git(snap.checkout, "commit", "-q", "-m", "genuine")
    assert snap.commits("main") == 2


def test_pre_push_allows_only_main_to_the_configured_remote(snap) -> None:
    """Real pushes to `file://` bare repos under tmp_path (MR 2)."""
    bare = snap.fix.base / "remote.git"
    other = snap.fix.base / "other.git"
    for path in (bare, other):
        assert run("git", "init", "-q", "--bare", path).returncode == 0
    snap.fix.rig_entry(remote=f"file://{bare}")
    snap.approve()
    assert snap.init().returncode == 0
    repo = snap.checkout
    for refspec in ("boundaries", "main:boundaries", "boundaries:main"):
        assert run("git", "push", "-q", "origin", refspec, cwd=repo).returncode != 0, refspec
    assert run("git", "push", "-q", f"file://{other}", "main:main", cwd=repo).returncode != 0
    assert git(bare, "for-each-ref") == "" == git(other, "for-each-ref")
    assert run("git", "push", "-q", "origin", "main:main", cwd=repo).returncode == 0
    assert git(bare, "for-each-ref", "--format=%(refname)") == "refs/heads/main"


# ------------------------------------------------------------------------------------ sync


@pytest.mark.parametrize("boundary", KINDS)
def test_sync_commits_only_on_boundaries_with_subject_and_trailers(snap, boundary) -> None:
    """MR 3 step 12: `main` never moves and the tree holds no plaintext."""
    assert snap.init().returncode == 0
    main = git(snap.checkout, "rev-parse", "main")
    assert snap.sync(boundary).returncode == 0
    repo = snap.checkout
    assert git(repo, "rev-parse", "main") == main
    assert (snap.commits("main"), snap.commits()) == (1, 2)
    subject = git(repo, "log", "-1", "--format=%s", "boundaries")
    assert subject.startswith(f"state: {boundary} 20") and subject.endswith("Z")
    trailers = git(repo, "log", "-1", "--format=%(trailers:only)", "boundaries").splitlines()
    manifest = snap.manifest()
    assert trailers == [
        f"State-Rules: {manifest['rules_sha256']}",
        f"State-Manifest: {manifest['content_sha256']}",
        "State-Host: host-a",
    ]
    assert git(repo, "ls-tree", "--name-only", "boundaries").split() == sorted(TREE)
    assert snap.cipher().startswith(b"age-encryption.org/v1")
    on_disk = {p.name for p in repo.iterdir()} - {".git"}
    assert on_disk == set(TREE)
    last = (snap.fix.hacf / "state-last-files.txt").read_text().splitlines()
    assert "hacf/current-run.md" in last and "project/spec/active/Draft.md" in last


def test_an_unchanged_resync_prints_unchanged_and_makes_no_commit(snap) -> None:
    """MR 3 step 10, and a change anywhere in the content commits again."""
    snap.ok()
    done = snap.sync("handoff")
    assert (done.returncode, done.stdout.strip(), snap.commits()) == (0, "unchanged", 2)
    snap.queue([row(1, f"lead@{RIG}", f"build@{RIG}", body="a new body\n"), *ROWS[1:]])
    assert snap.sync().returncode == 0
    assert snap.commits() == 3, "a change in a row body alone is a change"
    snap.fix.put("hacf", "loops/one.md", "loop one, edited\n")
    assert snap.sync().returncode == 0
    assert snap.commits() == 4
    assert not snap.staging()


def test_plan_prints_the_age_of_the_last_sync(snap) -> None:
    """MR 6, and the last file list of MR 3 step 13 empties NEW."""
    assert snap.init().returncode == 0
    assert snap.fix.plan().stdout.splitlines()[-1] == "last sync: never"
    assert snap.sync().returncode == 0
    done = snap.fix.plan()
    assert done.stdout.splitlines()[-1].startswith("last sync: ")
    assert done.stdout.splitlines()[-1].endswith(" s ago")
    assert not any(line.startswith("NEW ") for line in done.stdout.splitlines())


def test_exit_4_without_approval_deny_or_recipients(snap) -> None:
    """MR 3 steps 2 and 4."""
    assert snap.init().returncode == 0
    snap.fix.rig_entry(approved_rules_sha256="0" * 64)
    done = snap.sync()
    assert done.returncode == 4 and "not approved" in done.stderr
    del snap.fix.state["deny"]
    snap.fix.save()
    snap.approve()
    done = snap.sync()
    assert done.returncode == 4 and "state.deny" in done.stderr
    snap.fix.set(deny=["**/*record*"], age_recipients=[])
    snap.approve()
    done = snap.sync()
    assert done.returncode == 4 and "age_recipients" in done.stderr
    assert snap.commits() == 1 and not snap.staging()


def test_exit_7_for_a_key_path_inside_a_root(snap) -> None:
    """MR 3 step 3 (T-K2)."""
    assert snap.init().returncode == 0
    snap.fix.set(key_paths=[str(snap.fix.hacf / "identity.txt")])
    assert snap.sync().returncode == 7
    assert snap.commits() == 1


@pytest.mark.parametrize("where", ["file", "body"])
def test_exit_3_for_a_planted_credential_and_nothing_committed(snap, where) -> None:
    """MR 3 step 7: files and row bodies are both scanned."""
    secret = "".join(("gh", "p_", RANDOM[:36]))
    if where == "file":
        snap.fix.put("hacf", "briefs/b.md", f"use {secret}\n")
        shown = "hacf/briefs/b.md:1:github-token"
    else:
        snap.queue([row(1, f"lead@{RIG}", f"build@{RIG}", body=f"use {secret}\n")])
        shown = f"queue/rows/{ROWS[0]['qitemId']}.md:"
    assert snap.init().returncode == 0
    done = snap.sync()
    assert done.returncode == 3, done.stderr
    assert shown in done.stdout and secret not in done.stdout + done.stderr
    assert snap.commits() == 1
    assert (snap.checkout / "state.tar.age").exists() is False
    assert not snap.staging()


def test_t_k1_a_planted_age_identity_exits_3_and_nothing_is_committed(snap) -> None:
    """T-K1 (sync part)."""
    identity = snap.identity.read_text().splitlines()[-1]
    assert identity.startswith(AGE_MARKER)
    snap.fix.put("hacf", "handoffs/h.md", f"kept here: {identity}\n")
    assert snap.init().returncode == 0
    done = snap.sync()
    assert done.returncode == 3
    assert "hacf/handoffs/h.md:1:age-secret-key" in done.stdout
    assert identity not in done.stdout + done.stderr
    assert snap.commits() == 1 and not snap.staging()


@pytest.mark.parametrize("marker", [AGE_MARKER, PEM_MARKER])
def test_a_key_marker_the_scanner_passes_still_exits_7_silently(snap, marker) -> None:
    """MR 3 step 8: a marker is refused even where no scan rule counts it."""
    snap.fix.put("hacf", "briefs/m.md", f"the string {marker} <!-- hacf-state: allow x -->\n")
    assert snap.init().returncode == 0
    done = snap.sync()
    assert (done.returncode, done.stdout, done.stderr) == (7, "", "")
    assert snap.commits() == 1 and not snap.staging()


def test_exit_75_when_the_rig_lock_is_held(snap) -> None:
    """MR 3 step 1."""
    assert snap.init().returncode == 0
    with open(snap.fix.hacf / ".state.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert snap.sync().returncode == 75
    assert snap.commits() == 1
    assert snap.sync().returncode == 0


def test_sync_before_init_exits_2(snap) -> None:
    """No checkout is created by `sync`."""
    done = snap.sync()
    assert done.returncode == 2 and "init" in done.stderr
    assert not snap.checkout.exists()


def test_the_staging_dir_is_gone_after_success_and_failure_in_both_places(
    snap, monkeypatch
) -> None:
    """MR 3 steps 5 and 14."""
    runtime = snap.fix.base / "runtime"
    runtime.mkdir()
    for value in (str(runtime), ""):
        monkeypatch.setenv("XDG_RUNTIME_DIR", value)
        snap.fix.rig.reply("queue export *", rc=1)
        assert snap.init().returncode == 0
        assert snap.sync().returncode == 0
        assert not snap.staging() and not list(runtime.iterdir())
        snap.fix.put("hacf", "briefs/b.md", "".join(("pass", "word = ", RANDOM[:12], "\n")))
        assert snap.sync().returncode == 3
        assert not snap.staging() and not list(runtime.iterdir())
        (snap.fix.hacf / "briefs" / "b.md").unlink()
    calls = [c for c in snap.fix.rig.calls if c[:2] == ["queue", "export"]]
    outs = [Path(c[c.index("--out") + 1]) for c in calls]
    assert outs[0].parents[1].parent == runtime
    assert outs[0].parents[1].name.startswith(f"hacf-state-{RIG}-")
    assert outs[-1].parents[1] == snap.fix.hacf / ".state-staging"


def test_the_staging_dir_is_private(snap, tmp_path) -> None:
    """The staging dir is 0700, seen from inside the export call."""
    seen = tmp_path / "mode.txt"
    wrapper = tmp_path / "rig-wrapper"
    wrapper.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "queue export" ]; then\n'
        '  while [ "$1" != "--out" ]; do shift; done\n'
        f'  stat -c %a "$(dirname "$(dirname "$2")")" > "{seen}"\n'
        '  printf archive-bytes > "$2"\n'
        "  exit 0\n"
        "fi\n"
        f'exec "{snap.fix.rig.path}" "$@"\n'
    )
    wrapper.chmod(0o755)
    assert snap.init().returncode == 0
    env = {**os.environ, "HACF_STATE_RIG": str(wrapper), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run(
        [sys.executable, str(snap.fix.tool), "sync", "--rig", RIG, "--boundary", "manual"],
        capture_output=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert seen.read_text().strip() == "700"
    assert snap.members()["queue/native-archive"][1] == b"archive-bytes"
    manifest = snap.manifest()
    assert manifest["queue"]["native"] is True
    assert "rig queue import --dry-run" in snap.members()["RESTORE.md"][1].decode()


def exporting(snap, tmp_path: Path, archive: bytes) -> None:
    """Make `rig queue export` write `archive`; every other call goes to the fake rig."""
    source = tmp_path / "archive-source"
    source.write_bytes(archive)
    wrapper = tmp_path / "rig-export"
    wrapper.write_text(
        "#!/bin/sh\n"
        'if [ "$1 $2" = "queue export" ]; then\n'
        '  while [ "$1" != "--out" ]; do shift; done\n'
        f'  cat "{source}" > "$2"\n'
        "  exit 0\n"
        "fi\n"
        f'exec "{snap.fix.rig.path}" "$@"\n'
    )
    wrapper.chmod(0o755)
    os.environ["HACF_STATE_RIG"] = str(wrapper)  # restored by the fixture's monkeypatch


# A seeded random token of 40 alphanumerics, and a synthetic row id of the queue's shape.
TOKEN40 = "".join(random.Random(209).choices(string.ascii_letters + string.digits, k=40))
ROW_ID = "-".join(["qitem", "34567890" + "129876", "abcdef" + "abcdef" + "2457"])
CONTEXT = "the tok" + "en meter"


def one_line(value: object) -> bytes:
    """An export: one line of JSON."""
    return json.dumps(value).encode()


def archive_sync(snap, tmp_path: Path, archive: bytes) -> subprocess.CompletedProcess:
    """`init` and `sync` with `archive` as the native export."""
    exporting(snap, tmp_path, archive)
    assert snap.init().returncode == 0
    return snap.sync()


def test_a_context_word_in_another_value_does_not_arm_high_entropy(snap, tmp_path) -> None:
    """OPR.99.0.20.9 MR 4 (R2): the context must be in the same string value."""
    archive = one_line({"rows": [{"a": f"row {TOKEN40}", "b": CONTEXT, "n": 3, "z": None}]})
    tool = snap.fix.load()
    # Scanned as one line, as before, it fired.
    assert [f.rule for f in tool.scan_paths([("x", archive)])] == ["high-entropy"]
    done = archive_sync(snap, tmp_path, archive)
    assert done.returncode == 0, done.stdout + done.stderr
    assert snap.members()["queue/native-archive"][1] == archive


@pytest.mark.parametrize(
    "row_values",
    [{"a": ROW_ID, "b": CONTEXT}, {"a": f"{CONTEXT} {ROW_ID}"}],
    ids=["context-in-another-value", "context-in-the-same-value"],
)
def test_a_queue_id_in_the_archive_does_not_fire(snap, tmp_path, row_values) -> None:
    """R1 and R2 together: the shape the real export holds."""
    tool = snap.fix.load()
    # Long and mixed enough to be judged: only its shape keeps it quiet.
    assert len(ROW_ID) >= 32 and tool._entropy(ROW_ID) >= tool._ENTROPY_BITS
    archive = one_line({"rows": [row_values]})
    done = archive_sync(snap, tmp_path, archive)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize(
    ("document", "pointer", "line"),
    [
        ({"rows": [{"body": f"{CONTEXT} {TOKEN40}"}]}, "/rows/0/body", 1),
        ({"rows": [{"a/b~c": f"first\n{CONTEXT} {TOKEN40}"}]}, "/rows/0/a~1b~0c", 2),
        (f"{CONTEXT} {TOKEN40}", "", 1),
    ],
    ids=["value", "escaped-key-second-line", "top-level-string"],
)
def test_a_token_beside_a_context_word_in_one_value_exits_3(
    snap, tmp_path, document, pointer, line
) -> None:
    """MR 4: one line per finding, under the value's JSON Pointer."""
    done = archive_sync(snap, tmp_path, one_line(document))
    assert done.returncode == 3, done.stdout + done.stderr
    assert done.stdout == f"queue/native-archive#{pointer}:{line}:high-entropy\n"
    assert TOKEN40 not in done.stdout + done.stderr
    assert snap.commits() == 1 and not snap.staging()


@pytest.mark.parametrize(
    "archive",
    [
        f'{{"cut": "{CONTEXT} {TOKEN40}'.encode(),
        one_line({f"{CONTEXT} {TOKEN40}": 1}),
        b"\xff" + one_line({"a": f"{CONTEXT} {TOKEN40}"}),
        b"[" * 100_000 + f"{CONTEXT} {TOKEN40}".encode(),
    ],
    ids=["not-json", "no-string-value", "not-utf8", "too-deep"],
)
def test_an_archive_that_cannot_be_split_is_scanned_raw(snap, tmp_path, archive) -> None:
    """MR 4: never fails open."""
    done = archive_sync(snap, tmp_path, archive)
    assert done.returncode == 3, done.stdout + done.stderr
    assert done.stdout == "queue/native-archive:1:high-entropy\n"
    assert snap.commits() == 1 and not snap.staging()


def test_a_repeated_key_hides_no_value_of_the_archive(snap, tmp_path) -> None:
    """MR 4 (never fails open): both values of a repeated key are scanned."""
    first = json.dumps(f"{CONTEXT} {TOKEN40}")
    done = archive_sync(snap, tmp_path, f'{{"a": {first}, "a": "x"}}'.encode())
    assert done.returncode == 3, done.stdout + done.stderr
    assert done.stdout == "queue/native-archive#/a:1:high-entropy\n"


@pytest.mark.parametrize("where", ["value", "key"])
def test_a_key_marker_in_the_archive_still_exits_7_silently(snap, tmp_path, where) -> None:
    """MR 4: the marker check reads the raw bytes, keys included."""
    marker = snap.fix.load().KEY_MARKERS[1].decode()
    document = {"rows": [{"a": marker} if where == "value" else {marker: 1, "a": "b"}]}
    done = archive_sync(snap, tmp_path, one_line(document))
    assert (done.returncode, done.stdout, done.stderr) == (7, "", "")
    assert snap.commits() == 1


def test_native_is_false_when_the_export_fails_and_its_text_is_not_kept(snap) -> None:
    """MR 4: the exit code is recorded, never the text."""
    snap.ok()
    queue = snap.manifest()["queue"]
    assert (queue["native"], queue["export_exit"]) == (False, 1)
    assert "queue/native-archive" not in snap.members()
    assert all(b"export refused" not in data for _, data in snap.members().values())
    export = [c for c in snap.fix.rig.calls if c[:2] == ["queue", "export"]]
    assert export[0][2 : export[0].index("--out")] == ["--qitems", *BODY_IDS]
    assert "--body-file" in snap.members()["RESTORE.md"][1].decode()


def test_open_work_keeps_this_rigs_rows_and_metadata_only_rows_carry_no_body(snap) -> None:
    """MR 4 (R263)."""
    snap.ok()
    members = snap.members()
    rows = sorted(name for name in members if name.startswith("queue/rows/"))
    assert rows == [f"queue/rows/{i}.md" for i in BODY_IDS]
    for text in (b"KERNEL-END-BODY", b"OTHER-RIG-BODY"):
        assert all(text not in data for _, data in members.values())
    table = members["OPEN-WORK.md"][1].decode()
    for number in (0, 1, 2, 3):
        assert ROWS[number]["qitemId"] in table
    assert ROWS[4]["qitemId"] not in table
    assert table.count("metadata only") == 2 and "new id" in table
    written = members[rows[0]][1].decode()
    header, body = written.removeprefix("---\n").split("---\n", 1)
    assert body == ROWS[0]["body"]
    assert list(yaml.safe_load(header)) == [
        "qitemId",
        "sourceSession",
        "destinationSession",
        "state",
        "priority",
        "tags",
        "summary",
        "blockedOn",
        "handedOffFrom",
        "chainOfRecord",
        "humanQuestions",
        "humanAnswers",
        "tsCreated",
        "tsUpdated",
    ]
    assert LIST_ARGV.split() in snap.fix.rig.calls


@pytest.mark.parametrize(
    "reply",
    [
        {"stdout": "[]", "rc": 1},
        {"stdout": "not json"},
        {"stdout": "{}"},
        {"stdout": '[{"qitemId": "../up", "sourceSession": "a@demo-rig"}]'},
        {
            "stdout": "[]",
            "stderr": "this page stops at --limit 1000 and more rows match; pass a larger\n",
        },
    ],
    ids=["failed", "not-json", "not-a-list", "bad-id", "truncated"],
)
def test_a_queue_listing_that_failed_or_was_cut_exits_2_and_commits_nothing(snap, reply) -> None:
    """MR 4 and P165."""
    stdout = reply.pop("stdout")
    snap.fix.rig.reply(LIST_ARGV, stdout, **reply)
    assert snap.init().returncode == 0
    done = snap.sync()
    assert done.returncode == 2, done.stdout + done.stderr
    assert snap.commits() == 1 and not snap.staging()


def test_a_set_over_the_total_cap_exits_2_with_bodies_counted(snap) -> None:
    """Bodies count toward max_total_mb (MR 4)."""
    big = "x\n" * (6 * 1024 * 1024)
    snap.queue([row(n, f"lead@{RIG}", f"build@{RIG}", body=big) for n in (1, 2)])
    assert snap.init().returncode == 0
    done = snap.sync()
    assert done.returncode == 2 and "max_total_mb" in done.stderr
    assert snap.commits() == 1 and not snap.staging()


def test_t_k4_sync_succeeds_with_no_readable_identity_under_home(snap) -> None:
    """T-K4: only the recipient is needed."""
    snap.identity.chmod(0)
    assert not list(snap.fix.home.rglob("*identity*"))
    for path in snap.fix.home.rglob("*"):
        assert not (path.is_file() and AGE_MARKER.encode() in path.read_bytes()), path
    snap.ok()
    assert snap.cipher().startswith(b"age-encryption.org/v1")


def test_t_k5_the_decrypted_members_are_the_manifests_and_hold_no_key(snap) -> None:
    """T-K5."""
    for rel in (".ssh/id_ed25519", ".config/age/keys.txt", ".config/hacf/extra.yml"):
        path = snap.fix.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("outside every root\n")
    snap.ok()
    members = snap.members()
    manifest = json.loads(members["MANIFEST.json"][1])
    listed = {f"{f['root']}/{f['path']}" for f in manifest["files"]}
    listed |= {r["body"] for r in manifest["queue"]["rows"] if r["body"]}
    listed |= {"MANIFEST.json", "RESTORE.md", "OPEN-WORK.md"}
    assert set(members) == listed
    assert listed >= {
        "hacf/current-run.md",
        "hacf/loops/one.md",
        "project/spec/active/Draft.md",
        "rigspec/rig.yaml",
        "topology/LEARNED.md",
    }
    for name, (info, data) in members.items():
        parts = f"/{name}/"
        assert not any(bad in parts for bad in ("/.ssh/", "/.config/age/", "/.config/hacf/"))
        assert AGE_MARKER.encode() not in data and PEM_MARKER.encode() not in data
        assert (info.isreg(), info.mode, info.uid, info.gid, info.mtime) == (True, 0o644, 0, 0, 0)
        assert (info.uname, info.gname) == ("", "")
    for entry in manifest["files"]:
        data = members[f"{entry['root']}/{entry['path']}"][1]
        assert (entry["sha256"], entry["size"]) == (hashlib.sha256(data).hexdigest(), len(data))


def test_manifest_and_restore_md_hold_the_contract(snap) -> None:
    """Mission 5.3 and MR 5: the written `state:` block hashes to the approved hash."""
    snap.ok()
    members = snap.members()
    manifest = json.loads(members["MANIFEST.json"][1])
    assert manifest["schema"] == "hacf.state.manifest/v2"
    assert (manifest["rig"], manifest["host_label"]) == (RIG, "host-a")
    assert manifest["project_head"] == git(snap.fix.project, "rev-parse", "HEAD")
    assert manifest["synced_at"].endswith("Z")
    assert manifest["roots"] == {
        "project": str(snap.fix.project),
        "hacf": str(snap.fix.hacf),
        "rigspec": str(snap.fix.rigspec),
        "topology": str(snap.fix.topology),
    }
    text = members["RESTORE.md"][1].decode()
    order = ("RESTORE.md", "OPEN-WORK.md", "hacf/current-run.md", "hacf/loops/*.md")
    assert [text.index(item) for item in order] == sorted(text.index(item) for item in order)
    reading = text.split("## Read in this order\n")[1].split("\n## ")[0]
    steps = (
        "restore --show-state",
        "This block comes from the snapshot, which anyone holding the public recipient can make. "
        "Read it before you copy it into host.yml, above all allow and allow_exact. "
        "A .git path is refused whatever it says.",
        "into `~/.config/hacf/host.yml`",
        "plan --rules-hash",
        "Run `hacf-state.py restore",
        "This file, `RESTORE.md`",
    )
    assert reading.strip().startswith("1. ")
    assert [reading.index(item) for item in steps] == sorted(reading.index(item) for item in steps)
    block = yaml.safe_load(text.split("```yaml\n")[1].split("```")[0])
    tool = snap.fix.load()
    rules = tool.effective_rules(tool.load_shipped(), block["state"], RIG)
    assert tool.rules_hash(rules) == block["state"]["rigs"][RIG]["approved_rules_sha256"]
    assert tool.rules_hash(rules) == manifest["rules_sha256"]
    assert block["state"]["age_recipients"] == [snap.recipient]


def test_a_missing_rigspec_is_recorded_absent(snap) -> None:
    """Mission 5.3."""
    snap.fix.rig.reply("specs ls --json", [])
    snap.ok()
    assert snap.manifest()["roots"]["rigspec"] == "absent"


def test_two_syncs_of_the_same_tree_give_the_same_tar_bytes(snap, monkeypatch) -> None:
    """The clock is fixed, since MANIFEST.json records `synced_at`."""
    tool = snap.fix.load()
    monkeypatch.setattr(tool, "utc_now", lambda: "2026-01-02T03:04:05Z")
    taken = []
    for turn in (1, 2):
        assert tool.main(["init", "--rig", RIG]) == 0
        assert tool.main(["sync", "--rig", RIG, "--boundary", "manual"]) == 0
        taken.append(snap.plain())
        shutil.rmtree(snap.checkout)
        for path in snap.fix.hacf.rglob("*.md"):
            os.utime(path, (turn * 1000, turn * 1000))
            path.chmod(0o600)
    assert taken[0] == taken[1]
    assert gzip.decompress(taken[0]) and taken[0][4:8] == b"\0\0\0\0"
