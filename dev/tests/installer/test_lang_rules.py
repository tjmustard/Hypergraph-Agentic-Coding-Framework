"""Language-aware installed rules (OPR.99.0.19.5).

The installer records one project language in the manifest, installs the universal rules plus
that language's toolchain set, keeps every edited rule file, removes an unedited rule file of
another language after a backup, and refuses a wrong-language `--files=` repair. Every run
happens in a temp project against the temp upstream.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conftest import REPO_ROOT, sha256, snapshot

MANIFEST_REL = ".agents/hacf-manifest.json"
RULES_REL = ".agents/rules"
UNIVERSAL = {"security.md", "git-workflow.md"}
PYTHON = {"python.md", "testing.md", "package-management.md"}
NODE = {"node.md", "node-testing.md", "node-package-management.md"}
NOTICE_BOTH = "notice: both pyproject.toml and package.json found; rerun with --lang python|node"
NOTICE_NONE = "notice: no language manifest found; rerun with --lang"


def manifest_of(project: Path) -> dict:
    """Return the project's parsed manifest."""
    return json.loads((project / MANIFEST_REL).read_text(encoding="utf-8"))


def installed_rules(project: Path) -> set[str]:
    """Return the names of the project's rule files."""
    return {path.name for path in (project / RULES_REL).glob("*.md")}


def recorded_rules(project: Path) -> set[str]:
    """Return the names of the rule files the manifest records."""
    return {
        rel.rsplit("/", 1)[1]
        for rel in manifest_of(project)["files"]
        if rel.startswith(RULES_REL + "/")
    }


def make_python(project: Path) -> None:
    """Give the project a root pyproject.toml."""
    (project / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")


def make_node(project: Path) -> None:
    """Give the project a root package.json."""
    (project / "package.json").write_text('{"name": "demo"}\n', encoding="utf-8")


def install(run_install, project: Path, *args: str) -> str:
    """Run a non-interactive claude-only install, expect success and return the output."""
    run = run_install(project, "-y", "--ides=claude", *args)
    assert run.returncode == 0, run.output
    assert run.shim_calls == []
    return run.output


def as_old_python_install(run_install, project: Path) -> None:
    """Make the shape of a pre-language install: the python set, recorded, no `language` key."""
    install(run_install, project, "--lang=python")
    manifest = manifest_of(project)
    del manifest["language"]
    (project / MANIFEST_REL).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def test_every_shipped_rule_is_in_one_set() -> None:
    """A rule file in no set would silently stop shipping."""
    assert {path.name for path in (REPO_ROOT / RULES_REL).iterdir()} == UNIVERSAL | PYTHON | NODE


@pytest.mark.parametrize("marker", ["pyproject.toml", "setup.py"])
def test_python_bootstrap_gets_five_files(project: Path, run_install, marker: str) -> None:
    """MR 7: a Python bootstrap gets five files, and the manifest records the language."""
    (project / marker).write_text("\n", encoding="utf-8")
    output = install(run_install, project)
    assert "language: python (detected)" in output
    assert "notice: " not in output
    assert installed_rules(project) == UNIVERSAL | PYTHON
    assert recorded_rules(project) == UNIVERSAL | PYTHON
    assert manifest_of(project)["language"] == "python"


def test_node_bootstrap_gets_node_files(project: Path, run_install) -> None:
    """MR 7: a Node bootstrap gets universal plus node files and no python.md."""
    make_node(project)
    output = install(run_install, project)
    assert "language: node (detected)" in output
    assert installed_rules(project) == UNIVERSAL | NODE
    assert recorded_rules(project) == UNIVERSAL | NODE
    assert not (project / RULES_REL / "python.md").exists()
    assert manifest_of(project)["language"] == "node"


def test_no_manifest_project_gets_universal_only(project: Path, run_install) -> None:
    """MR 7: no language manifest gives the universal set and the notice, once."""
    output = install(run_install, project)
    assert "language: none (detected)" in output
    assert NOTICE_NONE in output
    assert installed_rules(project) == UNIVERSAL
    assert manifest_of(project)["language"] == "none"
    # The record sticks: no second detection, even once a manifest appears.
    make_python(project)
    output = install(run_install, project)
    assert "language: none (recorded)" in output
    assert "notice: " not in output
    assert installed_rules(project) == UNIVERSAL


def test_polyglot_notice_then_lang_node_sticks(project: Path, run_install) -> None:
    """MR 7: a polyglot project gets universal only; --lang node then sticks."""
    make_python(project)
    make_node(project)
    output = install(run_install, project)
    assert NOTICE_BOTH in output
    assert installed_rules(project) == UNIVERSAL
    assert manifest_of(project)["language"] == "none"

    output = install(run_install, project, "--lang", "node")
    assert "language: node (--lang)" in output
    assert installed_rules(project) == UNIVERSAL | NODE

    output = install(run_install, project)
    assert "language: node (recorded)" in output
    assert installed_rules(project) == UNIVERSAL | NODE
    assert manifest_of(project)["language"] == "node"


@pytest.mark.parametrize("mode", ["skills", "ide"])
def test_modes_without_rules_keep_or_set_the_language(
    project: Path, run_install, mode: str
) -> None:
    """A mode that copies no rules carries the record forward; --lang there still sticks."""
    make_node(project)
    install(run_install, project)
    install(run_install, project, f"--mode={mode}")
    assert manifest_of(project)["language"] == "node"
    install(run_install, project, f"--mode={mode}", "--lang=python")
    assert manifest_of(project)["language"] == "python"
    assert installed_rules(project) == UNIVERSAL | NODE


@pytest.mark.parametrize("language", ["node", "python"])
def test_edited_rule_survives_upgrade(project: Path, run_install, language: str) -> None:
    """MR 7: an edited testing.md survives byte for byte, whether or not it fits the language."""
    make_python(project)
    install(run_install, project)
    rule = project / RULES_REL / "testing.md"
    recorded = manifest_of(project)["files"][f"{RULES_REL}/testing.md"]
    edited = rule.read_bytes() + b"\n- Team rule.\n"
    rule.write_bytes(edited)

    for _ in range(2):  # the second run still knows it is edited
        output = install(run_install, project, f"--lang={language}")
        assert f"kept (edited): {RULES_REL}/testing.md" in output
        assert rule.read_bytes() == edited
        assert manifest_of(project)["files"][f"{RULES_REL}/testing.md"] == recorded
        assert not list((project / ".agents/.backup").rglob("testing.md"))


def test_rule_without_a_manifest_entry_is_kept(project: Path, run_install) -> None:
    """MR 3: a rule file the manifest does not record counts as edited."""
    install(run_install, project, "--lang=node")
    own = project / RULES_REL / "testing.md"
    own.write_bytes((REPO_ROOT / RULES_REL / "testing.md").read_bytes())  # same bytes as HACF's
    mine = project / RULES_REL / "node.md"
    mine.write_text("our own node rules\n", encoding="utf-8")
    manifest = manifest_of(project)
    del manifest["files"][f"{RULES_REL}/node.md"]
    (project / MANIFEST_REL).write_text(json.dumps(manifest) + "\n", encoding="utf-8")

    output = install(run_install, project)
    assert f"kept (edited): {RULES_REL}/testing.md" in output
    assert f"kept (edited): {RULES_REL}/node.md" in output
    assert own.is_file()
    assert mine.read_text(encoding="utf-8") == "our own node rules\n"


@pytest.mark.parametrize("mode", ["full", "system"])
def test_unedited_wrong_language_rules_are_removed_with_backup(
    project: Path, run_install, mode: str
) -> None:
    """MR 7: unedited python rules in a node project go, each backed up and listed."""
    as_old_python_install(run_install, project)
    make_node(project)
    shas = {name: sha256(project / RULES_REL / name) for name in PYTHON}
    team = project / RULES_REL / "team.md"
    team.write_text("ours\n", encoding="utf-8")

    output = install(run_install, project, f"--mode={mode}")
    assert "language: node (detected)" in output
    assert installed_rules(project) == UNIVERSAL | NODE | {"team.md"}
    assert recorded_rules(project) == UNIVERSAL | NODE
    for name, digest in shas.items():
        backups = list((project / ".agents/.backup").glob(f"*/{RULES_REL}/{name}"))
        assert len(backups) == 1, name
        assert sha256(backups[0]) == digest, name
        backup = backups[0].relative_to(project).as_posix()
        line = f"removed (other language, unedited; backup {backup}): {RULES_REL}/{name}"
        assert line in output, output


def test_dry_run_lists_would_remove_and_writes_nothing(project: Path, run_install) -> None:
    """MR 5: --dry-run prints the language and each removal as `would remove`."""
    as_old_python_install(run_install, project)
    make_node(project)
    before = snapshot(project)
    output = install(run_install, project, "--dry-run")
    assert "language: node (detected)" in output
    for name in PYTHON:
        assert f"would remove (other language, unedited): {RULES_REL}/{name}" in output
    assert snapshot(project) == before


def test_repair_removes_nothing(project: Path, run_install) -> None:
    """--mode=repair only installs missing pieces."""
    as_old_python_install(run_install, project)
    install(run_install, project, "--mode=repair", "--lang=node")
    assert installed_rules(project) == UNIVERSAL | PYTHON | NODE


def test_rules_behind_a_symlinked_directory_are_not_removed(
    project: Path, run_install, tmp_path: Path
) -> None:
    """A removal never reaches through a link to files that live somewhere else."""
    install(run_install, project, "--lang=python")
    shared = tmp_path / "shared-rules"
    (project / RULES_REL).rename(shared)
    (project / RULES_REL).symlink_to(shared)
    output = install(run_install, project, "--lang=node")
    assert f"left (reached through a symlink): {RULES_REL}/python.md" in output
    assert PYTHON <= {path.name for path in shared.glob("*.md")}


@pytest.mark.parametrize(
    ("language", "target", "kind"),
    [
        ("node", "python-rules", "python"),
        ("node", "testing-rules", "python"),
        ("node", "package-rules", "python"),
        ("none", "python-rules", "python"),
        ("python", "node-rules", "node"),
        ("python", "node-testing-rules", "node"),
        ("none", "node-package-rules", "node"),
    ],
)
def test_wrong_language_files_target_is_refused(
    project: Path, run_install, language: str, target: str, kind: str
) -> None:
    """MR 7: a wrong-language --files repair is refused and nothing is written."""
    install(run_install, project, f"--lang={language}")
    (project / RULES_REL / "security.md").unlink()
    before = snapshot(project)
    run = run_install(project, "-y", f"--files=security-rules,{target}")
    assert run.returncode == 1, run.output
    refusal = f"refused: {target} is a {kind} rule; this project's language is {language}"
    assert refusal in run.output
    assert snapshot(project) == before


def test_files_target_without_a_recorded_language_is_refused(project: Path, run_install) -> None:
    """MR 4: only a recorded language allows a language target."""
    before = snapshot(project)
    run = run_install(project, "-y", "--files=python-rules")
    assert run.returncode == 1, run.output
    assert "this project's language is not recorded" in run.output
    assert snapshot(project) == before


@pytest.mark.parametrize(
    ("language", "targets", "names"),
    [
        ("python", "python-rules,testing-rules,package-rules", PYTHON),
        ("node", "node-rules,node-testing-rules,node-package-rules", NODE),
    ],
)
def test_matching_files_targets_restore(
    project: Path, run_install, language: str, targets: str, names: set[str]
) -> None:
    """The language's own targets restore its missing rule files."""
    install(run_install, project, f"--lang={language}")
    for name in names:
        (project / RULES_REL / name).unlink()
    run = run_install(project, "-y", f"--files={targets}")
    assert run.returncode == 0, run.output
    assert installed_rules(project) == UNIVERSAL | names


@pytest.mark.parametrize(
    "args", [["--lang=ruby"], ["--lang="], ["--lang=node", "--files=pre-commit"]]
)
def test_lang_usage_errors(project: Path, run_install, args: list[str]) -> None:
    """A bad --lang exits 2 with usage and writes nothing."""
    before = snapshot(project)
    run = run_install(project, "-y", *args)
    assert run.returncode == 2, run.output
    assert "Nothing was written." in run.output and "Usage:" in run.output
    assert snapshot(project) == before


def test_hyper_init_offers_pyproject_only_for_python() -> None:
    """MR 6: the skill gates Step 2b on the recorded language; the template stays shipped."""
    skill = (REPO_ROOT / ".agents/skills/hyper-init/SKILL.md").read_text(encoding="utf-8")
    step = skill.split("## Step 2b", 1)[1].split("## Step 3", 1)[0]
    assert "Only when the project's language is `python`" in step
    assert "`.agents/hacf-manifest.json`" in step
    assert (REPO_ROOT / ".agents/schemas/project-templates/pyproject.toml").is_file()


@pytest.mark.parametrize(
    "manifests", [[], ["pyproject.toml", "package.json"], ["requirements.txt"]]
)
def test_language_none_removes_nothing(project: Path, run_install, manifests: list[str]) -> None:
    """P143: only a python or node language removes the other set; `none` removes nothing."""
    as_old_python_install(run_install, project)
    for name in manifests:
        (project / name).write_text("{}\n", encoding="utf-8")
    output = install(run_install, project)
    assert "language: none (detected)" in output
    assert "removed (" not in output
    assert installed_rules(project) == UNIVERSAL | PYTHON
    assert recorded_rules(project) == UNIVERSAL | PYTHON
    output = install(run_install, project, "--lang=none")
    assert "removed (" not in output
    assert installed_rules(project) == UNIVERSAL | PYTHON


# ---------------------------------------------------------------------------
# P144: no installed instruction file or bridge points at a rule that is not there
# ---------------------------------------------------------------------------

PYTHON_BRIDGES = (
    ".cursor/rules/python.mdc",
    ".cursor/rules/testing.mdc",
    ".cursor/rules/package-management.mdc",
    ".clinerules/python.md",
    ".roo/rules-code/testing.md",
    ".windsurf/rules/package-management.md",
)
ALL = ("-y", "--ides=all")


RULES_LINE = "Apply every rule file in `.agents/rules/`."


def assert_generic_rules_line(project: Path) -> None:
    """AGENTS.md points at the rules directory and names no language's rule file (P145)."""
    text = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert RULES_LINE in text.splitlines()
    assert [name for name in PYTHON | NODE if f"`{name}`" in text] == []


@pytest.mark.parametrize("language", ["python", "node", "none"])
def test_agents_md_rules_line_is_the_same_for_every_language(
    project: Path, run_install, language: str
) -> None:
    """One generic rules line for every language; bridges exist only for installed rules."""
    assert run_install(project, *ALL, f"--lang={language}").returncode == 0
    assert_generic_rules_line(project)
    for rel in PYTHON_BRIDGES:
        assert (project / rel).is_file() == (language == "python"), rel
    assert (project / ".cursor/rules/security.mdc").is_file()
    # The block is written from the template as shipped, which is what a later migration reads.
    installed = project / ".agents/install-templates/AGENTS.md"
    source = REPO_ROOT / ".agents/install-templates/AGENTS.md"
    assert installed.read_bytes() == source.read_bytes()


@pytest.mark.parametrize("mode", ["full", "system"])
def test_upgrade_to_node_drops_unedited_bridges(project: Path, run_install, mode: str) -> None:
    """Removing the python rules removes their bridges (backed up); AGENTS.md stays generic."""
    assert run_install(project, *ALL, "--lang=python").returncode == 0
    run = run_install(project, "-y", f"--mode={mode}", "--lang=node")
    assert run.returncode == 0, run.output
    for rel in PYTHON_BRIDGES:
        assert not (project / rel).exists(), rel
        assert list((project / ".agents/.backup").glob(f"*/{rel}")), rel
        assert rel not in manifest_of(project)["files"], rel
    assert "removed (rule not installed, unedited; backup " in run.output
    assert_generic_rules_line(project)
    assert "names the rule" not in run.output
    assert run_install(project, "-y", "--lang=python").returncode == 0
    assert_generic_rules_line(project)
    assert (project / ".cursor/rules/python.mdc").is_file()


def test_edited_bridge_and_agents_block_are_kept_and_reported(project: Path, run_install) -> None:
    """A person-edited AGENTS.md block or bridge is never rewritten or removed; it is reported."""
    assert run_install(project, *ALL, "--lang=python").returncode == 0
    bridge = project / ".cursor/rules/python.mdc"
    bridge.write_bytes(bridge.read_bytes() + b"\nOur note.\n")
    agents = project / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace(
            "### 7. Always-On Coding Rules",
            "### 7. Our Coding Rules\nFollow `.agents/rules/python.md`.",
        ),
        encoding="utf-8",
    )
    edited = (bridge.read_bytes(), agents.read_bytes())
    for _ in range(2):
        run = run_install(project, "-y", "--lang=node")
        assert run.returncode == 0, run.output
        assert (bridge.read_bytes(), agents.read_bytes()) == edited
        assert "kept (edited): .cursor/rules/python.mdc" in run.output
        for rel in (".cursor/rules/python.mdc", "AGENTS.md"):
            line = f"{rel}: names the rule python.md, which is not installed; left unchanged."
            assert line in run.output, run.output


def test_edited_bridge_is_not_replaced_when_its_rule_is_installed(
    project: Path, run_install
) -> None:
    """The bridge follows the rule files' keep-on-edit rule."""
    assert run_install(project, *ALL, "--lang=python").returncode == 0
    bridge = project / ".clinerules/security.md"
    bridge.write_text("our own bridge\n", encoding="utf-8")
    run = run_install(project, "-y")
    assert run.returncode == 0, run.output
    assert "kept (edited): .clinerules/security.md" in run.output
    assert bridge.read_text(encoding="utf-8") == "our own bridge\n"
