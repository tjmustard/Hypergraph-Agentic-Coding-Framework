"""The installer's create-if-absent README-kit scaffold (OPR.99.0.18.7).

For a project that opted in (`--readme-kit`, or a `readme:` key already in
`.agents/local/hacf.yml`), a bootstrap, and an upgrade in full or system mode, create
`docs/ROADMAP.md`, that key and, for a Python project, `tests/test_hacf_readme.py`, each only when
absent. Any other project gets one line on how to opt in. The files are the project's own: the
manifest owns none, uninstall leaves them, and the README is only read. Every run happens in a
temp project against a temp upstream (see conftest.py).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from .conftest import REPO_ROOT, UNINSTALLER, run_uninstall_script, sha256, snapshot

ROADMAP = "docs/ROADMAP.md"
LOCAL = ".agents/local/hacf.yml"
TEST_MODULE = "tests/test_hacf_readme.py"
SCAFFOLD = (ROADMAP, LOCAL, TEST_MODULE)
MANIFEST_REL = ".agents/hacf-manifest.json"
TEMPLATE = REPO_ROOT / ".agents" / "schemas" / "project-templates" / "ROADMAP.md"
BRIDGE = ".claude/commands/hyper-readme-kit.md"
SKILL = ".agents/skills/hyper-readme-kit/SKILL.md"
DEFAULT_KEY = {"roadmap_path": ROADMAP}
KIT = "--readme-kit"
NOT_ADOPTED = (
    "    ⏭️   not adopted here; to add it, re-run with --readme-kit "
    "(or add a readme: key to .agents/local/hacf.yml)."
)

README = """# Demo

- [x] not a roadmap item

## 🗺️ Roadmap

- [ ] Parent plan
  - [x] First built thing
  - [ ] Nested plan
- [x] v0.2.0: second built thing

```markdown
- [x] fenced example
```

<!--
- [ ] commented example
-->

### Later

* [X] Third built thing
- [ ] v0.3.0: next

## License

- [ ] not a roadmap item either
"""

SEEDED = """# Roadmap

## Built

- vUNKNOWN: existing roadmap (review)
  - First built thing
  - v0.2.0: second built thing
  - Third built thing

## Planned

- [ ] Parent plan
- [ ] Nested plan
- [ ] v0.3.0: next
"""


def python_project(project: Path, marker: str = "pyproject.toml") -> Path:
    """Make the temp project a Python project and return it."""
    (project / marker).write_text("", encoding="utf-8")
    return project


def install(run_install, project: Path, *args: str):
    """Run the installer non-interactively and require exit 0."""
    run = run_install(project, "-y", "--ides=claude", *args)
    assert run.returncode == 0, run.output
    return run


def remove_scaffold(project: Path) -> None:
    """Return an installed project to the state before the scaffold existed."""
    (project / ROADMAP).unlink()
    (project / TEST_MODULE).unlink(missing_ok=True)
    path = project / LOCAL
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    del data["readme"]
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def local_config(project: Path) -> dict:
    """Return the parsed .agents/local/hacf.yml."""
    return yaml.safe_load((project / LOCAL).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("marker", ["pyproject.toml", "setup.py"])
def test_bootstrap_creates_the_three_paths(project: Path, run_install, marker: str) -> None:
    """A Python bootstrap creates the roadmap (from the template), the key and the test module."""
    python_project(project, marker)
    run = install(run_install, project, KIT)
    assert (project / ROADMAP).read_bytes() == TEMPLATE.read_bytes()
    assert local_config(project)["readme"] == DEFAULT_KEY
    assert local_config(project)["code_graph"]["backend"] == "none"
    assert (project / TEST_MODULE).is_file()
    assert "created docs/ROADMAP.md (from template)" in run.output
    assert f"created {TEST_MODULE}" in run.output
    assert not (project / "README.md").exists()


def test_node_project_gets_no_test_module(project: Path, run_install) -> None:
    """A project without pyproject.toml or setup.py gets no pytest module."""
    (project / "package.json").write_text('{"version": "1.0.0"}\n', encoding="utf-8")
    run = install(run_install, project, KIT)
    assert (project / ROADMAP).is_file()
    assert local_config(project)["readme"] == DEFAULT_KEY
    assert not (project / TEST_MODULE).exists()
    assert TEST_MODULE not in run.output


@pytest.mark.parametrize("code", [0, 1, 2, 3])
def test_generated_module_fails_only_on_exit_1(project: Path, run_install, code: int) -> None:
    """The module runs `hyper_readme.py check` from the project root; only exit 1 fails it."""
    install(run_install, python_project(project), KIT)
    argv_log = project / "argv.log"
    (project / ".agents" / "scripts" / "hyper_readme.py").write_text(
        "import os, sys\n"
        f"open({str(argv_log)!r}, 'w').write(os.getcwd() + ' ' + ' '.join(sys.argv[1:]))\n"
        f"sys.exit({code})\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST_MODULE],
        cwd=project,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == (1 if code == 1 else 0), proc.stdout + proc.stderr
    assert argv_log.read_text(encoding="utf-8") == f"{project.resolve()} check"


def test_generated_module_passes_ruff(project: Path, run_install) -> None:
    """The written module passes this repository's ruff lint and format rules."""
    pytest.importorskip("ruff")  # a dev dependency of the uv leg; the 3.10 leg has none
    install(run_install, python_project(project), KIT)
    # S101 is excused: the written module is a pytest file, and pytest's assert is the point.
    for args in (["check", "--extend-ignore", "S101"], ["format", "--check"]):
        argv = [sys.executable, "-m", "ruff", *args, "--no-cache"]
        proc = subprocess.run(
            [*argv, "--stdin-filename", TEST_MODULE, "-"],
            cwd=REPO_ROOT,
            input=(project / TEST_MODULE).read_text(encoding="utf-8"),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_kit_scripts_and_skill_are_installed(project: Path, run_install) -> None:
    """The checker, the media script and the walkthrough skill arrive through the existing sync."""
    install(run_install, project)
    for rel in (
        ".agents/scripts/hyper_readme.py",
        ".agents/scripts/hyper_media.py",
        SKILL,
    ):
        assert (project / rel).read_bytes() == (REPO_ROOT / rel).read_bytes(), rel
    prompters = ".agents/skills/hyper-readme-kit/prompters"
    shipped = [p for p in (REPO_ROOT / prompters).rglob("*") if p.is_file()]
    assert shipped
    for source in shipped:
        rel = source.relative_to(REPO_ROOT)
        assert (project / rel).read_bytes() == source.read_bytes(), rel


def test_the_bridge_is_installed_and_names_the_skill(project: Path, run_install) -> None:
    """A bootstrap installs the /hyper-readme-kit bridge, which points at the skill."""
    install(run_install, project)
    text = (project / BRIDGE).read_text(encoding="utf-8")
    assert SKILL in text
    assert (project / SKILL).is_file()


# ---------------------------------------------------------------------------
# Upgrade: seeding, keeping and the README
# ---------------------------------------------------------------------------


def test_upgrade_seeds_the_roadmap_and_leaves_the_readme(v059_project, run_install) -> None:
    """An upgrade seeds docs/ROADMAP.md from the README's Roadmap; the README stays unchanged."""
    project = v059_project("default", extras={"README.md": README})
    assert not (project / ROADMAP).exists()
    before = sha256(project / "README.md")
    mtime = (project / "README.md").stat().st_mtime_ns
    run = run_install(project, "-y", KIT)
    assert run.returncode == 0, run.output
    assert "UPGRADE mode" in run.output
    assert "created docs/ROADMAP.md (seeded from README Roadmap)" in run.output
    assert (project / ROADMAP).read_text(encoding="utf-8") == SEEDED
    assert local_config(project)["readme"] == DEFAULT_KEY
    assert sha256(project / "README.md") == before
    assert (project / "README.md").stat().st_mtime_ns == mtime
    # <backup>/README.md would be the root one (framework READMEs below it may be backed up).
    assert list((project / ".agents" / ".backup").glob("*/README.md")) == []


@pytest.mark.parametrize(
    "readme",
    [
        "# Demo\n\n- [x] outside any roadmap\n",
        "# Demo\n\n## Roadmap\n\nSee the tracker.\n",
        "# Demo\n\n```\n## Roadmap\n- [x] fenced\n```\n",
    ],
    ids=["no-section", "no-checkbox", "fenced-section"],
)
def test_nothing_to_seed_uses_the_template(project: Path, run_install, readme: str) -> None:
    """Without a Roadmap checkbox to carry over, the roadmap file is the template."""
    (project / "README.md").write_text(readme, encoding="utf-8")
    run = install(run_install, project, KIT)
    assert (project / ROADMAP).read_bytes() == TEMPLATE.read_bytes()
    assert "created docs/ROADMAP.md (from template)" in run.output
    assert (project / "README.md").read_text(encoding="utf-8") == readme


def test_only_planned_items_add_no_unknown_built_line(project: Path, run_install) -> None:
    """A Roadmap with no done item seeds no `vUNKNOWN` Built line."""
    (project / "README.md").write_text("## Roadmap\n\n- [ ] one\n", encoding="utf-8")
    install(run_install, project, KIT)
    assert (project / ROADMAP).read_text(encoding="utf-8") == (
        "# Roadmap\n\n## Built\n\n## Planned\n\n- [ ] one\n"
    )


def test_second_upgrade_keeps_edits_byte_for_byte(project: Path, run_install) -> None:
    """An edited roadmap file, readme key and test module survive another upgrade."""
    install(run_install, python_project(project), KIT)
    edited = {
        ROADMAP: b"# Roadmap\r\n\r\n## Built\r\n\r\n## Planned\r\n\r\n- v9.9.9: mine\r\n",
        LOCAL: (
            b"# mine\ncode_graph:\n  backend: none\nreadme:   # keep\n  media:\n    icon: [32]\n"
        ),
        TEST_MODULE: b"# my own test module\n",
    }
    for rel, data in edited.items():
        (project / rel).write_bytes(data)
    run = install(run_install, project)
    assert "UPGRADE mode" in run.output
    for rel, data in edited.items():
        assert (project / rel).read_bytes() == data, rel
    assert f"kept {ROADMAP}" in run.output
    assert f"kept {TEST_MODULE}" in run.output
    assert f"{LOCAL}: readme already set" in run.output


@pytest.mark.parametrize(
    "before",
    [b"# team\r\nopenrig:\r\n  id_prefix: ABC\r\n", b"openrig:\n  id_prefix: ABC", b"# only\n"],
    ids=["crlf", "no-final-newline", "comment-only"],
)
def test_adding_the_key_keeps_every_existing_byte(
    project: Path, run_install, before: bytes
) -> None:
    """The readme key is appended; the file's earlier bytes are unchanged."""
    install(run_install, project)
    (project / LOCAL).write_bytes(before)
    install(run_install, project, "--mode=system", KIT)
    after = (project / LOCAL).read_bytes()
    assert after.startswith(before)
    assert local_config(project)["readme"] == DEFAULT_KEY


@pytest.mark.parametrize(
    "text", ["- a list\n", "key: [unclosed\n"], ids=["not-a-mapping", "invalid"]
)
def test_unusable_config_is_left_unchanged(project: Path, run_install, text: str) -> None:
    """A hacf.yml that is no YAML mapping is reported and not written; the run still succeeds."""
    install(run_install, project)
    (project / LOCAL).write_text(text, encoding="utf-8")
    run = install(run_install, project, "--mode=system", KIT)
    assert (project / LOCAL).read_text(encoding="utf-8") == text
    assert f"{LOCAL}: readme was not written" in run.output


@pytest.mark.parametrize(
    ("mode", "writes"),
    [("full", True), ("system", True), ("skills", False), ("ide", False), ("repair", False)],
)
def test_upgrade_modes(project: Path, run_install, mode: str, writes: bool) -> None:
    """Only the full and system upgrade modes run the scaffold."""
    install(run_install, python_project(project), KIT)
    remove_scaffold(project)
    install(run_install, project, f"--mode={mode}", KIT)
    assert (project / ROADMAP).exists() is writes
    assert (project / TEST_MODULE).exists() is writes
    assert ("readme" in local_config(project)) is writes


def test_dry_run_writes_nothing_on_bootstrap(project: Path, run_install) -> None:
    """A bootstrap dry run prints the planned files and writes no byte."""
    python_project(project)
    (project / "README.md").write_text(README, encoding="utf-8")
    before = snapshot(project)
    run = install(run_install, project, "--dry-run", KIT)
    assert snapshot(project) == before
    assert "[DRY-RUN] would create docs/ROADMAP.md (seeded from README Roadmap)" in run.output
    assert f"[DRY-RUN] would create {TEST_MODULE}" in run.output
    assert "[DRY-RUN] would set readme.roadmap_path" in run.output


@pytest.mark.parametrize("mode", ["full", "system"])
def test_dry_run_writes_nothing_on_upgrade(project: Path, run_install, mode: str) -> None:
    """An upgrade dry run prints the planned files and writes no byte."""
    install(run_install, python_project(project), KIT)
    remove_scaffold(project)
    before = snapshot(project)
    run = install(run_install, project, f"--mode={mode}", "--dry-run", KIT)
    assert snapshot(project) == before
    assert "[DRY-RUN] would create docs/ROADMAP.md (from template)" in run.output
    assert f"[DRY-RUN] would create {TEST_MODULE}" in run.output
    assert "[DRY-RUN] would set readme.roadmap_path" in run.output


@pytest.mark.parametrize("parent", ["docs", "tests"])
def test_a_symlinked_parent_is_never_written_through(
    tmp_path: Path, project: Path, run_install, parent: str
) -> None:
    """A scaffold path under a symlinked directory is left alone, and nothing lands outside."""
    install(run_install, python_project(project), KIT)
    remove_scaffold(project)
    directory = project / parent
    directory.rename(tmp_path / f"moved-{parent}")
    outside = tmp_path / "outside"
    outside.mkdir()
    directory.symlink_to(outside)
    run = install(run_install, project, "--mode=system", KIT)
    assert list(outside.glob("ROADMAP.md")) == []
    assert list(outside.glob("test_hacf_readme.py")) == []
    assert "README kit: a file was not written" in run.output


def test_a_dangling_symlink_destination_is_kept(tmp_path: Path, project: Path, run_install) -> None:
    """A dangling symlink at a scaffold path counts as present: it is never written through."""
    install(run_install, project, KIT)
    remove_scaffold(project)
    target = tmp_path / "elsewhere.md"
    (project / ROADMAP).symlink_to(target)
    run = install(run_install, project, "--mode=system", KIT)
    assert not target.exists()
    assert f"kept {ROADMAP}" in run.output


# ---------------------------------------------------------------------------
# Opting in (OPR.99.0.21.2)
# ---------------------------------------------------------------------------


def test_not_opted_in_bootstrap_writes_nothing(project: Path, run_install) -> None:
    """Without the flag or a key, a Python bootstrap writes no kit file and says how to opt in."""
    run = install(run_install, python_project(project))
    assert not (project / ROADMAP).exists()
    assert not (project / TEST_MODULE).exists()
    assert "readme" not in local_config(project)
    assert run.output.splitlines().count(NOT_ADOPTED) == 1


@pytest.mark.parametrize("mode", ["full", "system"])
def test_not_opted_in_upgrade_keeps_existing_files(project: Path, run_install, mode: str) -> None:
    """A project's own roadmap and test module stay byte for byte, and no key is added."""
    install(run_install, python_project(project))
    own = {ROADMAP: b"mine\r\n\x00\xff", TEST_MODULE: b"# not HACF's\n"}
    for rel, data in own.items():
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_bytes(data)
    run = install(run_install, project, f"--mode={mode}")
    for rel, data in own.items():
        assert (project / rel).read_bytes() == data, rel
    assert "readme" not in local_config(project)
    assert run.output.splitlines().count(NOT_ADOPTED) == 1


@pytest.mark.parametrize(
    "key", [b"readme:\n  media:\n    icon: [32]\n", b"readme:\n"], ids=["mapping", "null"]
)
def test_an_existing_key_opts_in_on_upgrade(project: Path, run_install, key: bytes) -> None:
    """A `readme` key of any value opts a system upgrade in; the key's bytes are unchanged."""
    install(run_install, python_project(project))
    before = (project / LOCAL).read_bytes() + key
    (project / LOCAL).write_bytes(before)
    run = install(run_install, project, "--mode=system")
    assert (project / ROADMAP).read_bytes() == TEMPLATE.read_bytes()
    assert (project / TEST_MODULE).is_file()
    assert (project / LOCAL).read_bytes() == before
    assert NOT_ADOPTED not in run.output


@pytest.mark.parametrize("args", [(), ("--mode=system",)], ids=["bootstrap", "system"])
def test_not_opted_in_dry_run_prints_the_line(project: Path, run_install, args: tuple) -> None:
    """A dry run that is not opted in prints the same line, plans no kit file and writes nothing."""
    python_project(project)
    if args:
        install(run_install, project)
    before = snapshot(project)
    run = install(run_install, project, *args, "--dry-run")
    assert snapshot(project) == before
    assert run.output.splitlines().count(NOT_ADOPTED) == 1
    assert "would create docs/ROADMAP.md" not in run.output
    assert f"would create {TEST_MODULE}" not in run.output
    assert "would set readme." not in run.output


@pytest.mark.parametrize(
    "data",
    [b"- readme\n", b"readme: [unclosed\n", b"readme: \xff\n"],
    ids=["not-a-mapping", "invalid", "not-utf8"],
)
def test_unusable_config_is_not_opted_in(project: Path, run_install, data: bytes) -> None:
    """Without the flag, a hacf.yml that is no readable mapping opts nothing in; exit is 0."""
    install(run_install, python_project(project))
    (project / LOCAL).write_bytes(data)
    run = install(run_install, project, "--mode=system")
    assert (project / LOCAL).read_bytes() == data
    assert not (project / ROADMAP).exists()
    assert not (project / TEST_MODULE).exists()
    assert run.output.splitlines().count(NOT_ADOPTED) == 1


def test_help_names_the_flag(project: Path, run_install) -> None:
    """`--help` lists --readme-kit once."""
    run = run_install(project, "--help")
    assert run.returncode == 0, run.output
    assert [line.split()[:1] for line in run.output.splitlines()].count([KIT]) == 1


# ---------------------------------------------------------------------------
# Ownership and uninstall
# ---------------------------------------------------------------------------


def test_the_manifest_owns_none_of_the_three(project: Path, run_install) -> None:
    """Neither a bootstrap nor an upgrade records a scaffold path."""
    install(run_install, python_project(project), KIT)
    for _ in range(2):
        text = (project / MANIFEST_REL).read_text(encoding="utf-8")
        assert set(SCAFFOLD).isdisjoint(json.loads(text)["files"])
        for rel in SCAFFOLD:
            assert rel not in text, rel
        install(run_install, project)


def test_uninstall_leaves_the_three(scratch: Path, project: Path, run_install, upstream) -> None:
    """Uninstall removes HACF's files and leaves the scaffold byte for byte."""
    install(run_install, python_project(project), KIT)
    before = {rel: sha256(project / rel) for rel in SCAFFOLD}
    run = run_uninstall_script(scratch, upstream.url, project, "-y", script=UNINSTALLER)
    assert run.returncode == 0, run.output
    assert not (project / ".agents" / "scripts" / "hyper_readme.py").exists()
    assert {rel: sha256(project / rel) for rel in SCAFFOLD} == before
