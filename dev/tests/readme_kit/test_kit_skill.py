"""The hyper-readme-kit skill, its walkthrough and its two prompters (OPR.99.0.18.6).

The shipped files are read from the kit; nothing here writes into the repository. The prompter
files are the project owner's text and ship unchanged, so they are pinned by digest.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import REPO_ROOT

SKILL_DIR = REPO_ROOT / ".agents" / "skills" / "hyper-readme-kit"
SKILL = SKILL_DIR / "SKILL.md"
WALKTHROUGH = SKILL_DIR / "walkthrough.md"
TEMPLATE = REPO_ROOT / ".agents" / "schemas" / "project-templates" / "README.md"
PROMPTERS = {
    "prompters/repo-icon-prompter/SKILL.md": (
        "769a5b364762bb7689257b2aa7df5fd394f98c36e0b5bded751aa181891b8e29"
    ),
    "prompters/repo-banner-prompter/SKILL.md": (
        "820123fc4c73ff40261589ed4fa7e9cf28a63759e0277cef983560b25e95a1c7"
    ),
}
SHIPPED = sorted(["SKILL.md", "walkthrough.md", *PROMPTERS])
BANNER_SIZES = "--sizes 1280x720,2560x1440"


def read(path: Path) -> str:
    """Return a shipped file's text."""
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Return the text on one line, so a phrase may wrap in the file."""
    return " ".join(text.split())


def skill_steps() -> dict[int, str]:
    """Return the skill's `## Step N — …` sections by number, in file order."""
    found = {}
    for section in read(SKILL).split("\n## Step ")[1:]:
        number = int(section.split(" ", 1)[0])
        assert number not in found, f"step {number} twice"
        found[number] = section.split("\n## ")[0]
    return found


def test_skill_front_matter_parses() -> None:
    """The skill has a name, a description and its trigger."""
    head = read(SKILL).split("---\n")[1]
    data = yaml.safe_load(head)
    assert data["name"] == "hyper-readme-kit"
    assert isinstance(data["description"], str) and data["description"].strip()
    assert data["trigger"] == "/hyper-readme-kit"


def test_the_skill_ships_exactly_these_files() -> None:
    """The skill, the walkthrough and the two prompters, nothing else."""
    found = sorted(p.relative_to(SKILL_DIR).as_posix() for p in SKILL_DIR.rglob("*") if p.is_file())
    assert found == SHIPPED


def test_no_prompt_set_or_style_rules_ship() -> None:
    """The prompts are written into the project at run time, not shipped."""
    assert not (SKILL_DIR / "prompts").exists()
    assert not (SKILL_DIR / "style-rules.md").exists()


@pytest.mark.parametrize(("relative", "digest"), sorted(PROMPTERS.items()))
def test_the_prompter_text_is_unchanged(relative: str, digest: str) -> None:
    """Not one byte of either prompter differs from its author's file."""
    assert hashlib.sha256((SKILL_DIR / relative).read_bytes()).hexdigest() == digest


def test_skill_steps_stand_in_order() -> None:
    """Eleven steps: icon first, then the banner with the chosen icon attached."""
    steps = skill_steps()
    assert list(steps) == list(range(1, 12))
    wanted = {
        1: (".agents/schemas/project-templates/README.md", "README.md"),
        2: (".agents/schemas/project-templates/ROADMAP.md", "docs/ROADMAP.md"),
        3: ("assets/brand/", "prompts/"),
        4: (
            "prompters/repo-icon-prompter/SKILL.md",
            "prompts/icon/00-brand-dna.md",
            "prompts/icon/01.md",
            "prompts/icon/10.md",
            "kind: icon",
            'aspect: "1:1"',
            "archetype:",
            "output: assets/brand/icon-master.png",
        ),
        5: (r"grep -HnE '\[[A-Z0-9_]+\\?\]'",),
        6: ("pick point", "assets/brand/icon-master.png"),
        7: ("hyper_media.py icon assets/brand/icon-master.png",),
        8: (
            "prompters/repo-banner-prompter/SKILL.md",
            "attach",
            "prompts/banner/00-brand-dna.md",
            "prompts/banner/01.md",
            "prompts/banner/10.md",
            "kind: banner",
            'aspect: "16:9"',
            "archetype:",
            "output: assets/brand/banner-master.png",
            "reference: assets/brand/icon-master.png",
            "step 5",
        ),
        9: ("pick point", "icon attached", "assets/brand/banner-master.png"),
        10: (f"hyper_media.py banner assets/brand/banner-master.png {BANNER_SIZES}",),
        11: ("icon-256.webp", "banner-1280x720.webp", "hyper_readme.py check"),
    }
    for number, phrases in wanted.items():
        section = flat(steps[number])
        for phrase in phrases:
            assert phrase in section, f"step {number}: {phrase}"


@pytest.mark.parametrize("number", [6, 9])
def test_each_pick_point_is_a_queue_row_and_never_a_prompt(number: int) -> None:
    """Steps 6 and 9 stop for the person through a queue row."""
    section = flat(skill_steps()[number])
    assert "--human-intent decision" in section
    assert "Never use AskUserQuestion" in section
    assert "which prompt" in section


@pytest.mark.parametrize("kind", ["icon", "banner"])
def test_the_placeholder_search_finds_a_leftover(tmp_path: Path, kind: str) -> None:
    """Step 5's command, run as written, finds a blank in either spelling and nothing else."""
    block = skill_steps()[5].split("```bash\n")[1].split("```")[0]
    commands = [line for line in block.splitlines() if f"prompts/{kind}/" in line]
    assert len(commands) == 1, block
    folder = tmp_path / "prompts" / kind
    folder.mkdir(parents=True)
    # The summary names the variables, so it is not searched.
    (folder / "00-brand-dna.md").write_text("[REPO_NAME]: Widget\n", encoding="utf-8")
    prompt = folder / "01.md"
    prompt.write_text('A banner reading "Widget" [see notes].\n', encoding="utf-8")

    def search() -> int:
        other = tmp_path / "prompts" / kind / "10.md"
        other.write_text("A plain prompt.\n", encoding="utf-8")
        return subprocess.run(
            ["bash", "-c", commands[0]], cwd=tmp_path, capture_output=True, check=False
        ).returncode

    assert search() == 1
    for leftover in ("[TAGLINE]", "\\[TILE_1_VISUAL\\]"):
        prompt.write_text(f"A prompt with {leftover} left.\n", encoding="utf-8")
        assert search() == 0, leftover


@pytest.mark.parametrize("path", [SKILL, WALKTHROUGH], ids=lambda p: p.name)
def test_the_contract_is_stated(path: Path) -> None:
    """Prompt file, master image, size script, size set, README embed."""
    contract = read(path).split("The contract")[1].split("\n## ")[0]
    order = [
        "prompt file",
        "master image",
        "hyper_media.py",
        "size set",
        "icon-256.webp",
        "banner-1280x720.webp",
    ]
    positions = [contract.index(item) for item in order]
    assert positions == sorted(positions), list(zip(order, positions))


def test_walkthrough_follows_the_flow() -> None:
    """A "you are here" list, icon before banner, and the icon attached to the banner."""
    text = read(WALKTHROUGH)
    assert "## You are here" in text
    assert len(re.findall(r"^- \[ \] ", text, re.MULTILINE)) == len(
        re.findall(r"^## Step \d+: ", text, re.MULTILINE)
    )
    order = [
        "prompters/repo-icon-prompter/SKILL.md",
        "prompters/repo-banner-prompter/SKILL.md",
    ]
    assert text.index(order[0]) < text.index(order[1])
    words = flat(text)
    for phrase in (
        "your chosen icon attached",
        "Gemini's image generator",
        "any image generator that accepts a reference image",
        BANNER_SIZES,
        "hyper_readme.py check",
    ):
        assert phrase in words, phrase


def test_the_readme_embed_lines_match_the_template() -> None:
    """The image lines the walkthrough shows are the template's own."""
    template = read(TEMPLATE)
    assert "banner-1280x320" not in template
    for name in ("icon-256.webp", "banner-1280x720.webp"):
        path = f'src="assets/brand/{name}"'
        assert path in template
        assert path in read(WALKTHROUGH), name


def test_no_shipped_file_cites_a_lore_id_or_names_the_user() -> None:
    """No bare ADR id, and never the configured git user's name."""
    result = subprocess.run(
        ["git", "config", "user.name"], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    name = result.stdout.strip().casefold()
    assert name, "git config user.name is empty, so this check would prove nothing"
    for relative in SHIPPED:
        text = read(SKILL_DIR / relative)
        assert not re.search(r"ADR-\d{4}", text), relative
        assert name not in text.casefold(), relative


def test_privacy_scan_passes_with_the_new_files(tmp_path: Path) -> None:
    """check.sh's privacy leg over the work tree, which holds the skill's files."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "--", str(SKILL_DIR)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert len(listed) == len(SHIPPED), "the scan would not see every shipped file"
    env = dict(os.environ)
    # The digest file is the one thing read from the user's config; nothing is written there.
    config = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    env.setdefault("HACF_EXPORT_DIGESTS", str(config / "hacf" / "export-digests"))
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    result = subprocess.run(
        [sys.executable, "-B", "dev/release_export.py", "scan", "--tree", "worktree"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 3:
        pytest.skip("privacy scan unknown: no digest file")
    assert result.returncode == 0, result.stdout + result.stderr
