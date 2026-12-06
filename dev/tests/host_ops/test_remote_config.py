"""Tests of the `remote:` config, the remote refusal check and the fake `ssh` (OPR.99.0.24.1).

Every test runs on conftest.py's isolated host: temp state and config, and a fake `ssh` first on
PATH. Names are synthetic; nothing here reaches a runner.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from . import conftest
from .conftest import TOOL

RUNNER = {"ssh": "runner-a-alias", "os": "linux"}


def check(tool, remote: object) -> tuple[object, list[str]]:
    """The normalized `remote` and the problems of a config holding only `remote:`."""
    config, problems = tool.check_config({"remote": remote})
    return config["remote"], problems


def cli(*args: str) -> subprocess.CompletedProcess:
    """Run the script as a user does, with the isolated environment."""
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        timeout=60,
        check=False,
    )


EMPTY = {
    "runners": {},
    "remote_rigs": [],
    "remote_jobs": [],
    "verdict_jobs": ["^check$"],
    "busy_fallback_min": 20,
    "never_remote": ["oin", "kernel"],
}


# ----------------------------------------------------------------------------------- the config


def test_absent_remote_is_none_and_config_check_is_unchanged(tool, host) -> None:
    """Without `remote:` nothing changes: None, no problem, the same `config check` output."""
    path = host.write_config("schema: hacf.host-config/v1\nreserve_mb: 4096\n")
    config, problems = tool.load_config(path)
    assert config["remote"] is None
    assert problems == []
    done = cli("config", "check")
    assert (done.returncode, done.stdout, done.stderr) == (0, f"host.yml: ok ({path})\n", "")


@pytest.mark.parametrize("value", [{}, None])
def test_an_empty_remote_is_all_defaults(tool, value) -> None:
    """`remote: {}` and `remote: null` normalize to every default with no runner."""
    assert check(tool, value) == (EMPTY, [])


def test_a_full_example_normalizes(tool, host) -> None:
    """Given values are kept and each runner's defaults are filled in."""
    text = """\
remote:
  runners:
    runner-a:
      ssh: Alias.a_1-x
      os: linux
    runner-b:
      ssh: alias-b
      os: macos
      slots: 4
      tiers: [macos]
      max_job_s: 86400
  remote_rigs: [rig-x]
  remote_jobs: ['^check$', '^pytest']
  verdict_jobs: ['^verdict$']
  busy_fallback_min: 0
  never_remote: [secret]
"""
    config, problems = tool.load_config(host.write_config(text))
    assert problems == []
    assert config["remote"] == {
        "runners": {
            "runner-a": {
                "ssh": "Alias.a_1-x",
                "os": "linux",
                "slots": 1,
                "tiers": ["linux", "any"],
                "max_job_s": 3600,
            },
            "runner-b": {
                "ssh": "alias-b",
                "os": "macos",
                "slots": 4,
                "tiers": ["macos"],
                "max_job_s": 86400,
            },
        },
        "remote_rigs": ["rig-x"],
        "remote_jobs": ["^check$", "^pytest"],
        "verdict_jobs": ["^verdict$"],
        "busy_fallback_min": 0,
        "never_remote": ["secret"],
    }
    assert cli("config", "check").returncode == 0


RUNNER_PROBLEMS = [
    ({"ssh": "user@alias"}, "ssh: not a plain ssh alias"),
    ({"ssh": "-oProxyCommand=x"}, "ssh: not a plain ssh alias"),
    ({"ssh": "two words"}, "ssh: not a plain ssh alias"),
    ({"ssh": "alias\n"}, "ssh: not a plain ssh alias"),
    ({"ssh": 7}, "ssh: not a plain ssh alias"),
    ({"os": "windows"}, "os: expected linux or macos"),
    ({"os": ["linux"]}, "os: expected linux or macos"),
    ({"slots": 0}, "slots: expected an integer from 1 to 4"),
    ({"slots": 5}, "slots: expected an integer from 1 to 4"),
    ({"slots": True}, "slots: expected an integer from 1 to 4"),
    ({"tiers": ["bsd"]}, "tiers[0]: expected linux, macos or any"),
    ({"tiers": "linux"}, "tiers: expected a list"),
    ({"max_job_s": 59}, "max_job_s: expected an integer from 60 to 86400"),
    ({"max_job_s": 86401}, "max_job_s: expected an integer from 60 to 86400"),
    ({"port": 22}, "port: unknown key"),
]


@pytest.mark.parametrize(("change", "line"), RUNNER_PROBLEMS)
def test_a_runner_with_a_problem_is_reported_and_dropped(tool, change, line) -> None:
    """One problem line; that runner is dropped and the other one stays."""
    remote, problems = check(tool, {"runners": {"bad": {**RUNNER, **change}, "good": dict(RUNNER)}})
    assert problems == [f"host.yml: remote.runners.bad.{line}"]
    assert list(remote["runners"]) == ["good"]


@pytest.mark.parametrize("missing", ["ssh", "os"])
def test_a_runner_without_ssh_or_os_is_reported_and_dropped(tool, missing) -> None:
    """`ssh` and `os` have no default."""
    spec = {key: value for key, value in RUNNER.items() if key != missing}
    remote, problems = check(tool, {"runners": {"bad": spec}})
    assert problems == [f"host.yml: remote.runners.bad.{missing}: required"]
    assert remote["runners"] == {}


@pytest.mark.parametrize("name", ["Runner-A", "-a", "a" * 33, "a_b", "a\n", 3])
def test_a_bad_runner_name(tool, name) -> None:
    """The name is ^[a-z0-9][a-z0-9-]{0,31}$."""
    remote, problems = check(tool, {"runners": {name: dict(RUNNER)}})
    assert len(problems) == 1
    assert problems[0].startswith("host.yml: remote.runners.")
    assert problems[0].endswith(": not a runner name")
    assert remote["runners"] == {}


SECTION_PROBLEMS = [
    ({"foo": 1}, "remote.foo: unknown key", "runners", {}),
    ({"runners": []}, "remote.runners: expected a mapping", "runners", {}),
    ({"runners": {"a": "alias"}}, "remote.runners.a: expected a mapping", "runners", {}),
    ({"remote_rigs": "rig-x"}, "remote.remote_rigs: expected a list", "remote_rigs", []),
    ({"remote_rigs": [1]}, "remote.remote_rigs[0]: expected a string", "remote_rigs", []),
    (
        {"remote_jobs": ["ok", "("]},
        "remote.remote_jobs[1]: not a valid regex",
        "remote_jobs",
        [],
    ),
    (
        {"verdict_jobs": ["["]},
        "remote.verdict_jobs[0]: not a valid regex",
        "verdict_jobs",
        ["^check$"],
    ),
    (
        {"busy_fallback_min": -1},
        "remote.busy_fallback_min: expected an integer of 0 or more",
        "busy_fallback_min",
        20,
    ),
    (
        {"never_remote": ["oin", ""]},
        "remote.never_remote[1]: expected a non-empty string",
        "never_remote",
        ["oin", "kernel"],
    ),
]


@pytest.mark.parametrize(("value", "line", "key", "kept"), SECTION_PROBLEMS)
def test_a_section_problem_keeps_the_default(tool, value, line, key, kept) -> None:
    """One problem line per fault, and the key stays at its default."""
    remote, problems = check(tool, value)
    assert problems == [f"host.yml: {line}"]
    assert remote[key] == kept


def test_a_remote_that_is_not_a_mapping(tool) -> None:
    """Anything else is `expected a mapping`, and the default stays."""
    assert check(tool, ["runner-a"]) == (None, ["host.yml: remote: expected a mapping"])


def test_config_check_prints_a_remote_problem(host) -> None:
    """`config check` fails and prints the line like any other problem."""
    host.write_config("remote:\n  runners:\n    runner-a: {ssh: a@b, os: linux}\n")
    done = cli("config", "check")
    assert done.returncode == 1
    assert "host.yml: remote.runners.runner-a.ssh: not a plain ssh alias\n" in done.stderr


def test_checking_does_not_change_the_defaults(tool) -> None:
    """A checked file leaves DEFAULT_CONFIG alone."""
    check(tool, {"never_remote": ["secret"], "runners": {"a": dict(RUNNER)}})
    assert tool.DEFAULT_CONFIG["remote"] is None
    assert check(tool, {}) == (EMPTY, [])


@pytest.mark.parametrize(
    ("key", "value", "kept"),
    [
        ("never_remote", ["secret", ""], ["oin", "kernel", "secret"]),
        ("verdict_jobs", ["^audit$", "("], ["^check$", "^audit$"]),
        ("remote_rigs", ["rig-x", 1], []),
        ("remote_jobs", ["^check$", "("], []),
    ],
)
def test_a_faulty_list_never_loosens(tool, key, value, kept) -> None:
    """A faulty allow-list allows nothing; a faulty restricting list loses no good entry."""
    remote, problems = check(tool, {key: value})
    assert len(problems) == 1
    assert remote[key] == kept


# ------------------------------------------------------------------------------- the state globs


def test_state_globs_cover_the_remote_queue(tool, tmp_path) -> None:
    """A newer or unreadable remote ticket is seen like any state file."""
    assert "queue-remote/*.json" in tool.STATE_GLOBS
    ticket = tmp_path / "root" / "queue-remote" / "t.json"
    ticket.parent.mkdir(parents=True)
    ticket.write_text(json.dumps({"schema": "hacf.host/v2"}), encoding="utf-8")
    assert tool.scan_state(tmp_path / "root") == ({"queue-remote/t.json": 2}, [])


# ---------------------------------------------------------------------------------- the refusals


def config_for(tool, **changes: object) -> dict:
    """A checked config: two runners, one listed rig and two listed jobs."""
    remote = {
        "runners": {
            "runner-a": {"ssh": "alias-a", "os": "linux"},
            "runner-b": {"ssh": "alias-b", "os": "macos", "tiers": ["macos"]},
        },
        "remote_rigs": ["rig-x", "Kernel-queue", "coin-rig"],
        "remote_jobs": ["^check$", "pytest"],
        **changes,
    }
    config, problems = tool.check_config({"remote": remote})
    assert problems == []
    return config


def refusal(tool, config: dict | None = None, **changes: object) -> str | None:
    """`remote_refusal` of an allowed job, with `changes`."""
    args = {
        "config": config_for(tool) if config is None else config,
        "runner": "runner-a",
        "runner_tier": None,
        "gpu": False,
        "rig": "rig-x",
        "job": "check",
        "work_tree_root": "/srv/work/project",
        **changes,
    }
    return tool.remote_refusal(**args)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"job": "run-pytest-x"},  # re.search: the pattern need not start the name
        {"runner": None, "runner_tier": "linux"},
        {"runner": None, "runner_tier": "macos"},
        {"runner": None, "runner_tier": "any"},
        {"work_tree_root": Path("/srv/work/project")},
    ],
)
def test_an_allowed_job_is_not_refused(tool, changes) -> None:
    """Every rule passes: None."""
    assert refusal(tool, **changes) is None


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"gpu": True}, "--gpu jobs never run remotely"),
        ({"work_tree_root": None}, "not inside a git work tree"),
        ({"runner": "runner-z"}, "unknown runner runner-z"),
        ({"runner": None, "runner_tier": "bsd"}, "unknown runner tier bsd"),
        ({"rig": None}, "no rig: remote placement needs a rig on remote.remote_rigs"),
        ({"rig": "rig-y"}, "rig rig-y is not on remote.remote_rigs"),
        ({"job": "build"}, "job build is not on remote.remote_jobs"),
    ],
)
def test_each_refusal(tool, changes, reason) -> None:
    """One case per reason."""
    assert refusal(tool, **changes) == reason


def test_a_tier_no_runner_offers(tool) -> None:
    """`macos` is a known tier that this config's one runner does not offer."""
    config = config_for(tool, runners={"runner-a": {"ssh": "alias-a", "os": "linux"}})
    reason = refusal(tool, config, runner=None, runner_tier="macos")
    assert reason == "no runner offers tier macos"


def test_no_remote_config_or_no_runners(tool) -> None:
    """Both read the same."""
    wanted = "no remote runners configured"
    assert refusal(tool, tool.check_config({})[0]) == wanted
    assert refusal(tool, config_for(tool, runners={})) == wanted


def test_the_first_reason_wins(tool) -> None:
    """The order is gpu, work tree, runners, rig, job, never_remote."""
    worst = {
        "gpu": True,
        "work_tree_root": None,
        "runner": "runner-z",
        "rig": "oin-rig",
        "job": "build",
    }
    assert refusal(tool, **worst) == "--gpu jobs never run remotely"
    worst["gpu"] = False
    assert refusal(tool, **worst) == "not inside a git work tree"
    worst["work_tree_root"] = "/srv/oin/project"
    assert refusal(tool, **worst) == "unknown runner runner-z"
    worst["runner"] = "runner-a"
    assert refusal(tool, **worst) == "rig oin-rig is not on remote.remote_rigs"
    worst["rig"] = "rig-x"
    assert refusal(tool, **worst) == "job build is not on remote.remote_jobs"
    worst["job"] = "check"
    assert refusal(tool, **worst) == "never_remote: oin"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"work_tree_root": "/srv/OIN-SMILES/project"}, "never_remote: oin"),
        ({"work_tree_root": "/srv/work/oin-dev"}, "never_remote: oin"),
        ({"rig": "Kernel-queue"}, "never_remote: kernel"),
        ({"work_tree_root": "/srv/coin/join"}, None),  # a prefix, never a substring (D4)
        ({"rig": "coin-rig"}, None),
    ],
)
def test_never_remote_is_a_case_insensitive_prefix(tool, changes, reason) -> None:
    """The rig name and each path component of the work tree; the reason names no path."""
    assert refusal(tool, **changes) == reason


def test_never_remote_names_the_entry_as_configured(tool) -> None:
    """An upper-case entry matches a lower-case component and is quoted as written."""
    config = config_for(tool, never_remote=["Secret"])
    assert refusal(tool, config, work_tree_root="/srv/secrets") == "never_remote: Secret"


# ------------------------------------------------------------------------------- the fake `ssh`


def test_the_fake_ssh_records_and_fails_by_default(host) -> None:
    """The first `ssh` on PATH logs its argv and exits 255 until a later test says otherwise."""
    assert shutil.which("ssh") == str(host.ssh.path)  # first: a bare `ssh` below must be this one
    done = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "alias-a"], capture_output=True, text=True, check=False
    )
    assert (done.returncode, done.stderr) == (255, "ssh: fake: no transport configured\n")
    assert host.ssh.calls == [["-o", "BatchMode=yes", "alias-a"]]
    host.ssh.reply(stdout="up\n", rc=0)
    done = subprocess.run(["ssh", "alias-a"], capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout, done.stderr) == (0, "up\n", "")


def test_the_guard_refuses_the_real_ssh(host) -> None:
    """The host's own `ssh`, by absolute path, is refused, recorded and never run."""
    assert host.ssh.path.exists()  # first: without the harness nothing below may run
    with pytest.raises(RuntimeError, match="no test reaches a real runner"):
        subprocess.run(["/usr/bin/ssh", "-V"], capture_output=True, check=False)
    assert conftest._GUARD["seen"] == ["subprocess.Popen /usr/bin/ssh"]
    conftest._GUARD["seen"].clear()  # expected here; the autouse guard fails on any other


# The cases below name a path that does not exist: a broken guard could run nothing there.
ABSENT = "/nonexistent-hacf"


@pytest.mark.parametrize("name", ["ssh", "scp", "sftp"])
@pytest.mark.parametrize("how", ["Popen", "execv", "posix_spawn"])
def test_the_guard_covers_every_way_to_run(name, how) -> None:
    """`ssh`, `scp` and `sftp`, by `Popen`, `os.exec` and `os.posix_spawn`."""
    path = f"{ABSENT}/{name}"
    with pytest.raises(RuntimeError, match="no test reaches a real runner"):
        if how == "Popen":
            subprocess.run([path], check=False)
        elif how == "execv":
            os.execv(path, [name])
        else:
            os.posix_spawn(path, [name], dict(os.environ))
    assert len(conftest._GUARD["seen"]) == 1
    conftest._GUARD["seen"].clear()


def test_the_guard_resolves_a_bare_name_on_the_given_path(host, tmp_path) -> None:
    """A bare `ssh` is judged by the file its PATH finds: outside tmp_path it is refused."""
    assert host.ssh.path.exists()
    with pytest.raises(RuntimeError, match="no test reaches a real runner"):
        subprocess.run(["ssh"], env={"PATH": ABSENT}, check=False)
    conftest._GUARD["seen"].clear()
    env = {"PATH": str(host.ssh.base)}
    assert subprocess.run(["ssh"], env=env, capture_output=True, check=False).returncode == 255
    link = tmp_path / "ssh"
    link.symlink_to(f"{ABSENT}/ssh")  # a link out of tmp_path is not a fake
    with pytest.raises(RuntimeError, match="no test reaches a real runner"):
        subprocess.run([str(link)], check=False)
    conftest._GUARD["seen"].clear()


def test_the_example_still_parses(tool) -> None:
    """host.example.yml sets no remote runner."""
    assert yaml.safe_load(conftest.EXAMPLE.read_text(encoding="utf-8")).get("remote") is None
    assert tool.load_config(conftest.EXAMPLE)[0]["remote"] is None
