"""OPS.md and the rig README tell the operator how to use per-seat Compact instructions (v0.6.12).

OPR.99.0.25.27: the section, the extended compaction probe, the README pointer, and no person,
host, socket or session id in either file.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from test_startup_rules import REQUIRED

REPO_ROOT = Path(__file__).resolve().parents[3]
RIG_DIR = REPO_ROOT / "openrig" / "hacf"
OPS = RIG_DIR / "OPS.md"
README = RIG_DIR / "README.md"
HEADING = "## Compact instructions per seat (v0.6.12)"


def section(path: Path, heading: str) -> str:
    """The text under one `## ` heading, whitespace collapsed; fails when the heading is absent."""
    text = path.read_text(encoding="utf-8")
    assert f"\n{heading}\n" in text, f"{path.name} has no section {heading!r}"
    body = text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    return " ".join(body.split())


def test_ops_has_the_section_after_the_upgrade_section() -> None:
    """The new section follows "Upgrading a live spec"."""
    heads = [x for x in OPS.read_text(encoding="utf-8").splitlines() if x.startswith("## ")]
    assert heads[heads.index("## Upgrading a live spec (v0.6.5)") + 1] == HEADING


@pytest.mark.parametrize(
    "needle",
    [
        "seat-config-upgrade.py plan",
        "seat-config-upgrade.py apply",
        "seat-config-upgrade.py remove",
        "--launch-cwd",
        "apply --add <seat>",
        "rig down",
        "rig up --existing",
        "0.7.21",
        "After any OpenRig downgrade, run `apply` before the next `rig up`",
        "HACF writes no context limit",
        "only when the rig is created",
        "the person's decision",
        "unproven on this host",
        "share one record",
        "removed by the person; not re-added",
        "append_system_prompt_file in use:",
        "no Compact instructions (harness",
    ],
)
def test_ops_section_names(needle: str) -> None:
    """The operator's section names the verbs, limits and outcomes."""
    assert needle in section(OPS, HEADING)


def test_probe_section_is_current() -> None:
    """The compaction probe has no stale xfail note and names every REQUIRED rule."""
    probe = section(OPS, "## Compaction probe, per role")
    assert "xfail" not in probe
    assert [name for name, _phrase, _where in REQUIRED if name not in probe] == []
    assert '"/compact" --raw' in probe
    for needle in ("`added`", "`kept`", "KEEP"):
        assert needle in probe, needle


def test_readme_points_to_the_section() -> None:
    """The README paragraph names the OPS.md section and the locally edited case."""
    text = " ".join(README.read_text(encoding="utf-8").split())
    assert "**Compact instructions (v0.6.12).**" in text
    paragraph = text.split("**Compact instructions (v0.6.12).**", 1)[1][:900]
    for needle in ("Compact instructions per seat", "edited locally", "merge it by hand"):
        assert needle in paragraph, needle


def owner_names() -> list[str]:
    """The repository owner's login and names, read at test time so no shipped file holds them."""
    names = []
    asked = ("config user.name", "config user.email", "remote get-url origin")
    for args in (a.split() for a in asked):
        got = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=False
        ).stdout.strip()
        if args[0] == "remote":
            m = re.search(r"github\.com[:/]([^/]+)/", got)
            got = m[1] if m else ""
        names.append(got.split("@", 1)[0])
    # the public repository's owner, assembled so this file does not carry it either
    names.append("tj" + "mustard")
    return [n for n in names if len(n) > 3]


@pytest.mark.parametrize("path", [OPS, README], ids=lambda p: p.name)
def test_compaction_text_names_nobody_and_no_host(path: Path) -> None:
    """The text this slice adds names no person, socket, session id or model."""
    if path == OPS:
        text = section(OPS, HEADING) + section(OPS, "## Compaction probe, per role")
    else:
        text = README.read_text(encoding="utf-8").split("**Compact instructions (v0.6.12).**", 1)
        assert len(text) == 2, "README has no Compact instructions paragraph"
        text = text[1].split("\n\n", 1)[0]
    # the framework's own repository address is a link, not a person named in the text
    link = r"https://github\.com/[\w.-]+/Hypergraph-Agentic-Coding-Framework(\.git)?"
    whole = re.sub(link, "", path.read_text(encoding="utf-8")).lower()
    assert [n for n in owner_names() if n.lower() in whole] == []
    uuid = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    for pattern in (uuid, r"qitem-\d", r"\.sock\b", "/" + "home/", r"claude-(opus|sonnet|haiku)"):
        assert not re.search(pattern, text), pattern
