"""Tests of the rig on every job and of the dev-copy refusal (OPR.99.0.22.2).

The rig of a job with neither `--rig` nor OPENRIG_SESSION_NAME is the one host.yml `projects` maps
to the checkout the calling script sits in. With HACF_DEV_COPY=1 a development copy refuses the
live lock, state and config under the account's real home (MR 5, as amended by ruling P173).

Every test runs on conftest.py's isolated host. The guard tests give the child process a temp
"real home" through a patched `pwd.getpwuid`, so nothing under the user's own home is a target,
and an audit hook ends the child at once if it opens a path under a protected dir of that home.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO_ROOT, clean_env

from . import test_scheduler as scheduler
from .conftest import TOOL

PY = sys.executable
sched = scheduler.sched
SCRIPTS = REPO_ROOT / "dev" / "scripts"
TESTS = REPO_ROOT / "dev" / "tests"
REFUSAL = "dev copy: refusing the live lock ("
OPENED = 99  # the audit hook's exit code: a protected path was opened
PROTECTED = ((".local", "state", "hacf"), (".config", "hacf"), (".local", "share", "hacf"))


# ------------------------------------------------------------------------------------- the rig


def checkout(base: Path, name: str) -> Path:
    """A project root holding its own copy of the tool at openrig/hacf/bin/."""
    root = base / "checkouts" / name
    (root / "openrig" / "hacf" / "bin").mkdir(parents=True)
    shutil.copyfile(TOOL, root / "openrig" / "hacf" / "bin" / "hacf-host.py")
    return root


def map_projects(host, **projects: Path) -> None:
    """A host.yml binding each rig name to a project root."""
    lines = "".join(f"  {rig}: {root}\n" for rig, root in projects.items())
    host.write_config(f"schema: hacf.host-config/v1\nprojects:\n{lines}")


def acquire_line(sched, script: Path, *options: str, cwd: Path | None = None, **env: str) -> str:
    """Run one job with `script` and return its acquire line of heavy-job.log."""
    proc = subprocess.run(
        [PY, str(script), "job", "run", "--job", "j", *options, "--", "true"],
        env=clean_env(**env),
        cwd=cwd or sched.host.base,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = sched.lock.with_suffix(".log").read_text().splitlines()
    return [line for line in log if line.split()[1] == "acquire"][-1]


def rig_of(line: str) -> str:
    """The `rig=` value of a log line."""
    return next(word for word in line.split() if word.startswith("rig=")).removeprefix("rig=")


def tool_in(root: Path) -> Path:
    """The tool's path in a checkout."""
    return root / "openrig" / "hacf" / "bin" / "hacf-host.py"


def test_a_job_from_a_mapped_checkout_has_its_rig(host, sched) -> None:
    """No --rig and no session: the checkout root the script sits in names the rig."""
    root = checkout(host.base, "alpha")
    map_projects(host, alpha=root)
    line = acquire_line(sched, tool_in(root))
    assert rig_of(line) == "alpha"
    assert "rigless_parent=" not in line


def test_the_checkout_root_is_compared_resolved(host, sched) -> None:
    """A `projects` value that is a symlink to the checkout still names it."""
    root = checkout(host.base, "alpha")
    link = host.base / "alpha-link"
    link.symlink_to(root)
    map_projects(host, alpha=link)
    assert rig_of(acquire_line(sched, tool_in(root))) == "alpha"


def test_the_session_beats_the_checkout_and_the_flag_beats_both(host, sched) -> None:
    """--rig, then OPENRIG_SESSION_NAME, then the checkout root."""
    root = checkout(host.base, "alpha")
    map_projects(host, alpha=root)
    session = {"OPENRIG_SESSION_NAME": "build-execute@beta"}
    assert rig_of(acquire_line(sched, tool_in(root), **session)) == "beta"
    assert rig_of(acquire_line(sched, tool_in(root), "--rig", "gamma", **session)) == "gamma"
    assert rig_of(acquire_line(sched, tool_in(root), "--rig", "gamma")) == "gamma"


def test_an_unmapped_checkout_is_rigless_and_names_its_parent(host, sched) -> None:
    """A rig-less acquire logs the comm of its parent process, once, on the acquire line only."""
    root = checkout(host.base, "alpha")
    map_projects(host, other=checkout(host.base, "other"))
    line = acquire_line(sched, tool_in(root))
    comm = Path(f"/proc/{os.getpid()}/comm").read_text().strip().replace(" ", "_")
    assert rig_of(line) == "-"
    assert line.endswith(f" rigless_parent={comm}"), line
    log = sched.lock.with_suffix(".log").read_text()
    assert log.count("rigless_parent=") == 1


def test_a_checkout_mapped_twice_is_rigless(host, sched) -> None:
    """Several rigs bound to one root name none."""
    root = checkout(host.base, "alpha")
    map_projects(host, alpha=root, beta=root)
    assert rig_of(acquire_line(sched, tool_in(root))) == "-"


def test_the_cwd_never_names_the_rig(host, sched) -> None:
    """A cwd inside a mapped project with the script outside it stays rig-less (R185)."""
    inside = checkout(host.base, "alpha")
    outside = checkout(host.base, "outside")
    map_projects(host, alpha=inside)
    assert rig_of(acquire_line(sched, tool_in(outside), cwd=inside)) == "-"


def test_a_relative_project_root_never_matches_by_the_cwd(host, sched) -> None:
    """A relative `projects` value would resolve against the cwd, so it names no rig."""
    root = checkout(host.base, "alpha")
    host.write_config("schema: hacf.host-config/v1\nprojects:\n  alpha: .\n")
    assert rig_of(acquire_line(sched, tool_in(root), cwd=root)) == "-"


def test_a_spec_bin_copy_has_no_checkout_root(host, sched) -> None:
    """A copy at <spec>/bin/ names no rig, even when a parent of it is a mapped project."""
    root = host.base / "checkouts" / "alpha"
    script = root / "specs" / "r" / "bin" / "hacf-host.py"
    script.parent.mkdir(parents=True)
    shutil.copyfile(TOOL, script)
    map_projects(host, alpha=root, beta=root / "specs", gamma=root / "specs" / "r")
    assert rig_of(acquire_line(sched, script)) == "-"


def test_hacf_heavy_rig_changes_nothing(host, sched) -> None:
    """No HACF_HEAVY_RIG is read anywhere."""
    root = checkout(host.base, "alpha")
    map_projects(host, alpha=root)
    assert rig_of(acquire_line(sched, tool_in(root), HACF_HEAVY_RIG="beta")) == "alpha"
    other = checkout(host.base, "other")
    assert rig_of(acquire_line(sched, tool_in(other), HACF_HEAVY_RIG="alpha")) == "-"
    for script in (TOOL, SCRIPTS / "host_gate.py", TESTS / "conftest.py"):
        assert "HACF_HEAVY_RIG" not in script.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- the dev-copy guard

# The child: `pwd.getpwuid` answers a temp home, and opening or making anything under one of that
# home's protected dirs ends the process with OPENED. Then it runs the entry point.
GUARDED = """\
import os, pwd, runpy, sys
real_home, entry, argv = sys.argv[1], sys.argv[2], sys.argv[3:]
live = [os.path.realpath(os.path.join(real_home, *parts)) for parts in {protected!r}]
class Account:
    pw_dir = real_home
pwd.getpwuid = lambda uid: Account
def hook(event, args):
    if event in ("open", "os.mkdir") and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.path.realpath(os.fsdecode(args[0]))
        if any(path == d or path.startswith(d + os.sep) for d in live):
            os.write(2, ("PROTECTED OPENED " + path + "\\n").encode())
            os._exit({opened})
sys.addaudithook(hook)
if entry == "pytest_configure":
    sys.dont_write_bytecode = True
    sys.path.insert(0, {tests!r})
    import conftest, pytest
    class Config:
        stash = pytest.Stash()
    try:
        conftest.pytest_configure(Config)
    except pytest.exit.Exception as error:
        print(error.msg, file=sys.stderr)
        sys.exit(error.returncode)
    open(argv[0], "w").close()
    conftest.pytest_unconfigure(Config)
else:
    sys.argv = [entry, *argv]
    runpy.run_path(entry, run_name="__main__")
""".format(protected=PROTECTED, opened=OPENED, tests=str(TESTS))

ENTRIES = ("hacf-host", "host_gate", "pytest_configure")


class Guard:
    """A temp real home, a moved HOME and a private dir, and one child per entry point."""

    def __init__(self, base: Path) -> None:
        """Make the dirs, the child script and a fake meminfo under `base`."""
        self.real, self.moved, self.private = base / "real", base / "moved", base / "private"
        for path in (self.real, self.moved, self.private):
            path.mkdir()
        self.marker = base / "ran.txt"
        self.script = base / "guarded.py"
        self.script.write_text(GUARDED)
        self.meminfo = base / "meminfo"
        self.meminfo.write_text("MemTotal: 33554432 kB\nMemAvailable: 16777216 kB\n")

    def env(self, **extra: str | Path) -> dict[str, str]:
        """No path override and no XDG variable but those in `extra`; HACF_DEV_COPY=1."""
        env = clean_env()
        for name in list(env):
            if name.startswith(("PYTEST_", "XDG_", "HACF_", "OPENRIG_")):
                env.pop(name)
        env.update(
            PYTHONDONTWRITEBYTECODE="1",
            HOME=str(self.moved),
            HACF_DEV_COPY="1",
            HACF_HOST_MEMINFO=str(self.meminfo),
            HACF_HEAVY_POLL_S="0.05",
            HACF_HEAVY_WAIT_S="10",
        )
        env.update({name: str(value) for name, value in extra.items()})
        return env

    def run(self, entry: str, env: dict[str, str]) -> subprocess.CompletedProcess:
        """Run one entry point; a job that is admitted touches the marker."""
        touch = ["run", "--job", "j", "--", "touch", str(self.marker)]
        target, argv = {
            "hacf-host": (str(TOOL), ["job", *touch]),
            "host_gate": (str(SCRIPTS / "host_gate.py"), touch),
            "pytest_configure": ("pytest_configure", [str(self.marker)]),
        }[entry]
        return self.child(target, argv, env)

    def child(self, target: str, argv: list[str], env: dict[str, str]):
        """Run `target` under the guard script, from the private dir."""
        return subprocess.run(
            [PY, str(self.script), str(self.real), target, *argv],
            env=env,
            cwd=self.private,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def under_private(self) -> dict[str, Path]:
        """Every path of a job under the private dir, as the mission's lease wrapper sets them."""
        return {
            "HACF_HEAVY_LOCK_PATH": self.private / "lock" / "heavy-job.lock",
            "XDG_STATE_HOME": self.private / "state",
            "HACF_HOST_STATE_DIR": self.private / "host",
            "XDG_CONFIG_HOME": self.private / "config",
        }


@pytest.fixture
def guard(tmp_path: Path) -> Guard:
    """A fresh temp real home, moved HOME and private dir."""
    base = tmp_path / "guard"
    base.mkdir()
    return Guard(base)


def refused(guard: Guard, proc: subprocess.CompletedProcess) -> None:
    """Exit 2 with the refusal, and the job never ran."""
    assert proc.returncode == 2, (proc.returncode, proc.stdout, proc.stderr)
    assert REFUSAL in proc.stderr, proc.stderr
    assert not guard.marker.exists()


def ran(guard: Guard, proc: subprocess.CompletedProcess) -> None:
    """Exit 0, no refusal, and the job ran."""
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    assert REFUSAL not in proc.stderr
    assert guard.marker.exists()


@pytest.mark.parametrize("entry", ENTRIES)
def test_a1_an_unisolated_dev_copy_is_refused(guard: Guard, entry: str) -> None:
    """P173 (a1): HOME at the real home, XDG unset."""
    refused(guard, guard.run(entry, guard.env(HOME=guard.real)))


@pytest.mark.parametrize("entry", ENTRIES)
def test_a2_a_moved_home_alone_runs_and_opens_nothing_protected(guard: Guard, entry: str) -> None:
    """P173 (a2): HOME moved, XDG unset: every default follows HOME."""
    ran(guard, guard.run(entry, guard.env()))
    assert list(guard.real.iterdir()) == []


@pytest.mark.parametrize("entry", ENTRIES)
def test_b_an_absolute_state_home_at_the_real_dirs_is_refused(guard: Guard, entry: str) -> None:
    """MR 5 (b): HOME moved, XDG_STATE_HOME still at the real state."""
    env = guard.env(XDG_STATE_HOME=guard.real / ".local" / "state")
    refused(guard, guard.run(entry, env))


@pytest.mark.parametrize("entry", ENTRIES)
def test_c_an_absolute_config_home_at_the_real_dirs_is_refused(guard: Guard, entry: str) -> None:
    """MR 5 (c): HOME moved, XDG_CONFIG_HOME still at the real config."""
    env = guard.env(XDG_CONFIG_HOME=guard.real / ".config")
    refused(guard, guard.run(entry, env))


@pytest.mark.parametrize("entry", ENTRIES)
def test_d_a_lock_path_under_the_real_state_is_refused(guard: Guard, entry: str) -> None:
    """MR 5 (d): every other path private, the lock override under the real state."""
    lock = guard.real / ".local" / "state" / "hacf" / "other.lock"
    env = guard.env(**{**guard.under_private(), "HACF_HEAVY_LOCK_PATH": lock})
    refused(guard, guard.run(entry, env))


@pytest.mark.parametrize("entry", ENTRIES)
def test_e_private_paths_run_with_the_real_home(guard: Guard, entry: str) -> None:
    """Every path under a private dir, HOME at the real home and XDG_DATA_HOME unset."""
    ran(guard, guard.run(entry, guard.env(HOME=guard.real, **guard.under_private())))
    assert (guard.private / "lock" / "heavy-job.log").exists()


@pytest.mark.parametrize("entry", ENTRIES)
def test_a_state_dir_or_a_symlink_into_the_real_dirs_is_refused(guard: Guard, entry: str) -> None:
    """HACF_HOST_STATE_DIR under a protected dir, and a path that only resolves into one."""
    share = guard.real / ".local" / "share" / "hacf" / "x"
    env = guard.env(**{**guard.under_private(), "HACF_HOST_STATE_DIR": share})
    refused(guard, guard.run(entry, env))
    (guard.real / ".config" / "hacf").mkdir(parents=True)
    link = guard.private / "link"
    link.symlink_to(guard.real / ".config")
    env = guard.env(**{**guard.under_private(), "XDG_CONFIG_HOME": link})
    refused(guard, guard.run(entry, env))


def test_host_gate_status_and_the_token_check_are_refused(guard: Guard) -> None:
    """`host_gate.py status`, and check.sh's `token_valid` call, which reads the holder record."""
    env = guard.env(HOME=guard.real, HACF_HEAVY_LOCK_HELD="0" * 32)
    refused(guard, guard.child(str(SCRIPTS / "host_gate.py"), ["status"], env))
    probe = guard.private / "probe.py"
    probe.write_text(
        f"import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, {str(SCRIPTS)!r})\n"
        "import host_gate as h\nsys.exit(0 if h.token_valid() else 1)\n"
    )
    refused(guard, guard.child(str(probe), [], env))


def test_every_verb_and_the_supervisors_copy_dir_are_refused(guard: Guard) -> None:
    """`job status` too; the supervisor also checks its copy dir under XDG_DATA_HOME."""
    env = guard.env(HOME=guard.real)
    refused(guard, guard.child(str(TOOL), ["job", "status"], env))
    data = guard.real / ".local" / "share"
    env = guard.env(**guard.under_private(), XDG_DATA_HOME=data)
    refused(guard, guard.child(str(TOOL), ["supervisor", "status"], env))


@pytest.mark.parametrize("value", ["", "0"])
def test_without_the_dev_copy_variable_nothing_changes(guard: Guard, value: str) -> None:
    """The same un-isolated paths run when HACF_DEV_COPY is not 1 (here on the temp home)."""
    env = guard.env(HOME=guard.moved, HACF_DEV_COPY=value)
    env["XDG_STATE_HOME"] = str(guard.moved / "xdg")
    proc = guard.run("hacf-host", env)
    ran(guard, proc)
