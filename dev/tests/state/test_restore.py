"""`hacf-state.py restore` and `verify` (OPR.99.0.20.4).

Snapshots are made by `sync` under tmp_path with the real `age`, and published to a `file://` bare
repo by a plain `git push` from a scratch clone (standing in for slice 05). The crafted-tar tests
encrypt their own archives to the same recipient. No full key-like literal is written here.
"""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import io
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest
import yaml

from .conftest import RIG, Fixture
from .test_sync import AGE_MARKER, BODY_IDS, Snapshots, git, need, run

ROOT_NAMES = ("project", "hacf", "rigspec", "topology")
KEPT = {
    "project": ["spec/active/Draft.md", "spec/compiled/Mini.md", "spec/process/loop.md"],
    "hacf": ["current-run.md", "loops/one.md", "handoffs/h.md"],
    "rigspec": ["rig.yaml", "guidance/note.md"],
    "topology": ["LEARNED.md", "seats/a/RECAP.md"],
}
LEFT_OUT = {
    "hacf": [
        "briefs/secret-notes.md",
        "briefs/a-record.md",
        "briefs/big.md",
        "briefs/binary.md",
    ],
}
# What `restore` itself keeps in ~/.hacf/<rig> before any check can run.
OWN = ("state-repo", ".state.lock", ".state-staging")


class Restores(Snapshots):
    """A synced fixture rig, its bare remote, and ways to take the machine away."""

    def __init__(self, fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
        """Add one file of each kind, and a bare remote with no commit yet."""
        super().__init__(fix, monkeypatch)
        for root, names in KEPT.items():
            for rel in names:
                if not (getattr(fix, root) / rel).exists():
                    fix.put(root, rel, f"{root} {rel}\n")
        fix.put("hacf", "briefs/secret-notes.md", "denied by name\n")
        fix.put("hacf", "briefs/a-record.md", "denied as a record\n")
        fix.put("hacf", "briefs/big.md", "x\n" * (200 * 1024))
        fix.put("hacf", "briefs/binary.md", b"a\0b\n")
        self.bare = fix.base / "remote.git"
        assert run("git", "init", "-q", "--bare", "-b", "main", self.bare).returncode == 0
        self.url = f"file://{self.bare}"
        self.pushes = 0
        fix.rig.reply("ps --json", [])
        # The crafted snapshots' one good file: restore needs an approved rule that names it.
        fix.rig_entry(allow=[{"hacf": "crafted.md"}])
        self.approve()

    def push(self, repo: Path, ref: str) -> str:
        """Make `ref` of `repo` the remote's `main`, by a plain push."""
        git(repo, "push", "-q", "-f", self.url, f"{ref}:refs/heads/main")
        return git(self.bare, "rev-parse", "main")

    def publish_synced(self) -> str:
        """`sync`, then push the boundary from a scratch clone, which has none of the hooks."""
        assert self.init().returncode == 0
        done = self.sync()
        assert done.returncode == 0, done.stdout + done.stderr
        self.pushes += 1
        scratch = self.fix.base / f"scratch-{self.pushes}"
        assert run("git", "clone", "-q", self.checkout, scratch).returncode == 0
        return self.push(scratch, "refs/remotes/origin/boundaries")

    def publish_tar(self, data: bytes) -> str:
        """Encrypt `data` to the recipient and make it the remote's snapshot."""
        self.pushes += 1
        repo = self.fix.base / f"crafted-{self.pushes}"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        out = repo / "state.tar.age"
        done = run(need("age"), "-r", self.recipient, "-o", out, input=data)
        assert done.returncode == 0, done.stderr
        git(repo, "add", "--", "state.tar.age")
        git(repo, "commit", "-q", "-m", "crafted")
        return self.push(repo, "main")

    def originals(self) -> dict[str, bytes]:
        """`<root>/<rel>` -> bytes of every file that a snapshot takes."""
        return {
            f"{root}/{rel}": (getattr(self.fix, root) / rel).read_bytes()
            for root, names in KEPT.items()
            for rel in names
        }

    def wipe(self) -> None:
        """Remove every file a restore could write, and this rig's checkout."""
        for root, names in KEPT.items():
            for rel in names:
                (getattr(self.fix, root) / rel).unlink()
        for rel in LEFT_OUT["hacf"]:
            (self.fix.hacf / rel).unlink()
        if self.checkout.exists():
            shutil.rmtree(self.checkout)

    def restore(self, *args: str, source: str | None = None) -> subprocess.CompletedProcess:
        """Run `restore`."""
        return self.fix.cli(
            "restore",
            "--rig",
            RIG,
            "--from",
            source or self.url,
            "--identity",
            str(self.identity),
            *args,
        )

    def verify(self, *args: str) -> subprocess.CompletedProcess:
        """Run `verify`."""
        return self.fix.cli("verify", "--rig", RIG, "--identity", str(self.identity), *args)

    def files(self) -> dict[str, bytes]:
        """Every file in the four roots, but for what `restore` keeps for itself."""
        found = {}
        for root in ROOT_NAMES:
            base = getattr(self.fix, root)
            for path in sorted(base.rglob("*")):
                rel = path.relative_to(base)
                if rel.parts[0] in (".git", *OWN) or path.is_dir():
                    continue
                found[f"{root}/{rel}"] = path.read_bytes()
        return found

    def command(self, *args: str) -> list[str]:
        """The argv of a `restore`, for a test that drives the process itself."""
        head = [sys.executable, str(self.fix.tool), "restore", "--rig", RIG]
        return [*head, "--from", self.url, "--identity", str(self.identity), *args]


@pytest.fixture
def box(fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> Restores:
    """A fixture rig ready to sync and restore."""
    return Restores(fix, monkeypatch)


def make_tar(members: list[tuple]) -> bytes:
    """A tar.gz of (name, bytes) files and (name, tar type, link target) specials."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for member in members:
            info = tarfile.TarInfo(member[0])
            if len(member) == 2:
                info.size = len(member[1])
                tar.addfile(info, io.BytesIO(member[1]))
            else:
                info.type, info.linkname = member[1], member[2]
                tar.addfile(info)
    return gzip.compress(buffer.getvalue())


def sha(data: bytes) -> str:
    """The sha256 of `data`."""
    return hashlib.sha256(data).hexdigest()


def manifest_for(box: Restores, content: dict[str, bytes], **changes: object) -> dict:
    """A manifest listing `content` (`<root>/<rel>` -> bytes) that passes every check here."""
    return {
        "schema": "hacf.state.manifest/v2",
        "rig": RIG,
        "project_head": git(box.fix.project, "rev-parse", "HEAD"),
        "roots": {name: str(getattr(box.fix, name)) for name in ROOT_NAMES},
        "files": [
            {
                "root": name.split("/", 1)[0],
                "path": name.split("/", 1)[1],
                "sha256": sha(data),
                "size": len(data),
            }
            for name, data in content.items()
        ],
        "queue": {"native": False, "rows": []},
        **changes,
    }


GOOD = {"hacf/crafted.md": b"crafted\n"}


def crafted(box: Restores, extra: list[tuple] = (), listed: dict | None = None, **changes) -> str:
    """Publish a tar of one good file, its manifest and `extra` members."""
    files = GOOD if listed is None else listed
    manifest = json.dumps(manifest_for(box, files, **changes)).encode()
    members = [("MANIFEST.json", manifest), *GOOD.items(), *extra]
    return box.publish_tar(make_tar(members))


def assert_nothing_written(box: Restores, before: dict[str, bytes]) -> None:
    """No root changed, no queue copy, no plaintext left."""
    assert box.files() == before
    assert not (box.fix.hacf / "restored-queue").exists()
    assert not box.staging()


# ------------------------------------------------------------------------------------ D1


def test_d1_sync_publish_and_restore_into_a_second_home_round_trips_byte_for_byte(box) -> None:
    """D1 (local part): a second HOME and project at the same paths, then verify."""
    original = box.originals()
    box.publish_synced()
    fix = box.fix
    # Host A goes away; host B has the same paths, a fresh HOME and the project at its HEAD.
    kept = fix.base / "host-a"
    kept.mkdir()
    for name, path in (("home", fix.home), ("project", fix.project)):
        path.rename(kept / name)
    shutil.rmtree(fix.base / "specs")
    shutil.rmtree(fix.topology_root)
    fix.home.mkdir()
    assert run("git", "clone", "-q", kept / "project", fix.project).returncode == 0

    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    for name, data in original.items():
        root, rel = name.split("/", 1)
        assert (getattr(fix, root) / rel).read_bytes() == data, name
    for rel in LEFT_OUT["hacf"]:
        assert not (fix.hacf / rel).exists(), rel
    restored = {name for name in box.files() if not name.startswith("hacf/restored-queue/")}
    assert restored == set(original)
    assert f"verify: {len(original)} files, 0 mismatches" in done.stdout
    assert done.stdout.index("# Restore: ") < done.stdout.index("# Open work")
    queue = fix.hacf / "restored-queue"
    assert sorted(p.name for p in (queue / "rows").iterdir()) == [f"{i}.md" for i in BODY_IDS]
    assert (queue / "rows" / f"{BODY_IDS[0]}.md").read_bytes().endswith(b"second line\n")
    for path in (fix.hacf / "loops", queue, queue / "rows", fix.topology / "seats" / "a"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700, path
    assert not box.staging()
    again = box.verify("--live")
    assert (again.returncode, again.stdout.strip()) == (
        0,
        f"verify: {len(original)} files, 0 mismatches",
    )
    assert str(box.identity) not in done.stdout + done.stderr + again.stdout + again.stderr
    marker = AGE_MARKER.encode()
    assert all(marker not in p.read_bytes() for p in fix.home.rglob("*") if p.is_file())


def test_the_native_archive_is_copied_beside_the_rows(box) -> None:
    """MR 6: `queue/` goes to restored-queue/ whole."""
    manifest = manifest_for(box, GOOD)
    manifest["queue"]["native"] = True
    members = [("MANIFEST.json", json.dumps(manifest).encode()), *GOOD.items()]
    box.publish_tar(make_tar([*members, ("queue/native-archive", b"archive\n")]))
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.fix.hacf / "restored-queue" / "native-archive").read_bytes() == b"archive\n"


# ------------------------------------------------------------------------------------ MR 3


@pytest.mark.parametrize(
    ("changes", "shown"),
    [({"schema": "hacf.state.manifest/v1"}, "schema"), ({"rig": "other-rig"}, "rig")],
    ids=["schema", "rig"],
)
def test_a_foreign_manifest_exits_2_and_writes_nothing(box, changes, shown) -> None:
    """MR 3, first check."""
    box.wipe()
    crafted(box, **changes)
    before = box.files()
    done = box.restore()
    assert done.returncode == 2, done.stdout + done.stderr
    assert shown in done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize("root", ROOT_NAMES)
def test_a_root_that_resolves_elsewhere_exits_2_naming_the_root_only(box, root) -> None:
    """MR 3, second check."""
    box.wipe()
    elsewhere = box.fix.base / "elsewhere"
    manifest_roots = {name: str(getattr(box.fix, name)) for name in ROOT_NAMES}
    manifest_roots[root] = str(elsewhere / root)
    crafted(box, roots=manifest_roots)
    before = box.files()
    done = box.restore()
    assert done.returncode == 2, done.stdout + done.stderr
    assert f"root {root}" in done.stderr
    assert str(box.fix.base) not in done.stderr
    assert_nothing_written(box, before)
    assert not elsewhere.exists()


def test_a_rigspec_that_this_host_does_not_list_exits_2(box) -> None:
    """MR 3: a recorded rigspec must resolve here."""
    box.publish_synced()
    box.wipe()
    box.fix.rig.reply("specs ls --json", [])
    before = box.files()
    done = box.restore()
    assert done.returncode == 2 and "root rigspec" in done.stderr
    assert_nothing_written(box, before)


def test_a_rigspec_recorded_absent_is_not_checked(box) -> None:
    """MR 3: `absent` skips the rigspec check."""
    box.fix.rig.reply("specs ls --json", [])
    roots = {name: str(getattr(box.fix, name)) for name in ROOT_NAMES}
    crafted(box, roots={**roots, "rigspec": "absent"})
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr


def test_another_project_head_exits_2_and_writes_nothing(box) -> None:
    """MR 3, third check."""
    box.publish_synced()
    box.wipe()
    git(box.fix.project, "commit", "-q", "--allow-empty", "-m", "moved on")
    before = box.files()
    done = box.restore()
    assert done.returncode == 2 and "project_head" in done.stderr
    assert str(box.fix.project) not in done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize("status", ["running", "partial", "unheard-of"])
def test_a_rig_that_is_not_stopped_exits_2_and_writes_nothing(box, status) -> None:
    """MR 3, fourth check: only `stopped` (or not listed) lets a restore write."""
    box.publish_synced()
    box.wipe()
    box.fix.rig.reply("ps --json", [{"name": RIG, "rigName": RIG, "status": status}])
    before = box.files()
    done = box.restore()
    assert done.returncode == 2 and "running" in done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize(
    "reply",
    [{"stdout": "[]", "rc": 1}, {"stdout": "not json"}, {"stdout": '[{"name": "demo-rig"}]'}],
    ids=["failed", "not-json", "no-status"],
)
def test_an_unreadable_rig_listing_exits_2_and_writes_nothing(box, reply) -> None:
    """MR 3: unknown is not stopped."""
    box.publish_synced()
    box.wipe()
    box.fix.rig.reply("ps --json", reply.pop("stdout"), **reply)
    before = box.files()
    done = box.restore()
    assert done.returncode == 2, done.stdout + done.stderr
    assert_nothing_written(box, before)


def test_a_stopped_rig_and_another_running_rig_do_not_block(box) -> None:
    """MR 3: only this rig's rows count."""
    box.publish_synced()
    box.wipe()
    box.fix.rig.reply(
        "ps --json",
        [{"name": RIG, "status": "stopped"}, {"name": "other-rig", "status": "running"}],
    )
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr


# ------------------------------------------------------------------------------------ MR 4


@pytest.mark.parametrize(
    ("member", "reason"),
    [
        (("../x", b"up\n"), "unsafe name"),
        (("hacf/../../x", b"up\n"), "unsafe name"),
        (("/etc/x", b"absolute\n"), "unsafe name"),
        (("hacf/./crafted.md", b"another spelling\n"), "unsafe name"),
        (("hacf/link", tarfile.SYMTYPE, "/etc/passwd"), "not a regular file"),
        (("hacf/hard", tarfile.LNKTYPE, "hacf/crafted.md"), "not a regular file"),
        (("hacf/pipe", tarfile.FIFOTYPE, ""), "not a regular file"),
        (("hacf/device", tarfile.CHRTYPE, ""), "not a regular file"),
        (("hacf/dir", tarfile.DIRTYPE, ""), "not a regular file"),
        (("hacf/crafted.md", b"crafted\n"), "duplicate member"),
    ],
    ids=[
        "traversal-dotdot",
        "traversal-inside",
        "absolute",
        "dot-segment",
        "symlink",
        "hard-link",
        "fifo",
        "device",
        "directory",
        "duplicate",
    ],
)
def test_a_crafted_member_exits_6_and_writes_nothing(box, member, reason) -> None:
    """MR 4: refused by the tool's own checks, with the good member unwritten too."""
    # A link or a device is listed as an empty file, so only its type can refuse it.
    listed = dict(GOOD)
    if len(member) == 3:
        listed[member[0]] = b""
    crafted(box, extra=[member], listed=listed)
    before = box.files()
    done = box.restore()
    assert done.returncode == 6, done.stdout + done.stderr
    assert f"{reason}: {member[0]}" in done.stderr
    assert_nothing_written(box, before)
    assert not (box.fix.base / "x").exists() and not (box.fix.home / "x").exists()


@pytest.mark.parametrize(
    ("extra", "listed"),
    [
        ([("hacf/unlisted.md", b"not in the manifest\n")], None),
        ([("stray.md", b"no root\n")], None),
        ([("hacf/other.md", b"as sent\n")], {**GOOD, "hacf/other.md": b"as listed\n"}),
        ([], {**GOOD, "hacf/missing.md": b"never sent\n"}),
        ([("hacf/a", b"file\n"), ("hacf/a/b", b"below it\n")], "all"),
        ([("other/x.md", b"no such root\n")], {**GOOD, "other/x.md": b"no such root\n"}),
    ],
    ids=["unlisted", "no-root", "sha-mismatch", "missing", "file-under-file", "bad-root"],
)
def test_a_member_the_manifest_does_not_vouch_for_exits_6(box, extra, listed) -> None:
    """MR 4: listed, with a matching sha256, or nothing is written."""
    if listed == "all":
        listed = {**GOOD, **dict(extra)}
    crafted(box, extra=extra, listed=listed)
    before = box.files()
    done = box.restore()
    assert done.returncode == 6, done.stdout + done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize("which", ["row", "open-work"])
def test_a_companion_with_a_recorded_sha_that_differs_exits_6(box, which) -> None:
    """MR 4: a row body or OPEN-WORK.md the manifest hashes must match it."""
    queue = {
        "native": False,
        "rows": [{"id": "q1", "body": "queue/rows/q1.md", "sha256": sha(b"as listed\n")}],
        "open_work_sha256": sha(b"# Open work\n"),
    }
    row = b"changed\n" if which == "row" else b"as listed\n"
    table = b"changed\n" if which == "open-work" else b"# Open work\n"
    crafted(box, extra=[("queue/rows/q1.md", row), ("OPEN-WORK.md", table)], queue=queue)
    before = box.files()
    done = box.restore()
    assert done.returncode == 6, done.stdout + done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize(
    "data",
    [
        b"not a tar",
        make_tar([("hacf/crafted.md", b"crafted\n")]),
        make_tar([("MANIFEST.json", b"{")]),
    ],
    ids=["not-a-tar", "no-manifest", "bad-manifest"],
)
def test_a_snapshot_that_cannot_be_read_exits_6(box, data) -> None:
    """MR 4: no readable manifest, nothing written."""
    box.publish_tar(data)
    before = box.files()
    done = box.restore()
    assert done.returncode == 6, done.stdout + done.stderr
    assert "Traceback" not in done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize(
    "changes",
    [{"roots": []}, {"files": [{"root": "hacf"}]}, {"files": None}, {"queue": {"rows": [1]}}],
    ids=["roots-not-a-mapping", "file-without-path", "files-null", "row-not-a-mapping"],
)
def test_a_malformed_manifest_is_refused_without_a_traceback(box, changes) -> None:
    """MR 3 and 4: whatever its shape, nothing is written."""
    crafted(box, **changes)
    before = box.files()
    done = box.restore()
    assert done.returncode in (2, 6), done.stdout + done.stderr
    assert "Traceback" not in done.stderr
    assert_nothing_written(box, before)


# ------------------------------------------------------------------------------------ MR 5


def test_an_existing_different_file_is_refused_and_replaced_only_with_overwrite(box) -> None:
    """MR 5: the refusal lists the paths and writes nothing; identical files are left alone."""
    original = box.originals()
    box.publish_synced()
    box.wipe()
    box.fix.put("hacf", "loops/one.md", "mine\n")
    same = box.fix.put("topology", "LEARNED.md", original["topology/LEARNED.md"])
    os.utime(same, (1000, 1000))
    before = box.files()
    done = box.restore()
    assert done.returncode == 2, done.stdout + done.stderr
    assert "hacf/loops/one.md" in done.stderr and "topology/LEARNED.md" not in done.stderr
    assert_nothing_written(box, before)

    done = box.restore("--overwrite")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.fix.hacf / "loops/one.md").read_bytes() == original["hacf/loops/one.md"]
    assert same.stat().st_mtime == 1000
    assert not list(box.fix.base.rglob("*.hacf-restore.*"))


@pytest.mark.parametrize("what", ["linked-dir", "linked-file", "dir-in-place", "file-as-parent"])
def test_a_destination_that_would_leave_the_root_or_is_no_file_is_refused(box, what) -> None:
    """MR 5: a link or the wrong kind of entry is refused, even with --overwrite."""
    box.publish_synced()
    box.wipe()
    outside = box.fix.base / "outside"
    outside.mkdir()
    loops = box.fix.hacf / "loops"
    if what == "linked-dir":
        shutil.rmtree(loops)
        loops.symlink_to(outside)
    elif what == "linked-file":
        (outside / "target.md").write_text("target\n")
        (loops / "one.md").symlink_to(outside / "target.md")
    elif what == "dir-in-place":
        (loops / "one.md").mkdir()
    else:
        shutil.rmtree(loops)
        loops.write_text("a file\n")
    held = {p.name: p.read_bytes() for p in outside.iterdir()}
    done = box.restore("--overwrite")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "hacf/loops/one.md" in done.stderr
    assert {p.name: p.read_bytes() for p in outside.iterdir()} == held
    assert not (box.fix.hacf / "current-run.md").exists()
    assert not (box.fix.hacf / "restored-queue").exists()


# ------------------------------------------------------------------------------------ verify


def test_verify_checks_the_snapshot_and_counts_a_hand_edit_only_with_live(box) -> None:
    """MR 7."""
    box.publish_synced()
    box.wipe()
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    count = len(box.originals())
    (box.fix.hacf / "loops/one.md").write_text("hand edit\n")
    assert box.verify().stdout.strip() == f"verify: {count} files, 0 mismatches"
    done = box.verify("--live")
    assert done.returncode == 6
    assert done.stdout.strip() == f"verify: {count} files, 1 mismatches"
    assert "hacf/loops/one.md" in done.stderr
    (box.fix.hacf / "loops/one.md").unlink()
    (box.fix.rigspec / "rig.yaml").unlink()
    done = box.verify("--live")
    assert done.stdout.strip() == f"verify: {count} files, 2 mismatches"
    assert not box.staging()


def test_verify_reports_a_snapshot_whose_member_does_not_match(box) -> None:
    """MR 7: every member against the manifest."""
    crafted(box)
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    commit = crafted(box, extra=[("hacf/unlisted.md", b"extra\n")])
    git(box.checkout, "fetch", "-q", "origin")
    done = box.verify("--commit", commit)
    assert done.returncode == 6, done.stdout + done.stderr
    assert done.stdout.strip() == "verify: 1 files, 1 mismatches"
    assert box.verify().returncode == 6, "origin/main is the default"
    assert not box.staging()


def test_verify_without_a_checkout_or_a_snapshot_exits_2(box) -> None:
    """MR 7: nothing to verify is a usage error."""
    assert box.verify().returncode == 2
    assert not box.checkout.exists()
    assert box.init().returncode == 0
    done = box.verify()
    assert done.returncode == 2 and "origin/main" in done.stderr


# ------------------------------------------------------------------------------------ drill


def test_drill_restores_under_the_drill_root_while_the_rig_runs(box) -> None:
    """MR 8: the four roots are remapped, the running check alone is skipped, no live file moves."""
    original = box.originals()
    box.publish_synced()
    box.fix.rig.running(RIG)
    (box.fix.hacf / "loops/one.md").write_text("the live file, since edited\n")
    live = box.files()
    drill = box.fix.base / "drill"
    assert run("git", "clone", "-q", box.fix.project, drill / "project").returncode == 0
    shutil.rmtree(box.checkout)
    box.fix.rig.reply("specs ls --json", [])
    calls = len(box.fix.rig.calls)
    done = box.restore("--drill", "--drill-root", str(drill))
    assert done.returncode == 0, done.stdout + done.stderr
    for name, data in original.items():
        assert (drill / name).read_bytes() == data, name
    assert (drill / "hacf" / "restored-queue" / "rows").is_dir()
    assert f"verify: {len(original)} files, 0 mismatches" in done.stdout
    assert box.files() == live
    assert not (box.fix.hacf / "restored-queue").exists()
    assert len(box.fix.rig.calls) == calls, "a drill asks `rig` nothing"


def test_drill_still_checks_the_project_head(box) -> None:
    """MR 8: the HEAD check applies to <dir>/project."""
    box.publish_synced()
    drill = box.fix.base / "drill"
    (drill / "project").mkdir(parents=True)
    git(drill / "project", "init", "-q", "-b", "main")
    git(drill / "project", "commit", "-q", "--allow-empty", "-m", "unrelated")
    shutil.rmtree(box.checkout)
    done = box.restore("--drill", "--drill-root", str(drill))
    assert done.returncode == 2 and "project_head" in done.stderr
    assert sorted(p.name for p in drill.iterdir()) == ["project"]


@pytest.mark.parametrize("args", [("--drill-root", "somewhere"), ("--drill",)])
def test_drill_and_drill_root_go_together(box, args) -> None:
    """MR 8: `--drill-root` alone exits 2, and `--drill` needs a root."""
    done = box.restore(*args)
    assert done.returncode == 2 and "--drill" in done.stderr
    assert not box.checkout.exists()


# ------------------------------------------------------------------------------------ source


def test_a_checkout_of_the_same_origin_is_fetched_and_commit_picks_an_older_snapshot(box) -> None:
    """MR 1: fetch, `origin/main` by default, `--commit` otherwise."""
    old = box.publish_synced()
    box.wipe()
    assert box.restore().returncode == 0
    box.fix.put("hacf", "loops/one.md", "second\n")
    mine = box.fix.base / "mine"
    box.checkout.rename(mine)
    box.publish_synced()
    shutil.rmtree(box.checkout)
    mine.rename(box.checkout)
    (box.fix.hacf / "loops/one.md").unlink()
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.fix.hacf / "loops/one.md").read_text() == "second\n"
    done = box.restore("--commit", old, "--overwrite")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.fix.hacf / "loops/one.md").read_text() == "loop one\n"


def test_a_path_is_a_source_too(box) -> None:
    """MR 1: `--from` is a URL or a path."""
    crafted(box)
    done = box.restore(source=str(box.bare))
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.restore(source=str(box.bare)).returncode == 0


def test_a_checkout_of_another_origin_exits_2(box) -> None:
    """MR 1."""
    crafted(box)
    assert box.init().returncode == 0
    before = box.files()
    done = box.restore()
    assert done.returncode == 2 and "origin" in done.stderr
    assert_nothing_written(box, before)


@pytest.mark.parametrize("commit", ["main", "--all", "0" * 40])
def test_a_commit_that_is_no_known_sha_exits_2(box, commit) -> None:
    """MR 1: `--commit` takes a sha."""
    crafted(box)
    before = box.files()
    done = box.restore(f"--commit={commit}")
    assert done.returncode == 2, done.stdout + done.stderr
    assert_nothing_written(box, before)


def test_a_source_that_cannot_be_cloned_leaves_no_checkout(box) -> None:
    """MR 1: a failed clone is not a checkout."""
    done = box.restore(source=str(box.fix.base / "nothing-here.git"))
    assert done.returncode == 2
    assert not list(box.fix.hacf.glob("state-repo*"))


def test_exit_75_when_the_rig_lock_is_held(box) -> None:
    """Mission 5.3: one `hacf-state` per rig."""
    crafted(box)
    with open(box.fix.hacf / ".state.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert box.restore().returncode == 75
        assert box.verify().returncode == 75


def test_an_unmapped_rig_exits_2_and_makes_no_dir(box) -> None:
    """Mission 5.3."""
    done = box.fix.cli("restore", "--rig", "nobody", "--from", box.url, "--identity", "x")
    assert done.returncode == 2
    assert not (box.fix.home / ".hacf" / "nobody").exists()


# ------------------------------------------------------------------------------------ temp dir


@pytest.mark.parametrize("runtime", [True, False], ids=["xdg-runtime", "hacf-staging"])
def test_the_temp_dir_is_gone_after_success_and_failure(box, monkeypatch, runtime) -> None:
    """MR 2: deleted in a `finally`, also when `age` fails."""
    base = box.fix.base / "runtime"
    base.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(base) if runtime else "")

    def clean() -> bool:
        return not box.staging() and not list(base.iterdir())

    crafted(box)
    assert box.restore().returncode == 0 and clean()
    assert box.verify("--live").returncode == 0 and clean()
    wrong = box.fix.base / "keys" / "wrong.txt"
    assert run(need("age-keygen"), "-o", wrong).returncode == 0
    for verb in (["restore", "--from", box.url], ["verify"]):
        done = box.fix.cli(*verb, "--rig", RIG, "--identity", str(wrong))
        assert done.returncode == 2 and "age failed" in done.stderr, done.stderr
        assert str(wrong) not in done.stdout + done.stderr
        assert clean()
    crafted(box, extra=[("hacf/unlisted.md", b"extra\n")])
    assert box.restore().returncode == 6 and clean()


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP], ids=["sigterm", "sighup"])
def test_a_signal_during_restore_removes_the_private_temp_dir(box, monkeypatch, number) -> None:
    """MR 2: the temp dir is 0700 while it holds plaintext, and a kill removes it."""
    base = box.fix.base / "runtime"
    base.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(base))
    crafted(box)
    box.fix.rig.reply("ps --json", [], sleep=5)
    before = box.files()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    with subprocess.Popen(
        box.command(), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        deadline = time.monotonic() + 30
        while ["ps", "--json"] not in box.fix.rig.calls:
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        (staging,) = base.iterdir()
        assert stat.S_IMODE(staging.stat().st_mode) == 0o700
        assert list(staging.iterdir()), "the plaintext is in the temp dir"
        process.send_signal(number)
        process.communicate(timeout=30)
    assert process.returncode == 128 + number
    assert not list(base.iterdir())
    assert_nothing_written(box, before)


# ------------------------------------------------------------------------------------ the guard

WARNING = (
    "This block comes from the snapshot, which anyone holding the public recipient can make. "
    "Read it before you copy it into host.yml, above all allow and allow_exact. "
    "A .git path is refused whatever it says."
)
HEADING = "## The `state:` block of host.yml"


def forged(box: Restores, files: dict[str, bytes], **changes: object) -> str:
    """A consistent snapshot of the good file and `files`: only the guard can refuse it."""
    return crafted(box, extra=list(files.items()), listed={**GOOD, **files}, **changes)


def refused(box: Restores, *lines: str, args: tuple = ()) -> None:
    """`restore` exits 6 with each of `lines`, and writes nothing."""
    before = box.files()
    done = box.restore(*args)
    assert done.returncode == 6, done.stdout + done.stderr
    assert "Traceback" not in done.stderr
    assert "nothing written" in done.stderr
    for line in lines:
        assert line in done.stderr.splitlines(), done.stderr
    assert_nothing_written(box, before)
    assert not (box.fix.hacf / "crafted.md").exists()


@pytest.mark.parametrize("ruled", [False, True], ids=["unruled", "an-approved-rule-selects-it"])
@pytest.mark.parametrize(
    "name",
    [
        "project/.git/hooks/post-checkout",
        "project/.GIT/hooks/post-checkout",
        "project/spec/active/.Git/note.md",
    ],
    ids=["git", "upper-case", "below-an-allowed-dir"],
)
def test_a_git_member_is_refused_whatever_the_rules_say(box, name, ruled) -> None:
    """MR 3: any `.git` segment, in any case, before the rules."""
    if ruled:
        box.fix.rig_entry(allow=[{"hacf": "crafted.md"}, {"project": "**"}])
        box.approve()
    forged(box, {name: b"#!/bin/sh\n"})
    refused(box, f"a .git path segment: {name}")
    # `files()` leaves `.git` out, so the hook is looked for by name.
    assert not (box.fix.base / name).exists()


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        ("hacf/other/x.md", b"x\n", "no allow rule names it"),
        ("hacf/loops/x.bak.md", b"x\n", "denied"),
        ("hacf/loops/a-record.md", b"x\n", "denied"),
        ("hacf/briefs/big.md", b"x" * (256 * 1024 + 1), "over-cap"),
        ("hacf/briefs/nul.md", b"a\0b\n", "not-text"),
        ("hacf/briefs/latin.md", b"\xff\n", "not-text"),
    ],
    ids=["no-allow", "shipped-deny", "state-deny", "over-cap", "nul", "not-utf-8"],
)
def test_a_member_the_local_rules_would_not_select_is_refused(box, name, data, reason) -> None:
    """MR 3: allow, deny and caps are the local ones."""
    box.wipe()
    forged(box, {name: data})
    refused(box, f"{reason}: {name}")


def test_every_refusal_is_listed(box) -> None:
    """MR 3: all refusals are collected."""
    forged(box, {"hacf/other/x.md": b"x\n", "hacf/loops/x.bak.md": b"x\n"})
    refused(box, "no allow rule names it: hacf/other/x.md", "denied: hacf/loops/x.bak.md")


def test_members_over_the_total_cap_together_are_refused(box) -> None:
    """MR 3: `max_total_mb` over the members written to a root."""
    files = {f"hacf/briefs/{n:03}.md": b"x" * (256 * 1024) for n in range(81)}
    forged(box, files)
    refused(box, "over-cap: hacf/briefs/000.md", "over-cap: hacf/briefs/080.md")


def test_the_manifests_rules_are_never_read(box) -> None:
    """MR 1: a snapshot that allows everything changes nothing."""
    rules = {"allow": ["hacf: **"], "deny": [], "rig_allow": ["hacf: **"], "state_deny": []}
    forged(box, {"hacf/other/x.md": b"x\n"}, rules=rules)
    refused(box, "no allow rule names it: hacf/other/x.md")


@pytest.mark.parametrize("index", ["tracked", "removed-from-the-index"])
def test_a_ledger_the_project_tracks_is_refused(box, index) -> None:
    """MR 3: git tracks the ledger at `project_head`."""
    ledger = box.fix.put("project", "spec/compiled/architecture.yml", "nodes: []\n")
    git(box.fix.project, "add", "--", "spec/compiled/architecture.yml")
    git(box.fix.project, "commit", "-q", "-m", "ledger")
    if index != "tracked":
        git(box.fix.project, "rm", "-q", "--cached", "--", "spec/compiled/architecture.yml")
    ledger.unlink()
    forged(box, {"project/spec/compiled/architecture.yml": b"nodes: [forged]\n"})
    refused(box, "tracked: project/spec/compiled/architecture.yml")
    assert not ledger.exists()


def test_an_absolute_deny_is_matched_against_where_the_file_would_go(box) -> None:
    """MR 3: under `--drill` the target root is the drill's."""
    drill = box.fix.base / "drill"
    assert run("git", "clone", "-q", box.fix.project, drill / "project").returncode == 0
    box.fix.set(deny=["**/*record*", f"{drill}/hacf/crafted.md"])
    box.approve()
    crafted(box)
    refused(box, "denied: hacf/crafted.md", args=("--drill", "--drill-root", str(drill)))
    assert sorted(p.name for p in drill.iterdir()) == ["project"]


def test_an_allow_exact_records_file_is_restored(box) -> None:
    """MR 3: the records lift applies as in `select`."""
    box.fix.rig_entry(allow_exact=[{"hacf": "loops/a-record.md"}])
    box.approve()
    forged(box, {"hacf/loops/a-record.md": b"kept\n"})
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.fix.hacf / "loops/a-record.md").read_bytes() == b"kept\n"


@pytest.mark.parametrize("change", ["hash", "no-deny"])
@pytest.mark.parametrize("drill", [False, True], ids=["plain", "drill"])
def test_unapproved_local_rules_exit_4_and_nothing_is_cloned(box, change, drill) -> None:
    """MR 1: the approval check comes before the clone."""
    box.wipe()
    crafted(box)
    if change == "hash":
        box.fix.rig_entry(approved_rules_sha256="0" * 64)
        shown = "rules not approved"
    else:
        del box.fix.state["deny"]
        box.fix.save()
        shown = "state.deny missing"
    before = box.files()
    root = box.fix.base / "drill"
    done = box.restore(*(("--drill", "--drill-root", str(root)) if drill else ()))
    assert done.returncode == 4, done.stdout + done.stderr
    assert shown in done.stderr and "Traceback" not in done.stderr
    assert not box.checkout.exists() and not root.exists()
    assert_nothing_written(box, before)


def test_unapproved_local_rules_fetch_nothing_into_a_checkout(box) -> None:
    """MR 1: an existing checkout is not fetched either."""
    crafted(box)
    assert box.restore().returncode == 0
    seen = git(box.checkout, "rev-parse", "origin/main")
    forged(box, {"hacf/loops/new.md": b"new\n"})
    box.fix.rig_entry(approved_rules_sha256="0" * 64)
    before = box.files()
    done = box.restore()
    assert done.returncode == 4, done.stdout + done.stderr
    assert git(box.checkout, "rev-parse", "origin/main") == seen
    assert box.files() == before and not box.staging()


@pytest.mark.parametrize(
    "name",
    [
        "queue/other.md",
        "queue/rows",
        "queue/rows/sub/q1.md",
        "queue/rows/.hidden.md",
        "queue/rows/q1.txt",
        "queue/native-archive.old",
        "stray.md",
    ],
)
def test_an_unknown_companion_name_exits_6(box, name) -> None:
    """MR 4: only the fixed names."""
    crafted(box, extra=[(name, b"x\n")])
    refused(box)


def test_a_row_body_the_manifest_hashes_still_needs_a_queue_name(box) -> None:
    """MR 4: being hashed does not make a name known."""
    queue = {"native": False, "rows": [{"id": "q1", "body": "queue/x.md", "sha256": sha(b"x\n")}]}
    crafted(box, extra=[("queue/x.md", b"x\n")], queue=queue)
    refused(box, "not a companion name: queue/x.md")


def test_the_guard_and_select_agree_on_the_fixture_set(box) -> None:
    """MR 6: the same decision, file by file."""
    box.fix.put("hacf", "loops/kept-record.md", "lifted by allow_exact\n")
    box.fix.rig_entry(allow_exact=[{"hacf": "loops/kept-record.md"}])
    box.fix.put("project", "spec/compiled/architecture.yml", "nodes: []\n")
    git(box.fix.project, "add", "--", "spec/compiled/architecture.yml")
    git(box.fix.project, "commit", "-q", "-m", "ledger")
    head = git(box.fix.project, "rev-parse", "HEAD")
    tool = box.fix.load()
    rules = tool.effective_rules(tool.load_shipped(), box.fix.state, RIG)
    roots = {name: getattr(box.fix, name) for name in ROOT_NAMES}
    entries, allow = tool.select(roots, rules)
    seen = set()
    for entry in entries:
        got = tool._member_refusal(
            entry.root, roots[entry.root], entry.rel, entry.path.read_bytes(), rules, allow, head
        )
        assert got == entry.reason, entry.name
        seen.add(entry.reason)
    assert seen == {"", "denied", "over-cap", "not-text", "tracked"}


# ------------------------------------------------------------------------------------ show-state


def state_block(box: Restores) -> str:
    """The fenced `state:` block of the snapshot's RESTORE.md, as it is written."""
    text = box.members()["RESTORE.md"][1].decode()
    return text.split(f"{HEADING}\n")[1].split("```yaml\n")[1].split("\n```\n")[0]


def printed(box: Restores, block: str) -> str:
    """What `--show-state` prints for `block`."""
    tool = box.fix.load()
    state = yaml.safe_load(block)["state"]
    digest = tool.rules_hash(tool.effective_rules(tool.load_shipped(), state, RIG))
    return f"{block}\nlocal rules hash: {digest}\n{WARNING}\n"


def test_show_state_prints_the_block_hash_and_warning_and_writes_nothing(box) -> None:
    """MR 2: no approval check, no target check, no write."""
    box.publish_synced()
    block = state_block(box)
    box.wipe()
    box.fix.rig.running(RIG)
    git(box.fix.project, "commit", "-q", "--allow-empty", "-m", "moved on")
    box.fix.rig_entry(approved_rules_sha256="0" * 64)
    before = box.files()
    kept = {p.name for p in box.fix.hacf.iterdir()}
    done = box.restore("--show-state")
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == printed(box, block)
    assert_nothing_written(box, before)
    assert {p.name for p in box.fix.hacf.iterdir()} == kept | {"state-repo"}


def test_show_state_takes_an_older_commit(box) -> None:
    """MR 2: `--commit` as for `restore`."""
    old = box.publish_synced()
    block = state_block(box)
    shutil.rmtree(box.checkout)
    assert box.restore("--show-state").returncode == 0
    crafted(box)
    assert box.restore("--show-state").returncode == 6, "the newest one holds no block"
    done = box.restore("--show-state", "--commit", old)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == printed(box, block)


def test_a_fresh_machine_approves_from_show_state_and_then_restores(box) -> None:
    """MR 6: restore exits 4, then the printed block is written, then restore succeeds."""
    original = box.originals()
    box.publish_synced()
    box.wipe()
    fix = box.fix
    fix.home.rename(fix.base / "home-a")
    fix.hacf.mkdir(parents=True)
    bare_config = yaml.safe_dump({"projects": {RIG: str(fix.project)}})
    fix.config.write_text(bare_config, encoding="utf-8")
    assert box.restore().returncode == 4
    assert not box.checkout.exists()

    shown = box.restore("--show-state")
    assert shown.returncode == 0, shown.stdout + shown.stderr
    block, tail = shown.stdout.split("\nlocal rules hash: ")
    fix.config.write_text(f"{bare_config}{block}\n", encoding="utf-8")
    assert fix.rules_hash() == tail.split("\n")[0]
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    for name, data in original.items():
        root, rel = name.split("/", 1)
        assert (getattr(fix, root) / rel).read_bytes() == data, name


@pytest.mark.parametrize(
    "args",
    [
        ("--overwrite",),
        ("--take-lease",),
        ("--drill",),
        ("--drill-root", "somewhere"),
        ("--drill", "--drill-root", "somewhere"),
    ],
    ids=["overwrite", "take-lease", "drill", "drill-root", "both"],
)
def test_show_state_with_a_writing_flag_exits_2(box, args) -> None:
    """MR 2."""
    crafted(box)
    done = box.restore("--show-state", *args)
    assert done.returncode == 2 and "--show-state" in done.stderr, done.stderr
    assert done.stdout == "" and not box.checkout.exists()


def fenced(block: str) -> bytes:
    """A RESTORE.md holding `block`."""
    return f"# Restore\n\n{HEADING}\n\n```yaml\n{block}\n```\n".encode()


@pytest.mark.parametrize(
    "text",
    [
        None,
        b"# Restore\n",
        b"\xff\n",
        f"# Restore\n\n{HEADING}\n\n```yaml\nstate:\n  deny: []\n".encode(),
        fenced("state: [unclosed"),
        fenced("- a list"),
        fenced("state: 3"),
        fenced("state:\n  deny: []\nprojects:\n  x: /tmp/x"),
        fenced("state:\n  surprise: 1"),
        fenced("state:\n  deny: []  # shown\r  rigs: {}"),
        fenced("state:\n  deny: []  # ‮ reversed"),
        fenced("state: " + "[" * 5000),
    ],
    ids=[
        "no-restore-md",
        "no-block",
        "not-utf-8",
        "unclosed-fence",
        "bad-yaml",
        "a-list",
        "state-not-a-mapping",
        "another-top-level-key",
        "unknown-state-key",
        "carriage-return",
        "bidi-override",
        "too-deep",
    ],
)
def test_show_state_without_a_parsable_block_exits_6_printing_nothing(box, text) -> None:
    """MR 2: only a `state:` block is ever printed."""
    extra = [] if text is None else [("RESTORE.md", text)]
    crafted(box, extra=extra)
    before = box.files()
    done = box.restore("--show-state")
    assert done.returncode == 6, done.stdout + done.stderr
    assert done.stdout == "" and "state block" in done.stderr
    assert "Traceback" not in done.stderr and "surprise: 1" not in done.stderr
    assert_nothing_written(box, before)


def test_show_state_refuses_a_snapshot_with_a_member_that_may_not_be_extracted(box) -> None:
    """A duplicate RESTORE.md could show one block and mean another."""
    block = fenced("state:\n  deny: []")
    crafted(box, extra=[("RESTORE.md", block), ("RESTORE.md", block)])
    done = box.restore("--show-state")
    assert done.returncode == 6 and done.stdout == "", done.stderr
