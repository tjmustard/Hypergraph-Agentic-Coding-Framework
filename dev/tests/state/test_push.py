"""`hacf-state.py push`, `push --check` and `restore --take-lease` (OPR.99.0.20.5).

Hosts A and B are two HOMEs that take turns at one path, since a restore writes to the recorded
paths only; each keeps its own state checkout of one `file://` bare repo. No test reaches a network
host or a real remote. No full key-like literal is written here.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from .conftest import RIG, TOOL, Fixture
from .test_restore import Restores
from .test_sync import AGE_MARKER, PEM_MARKER, forged, git, need, run

SSH_REMOTE = "ssh://git@state.example.invalid/state.git"
LEASE_B = "LEASE HELD BY host-b"


class Hosts(Restores):
    """The synced fixture rig of the restore tests, with the push settings and two hosts."""

    def __init__(self, fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
        """Configure the bare repo as the remote, and start as host A."""
        super().__init__(fix, monkeypatch)
        self.monkeypatch = monkeypatch
        self.deploy_key = fix.base / "keys" / "deploy-key"
        self.deploy_key.write_text("not a key\n", encoding="utf-8")
        fix.rig_entry(remote=self.url, deploy_key=str(self.deploy_key))
        self.host = "a"

    def use(self, name: str) -> None:
        """Make host `name` the one at the HOME path, with its label."""
        if name != self.host:
            parked = self.fix.base / f"home-{self.host}"
            self.fix.home.rename(parked)
            wanted = self.fix.base / f"home-{name}"
            if wanted.exists():
                wanted.rename(self.fix.home)
            else:
                self.fix.hacf.mkdir(parents=True)
                shutil.copy(parked / ".gitconfig", self.fix.home / ".gitconfig")
            self.host = name
        self.fix.set(host_label=f"host-{name}")

    def push_state(self, *args: str) -> subprocess.CompletedProcess:
        """Run `push`."""
        return self.fix.cli("push", "--rig", RIG, *args)

    def pushed(self) -> str:
        """A `push` that must succeed; the remote's `main` after it."""
        done = self.push_state()
        assert done.returncode == 0, done.stdout + done.stderr
        return self.remote_main()

    def start_a(self) -> str:
        """Host A: init, sync and the first push."""
        self.ok()
        return self.pushed()

    def take_lease(self, *args: str) -> subprocess.CompletedProcess:
        """Run `restore --take-lease`."""
        return self.restore("--take-lease", *args)

    def change(self, text: str) -> None:
        """Change one file of the set and sync it."""
        self.fix.put("hacf", "loops/one.md", f"{text}\n")
        done = self.sync()
        assert done.returncode == 0, done.stdout + done.stderr

    def remote_main(self) -> str:
        """The remote's `main`."""
        return git(self.bare, "rev-parse", "main")

    def ref(self, name: str) -> str:
        """One ref of the local checkout."""
        return git(self.checkout, "rev-parse", name)

    def remote_refs(self) -> list[str]:
        """Every ref of the remote."""
        return git(self.bare, "for-each-ref", "--format=%(refname)").split()

    def merges(self) -> list[str]:
        """Every merge commit of the remote and of the checkout."""
        return [
            sha
            for repo in (self.bare, self.checkout)
            for sha in git(repo, "rev-list", "--merges", "--all").split()
        ]

    def lease_host(self, repo: Path, rev: str = "main") -> str:
        """The host `rev:LEASE` of `repo` names."""
        return yaml.safe_load(git(repo, "show", f"{rev}:LEASE"))["host"]

    def age_file(self, *recipients: str, data: bytes = b"payload") -> bytes:
        """`data` encrypted to the recipients (by default the approved one)."""
        argv = [part for r in recipients or (self.recipient,) for part in ("-r", r)]
        done = run(need("age"), *argv, input=data)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def second_recipient(self) -> str:
        """A recipient that is not approved."""
        identity = self.fix.base / "keys" / "other.txt"
        assert run(need("age-keygen"), "-o", identity).returncode == 0
        return run(need("age-keygen"), "-y", identity).stdout.decode().strip()

    def plant(
        self,
        files: dict[str, bytes],
        message: str | None = None,
        *,
        ref: str = "main",
        repo: Path | None = None,
        parents: tuple[str, ...] = (),
    ) -> str:
        """Commit `files` over `ref` with plumbing, as something that runs no hook would."""
        repo = repo or self.checkout
        tree = {}
        for line in git(repo, "ls-tree", ref).splitlines():
            meta, name = line.split("\t")
            tree[name] = meta
        for name, data in files.items():
            done = run("git", "hash-object", "-w", "--stdin", cwd=repo, input=data)
            assert done.returncode == 0, done.stderr
            tree[name] = f"100644 blob {done.stdout.decode().strip()}"
        listing = "".join(f"{meta}\t{name}\n" for name, meta in tree.items()).encode()
        done = run("git", "mktree", cwd=repo, input=listing)
        assert done.returncode == 0, done.stderr
        heads = [
            arg for parent in (ref, *parents) for arg in ("-p", git(repo, "rev-parse", parent))
        ]
        message = message if message is not None else self.good_message()
        made = run(
            "git",
            "commit-tree",
            done.stdout.decode().strip(),
            *heads,
            "-F",
            "-",
            cwd=repo,
            input=message.encode(),
        )
        assert made.returncode == 0, made.stderr
        commit = made.stdout.decode().strip()
        git(repo, "update-ref", f"refs/heads/{ref}", commit)
        return commit

    def good_message(self, digest: str | None = None) -> str:
        """A commit message with the trailers `sync` writes."""
        return f"state: manual x\n\nState-Rules: {digest or self.fix.rules_hash()}\n"

    def scratch(self, name: str = "scratch") -> Path:
        """A plain clone of the remote, which has none of the hooks."""
        path = self.fix.base / name
        assert run("git", "clone", "-q", self.url, path).returncode == 0
        return path

    def script(self, path: Path, body: str) -> Path:
        """An executable shell script."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def shadow(self, name: str, body: str) -> None:
        """Put a fake `name` first on PATH."""
        self.script(self.fix.base / "shadow" / name, body)
        self.monkeypatch.setenv(
            "PATH", f"{self.fix.base / 'shadow'}{os.pathsep}{os.environ['PATH']}"
        )


@pytest.fixture
def hosts(fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> Hosts:
    """Two hosts around one bare repo, standing as host A."""
    return Hosts(fix, monkeypatch)


# ------------------------------------------------------------------------------------ push


def test_one_main_commit_per_push_carries_the_newest_tree_and_no_boundary_commit(hosts) -> None:
    """MR 1.5, 1.10: init's commit plus one, `main` only."""
    hosts.ok()
    hosts.change("second")
    hosts.change("third")
    boundaries = git(hosts.checkout, "rev-list", "main..boundaries").split()
    assert len(boundaries) == 3
    before = hosts.ref("main")
    head = hosts.pushed()
    assert hosts.remote_refs() == ["refs/heads/main"]
    assert git(hosts.bare, "rev-list", "main").split() == [head, before]
    assert git(hosts.bare, "rev-parse", "main^{tree}") == hosts.ref("boundaries^{tree}")
    assert git(hosts.bare, "log", "-1", "--format=%B") == git(
        hosts.checkout, "log", "-1", "--format=%B", "boundaries"
    )
    for sha in boundaries:
        assert run("git", "cat-file", "-e", sha, cwd=hosts.bare).returncode != 0
    again = hosts.push_state()
    assert (again.returncode, again.stdout.strip()) == (0, "push: nothing to push")
    assert hosts.remote_main() == head
    hosts.change("fourth")
    assert git(hosts.bare, "rev-list", "--count", hosts.pushed()) == "3"


def test_push_after_a_take_lease_elsewhere_is_exit_5_lease_held_by(hosts) -> None:
    """MR 1.7: B's take-lease, then A's push; and A's next sync warns (MR 4)."""
    hosts.start_a()
    hosts.use("b")
    done = hosts.take_lease()
    assert done.returncode == 0, done.stdout + done.stderr
    held = hosts.remote_main()
    assert hosts.lease_host(hosts.bare) == "host-b"
    hosts.use("a")
    hosts.change("after the take-over")
    main = hosts.ref("main")
    refused = hosts.push_state()
    assert (refused.returncode, refused.stderr.strip()) == (5, LEASE_B)
    assert (hosts.remote_main(), hosts.ref("main")) == (held, main)
    assert not hosts.merges()
    warned = hosts.sync()
    assert "warning: remote LEASE held by host-b" in warned.stdout, warned.stderr
    assert warned.returncode == 0


def test_a_moved_remote_is_exit_5_not_a_fast_forward_and_main_stays(hosts) -> None:
    """MR 1.8: another commit on the remote that leaves the lease alone."""
    hosts.start_a()
    other = hosts.scratch()
    hosts.plant({"state.tar.age": hosts.age_file()}, repo=other)
    git(other, "push", "-q", "origin", "main")
    moved = hosts.remote_main()
    hosts.change("mine")
    main = hosts.ref("main")
    refused = hosts.push_state()
    assert (refused.returncode, refused.stderr.strip()) == (5, "NOT A FAST-FORWARD")
    assert (hosts.remote_main(), hosts.ref("main")) == (moved, main)
    assert not hosts.merges()


def test_a_race_between_the_check_and_the_push_is_exit_5(hosts) -> None:
    """MR 1.10: the remote moves after the fetch, so git rejects the push."""
    hosts.start_a()
    other = hosts.scratch()
    hosts.plant({"state.tar.age": hosts.age_file()}, repo=other)
    hosts.script(
        hosts.checkout / ".git" / "hooks" / "pre-push",
        f"env -u GIT_DIR git -C '{other}' push -q origin main >&2",
    )
    hosts.change("mine")
    refused = hosts.push_state()
    assert refused.returncode == 5, refused.stdout + refused.stderr
    assert "PUSH REJECTED" in refused.stderr
    assert hosts.remote_main() == git(other, "rev-parse", "main")
    assert not hosts.merges()


def test_a_remote_that_refuses_the_push_is_exit_5_and_a_later_push_works(hosts) -> None:
    """MR 1.10: branch protection's answer."""
    first = hosts.start_a()
    hook = hosts.script(hosts.bare / "hooks" / "pre-receive", "exit 1")
    hosts.change("mine")
    refused = hosts.push_state()
    assert (refused.returncode, hosts.remote_main()) == (5, first)
    assert "PUSH REJECTED" in refused.stderr
    hook.unlink()
    assert git(hosts.bare, "rev-parse", f"{hosts.pushed()}^") == first


# ------------------------------------------------------------------------------------ take-lease


def test_take_lease_fails_when_the_other_host_pushed_first_and_writes_nothing(hosts) -> None:
    """MR 3: the compare-and-swap. A's push lands between B's clone and B's lease push."""
    hosts.start_a()
    other = hosts.scratch()
    hosts.plant({"state.tar.age": hosts.age_file()}, repo=other)
    theirs = git(other, "rev-parse", "main")
    # `age` runs after the clone and before the lease push: the moment A's push lands.
    hosts.shadow("age", f"git -C '{other}' push -q origin main >&2\nexec '{need('age')}' \"$@\"")
    hosts.wipe()
    hosts.use("b")
    before = hosts.files()
    refused = hosts.take_lease()
    assert refused.returncode == 5, refused.stdout + refused.stderr
    assert "the lease push was rejected" in refused.stderr
    assert hosts.remote_main() == theirs
    assert hosts.files() == before
    assert not (hosts.fix.hacf / "restored-queue").exists()
    assert not hosts.staging()
    assert not hosts.merges()


def test_take_lease_pushes_the_lease_first_and_the_host_can_then_sync_and_push(hosts) -> None:
    """MR 3, and the take-over: the restored checkout gets its hooks and `boundaries`."""
    first = hosts.start_a()
    hosts.wipe()
    hosts.use("b")
    done = hosts.take_lease()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 mismatches" in done.stdout
    taken = hosts.remote_main()
    assert git(hosts.bare, "rev-parse", f"{taken}^") == first
    assert hosts.lease_host(hosts.bare) == "host-b"
    assert git(hosts.bare, "diff", "--name-only", first, taken) == "LEASE"
    assert (hosts.ref("main"), hosts.ref("boundaries^{tree}")) == (taken, hosts.ref("main^{tree}"))
    for hook in ("pre-commit", "pre-push"):
        assert os.access(hosts.checkout / ".git" / "hooks" / hook, os.X_OK)
    hosts.change("from host b")
    assert git(hosts.bare, "rev-parse", f"{hosts.pushed()}^") == taken
    assert hosts.lease_host(hosts.bare) == "host-b"
    checked = hosts.push_state("--check")
    assert (checked.returncode, checked.stdout.strip()) == (0, "check: 4 commits, 0 problems")


def test_take_lease_back_on_the_first_host_keeps_its_checkout_usable(hosts) -> None:
    """A takes the lease back: `main` fast-forwards and the old boundaries stay in history."""
    hosts.start_a()
    hosts.use("b")
    assert hosts.take_lease().returncode == 0
    hosts.change("from host b")
    hosts.pushed()
    hosts.use("a")
    old = hosts.ref("boundaries")
    done = hosts.take_lease("--overwrite")
    assert done.returncode == 0, done.stdout + done.stderr
    taken = hosts.remote_main()
    assert hosts.ref("main") == taken
    assert (
        run("git", "merge-base", "--is-ancestor", old, "boundaries", cwd=hosts.checkout).returncode
        == 0
    )
    again = hosts.push_state()
    assert (again.returncode, again.stdout.strip()) == (0, "push: nothing to push")
    hosts.change("from host a again")
    assert git(hosts.bare, "rev-parse", f"{hosts.pushed()}^") == taken


def test_take_lease_leaves_a_diverged_main_and_says_how_to_recover(hosts) -> None:
    """A rejected push left a commit on `main` that the remote then moved past: nothing is lost."""
    hosts.start_a()
    hook = hosts.script(hosts.bare / "hooks" / "pre-receive", "exit 1")
    hosts.change("never accepted")
    assert hosts.push_state().returncode == 5
    hook.unlink()
    stranded = hosts.ref("main")
    other = hosts.scratch()
    hosts.plant({"state.tar.age": hosts.age_file()}, repo=other)
    git(other, "push", "-q", "origin", "main")
    snapshot = hosts.fix.hacf / "loops" / "one.md"
    snapshot.write_text("local edit\n", encoding="utf-8")
    done = hosts.take_lease("--commit", stranded, "--overwrite")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "move state-repo aside" in done.stderr
    assert hosts.ref("main") == stranded
    assert hosts.lease_host(hosts.bare) == "host-a"
    assert snapshot.read_text(encoding="utf-8") == "never accepted\n"
    assert hosts.push_state().returncode == 5


def test_a_replace_ref_does_not_hide_a_snapshot_from_the_check(hosts) -> None:
    """The check reads the objects that would be sent."""
    hosts.start_a()
    bad = hosts.plant({"state.tar.age": hosts.age_file()}, "forged\n")
    parent = git(hosts.checkout, "rev-parse", f"{bad}^")
    git(hosts.checkout, "replace", parent, bad)
    hosts.change("a good snapshot on top")
    done = hosts.push_state()
    assert done.returncode == 3, done.stdout + done.stderr
    assert "State-Rules" in done.stderr


def test_a_restore_that_would_be_refused_does_not_take_the_lease(hosts) -> None:
    """The read-only checks run before the lease push."""
    first = hosts.start_a()
    hosts.use("b")
    hosts.fix.put("hacf", "current-run.md", "something else\n")
    refused = hosts.take_lease()
    assert (refused.returncode, hosts.remote_main()) == (2, first)
    assert "differ" in refused.stderr


@pytest.mark.parametrize("missing", ["host_label", "remote", "deploy_key"])
def test_take_lease_needs_the_push_settings(hosts, missing: str) -> None:
    """MR 3: exit 2, naming the key and never its value."""
    first = hosts.start_a()
    hosts.use("b")
    if missing == "host_label":
        del hosts.fix.state[missing]
    else:
        del hosts.fix.state["rigs"][RIG][missing]
    hosts.fix.save()
    hosts.approve()
    refused = hosts.take_lease()
    assert (refused.returncode, hosts.remote_main()) == (2, first)
    assert missing in refused.stderr
    assert str(hosts.deploy_key) not in refused.stdout + refused.stderr


def test_take_lease_pushes_to_the_configured_remote_only_and_never_in_a_drill(hosts) -> None:
    """`--from` must be `remote`, and a drill leaves the live lease alone."""
    first = hosts.start_a()
    hosts.use("b")
    other = hosts.restore("--take-lease", source=str(hosts.bare))
    assert other.returncode == 2 and "--from" in other.stderr
    drill = hosts.take_lease("--drill", "--drill-root", str(hosts.fix.base / "drill"))
    assert drill.returncode == 2 and "--drill" in drill.stderr
    assert hosts.remote_main() == first
    assert not hosts.checkout.exists()


# ------------------------------------------------------------------------------------ gates


def test_push_gates_rules_settings_keys_and_lock(hosts) -> None:
    """MR 1.1-1.4: exits 75, 4, 2 and 7, with nothing pushed."""
    first = hosts.start_a()
    hosts.change("unpushed")
    fix = hosts.fix

    def refused(code: int, text: str, *args: str) -> None:
        done = hosts.push_state(*args)
        assert done.returncode == code, done.stdout + done.stderr
        assert text in done.stdout + done.stderr
        assert str(hosts.deploy_key) not in done.stdout + done.stderr
        assert hosts.remote_main() == first

    handle = os.open(fix.hacf / ".state.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        refused(75, "busy")
    finally:
        os.close(handle)
    saved = yaml.safe_dump(fix.state)
    for check in ([], ["--check"]):
        fix.rig_entry(approved_rules_sha256="0" * 64)
        refused(4, "rules not approved", *check)
        fix.state = yaml.safe_load(saved)
        del fix.state["deny"]
        fix.save()
        refused(4, "state.deny missing", *check)
        for key in ("host_label", "remote", "deploy_key"):
            fix.state = yaml.safe_load(saved)
            del (fix.state if key == "host_label" else fix.state["rigs"][RIG])[key]
            fix.save()
            refused(2, key, *check)
        fix.state = yaml.safe_load(saved)
        fix.set(key_paths=[str(fix.hacf / "key.txt")])
        refused(7, "KEY PATH INSIDE ROOT", *check)
        fix.state = yaml.safe_load(saved)
        fix.save()


@pytest.mark.parametrize(
    "change",
    [
        ("remote.origin.url", "file:///elsewhere/state.git"),
        ("remote.origin.pushurl", "file:///elsewhere/state.git"),
        ("url.file:///elsewhere/.insteadOf", "file://"),
    ],
)
def test_push_refuses_an_origin_that_is_not_exactly_the_remote(hosts, change) -> None:
    """MR 1.6: also when git config would rewrite the URL."""
    first = hosts.start_a()
    hosts.change("unpushed")
    git(hosts.checkout, "config", *change)
    refused = hosts.push_state()
    assert (refused.returncode, hosts.remote_main()) == (2, first)
    assert "origin" in refused.stderr


def test_push_refuses_a_tree_without_this_hosts_lease(hosts) -> None:
    """`init` before `host_label` was set: a push would drop the remote lease."""
    label = hosts.fix.state.pop("host_label")
    hosts.fix.save()
    assert hosts.init().returncode == 0
    assert hosts.sync().returncode == 0
    hosts.fix.set(host_label=label)
    refused = hosts.push_state()
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "LEASE" in refused.stderr
    assert hosts.remote_refs() == []


def test_push_sends_no_tag_even_with_follow_tags(hosts) -> None:
    """No ref but `main`."""
    hosts.start_a()
    hosts.change("tagged")
    git(hosts.checkout, "config", "push.followTags", "true")
    git(hosts.checkout, "tag", "-a", "-m", "tag", "extra", "main")
    hosts.pushed()
    assert hosts.remote_refs() == ["refs/heads/main"]


def test_the_pre_push_hook_refuses_boundaries(hosts) -> None:
    """The hook `init` installs."""
    hosts.start_a()
    done = run("git", "push", "origin", "boundaries", cwd=hosts.checkout)
    assert done.returncode != 0
    assert b"only refs/heads/main may be pushed" in done.stderr
    assert hosts.remote_refs() == ["refs/heads/main"]


def test_the_ssh_command_is_the_deploy_key_alone(hosts) -> None:
    """MR 1.6, 1.10: the value, as a fake `ssh` sees it for an `ssh://` remote."""
    seen = hosts.fix.base / "ssh-seen"
    hosts.shadow("ssh", f"printf '%s\\n' \"$GIT_SSH_COMMAND\" \"$*\" >>'{seen}'\nexit 1")
    hosts.fix.rig_entry(remote=SSH_REMOTE)
    hosts.approve()
    hosts.ok()
    done = hosts.push_state()
    assert done.returncode == 2, done.stdout + done.stderr
    command, argv = seen.read_text(encoding="utf-8").splitlines()[:2]
    assert command == f"ssh -i {hosts.deploy_key} -o IdentitiesOnly=yes -F /dev/null"
    assert argv.startswith(f"-i {hosts.deploy_key} -o IdentitiesOnly=yes -F /dev/null ")
    assert str(hosts.deploy_key) not in done.stdout + done.stderr


def test_the_push_itself_runs_with_the_same_ssh_command(hosts) -> None:
    """A `file://` push uses no ssh, so its environment is read from the hook."""
    hosts.start_a()
    seen = hosts.fix.base / "push-env"
    hosts.script(
        hosts.checkout / ".git" / "hooks" / "pre-push",
        f"printf '%s\\n' \"$GIT_SSH_COMMAND\" >'{seen}'",
    )
    hosts.change("mine")
    hosts.pushed()
    wanted = f"ssh -i {hosts.deploy_key} -o IdentitiesOnly=yes -F /dev/null\n"
    assert seen.read_text(encoding="utf-8") == wanted


def test_the_source_has_no_force_merge_or_rewrite_path() -> None:
    """The negative space, read from the source."""
    source = TOOL.read_text(encoding="utf-8")
    for word in ("--force", "force-with-lease", '"+', '"merge"', '"pull"', '"rebase"', "--hard"):
        assert word not in source, word


def test_a_large_repository_warns(hosts, capsys: pytest.CaptureFixture) -> None:
    """MR 1.11, with the limit lowered in-process."""
    hosts.ok()
    module = hosts.fix.load()
    assert module.REPO_WARN_BYTES == 500 * 1024 * 1024
    module.REPO_WARN_BYTES = 0
    assert module.main(["push", "--rig", RIG]) == 0
    assert "warning: the state repository is over" in capsys.readouterr().out


# ------------------------------------------------------------------------------------ history


def assert_push_refused(hosts: Hosts, code: int, reason: str) -> None:
    """The history check refuses, nothing is pushed, and `main` is not moved."""
    remote, main = hosts.remote_main(), hosts.ref("main")
    done = hosts.push_state()
    assert done.returncode == code, done.stdout + done.stderr
    assert reason in done.stderr, done.stderr
    assert (hosts.remote_main(), hosts.ref("main")) == (remote, main)


def planted_cases(hosts: Hosts) -> dict[str, tuple[dict[str, bytes], str | None, int, str]]:
    """Name -> (files, message, exit code, reason) of one bad commit."""
    good = hosts.age_file()
    other = hosts.second_recipient()
    scrypt = b"age-encryption.org/v1\n-> scrypt abc 18\nbody\n--- mac\nxx"
    marker = f"state: manual\n\n{AGE_MARKER}\n"
    return {
        "plaintext": ({"notes.md": b"plain state\n"}, None, 3, "not a state repository file"),
        "trailer": ({"state.tar.age": good}, hosts.good_message("1" * 64), 3, "State-Rules"),
        "no trailer": ({"state.tar.age": good}, "forged\n", 3, "State-Rules"),
        "message marker": ({}, marker + hosts.good_message(), 7, "key material"),
        "blob marker": ({"notes.md": PEM_MARKER.encode()}, None, 7, "key material"),
        "plain cipher": ({"state.tar.age": b"plain\n"}, None, 3, "not an age file"),
        "cipher marker": ({"state.tar.age": AGE_MARKER.encode()}, None, 7, "key material"),
        "two stanzas": (
            {"state.tar.age": hosts.age_file(hosts.recipient, other)},
            None,
            3,
            "stanza",
        ),
        "scrypt": ({"state.tar.age": scrypt}, None, 3, "stanza"),
        "readme": ({"README.md": b"changed\n"}, None, 3, "README.md"),
        "attributes": ({".gitattributes": b"* text\n"}, None, 3, ".gitattributes"),
        "lease": ({"LEASE": b"host: [\n"}, None, 3, "LEASE"),
    }


CASES = (
    "plaintext",
    "trailer",
    "no trailer",
    "message marker",
    "blob marker",
    "plain cipher",
    "cipher marker",
    "two stanzas",
    "scrypt",
    "readme",
    "attributes",
    "lease",
)


@pytest.mark.parametrize("case", CASES)
def test_a_bad_commit_in_the_pushed_range_is_refused(hosts, case: str) -> None:
    """MR 1.9 (R262): a forged commit below a good one still stops the push."""
    hosts.start_a()
    assert "warning" not in hosts.sync().stdout
    files, message, code, reason = planted_cases(hosts)[case]
    hosts.plant(files, message)
    # A good snapshot on top: the bad commit is in the range, not at its tip.
    hosts.change("a good snapshot on top")
    assert_push_refused(hosts, code, reason)


def test_a_merge_commit_in_the_pushed_range_is_refused(hosts) -> None:
    """No merge belongs in a state repository."""
    hosts.start_a()
    hosts.change("a distinct second parent")
    hosts.plant({}, parents=("boundaries",))
    assert_push_refused(hosts, 3, "merge commit")


def test_a_wrong_trailer_on_the_newest_boundary_is_refused_and_a_new_sync_recovers(hosts) -> None:
    """A refusal leaves `main` where it was, so the repository is not stuck."""
    hosts.start_a()
    hosts.plant({"state.tar.age": hosts.age_file()}, hosts.good_message("2" * 64), ref="boundaries")
    assert_push_refused(hosts, 3, "State-Rules")
    hosts.change("synced again")
    hosts.pushed()


def test_check_passes_a_clean_history_and_pushes_nothing(hosts) -> None:
    """MR 2 (T-K3)."""
    head = hosts.start_a()
    hosts.change("unpushed")
    done = hosts.push_state("--check")
    assert (done.returncode, done.stdout.strip()) == (0, "check: 2 commits, 0 problems")
    assert hosts.remote_main() == head


@pytest.mark.parametrize(("case", "code"), [("plaintext", 3), ("message marker", 7)])
def test_check_reports_a_planted_history(hosts, case: str, code: int) -> None:
    """MR 2 (T-K3): the bad commit is already on the remote."""
    hosts.start_a()
    other = hosts.scratch()
    files, message, _code, reason = planted_cases(hosts)[case]
    hosts.plant(files, message, repo=other)
    git(other, "push", "-q", "origin", "main")
    head = hosts.remote_main()
    done = hosts.push_state("--check")
    assert done.returncode == code, done.stdout + done.stderr
    assert done.stdout.strip() == "check: 3 commits, 1 problems", done.stderr
    assert reason in done.stderr
    assert hosts.remote_main() == head


def test_check_accepts_published_commits_made_under_an_earlier_approval(hosts) -> None:
    """P169.2: a new deny and a second recipient leave the published history clean."""
    hosts.start_a()
    hosts.fix.set(deny=["**/*record*", "**/*private*"])
    hosts.fix.set(age_recipients=[hosts.recipient, hosts.second_recipient()])
    hosts.approve()
    done = hosts.push_state("--check")
    assert (done.returncode, done.stdout.strip()) == (0, "check: 2 commits, 0 problems")


@pytest.mark.parametrize("where", ["header", "payload"])
@pytest.mark.parametrize("which", [0, 1])
def test_a_key_marker_inside_an_age_file_is_exit_7(hosts, which: int, where: str) -> None:
    """OPR.99.0.20.9 MR 1 (P170): an age header does not exempt `state.tar.age` from the markers."""
    hosts.start_a()
    hosts.change("a genuine sync")
    hosts.pushed()
    marker = hosts.fix.load().KEY_MARKERS[which]
    bad = forged(hosts.age_file(), marker, where)
    hosts.plant({"state.tar.age": bad})
    # A good snapshot on top: SC-5's audit probe, the bad commit is below the tip.
    hosts.change("a good snapshot on top")
    remote, main = hosts.remote_main(), hosts.ref("main")
    done = hosts.push_state()
    assert done.returncode == 7, done.stdout + done.stderr
    assert done.stderr.count("key material in a file") == 1
    assert marker.decode() not in done.stdout + done.stderr
    assert (hosts.remote_main(), hosts.ref("main")) == (remote, main)
    checked = hosts.push_state("--check")
    assert checked.returncode == 7, checked.stdout + checked.stderr
    assert checked.stderr.count("key material in a file") == 1
    assert marker.decode() not in checked.stdout + checked.stderr
    assert hosts.remote_main() == remote


# ------------------------------------------------------------------------------------ D1


def test_d1_round_trip_through_the_real_push(hosts) -> None:
    """D1 (push part): sync and push on A, restore and verify on B at the same paths."""
    original = hosts.originals()
    hosts.start_a()
    hosts.wipe()
    hosts.use("b")
    done = hosts.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    for name, data in original.items():
        root, rel = name.split("/", 1)
        assert (getattr(hosts.fix, root) / rel).read_bytes() == data, name
    again = hosts.verify("--live")
    wanted = f"verify: {len(original)} files, 0 mismatches"
    assert (again.returncode, again.stdout.strip()) == (0, wanted)
