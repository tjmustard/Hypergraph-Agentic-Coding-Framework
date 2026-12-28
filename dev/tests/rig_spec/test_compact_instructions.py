"""The kit's per-role Compact instructions files (v0612 OPR.99.0.25.23).

`openrig/hacf/compact/` holds one hard-rules file per profile (a shared core and a role tail), the
PreCompact KEEP hook plugin and `members.yml`, the two member keys per profile. Nothing attaches
them to a seat here, and OpenRig never reads `members.yml`.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
import yaml
from test_startup_rules import REPO_ROOT, REQUIRED, RIG_DIR, ROLES, squash

COMPACT = RIG_DIR / "compact"
PLUGIN = COMPACT / "plugin"
TAIL_HEADING = "\n## Your role: "

RECHECK = (
    "After a compaction, if OpenRig's restore message is present, follow it first (it is "
    "read-only). Then, before any action that changes state, re-check live state: "
    "`rig whoami --json`, your queue rows, the run record, your mission and loop notes, and "
    "(builder) `git status`, `git rev-parse HEAD` and the branch. Live state wins over the summary."
)
NEVER_READ = (
    "the never-read file (`${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt`): name its path "
    "only; never list its entries in a summary, note or packet."
)
LICENCE_SCOPE = (
    "Third-party code includes vendored or copied-in code; this project's own code, whoever wrote "
    "it, and HACF's code are not third-party."
)
LICENCE_DATA = (
    "It covers data too: never open a third-party data file to judge it; read its licence "
    "statement or landing page, and keep research-use data out of git."
)


def licence_safe() -> str:
    """The compact Safe sentence, rendered from the one source (v0.6.14), not typed here."""
    scripts = str(REPO_ROOT / ".agents" / "scripts")
    sys.path.insert(0, scripts)
    try:
        import hyper_licences
    finally:
        sys.path.remove(scripts)
    return hyper_licences.compact_safe_sentence()


SECRET = (
    "A summary never keeps a secret, redacted or not. An answer that holds a secret keeps only its "
    'row id and "contains a secret, see row". Data relayed from another rig keeps only its row id '
    "and a one-line description."
)
DENIED = ("tjmustard", "standing release")

TAILS = {
    "lead": (
        "project root, Phase, Waiting on, Base and Branch",
        "which seat holds which row",
        "the release gate's state",
        "grants in force",
        "The guard's handover warning fires once per occupant, so after a compaction it will not "
        "repeat.",
    ),
    "architect": (
        "the draft path",
        "decisions quoted with row ids",
        "open questions with recommendations",
        "pending human rows",
        "delta mode or not",
    ),
    "red-team": ("the report or SuperPRD path", "finding ids with status", "quoted"),
    "resolve": ("the report or SuperPRD path", "finding ids with status", "quoted"),
    "execute": (
        "the MiniPRD or slice SPEC path",
        "`Start` sha",
        "branch",
        "loop iteration",
        "the checkpoint note's id",
        "Never commit mid-step",
        "The checkpoint message fires once per occupant, so after a compaction it will not repeat.",
    ),
    "audit": (
        "the range `Start..sha`",
        "the iteration",
        "the latest verdict line",
        "Never pass `--apply` to `hypergraph_updater.py`; run it only as guidance/audit.md Phase 3 "
        "says.",
    ),
    "scribe": ("`Base..HEAD`", "the doc files touched", "the commit pending"),
}


def role_text(role: str) -> str:
    """The role's hard-rules file."""
    return (COMPACT / f"{role}.md").read_text(encoding="utf-8")


def shipped_texts() -> dict[str, str]:
    """Every file under compact/, by its path relative to compact/."""
    return {
        p.relative_to(COMPACT).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(COMPACT.rglob("*"))
        if p.is_file()
    }


def test_the_file_set() -> None:
    """One file per profile of agents/hacf/agent.yaml, members.yml and the hook plugin."""
    assert sorted(shipped_texts()) == sorted(
        [f"{role}.md" for role in ROLES]
        + [
            "members.yml",
            "plugin/.claude-plugin/plugin.json",
            "plugin/hooks/hooks.json",
            "plugin/keep.md",
            "plugin/keep.sh",
        ]
    )


def test_the_core_is_byte_identical() -> None:
    """Everything before the role heading is the same bytes in all seven files."""
    cores = {role: role_text(role).split(TAIL_HEADING, 1)[0] for role in ROLES}
    assert len(set(cores.values())) == 1, sorted(cores)


@pytest.mark.parametrize("role", ROLES)
def test_core_carries_every_rule(role: str) -> None:
    """Each REQUIRED phrase and the re-check, never-read, secret and two licence sentences."""
    core = squash(role_text(role).split(TAIL_HEADING, 1)[0])
    assert [n for n, phrase, _where in REQUIRED if squash(phrase) not in core] == []
    for sentence in (RECHECK, NEVER_READ, SECRET, LICENCE_SCOPE, licence_safe(), LICENCE_DATA):
        assert sentence in core, sentence


@pytest.mark.parametrize("role", ROLES)
def test_the_role_tail(role: str) -> None:
    """One tail of at most 10 lines, naming what the role keeps."""
    parts = role_text(role).split(TAIL_HEADING)
    assert len(parts) == 2 and parts[1].splitlines()[0] == role
    assert len((TAIL_HEADING.lstrip("\n") + parts[1]).rstrip().splitlines()) <= 10
    tail = squash(parts[1])
    for needle in TAILS[role]:
        assert needle in tail, needle


def test_the_audit_tail_allows_the_phase_3_updater_run() -> None:
    """The old any-mode rule is gone; the tail points to the audit guidance's Phase 3 (B112)."""
    tail = squash(role_text("audit").split(TAIL_HEADING, 1)[1])
    assert "in any mode" not in tail
    assert "guidance/audit.md Phase 3" in tail


@pytest.mark.parametrize("role", ROLES)
def test_the_budget(role: str) -> None:
    """At most 60 lines and 6 KiB each."""
    data = (COMPACT / f"{role}.md").read_bytes()
    assert len(data.splitlines()) <= 60
    assert len(data) <= 6 * 1024


def test_no_person_no_host_policy_no_never_read_entry() -> None:
    """The deny list appears nowhere; never-read is only ever the path clause."""
    texts = shipped_texts()
    assert texts
    for rel, text in texts.items():
        flat = squash(text)
        for denied in DENIED:
            assert denied not in flat.lower(), (rel, denied)
        assert "never-read" not in flat.replace(NEVER_READ, ""), rel


def test_the_keep_list() -> None:
    """The four kinds, the secret exception and the drop list."""
    text = squash((PLUGIN / "keep.md").read_text(encoding="utf-8"))
    for needle in (
        "1. The person's answers verbatim, each with the row id it answered and the time",
        "2. Every open, parked or blocked row by its **full** qitem id, who it waits on, and the "
        "next step",
        "3. Grants: what each allows, its limits, used or closed, its source row",
        "4. The current mission and slice (or feature and stage), the artifact path and the "
        "exact step",
        "Drop file contents, pane captures, tool output, and anything the rows, run record, loop "
        "record or mission files hold (keep their ids and paths).",
        SECRET,
    ):
        assert needle in text, needle


def test_members_yml() -> None:
    """Exactly the two member keys per profile, and the variant."""
    data = yaml.safe_load((COMPACT / "members.yml").read_text(encoding="utf-8"))
    assert data == {
        "variant": "hook",
        "profiles": {
            role: {
                "append_system_prompt_file": f"compact/{role}.md",
                "plugin_dirs": ["compact/plugin"],
            }
            for role in ROLES
        },
    }
    for keys in data["profiles"].values():
        assert (RIG_DIR / keys["append_system_prompt_file"]).is_file()
        assert (RIG_DIR / keys["plugin_dirs"][0]).is_dir()


def test_the_plugin_manifest_and_hook() -> None:
    """One PreCompact hook, timeout 5, running keep.sh from the plugin's own folder."""
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "hacf-compact"
    assert isinstance(manifest["version"], str) and manifest["version"]
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    assert hooks == {
        "hooks": {
            "PreCompact": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'sh "${CLAUDE_PLUGIN_ROOT}/keep.sh"',
                            "timeout": 5,
                        }
                    ]
                }
            ]
        }
    }


def test_the_hook_prints_keep_md(tmp_path) -> None:
    """Run from another directory, the command prints keep.md byte for byte and exits 0."""
    run = subprocess.run(
        ["sh", "-c", 'sh "${CLAUDE_PLUGIN_ROOT}/keep.sh"'],
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "CLAUDE_PLUGIN_ROOT": str(PLUGIN)},
        input=b"{}",
        capture_output=True,
        timeout=5,
    )
    assert (run.returncode, run.stderr) == (0, b"")
    assert run.stdout == (PLUGIN / "keep.md").read_bytes()
    assert list(tmp_path.iterdir()) == []


def test_scripts_are_executable_in_git() -> None:
    """Every script under compact/plugin/ is mode 100755 in the index (never the worktree bits)."""
    listed = subprocess.run(
        ["git", "ls-files", "-s", "--", "openrig/hacf/compact/plugin"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    modes = {line.split("\t", 1)[1]: line.split()[0] for line in listed}
    scripts = {p: m for p, m in modes.items() if p.endswith(".sh")}
    assert scripts == {"openrig/hacf/compact/plugin/keep.sh": "100755"}
