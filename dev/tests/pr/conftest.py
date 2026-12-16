"""One fixture for the pull-request slices of v0617 (slices 06 to 11).

Every repository here is a `git init` under `tmp_path`. The only remote is a local bare repository
whose `pre-receive` refuses `refs/heads/main`, the way a protected main does. The project carries
the kit's real `pre-push`, installed as the clone's hook. Every byte is generated, and nothing
contacts a host: tests push only to bare repositories under `tmp_path`.

`host(branch, how)` plays the person on the host: from another clone it merges, squashes or
rebases a branch into the remote's main. `odd_git_settings(repo)` sets the settings that change
what a careless git call returns (slice 02's audit, finding B); slices 06 to 11 use it.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / ".agents" / "scripts"
CONFIG = REPO_ROOT / ".agents" / "config" / "safe_licences.yml"
# The data guard's test helpers (a record, a blob) live beside their own tests.
sys.path.append(str(REPO_ROOT / "dev" / "tests" / "data_guard"))

REAL_GIT = shutil.which("git") or "git"
HOST = "PR_FIXTURE_HOST"
PRE_RECEIVE = f"""#!/bin/sh
# A protected main: only the fixture's host() may move it. Two knobs, set in the test's own
# environment, which git hands to receive-pack: PR_REFUSE refuses everything, PR_SLEEP waits.
[ -n "$PR_PIDFILE" ] && echo $$ > "$PR_PIDFILE"
[ -n "$PR_REFUSE" ] && {{ echo "refused by the fixture" >&2; exit 1; }}
while read old new ref; do
    if [ "$ref" = refs/heads/main ] && [ -z "${HOST}" ]; then
        echo "main is protected" >&2
        exit 1
    fi
done
[ -n "$PR_SLEEP" ] && sleep "$PR_SLEEP"
exit 0
"""
ODD = {
    "log.diffMerges": "off",
    "log.showRoot": "false",
    "log.showSignature": "true",
    "diff.renames": "copies",
    "diff.noprefix": "true",
    "color.ui": "always",
    "status.showUntrackedFiles": "no",
    "merge.ff": "only",
    "trailer.separators": "=",
}


def odd_git_settings(repo: Path | World) -> None:
    """Set, in that repository's own config, the settings that change a careless git call."""
    top = repo.top if isinstance(repo, World) else Path(repo)
    for key, value in ODD.items():
        subprocess.run(
            [REAL_GIT, "config", "--local", key, value], cwd=top, check=True, capture_output=True
        )


class Shim:
    """A `git` first on PATH that logs every call's arguments, one line each, then runs git."""

    def __init__(self, directory: Path) -> None:
        """Write the wrapper; `install` puts it on PATH."""
        directory.mkdir()
        self.log = directory / "calls.log"
        self.log.write_text("", encoding="utf-8")
        wrapper = directory / "git"
        wrapper.write_text(
            f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{self.log}"\nexec "{REAL_GIT}" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        self.directory = directory

    def calls(self, verb: str | None = None) -> list[str]:
        """Every logged argument line, or those whose first word is `verb`."""
        lines = self.log.read_text(encoding="utf-8").splitlines()
        return [ln for ln in lines if verb is None or ln.split(" ", 1)[0] == verb]


class World:
    """A project clone, its local bare remote `origin`, and a second clone that plays the host."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Seed main on the bare remote, then protect it and clone the project."""
        self.tmp = tmp_path
        config = tmp_path / "gitconfig"
        config.write_text("", encoding="utf-8")
        for key, value in {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CEILING_DIRECTORIES": str(tmp_path),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "HACF Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "HACF Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": "2026-10-21T12:00:00+00:00",
            "GIT_COMMITTER_DATE": "2026-10-21T12:00:00+00:00",
        }.items():
            monkeypatch.setenv(key, value)
        for knob in ("PR_REFUSE", "PR_SLEEP", "PR_PIDFILE", HOST):
            monkeypatch.delenv(knob, raising=False)
        self.monkeypatch = monkeypatch
        self.bare = tmp_path / "remote.git"
        self.top = tmp_path / "project"
        self.host_top = tmp_path / "host"
        self.url = str(self.bare)
        self._git(tmp_path, "init", "-q", "--bare", "-b", "main", str(self.bare))
        self._git(tmp_path, "init", "-q", "-b", "main", str(self.host_top))
        self._git(self.host_top, "config", "--local", "commit.gpgsign", "false")
        self._git(self.host_top, "remote", "add", "origin", self.url)
        (self.host_top / "README.md").write_text("# project\n", encoding="utf-8")
        hook = self.host_top / ".agents" / "scripts" / "pre-push"
        hook.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPTS / "pre-push", hook)
        hook.chmod(0o755)
        self._git(self.host_top, "add", "-A")
        self._git(self.host_top, "commit", "-q", "-m", "initial")
        self._git(self.host_top, "push", "-q", "origin", "main")
        pre = self.bare / "hooks" / "pre-receive"
        pre.write_text(PRE_RECEIVE, encoding="utf-8")
        pre.chmod(pre.stat().st_mode | stat.S_IXUSR)
        self._git(tmp_path, "clone", "-q", self.url, str(self.top))
        self.git("config", "--local", "commit.gpgsign", "false")
        kit = self.top / ".agents" / "scripts"
        for source in SCRIPTS.glob("*.py"):
            shutil.copyfile(source, kit / source.name)
        (self.top / ".agents" / "config").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CONFIG, self.top / ".agents" / "config" / CONFIG.name)
        self.install_hook()

    # ---- git ----------------------------------------------------------------------------------

    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        done = subprocess.run(
            [REAL_GIT, *args], cwd=cwd, capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
        return done.stdout

    def git(self, *args: str, cwd: Path | None = None) -> str:
        """Run the real git in the project clone (or `cwd`); a failure is the test's failure."""
        return self._git(cwd or self.top, *args)

    def install_hook(self) -> Path:
        """The kit's pre-push as the clone's hook, executable."""
        path = self.top / ".git" / "hooks" / "pre-push"
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.top / ".agents" / "scripts" / "pre-push", path)
        path.chmod(0o755)
        return path

    def shim(self) -> Shim:
        """Put a logging `git` first on PATH for the product's own calls."""
        shim = Shim(self.tmp / "shim")
        self.monkeypatch.setenv("PATH", f"{shim.directory}{os.pathsep}{os.environ['PATH']}")
        return shim

    def commit(self, rel: str, text: str | bytes, message: str = "c", cwd: Path | None = None):
        """Write one file, commit it, return the commit id."""
        top = cwd or self.top
        path = top / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        self._git(top, "add", "--", rel)
        self._git(top, "commit", "-q", "-m", message)
        return self._git(top, "rev-parse", "HEAD").strip()

    def branch(self, slug: str, rel: str | None = None, text: str = "change\n") -> str:
        """`hacf/pr/<slug>` made from main with one commit; the checkout stays on main."""
        name = f"hacf/pr/{slug}"
        self.git("checkout", "-q", "-b", name, "main")
        tip = self.commit(rel or f"{slug}.txt", text, f"work {slug}")
        self.git("checkout", "-q", "main")
        return tip

    # ---- the remote ---------------------------------------------------------------------------

    def remote_refs(self) -> dict[str, str]:
        """Every ref the bare remote holds, name to id."""
        out = self._git(self.bare, "for-each-ref", "--format=%(objectname) %(refname)").splitlines()
        return {ln.split(" ", 1)[1]: ln.split(" ", 1)[0] for ln in out}

    def second_remote(self, name: str = "other.git") -> Path:
        """Another bare repository, for a push URL that is not the fetch URL."""
        path = self.tmp / name
        self._git(self.tmp, "init", "-q", "--bare", "-b", "main", str(path))
        return path

    def host_push(self, branch: str, sha: str) -> None:
        """Put `branch` at `sha` on the remote, the way a user of the host would.

        A commit the remote already holds is pointed at directly (a branch made on the host's
        page runs no client hook); any other is pushed from the project clone.
        """
        have = subprocess.run(
            [REAL_GIT, "cat-file", "-e", f"{sha}^{{commit}}"],
            cwd=self.bare,
            capture_output=True,
            check=False,
        )
        if have.returncode == 0:
            self._git(self.bare, "update-ref", f"refs/heads/{branch}", sha)
        else:
            self.git("push", "-q", self.url, f"{sha}:refs/heads/{branch}")

    def host(self, branch: str, how: str) -> str:
        """The person merges `branch` into the remote's main: `merge`, `squash` or `rebase`."""
        top = self.host_top
        self._git(top, "fetch", "-q", "origin")
        self._git(top, "checkout", "-q", "-B", "main", "origin/main")
        theirs = f"origin/{branch}"
        if how == "merge":
            self._git(top, "merge", "-q", "--no-ff", "-m", f"merge {branch}", theirs)
        elif how == "squash":
            self._git(top, "merge", "-q", "--squash", theirs)
            self._git(top, "commit", "-q", "-m", f"squash {branch}")
        elif how == "rebase":
            self._git(top, "checkout", "-q", "-B", "host-tmp", theirs)
            self._git(top, "rebase", "-q", "origin/main")
            self._git(top, "checkout", "-q", "main")
            self._git(top, "merge", "-q", "--ff-only", "host-tmp")
        else:
            raise AssertionError(f"unknown way to land a branch: {how}")
        return self._host_push_main()

    def _host_push_main(self) -> str:
        """Push the host clone's main to the protected remote, as the person who may."""
        env = {**os.environ, HOST: "1"}
        done = subprocess.run(
            [REAL_GIT, "push", "-q", "origin", "main"],
            cwd=self.host_top,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        return self._git(self.host_top, "rev-parse", "HEAD").strip()

    def host_commit(self, rel: str, text: str | bytes, message: str = "c") -> str:
        """The host puts a commit straight on the remote's main; the project clone follows."""
        self._git(self.host_top, "checkout", "-q", "-B", "main", "origin/main")
        self.commit(rel, text, message, cwd=self.host_top)
        sha = self._host_push_main()
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "-B", "main", "origin/main")
        return sha

    def odd_git_settings(self) -> None:
        """`odd_git_settings` for the project clone."""
        odd_git_settings(self)


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """A project clone with a protected-main bare remote, the real hook and a host clone."""
    return World(tmp_path, monkeypatch)
