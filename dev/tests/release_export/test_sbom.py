"""Tests of dev/release_sbom.py and the gate's `sbom` step (v0618 OPR.99.0.33.5).

Offline and synthetic. `uv` is a shim on `PATH` under `tmp_path` that writes a CycloneDX document
the test builds, with a new `serialNumber` and `timestamp` on each call, and records its argv, its
`UV_*` environment and its working directory. No network, no real uv, no package is touched.
"""

from __future__ import annotations

import hashlib
import json
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_gate import rx

DEV = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DEV))
import release_sbom  # noqa: E402

ARGV = [
    "uv",
    "export",
    "--frozen",
    "--format",
    "cyclonedx1.5",
    "--only-group",
    "dev",
    "--no-emit-project",
]

SHIM = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
control = json.load(open(os.path.join(here, "control.json")))
counter = os.path.join(here, "count")
n = int(open(counter).read()) + 1 if os.path.exists(counter) else 1
open(counter, "w").write(str(n))
with open(os.path.join(here, "calls.jsonl"), "a") as log:
    uv_env = {{k: v for k, v in os.environ.items() if k.startswith("UV_")}}
    row = {{"argv": ["uv"] + sys.argv[1:], "env": uv_env, "cwd": os.getcwd()}}
    log.write(json.dumps(row) + "\\n")
if control["mode"] == "fail":
    sys.stderr.write("warning: first line\\nerror: " + control["last"] + "\\n")
    sys.exit(1)
alpha = n if control["mode"] == "third" else 0
doc = {{
    "bomFormat": "CycloneDX",
    "specVersion": "1.5",
    "version": 1,
    "serialNumber": "urn:uuid:run-%d" % n,
    "metadata": {{"timestamp": "2000-01-0%dT00:00:00Z" % n, "tools": [{{"name": "uv"}}]}},
    "components": [
        {{"type": "library", "name": "alpha", "version": "1.%d" % alpha}},
        {{"type": "library", "name": "beta", "version": "2.0"}},
        {{"type": "library", "name": "gamma", "version": "3.0"}},
    ],
    "dependencies": [],
}}
sys.stderr.write("warning: experimental\\n")
sys.stdout.write(json.dumps(doc, indent=2) + "\\n")
"""


class Shim:
    """The `uv` shim: where it lives and what it recorded."""

    def __init__(self, directory: Path) -> None:
        """Remember the shim directory."""
        self.dir = directory

    def mode(self, mode: str, last: str = "") -> None:
        """`ok`, `third` (a component version changes per call) or `fail` (exit 1, `last`)."""
        (self.dir / "control.json").write_text(json.dumps({"mode": mode, "last": last}))

    def calls(self) -> list[dict]:
        """Every recorded call, oldest first."""
        path = self.dir / "calls.jsonl"
        return [json.loads(ln) for ln in path.read_text().splitlines()] if path.exists() else []


def install_shim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Shim:
    """Put a `uv` shim first on PATH and clear every UV_* variable of the caller."""
    directory = tmp_path / "shim-bin"
    directory.mkdir()
    script = directory / "uv"
    script.write_text(SHIM.format(python=sys.executable))
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    shim = Shim(directory)
    shim.mode("ok")
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    for key in [k for k in __import__("os").environ if k.startswith("UV_")]:
        monkeypatch.delenv(key)
    return shim


@pytest.fixture
def shim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Shim:
    """A working shim."""
    return install_shim(tmp_path, monkeypatch)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A stand-in for the gate's public-only clone."""
    path = tmp_path / "clone"
    path.mkdir()
    return path


def normalised(doc: dict) -> str:
    """The second sha256's definition, written out again here."""
    doc = json.loads(json.dumps(doc))
    doc.pop("serialNumber", None)
    doc["metadata"].pop("timestamp", None)
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sbom_step(clone: Path, report_dir: Path):
    """Run the gate's step 14 on a stand-in run; return its outcome."""
    release = SimpleNamespace(version="9.9.9")
    run = SimpleNamespace(clone=clone, report_dir=report_dir, release=release)
    out = rx.StepOutcome(14, "sbom")
    dict(rx.STEPS)["sbom"](run, out)
    return out


def test_t1_argv_environment_and_no_network_setting(
    shim: Shim, clone: Path, tmp_path: Path
) -> None:
    """The argv is exactly MR 1's, `UV_OFFLINE=1` is set, and no other uv setting is passed."""
    release_sbom.write_sbom(clone, tmp_path / "out", "9.9.9")
    calls = shim.calls()
    assert calls and all(c["argv"] == ARGV for c in calls)
    assert all(c["env"] == {"UV_OFFLINE": "1"} for c in calls)
    assert all(Path(c["cwd"]).resolve() == clone.resolve() for c in calls)
    assert not any("offline" in a or "index" in a or "proxy" in a for c in calls for a in c["argv"])


def test_t2_two_runs_differ_in_sha256_and_agree_normalised(
    shim: Shim, clone: Path, tmp_path: Path
) -> None:
    """Two real runs: different file sha256, equal normalised sha256, MR 1's file name."""
    first = release_sbom.write_sbom(clone, tmp_path / "one", "9.9.9")
    second = release_sbom.write_sbom(clone, tmp_path / "two", "9.9.9")
    assert first.path == tmp_path / "one" / "sbom-9.9.9.cdx.json"
    assert second.path.name == "sbom-9.9.9.cdx.json"
    assert first.sha256 != second.sha256
    assert first.normalised_sha256 == second.normalised_sha256
    assert first.sha256 == hashlib.sha256(first.path.read_bytes()).hexdigest()
    assert first.normalised_sha256 == normalised(json.loads(first.path.read_text()))
    assert first.components == 3


def test_t3_a_third_field_that_varies_fails_naming_its_path(
    shim: Shim, clone: Path, tmp_path: Path
) -> None:
    """MR 3: only two fields are removed; any other difference fails and names the first path."""
    shim.mode("third")
    out = sbom_step(clone, tmp_path / "report")
    assert out.verdict == "FAIL"
    assert "components[0].version" in out.note
    assert not (tmp_path / "report" / "sbom-9.9.9.cdx.json").exists()


def test_t4_a_failing_uv_fails_with_its_last_line(shim: Shim, clone: Path, tmp_path: Path) -> None:
    """MR 4: uv failing (offline, missing, a stale lock) fails the step with uv's last line."""
    shim.mode("fail", last="the lockfile needs to be updated")
    out = sbom_step(clone, tmp_path / "report")
    assert out.verdict == "FAIL"
    assert out.note.endswith("error: the lockfile needs to be updated")


def test_a_missing_uv_fails_the_step(
    clone: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No `uv` on PATH: the step fails and says so."""
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    out = sbom_step(clone, tmp_path / "report")
    assert out.verdict == "FAIL"
    assert "uv" in out.note


def test_the_step_reports_both_sha256s_and_the_component_count(
    shim: Shim, clone: Path, tmp_path: Path
) -> None:
    """MR 4's report line, and the file sits in the report directory."""
    out = sbom_step(clone, tmp_path / "report")
    written = tmp_path / "report" / "sbom-9.9.9.cdx.json"
    doc = json.loads(written.read_text())
    expected = (
        f"sbom: sbom-9.9.9.cdx.json sha256 {hashlib.sha256(written.read_bytes()).hexdigest()} "
        f"normalised {normalised(doc)} components 3"
    )
    assert (out.verdict, out.note) == ("PASS", expected)
    assert out.exit_code == "0"


def test_the_step_without_a_clone_fails(tmp_path: Path) -> None:
    """Step 5 made no clone: nothing to export."""
    out = sbom_step(None, tmp_path / "report")  # type: ignore[arg-type]
    assert out.verdict == "FAIL"


def test_t5_the_step_list_has_sbom_after_licences() -> None:
    """MR 4: `sbom` follows `licences`, and steps 1-11 are unchanged."""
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
    assert names.index("sbom") == names.index("licences") + 1
