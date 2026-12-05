"""Shared fixtures of the host tool tests: an isolated host, a fake `rig` and a fake `systemctl`.

Every test points the state dir, the XDG dirs, the heavy lock and HACF_HOST_RIG under tmp_path,
so no test reads the user's host state or config or calls the host's `rig`. A fake `systemctl` is
first on PATH and the user bus variables are unset, so no test reaches the host's systemd. A fake
`nvidia-smi` is first on PATH too, and a guard fails any test whose process opens the host's
`nvidia-smi` or the real heavy-job lock (P129).
"""

from __future__ import annotations

import json
import os
import pwd
import shutil
import sys
import types
from pathlib import Path

import pytest
from conftest import REPO_ROOT

# HACF_HOST_UNDER_TEST (test-only) points every test at a build copy of the tool, so a slice can be
# proved before the live file (which every seat and the supervisor run) is swapped.
TOOL = Path(os.environ.get("HACF_HOST_UNDER_TEST") or REPO_ROOT / "openrig/hacf/bin/hacf-host.py")
EXAMPLE = REPO_ROOT / "openrig" / "hacf" / "host.example.yml"

# The fake `rig`: it logs each call's argv and replays the canned reply keyed on that argv (or on
# a key ending in " *" that starts it). A reply's `then` replaces replies once it is used, so a
# verb that changes the host (`down`, `up`) changes what the next reads see.
FAKE_RIG = """\
#!{python}
import json, re, sys, time
base = {base!r}
argv = sys.argv[1:]
with open(base + "/calls.jsonl", "a") as log:
    log.write(json.dumps(argv) + "\\n")
replies = json.load(open(base + "/replies.json"))
line = " ".join(argv)
reply = replies.get(line)
if reply is None:
    starts = [k for k in replies if k.endswith(" *") and line.startswith(k[:-1])]
    reply = replies[starts[0]] if starts else None
if reply is None:
    sys.stderr.write("fake rig: no reply for " + " ".join(argv) + "\\n")
    sys.exit(99)
if reply.get("queue_rules") and "--human-intent" in argv:
    # OpenRig 0.7.23's two refusals (queue-repository.js:2416-2425).
    intent = argv[argv.index("--human-intent") + 1]
    to = argv[argv.index("--destination") + 1]
    human = re.fullmatch(r"human(-[A-Za-z0-9._-]+)?@(kernel|host)|[A-Za-z0-9._:-]+@external", to)
    if intent not in ("decision", "update") or not human:
        sys.stderr.write("invalid_human_notification\\n")
        sys.exit(1)
if "then" in reply:
    json.dump({{**replies, **reply["then"]}}, open(base + "/replies.json", "w"))
time.sleep(reply.get("sleep", 0))
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("rc", 0))
"""


class FakeRig:
    """The canned replies of the fake `rig` and the calls it received."""

    def __init__(self, base: Path) -> None:
        """Write the executable under `base`, with no reply yet."""
        base.mkdir()
        self.base = base
        self.path = base / "rig"
        self.path.write_text(FAKE_RIG.format(python=sys.executable, base=str(base)))
        self.path.chmod(0o755)
        self.replies: dict[str, dict] = {}
        self._save()

    def _save(self) -> None:
        (self.base / "replies.json").write_text(json.dumps(self.replies))

    def reply(self, argv: str, stdout: object = "", **extra: object) -> None:
        """Answer `rig <argv>`; a non-string `stdout` is sent as JSON."""
        text = stdout if isinstance(stdout, str) else json.dumps(stdout)
        self.replies[argv] = {"stdout": text, **extra}
        self._save()

    def running(self, *names: str) -> None:
        """Answer `rig ps --json` with one running rig per name."""
        self.reply("ps --json", [{"name": n, "rigName": n, "status": "running"} for n in names])

    @property
    def calls(self) -> list[list[str]]:
        """The argv of every call, in order."""
        log = self.base / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]


# The fake `systemctl`: it logs each call's argv and replies by the verb after `--user`.
FAKE_SYSTEMCTL = """\
#!{python}
import json, sys
base = {base!r}
argv = sys.argv[1:]
with open(base + "/calls.jsonl", "a") as log:
    log.write(json.dumps(argv) + "\\n")
replies = json.load(open(base + "/replies.json"))
reply = replies.get(argv[1] if len(argv) > 1 else "", {{}})
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(reply.get("rc", 0))
"""


class FakeSystemctl:
    """The canned replies of the fake `systemctl`, by verb, and the calls it received."""

    def __init__(self, base: Path) -> None:
        """Write the executable under `base`; every verb succeeds until told otherwise."""
        base.mkdir()
        self.base = base
        self.path = base / "systemctl"
        self.path.write_text(FAKE_SYSTEMCTL.format(python=sys.executable, base=str(base)))
        self.path.chmod(0o755)
        self.replies: dict[str, dict] = {}
        self._save()

    def _save(self) -> None:
        (self.base / "replies.json").write_text(json.dumps(self.replies))

    def reply(self, verb: str, stdout: str = "", **extra: object) -> None:
        """Answer `systemctl --user <verb> ...`."""
        self.replies[verb] = {"stdout": stdout, **extra}
        self._save()

    @property
    def calls(self) -> list[list[str]]:
        """The argv of every call, in order."""
        log = self.base / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]


# The fake `nvidia-smi`: it answers the utilisation query (the n-th call gets the n-th figure of
# `util`, then the last) and the compute-apps query (pids only, or pid, name and MB).
FAKE_SMI = """\
#!{python}
import json, sys
base = {base!r}
argv = sys.argv[1:]
state = json.load(open(base + "/smi.json"))
with open(base + "/calls.jsonl", "a") as log:
    log.write(json.dumps(argv) + "\\n")
if state["rc"]:
    sys.exit(state["rc"])
if argv[0] == "--query-gpu=utilization.gpu,memory.free,memory.total":
    seen = sum("--query-gpu=" in line for line in open(base + "/calls.jsonl")) - state["since"]
    util = state["util"][min(seen, len(state["util"])) - 1]
    print(f"{{util}}, {{state['free']}}, {{state['total']}}")
elif argv[0] == "--query-compute-apps=pid":
    for pid, _, _ in state["apps"]:
        print(pid)
elif argv[0] == "--query-compute-apps=pid,process_name,used_memory":
    for app in state["apps"]:
        print(", ".join(map(str, app)))
else:
    sys.exit(98)
"""


class FakeSmi:
    """A fake `nvidia-smi` under `base`; by default an idle GPU with nothing listed."""

    def __init__(self, base: Path) -> None:
        """Write the executable under `base`."""
        base.mkdir()
        self.base = base
        self.path = base / "nvidia-smi"
        self.path.write_text(FAKE_SMI.format(python=sys.executable, base=str(base)))
        self.path.chmod(0o755)
        self.set()

    def set(
        self,
        util: tuple = (0,),
        free: int = 6300,
        total: int = 8192,
        apps: tuple = (),
        rc: int = 0,
    ) -> None:
        """What the next calls answer (atomically, so a poll never reads half a file)."""
        log = self.base / "calls.jsonl"
        since = log.read_text().count("--query-gpu=") if log.exists() else 0
        state = {"util": list(util), "free": free, "total": total, "apps": list(apps), "rc": rc}
        tmp = self.base / "smi.tmp"
        tmp.write_text(json.dumps({**state, "since": since}))
        os.replace(tmp, self.base / "smi.json")


# The host's own GPU tool and heavy-job lock, which no test may open (P129).
REAL_SMI = "/usr/bin/nvidia-smi"
REAL_LOCK_DIR = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, ".local", "state", "hacf")
_GUARD: dict = {"on": False, "seen": []}


def _guard_hook(event: str, args: tuple) -> None:
    """Refuse and record this process opening or running what no test may (audit hooks stay)."""
    if not _GUARD["on"] or event not in ("open", "subprocess.Popen", "os.exec", "os.posix_spawn"):
        return
    target = args[0]
    if not isinstance(target, (str, bytes, os.PathLike)):
        return
    path = os.fsdecode(target)
    if path == REAL_SMI or path.startswith(os.path.join(REAL_LOCK_DIR, "heavy-job")):
        _GUARD["seen"].append(f"{event} {path}")
        raise RuntimeError(f"P129: a test reached {path}")


sys.addaudithook(_guard_hook)


@pytest.fixture(autouse=True)
def real_host_guard(host: "Host", tmp_path: Path):
    """Fail a test that reaches the host's `nvidia-smi` or real heavy-job lock (P129)."""
    assert shutil.which("nvidia-smi").startswith(str(tmp_path))
    assert os.environ["HACF_HEAVY_LOCK_PATH"].startswith(str(tmp_path))
    _GUARD.update(on=True, seen=[])
    yield
    _GUARD["on"] = False
    assert _GUARD["seen"] == []


class Host:
    """One isolated host: its dirs, its config file, its fake `rig`, `systemctl` and GPU tool."""

    def __init__(self, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Point every seam under `base`."""
        self.base = base
        self.state = base / "host-state"
        self.config = base / "xdg-config" / "hacf" / "host.yml"
        self.rig = FakeRig(base / "fake-rig")
        self.rig.running()
        self.systemctl = FakeSystemctl(base / "fake-systemctl")
        self.smi = FakeSmi(base / "fake-smi")
        path = os.pathsep.join(
            (str(self.systemctl.base), str(self.smi.base), os.environ.get("PATH", ""))
        )
        monkeypatch.setenv("PATH", path)
        for name in ("OPENRIG_SESSION_NAME", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
            monkeypatch.delenv(name, raising=False)
        for name, value in (
            ("HOME", base / "home"),
            ("OPENRIG_HOME", base / "openrig-home"),  # never the real specs dir
            ("HACF_HOST_STATE_DIR", self.state),
            ("XDG_CONFIG_HOME", base / "xdg-config"),
            ("XDG_STATE_HOME", base / "xdg-state"),
            ("XDG_DATA_HOME", base / "xdg-data"),
            ("HACF_HEAVY_LOCK_PATH", base / "xdg-state" / "hacf" / "heavy-job.lock"),
            ("HACF_HOST_RIG", self.rig.path),
        ):
            monkeypatch.setenv(name, str(value))

    def write_config(self, text: str) -> Path:
        """Write the host config and return its path."""
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.config.write_text(text, encoding="utf-8")
        return self.config

    def project(self, name: str) -> Path:
        """A project root with a missions/ dir."""
        root = self.base / "projects" / name
        (root / "missions").mkdir(parents=True)
        return root


@pytest.fixture(autouse=True)
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    """Every test runs on its own isolated host."""
    return Host(tmp_path, monkeypatch)


@pytest.fixture
def tool() -> types.ModuleType:
    """The tool, compiled in-process so no bytecode lands beside the shipped file."""
    module = types.ModuleType("hacf_host")
    module.__file__ = str(TOOL)
    exec(compile(TOOL.read_text(encoding="utf-8"), str(TOOL), "exec"), module.__dict__)
    return module
