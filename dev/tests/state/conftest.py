"""Shared fixtures of the state tool tests: an isolated HOME, four fixture roots and a fake `rig`.

Every test points HOME and the XDG dirs under tmp_path, and HACF_STATE_RIG at a fake, so no test
reads the user's state, config or specs, or calls the host's `rig`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml
from conftest import REPO_ROOT
from host_ops.conftest import FakeRig

TOOL = REPO_ROOT / "openrig" / "hacf" / "bin" / "hacf-state.py"
RULES = REPO_ROOT / "openrig" / "hacf" / "state-allow.yml"
RIG = "demo-rig"


def load_tool() -> types.ModuleType:
    """The tool, compiled in-process so no bytecode lands beside the shipped file."""
    module = types.ModuleType("hacf_state")
    module.__file__ = str(TOOL)
    exec(compile(TOOL.read_text(encoding="utf-8"), str(TOOL), "exec"), module.__dict__)
    return module


class Fixture:
    """One isolated host with the rig's four roots and a person-owned `state:` block."""

    def __init__(self, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Create the roots and point every seam under `base`."""
        self.base = base
        self.home = base / "home"
        self.project = base / "project"
        self.hacf = self.home / ".hacf" / RIG
        self.rigspec = base / "specs" / RIG
        self.topology_root = base / "topology"
        self.topology = self.topology_root / "rigs" / RIG
        for path in (self.hacf, self.project / "missions", self.rigspec, self.topology):
            path.mkdir(parents=True)
        self.config = base / "xdg-config" / "hacf" / "host.yml"
        self.config.parent.mkdir(parents=True)
        self.rig = FakeRig(base / "fake-rig")
        self.rig.reply(
            "specs ls --json",
            [{"kind": "rig", "name": RIG, "sourcePath": str(self.rigspec / "rig.yaml")}],
        )
        self.rig.reply("config get topology.root", f"{self.topology_root}\n")
        self.state: dict = {"deny": ["**/*record*"]}
        self.save()
        for name in ("HACF_HOST_RIG", "OPENRIG_SESSION_NAME", "XDG_RUNTIME_DIR"):
            monkeypatch.delenv(name, raising=False)
        for name, value in (
            ("HOME", self.home),
            ("OPENRIG_HOME", base / "openrig-home"),
            ("XDG_CONFIG_HOME", base / "xdg-config"),
            ("XDG_STATE_HOME", base / "xdg-state"),
            ("XDG_DATA_HOME", base / "xdg-data"),
            ("HACF_HOST_STATE_DIR", base / "host-state"),
            ("HACF_HEAVY_LOCK_PATH", base / "xdg-state" / "heavy-job.lock"),
            ("HACF_STATE_RIG", self.rig.path),
        ):
            monkeypatch.setenv(name, str(value))

    def save(self) -> None:
        """Write host.yml from `self.state`."""
        config = {"projects": {RIG: str(self.project)}, "state": self.state}
        self.config.write_text(yaml.safe_dump(config), encoding="utf-8")

    def set(self, **keys: object) -> None:
        """Set keys of the `state:` block and write host.yml."""
        self.state.update(keys)
        self.save()

    def rig_entry(self, **keys: object) -> None:
        """Set keys of `state.rigs.<rig>` and write host.yml."""
        self.state.setdefault("rigs", {}).setdefault(RIG, {}).update(keys)
        self.save()

    def put(self, root: str, rel: str, data: str | bytes = "text\n") -> Path:
        """Write one file under a root."""
        path = getattr(self, root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    tool = TOOL

    def load(self) -> types.ModuleType:
        """The tool as a module, for in-process calls."""
        return load_tool()

    @property
    def listing(self) -> Path:
        """The full listing `plan` writes."""
        return self.hacf / "state-plan.txt"

    def listed(self, kind: str) -> list[str]:
        """The `<kind> ...` lines of the listing, without the kind."""
        lines = self.listing.read_text(encoding="utf-8").splitlines()
        return [line[len(kind) + 1 :] for line in lines if line.startswith(f"{kind} ")]

    def included(self) -> list[str]:
        """The `<root>/<rel>` of every included file in the listing."""
        return [line.split("  [")[0] for line in self.listed("included")]

    def excluded(self) -> dict[str, str]:
        """`<root>/<rel>` -> reason, for every exclusion in the listing."""
        found = {}
        for line in self.listed("excluded"):
            reason, rest = line.split(" ", 1)
            found[rest.split("  [")[0]] = reason
        return found

    def plan(self, *args: str) -> subprocess.CompletedProcess:
        """Run `hacf-state.py plan --rig <rig>` as a user does."""
        return self.cli("plan", "--rig", RIG, *args)

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        """Run the script with the isolated environment."""
        return subprocess.run(
            [sys.executable, str(TOOL), *args],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            timeout=60,
            check=False,
        )

    def rules_hash(self) -> str:
        """The rules hash `plan --rules-hash` prints."""
        done = self.plan("--rules-hash")
        assert done.returncode == 0, done.stderr
        return done.stdout.splitlines()[0].split()[-1]


@pytest.fixture
def fix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fixture:
    """An isolated host with an empty fixture rig."""
    return Fixture(tmp_path, monkeypatch)


@pytest.fixture
def tool() -> types.ModuleType:
    """The tool as a module."""
    return load_tool()


def tree(root: Path) -> dict[str, tuple[int, int]]:
    """Every path under `root`: its size and mtime."""
    return {
        str(p.relative_to(root)): (p.lstat().st_size, p.lstat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if not p.is_dir()
    }


def canonical(value: object) -> str:
    """The canonical JSON the rules hash is taken over."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))
