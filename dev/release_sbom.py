#!/usr/bin/env python3
"""A CycloneDX bill of materials of HACF's locked dev toolchain, offline (v0.6.18).

`write_sbom` runs `uv export --frozen --format cyclonedx1.5 --only-group dev --no-emit-project` in
the gate's public-only clone with `UV_OFFLINE=1`, writes what uv printed as
`sbom-<version>.cdx.json` and returns two sha256s: one of the file as written, and one of the
same JSON without the two fields that change on every run (`serialNumber` and
`metadata.timestamp`), so that two runs agree.

The bill lists HACF's locked dev toolchain only, the dev-locked `pyyaml` among it. The PyYAML that
the installer installs for the kit's runtime, without a pinned version, is not what this file
records. uv writes no licences, so the file holds none; the release gate's `licences` step reports
them beside it. Nothing is added to what uv wrote, and nothing is installed, synced or fetched.

`--frozen` exports the lock as it is: a `uv.lock` that no longer matches `pyproject.toml` is
exported without a complaint. The gate's earlier steps catch a stale lock, because `check.sh`
(step 6) and `ruff` (step 7) run `uv run --locked`, which fails on one.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

UV_ARGV = [
    "uv",
    "export",
    "--frozen",
    "--format",
    "cyclonedx1.5",
    "--only-group",
    "dev",
    "--no-emit-project",
]


class SbomError(Exception):
    """The bill could not be written, or two runs disagreed beyond the two removed fields."""


@dataclass(frozen=True)
class SbomResult:
    """The file written, its two sha256s and how many components it lists."""

    path: Path
    sha256: str
    normalised_sha256: str
    components: int


def _export(clone: Path) -> bytes:
    """One offline `uv export` run in `clone`: its stdout, or `SbomError` with uv's last line."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["UV_OFFLINE"] = "1"
    try:
        proc = subprocess.run(
            UV_ARGV,
            cwd=clone,
            env=env,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise SbomError(f"uv could not run: {exc.strerror or exc}") from exc
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        last = lines[-1] if lines else "no output"
        raise SbomError(f"uv exit {proc.returncode}; {last}")
    return proc.stdout


def _parse(raw: bytes) -> dict[str, Any]:
    """The JSON document uv printed, as a dict."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SbomError(f"uv printed no JSON document: {exc}") from exc
    if not isinstance(doc, dict):
        raise SbomError("uv printed JSON that is not an object")
    return doc


def normalise(doc: dict[str, Any]) -> dict[str, Any]:
    """A copy of `doc` without `serialNumber` and `metadata.timestamp`: the only two removals."""
    copy = json.loads(json.dumps(doc))
    copy.pop("serialNumber", None)
    metadata = copy.get("metadata")
    if isinstance(metadata, dict):
        metadata.pop("timestamp", None)
    return copy


def normalised_sha256(doc: dict[str, Any]) -> str:
    """The sha256 of the normalised document, keys sorted, no spaces, UTF-8."""
    text = json.dumps(normalise(doc), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def first_difference(a: Any, b: Any, path: str = "") -> str | None:
    """The JSON path of the first difference between `a` and `b`, or None if they are equal."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            here = f"{path}.{key}" if path else str(key)
            if key not in a or key not in b:
                return here
            found = first_difference(a[key], b[key], here)
            if found:
                return found
        return None
    if isinstance(a, list) and isinstance(b, list):
        for index in range(max(len(a), len(b))):
            here = f"{path}[{index}]"
            if index >= len(a) or index >= len(b):
                return here
            found = first_difference(a[index], b[index], here)
            if found:
                return found
        return None
    return None if a == b and type(a) is type(b) else (path or "$")


def write_sbom(clone: Path, out_dir: Path, version: str) -> SbomResult:
    """Run uv twice in `clone`, check the runs agree, write the first as `sbom-<version>.cdx.json`.

    Raises `SbomError` when uv fails (with its last line) or when the two runs differ in any field
    other than the two removed ones (naming the first differing path; the fix is a slice, not a
    wider removal).
    """
    first = _export(clone)
    second = _export(clone)
    doc, other = _parse(first), _parse(second)
    path = first_difference(normalise(doc), normalise(other))
    if path:
        raise SbomError(f"two runs differ beyond serialNumber and metadata.timestamp at {path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"sbom-{version}.cdx.json"
    target.write_bytes(first)
    components = doc.get("components")
    return SbomResult(
        path=target,
        sha256=hashlib.sha256(first).hexdigest(),
        normalised_sha256=normalised_sha256(doc),
        components=len(components) if isinstance(components, list) else 0,
    )
