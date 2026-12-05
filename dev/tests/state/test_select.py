"""`hacf-state.py` selection (OPR.99.0.20.1): rules, matching, roots, caps and symlinks."""

from __future__ import annotations

import builtins
import hashlib
import io
import os
import re
import subprocess

import pytest
import yaml
from conftest import REPO_ROOT

from .conftest import RIG, RULES, TOOL

# The shipped rule file's pin: a release that changes the rules moves it, which shows in review.
RULES_SHA256 = "bae30a11e4239ae0ba76480b281554cf6a91ce174ac05cdf5b70b380effe3e3d"


def test_shipped_rule_file_is_pinned() -> None:
    """The shipped rules change only with a visible pin move (MR 1)."""
    assert hashlib.sha256(RULES.read_bytes()).hexdigest() == RULES_SHA256


def test_shipped_rules_are_the_mission_rule_set() -> None:
    """The allow, deny, limits and metadata-only rigs of the mission (MR 1)."""
    rules = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    assert rules["schema"] == "hacf.state/v1"
    assert [f"{root}: {glob}" for item in rules["allow"] for root, glob in item.items()] == [
        "project: spec/process/**/*.md",
        "project: spec/active/*.md",
        "project: spec/compiled/*.md",
        "project: spec/compiled/architecture.yml",
        "hacf: current-run.md",
        "hacf: current-run-history-*.md",
        "hacf: current-run.*-final-*.md",
        "hacf: current-run.archive-*.md",
        "hacf: loops/*.md",
        "hacf: handoffs/*.md",
        "hacf: briefs/*.md",
        "hacf: drafts/*.md",
        "rigspec: **/*.{md,yml,yaml}",
        "topology: LEARNED.md",
        "topology: seats/*/LEARNED.md",
        "topology: seats/*/RECAP.md",
    ]
    assert rules["deny"] == [
        "**/*.bak*",
        "**/*.pre-*",
        "**/*.tgz",
        "**/*.pdf",
        "**/*.sqlite*",
        "**/*.jsonl",
        "**/.env*",
        "**/*{secret,credential,password}*",
        "**/*.{pem,key,p12,age}",
        "**/id_*",
        "state-repo/**",
        ".state-staging/**",
        "state-plan.txt",
        "state-last-files.txt",
        ".state.lock",
        "restored-queue/**",
    ]
    assert rules["limits"] == {"max_file_kb": 256, "max_total_mb": 20, "text_only": True}
    assert rules["metadata_only_rigs"] == ["kernel"]


@pytest.mark.parametrize(
    ("pattern", "path", "matches"),
    [
        ("**/*.md", "a.md", True),
        ("**/*.md", "x/y/a.md", True),
        ("spec/process/**/*.md", "spec/process/a.md", True),
        ("spec/process/**/*.md", "spec/process/x/y/a.md", True),
        ("spec/active/*.md", "spec/active/x/a.md", False),
        ("loops/*.md", "loops/a.md", True),
        ("loops/*.md", "xloops/a.md", False),
        ("a?c", "abc", True),
        ("a?c", "a/c", False),
        ("**/*.{pem,key}", "d/x.key", True),
        ("**/*.{pem,key}", "d/x.md", False),
        ("state-repo/**", "state-repo/a/b", True),
        ("state-repo/**", "state-repo", False),
        ("a[1].md", "a[1].md", True),
        ("a.md", "axmd", False),
    ],
)
def test_pattern_matching(tool, pattern: str, path: str, matches: bool) -> None:
    """`**/` spans directories, `*` and `?` stay in one segment, `{a,b}` alternates (MR 2)."""
    assert tool.matches(pattern, path) is matches


def test_deny_wins_over_allow(fix) -> None:
    """A file an allow names is still excluded by any deny (MR 2)."""
    fix.put("hacf", "briefs/ok.md")
    fix.put("hacf", "briefs/my-password.md")
    fix.put("hacf", "briefs/old.bak.md")
    fix.put("rigspec", "id_deploy.yml")
    fix.rig_entry(allow=[{"hacf": "extra/*"}])
    fix.put("hacf", "extra/.env")
    fix.put("hacf", "extra/x.PEM")
    fix.put("hacf", "extra/note.txt")
    assert fix.plan().returncode == 0
    assert fix.included() == ["hacf/briefs/ok.md", "hacf/extra/note.txt"]
    assert fix.excluded() == {
        "hacf/briefs/my-password.md": "denied",
        "hacf/briefs/old.bak.md": "denied",
        "hacf/extra/.env": "denied",
        "hacf/extra/x.PEM": "denied",
        "rigspec/id_deploy.yml": "denied",
    }


def test_mixed_case_records_names_are_denied(fix) -> None:
    """Deny ignores case; allow does not (MR 2)."""
    fix.put("hacf", "loops/Records_x.md")
    fix.put("hacf", "loops/loop-RECORD.md")
    fix.put("hacf", "loops/records-y.md")
    fix.put("hacf", "loops/UPPER.MD")
    assert fix.plan().returncode == 0
    assert fix.included() == []
    assert set(fix.excluded()) == {
        "hacf/loops/Records_x.md",
        "hacf/loops/loop-RECORD.md",
        "hacf/loops/records-y.md",
    }


def test_allow_exact_opens_only_that_records_file(fix) -> None:
    """allow_exact lifts the records-name deny for the exact path, and nothing else (P161)."""
    fix.put("hacf", "loops/loop-record.md")
    fix.put("hacf", "loops/other-record.md")
    fix.put("hacf", "notes/record-note.md")
    fix.put("hacf", "loops/record.bak.md")
    fix.put("hacf", "briefs/sealed-record.md")
    fix.set(deny=["**/*record*", "**/sealed-*"])
    fix.rig_entry(
        allow_exact=[
            {"hacf": "loops/loop-record.md"},
            {"hacf": "notes/record-note.md"},
            {"hacf": "loops/record.bak.md"},
            {"hacf": "briefs/sealed-record.md"},
        ]
    )
    assert fix.plan().returncode == 0
    assert fix.included() == ["hacf/loops/loop-record.md", "hacf/notes/record-note.md"]
    assert set(fix.excluded()) == {
        "hacf/loops/other-record.md",
        "hacf/loops/record.bak.md",
        "hacf/briefs/sealed-record.md",
    }


def test_allow_exact_is_not_a_glob(fix) -> None:
    """An allow_exact entry names one path; its `*` is a character."""
    fix.put("hacf", "loops/a-record.md")
    fix.rig_entry(allow_exact=[{"hacf": "loops/*"}])
    assert fix.plan().returncode == 0
    assert fix.included() == []


def test_absolute_host_deny(fix) -> None:
    """An absolute deny, `~` expanded, matches the absolute path (MR 2)."""
    fix.put("hacf", "briefs/a.md")
    fix.put("project", "spec/active/a.md")
    fix.put("project", "spec/active/b.md")
    fix.set(deny=["~/.hacf/*/briefs/**", f"{fix.project}/spec/active/B.md"])
    assert fix.plan().returncode == 0
    assert fix.included() == ["project/spec/active/a.md"]
    assert set(fix.excluded()) == {"hacf/briefs/a.md", "project/spec/active/b.md"}


def test_symlinks_are_excluded_and_never_followed(fix) -> None:
    """A linked file or dir is excluded as `symlink` (MR 2)."""
    outside = fix.base / "outside"
    outside.mkdir()
    (outside / "a.md").write_text("outside\n")
    (fix.hacf / "briefs").mkdir()
    (fix.hacf / "briefs" / "link.md").symlink_to(outside / "a.md")
    (fix.hacf / "loops").symlink_to(outside)
    fix.rigspec.joinpath("linked").symlink_to(outside)
    (fix.project / "spec").symlink_to(outside)
    assert fix.plan().returncode == 0
    assert fix.included() == []
    assert fix.excluded() == {
        "hacf/briefs/link.md": "symlink",
        "hacf/loops": "symlink",
        "project/spec": "symlink",
        "rigspec/linked": "symlink",
    }


def test_size_text_and_total_caps(fix) -> None:
    """Over-cap and non-text candidates are excluded (MR 4)."""
    fix.put("hacf", "briefs/edge.md", "x" * (256 * 1024))
    fix.put("hacf", "briefs/big.md", "x" * (256 * 1024 + 1))
    fix.put("hacf", "briefs/nul.md", "a\0b")
    fix.put("hacf", "briefs/latin.md", b"\xff\xfe")
    done = fix.plan()
    assert done.returncode == 0
    assert fix.included() == ["hacf/briefs/edge.md"]
    assert fix.excluded() == {
        "hacf/briefs/big.md": "over-cap",
        "hacf/briefs/latin.md": "not-text",
        "hacf/briefs/nul.md": "not-text",
    }
    assert "OVER-CAP hacf/briefs/big.md" in done.stdout
    assert "TOTAL OVER CAP" not in done.stdout


def test_total_over_cap(fix) -> None:
    """The set over max_total_mb is reported (MR 4)."""
    for n in range(81):
        fix.put("hacf", f"briefs/{n:03}.md", "x" * (256 * 1024))
    done = fix.plan()
    assert done.returncode == 0
    assert "TOTAL OVER CAP" in done.stdout


def test_bytes_are_not_read_for_an_excluded_file(fix, tool, monkeypatch, capsys) -> None:
    """Only a file that passed allow and deny is opened (R-14)."""
    kept = fix.put("hacf", "briefs/keep.md")
    excluded = [
        fix.put("hacf", "briefs/my-secret.md"),
        fix.put("hacf", "briefs/big.md", "x" * (256 * 1024 + 1)),
        fix.put("hacf", "loops/a-record.md"),
        fix.put("hacf", "notes/not-allowed.md"),
        fix.put("rigspec", "image.pdf"),
    ]
    target = fix.base / "target.md"
    target.write_text("t\n")
    (fix.hacf / "briefs" / "link.md").symlink_to(target)
    opened: list[str] = []

    def record(real):
        def wrapper(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)):
                opened.append(os.fspath(file))
            return real(file, *args, **kwargs)

        return wrapper

    for module, name in ((builtins, "open"), (io, "open"), (os, "open")):
        monkeypatch.setattr(module, name, record(getattr(module, name)))
    assert tool.main(["plan", "--rig", RIG]) == 0
    capsys.readouterr()
    assert str(kept) in opened
    for path in [*excluded, target, fix.hacf / "briefs" / "link.md"]:
        assert str(path) not in opened


def test_architecture_yml_only_when_untracked(fix) -> None:
    """A tracked ledger travels through git, not the snapshot (P161)."""
    fix.put("project", "spec/compiled/architecture.yml", "nodes: []\n")
    git = ["git", "-C", str(fix.project), "-c", "user.name=t", "-c", "user.email=t"]
    subprocess.run([*git, "init", "-q"], check=True, timeout=60)
    assert fix.plan().returncode == 0
    assert fix.included() == ["project/spec/compiled/architecture.yml"]
    subprocess.run([*git, "add", "spec/compiled/architecture.yml"], check=True, timeout=60)
    assert fix.plan().returncode == 0
    assert fix.included() == []
    assert fix.excluded() == {"project/spec/compiled/architecture.yml": "tracked"}


def test_missing_roots_are_reported_and_skipped(fix) -> None:
    """An absent rigspec or a missing dir does not fail the plan (MR 3)."""
    fix.rig.reply("specs ls --json", [])
    fix.topology.rmdir()
    fix.put("hacf", "briefs/a.md")
    done = fix.plan()
    assert done.returncode == 0
    assert "rigspec: absent" in done.stderr
    assert "topology: missing" in done.stderr
    assert fix.included() == ["hacf/briefs/a.md"]


def test_host_rig_names_the_binary_when_state_rig_is_unset(fix, monkeypatch) -> None:
    """HACF_STATE_RIG, else HACF_HOST_RIG, else rig (MR 3)."""
    monkeypatch.delenv("HACF_STATE_RIG")
    monkeypatch.setenv("HACF_HOST_RIG", str(fix.rig.path))
    fix.put("rigspec", "rig.yaml", "name: x\n")
    fix.put("topology", "LEARNED.md")
    assert fix.plan().returncode == 0
    assert fix.included() == ["rigspec/rig.yaml", "topology/LEARNED.md"]
    assert ["config", "get", "topology.root"] in fix.rig.calls


def test_unmapped_rig_exits_2(fix) -> None:
    """A rig that is not in host.yml projects is a usage error (MR 3)."""
    done = fix.cli("plan", "--rig", "other-rig")
    assert done.returncode == 2
    assert "other-rig" in done.stderr
    assert not (fix.home / ".hacf" / "other-rig").exists()
    assert fix.cli("plan", "--rig", "../x").returncode == 2


@pytest.mark.parametrize(
    ("block", "line"),
    [
        ({"deny": "x"}, "host.yml: state.deny: expected a list"),
        ({"deny": [1]}, "host.yml: state.deny[0]: expected a string"),
        ({"bogus": 1}, "host.yml: state.bogus: unknown key"),
        ({"age_recipients": ["x"]}, "host.yml: state.age_recipients[0]: not an age recipient"),
        ({"key_paths": ["rel"]}, "host.yml: state.key_paths[0]: not an absolute path"),
        ({"metadata_only_rigs": 1}, "host.yml: state.metadata_only_rigs: expected a list"),
        ({"rigs": []}, "host.yml: state.rigs: expected a mapping"),
        ({"rigs": {RIG: 1}}, f"host.yml: state.rigs.{RIG}: expected a mapping"),
        ({"rigs": {RIG: {"allow": ["x"]}}}, f"state.rigs.{RIG}.allow[0]: expected <root>:"),
        ({"rigs": {RIG: {"allow": [{"home": "x"}]}}}, "allow[0]: unknown root"),
        ({"rigs": {RIG: {"allow": [{"hacf": "../x"}]}}}, "allow[0]: not a path inside the root"),
        ({"rigs": {RIG: {"allow_exact": [{"hacf": "/x"}]}}}, "allow_exact[0]: not a path inside"),
        ({"rigs": {RIG: {"approved_rules_sha256": "x"}}}, "approved_rules_sha256: expected 64"),
        ({"rigs": {RIG: {"extra": 1}}}, f"host.yml: state.rigs.{RIG}.extra: unknown key"),
    ],
)
def test_malformed_state_keys_fail_closed(fix, block: dict, line: str) -> None:
    """Each malformed state.* key is reported, and nothing is selected (MR 8)."""
    fix.set(**block)
    done = fix.plan()
    assert done.returncode == 2
    assert line in done.stderr
    assert not fix.listing.exists()


def test_a_private_identity_given_as_recipient_is_not_printed(fix) -> None:
    """A pasted identity is refused without echoing it."""
    identity = "-".join(["AGE", "SECRET", "KEY", "1"]) + "Q" * 20
    fix.set(age_recipients=[identity])
    done = fix.plan("--rules-hash")
    assert done.returncode == 2
    assert identity not in done.stdout + done.stderr


def test_shipped_state_files_name_no_host() -> None:
    """No host path, and no seat or mail address but @kernel (R-13)."""
    home_root = "/".join(("", "home", ""))  # built here: the privacy scan refuses the literal
    for path in (TOOL, RULES):
        text = path.read_text(encoding="utf-8")
        assert home_root not in text
        assert [a for a in re.findall(r"[\w.+-]+@[\w.-]+", text) if not a.endswith("@kernel")] == []
    assert TOOL.relative_to(REPO_ROOT).parts[-2] == "bin"
