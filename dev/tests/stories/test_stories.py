"""`hyper_stories.py` (v0618 slice 10, OPR.99.0.33.10: T1 to T7).

Idea and approach of the script: Zbigniew Sobiecki. Every mission here is written by the test under
`tmp_path`; nothing reads `missions/`, `lore/` or the ledger, so the export gate can run it on a
public clone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_stories.py"

STORIES = (
    "- **US1 (visitor).** Sees the page.\n- US2 a person reads it.\n- **US3 (admin).** Edits it.\n"
)
PROOF = "- [ ] a check passes.\n- [x] another passes.\n"


def mission_spec(stories: str = STORIES, heading: str = "## 4. User stories") -> str:
    """A mission SPEC whose success metrics and prose also say US7 (not a story)."""
    return (
        "# Mission\n\n## Intent\n\nUS7 is named in prose and is not a story.\n\n"
        f"{heading}\n\n{stories}\n"
        "## 5. Success metrics\n\n- **US7 (metric).** Counted here, not a story.\n\n"
        "## Slices\n\n## Status\n"
    )


def slice_spec(covers: str | None, proof: str = PROOF) -> str:
    """A slice SPEC with a `## Covers` heading (None: without one) and a proof contract."""
    head = "# Slice\n\n## Intent\n\nDo it.\n\n"
    if covers is not None:
        head += f"## Covers\n\n{covers}\n\n"
    return head + f"## Mini-requirements\n\n1. Do.\n\n## Proof contract\n\n{proof}\n## Status\n"


def build(tmp_path: Path, spec: str, slices: dict[str, str | None], proof=None) -> Path:
    """Write a mission: `slices` maps a slice dir name to its Covers text (None: no heading)."""
    mission = tmp_path / "missions" / "m"
    mission.mkdir(parents=True)
    (mission / "SPEC.md").write_text(spec, encoding="utf-8")
    for name, covers in slices.items():
        folder = mission / "slices" / name
        folder.mkdir(parents=True)
        text = slice_spec(covers) if proof is None else slice_spec(covers, proof.get(name, PROOF))
        (folder / "SPEC.md").write_text(text, encoding="utf-8")
    return mission


def run(mission: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the script on a mission, with the bytecode switch the pipeline notes ask for."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--mission", str(mission), *args],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def test_t1_uncovered_story_fails_and_covered_passes(tmp_path: Path) -> None:
    """T1: three stories, two slices covering two: the third is uncovered, exit 1; all: exit 0."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1", "02-b": "US2"})
    done = run(mission)
    assert done.returncode == 1, done.stdout
    assert "US1: 01-a" in done.stdout
    assert "US2: 02-b" in done.stdout
    assert "US3: (no slice)" in done.stdout
    assert "uncovered stories: US3" in done.stdout
    as_json = json.loads(run(mission, "--json").stdout)
    assert as_json["uncovered"] == ["US3"]
    assert as_json["exit"] == 1
    assert run(mission, "--json").returncode == 1

    covered = build(tmp_path / "ok", mission_spec(), {"01-a": "US1, US3", "02-b": "US2"})
    done = run(covered)
    assert done.returncode == 0, done.stdout
    assert "US1: 01-a" in done.stdout
    assert "US3: 01-a" in done.stdout
    assert "uncovered stories" not in done.stdout
    as_json = json.loads(run(covered, "--json").stdout)
    assert as_json["uncovered"] == []
    assert [s["slices"] for s in as_json["stories"]] == [["01-a"], ["02-b"], ["01-a"]]


def test_t1_one_story_two_slices(tmp_path: Path) -> None:
    """A story two slices name lists both, in slice order."""
    mission = build(
        tmp_path, mission_spec(), {"01-a": "US1, US2", "02-b": "US2, US3", "03-c": "US2"}
    )
    done = run(mission)
    assert done.returncode == 0, done.stdout
    assert "US2: 01-a, 02-b, 03-c" in done.stdout


def test_t2_only_list_items_of_the_stories_section_are_stories(tmp_path: Path) -> None:
    """T2: `US7` in success metrics and in prose is not a story; both item shapes are."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3"})
    done = run(mission, "--json")
    assert done.returncode == 0, done.stdout
    ids = [s["id"] for s in json.loads(done.stdout)["stories"]]
    assert ids == ["US1", "US2", "US3"]
    # a slice naming US7 names an id the mission does not have
    named = build(tmp_path / "n", mission_spec(), {"01-a": "US1, US2, US3, US7"})
    done = run(named)
    assert done.returncode == 1
    assert "names US7, not a story here" in done.stdout


@pytest.mark.parametrize(
    "heading",
    ["## User stories", "## 4. User stories", "## 12.User Stories (anyone)", "## USER STORIES"],
)
def test_t2_heading_forms(tmp_path: Path, heading: str) -> None:
    """The section is found with or without a number, in any case, with a trailing word."""
    mission = build(tmp_path, mission_spec(heading=heading), {"01-a": "US1, US2, US3"})
    done = run(mission, "--json")
    assert done.returncode == 0, done.stdout
    assert len(json.loads(done.stdout)["stories"]) == 3


def test_t2_a_story_section_ends_at_the_next_heading(tmp_path: Path) -> None:
    """The story list stops at the next `## `; a later heading's items are not read."""
    spec = mission_spec() + "\n## 6. More\n\n- **US9 (later).** Not a story.\n"
    mission = build(tmp_path, spec, {"01-a": "US1, US2, US3"})
    ids = [s["id"] for s in json.loads(run(mission, "--json").stdout)["stories"]]
    assert ids == ["US1", "US2", "US3"]


def test_t2_a_fenced_heading_is_not_a_heading(tmp_path: Path) -> None:
    """A `## User stories` line inside a code fence does not open the section."""
    spec = "# M\n\n## Intent\n\n```\n## User stories\n- **US1 (x).** nope\n```\n\n## Status\n"
    mission = build(tmp_path, spec, {})
    done = run(mission)
    assert done.returncode == 0
    assert "no user-story section" in done.stdout


def test_t2_no_stories_section(tmp_path: Path) -> None:
    """No user-story section: the line, exit 0 (also with --require and as JSON)."""
    mission = build(tmp_path, "# M\n\n## Intent\n\nNone.\n\n## Status\n", {"01-a": "US1"})
    for flags in ((), ("--require",)):
        done = run(mission, *flags)
        assert done.returncode == 0, done.stdout
        assert "no user-story section" in done.stdout
    as_json = json.loads(run(mission, "--json").stdout)
    assert as_json["status"] == "no user-story section"
    assert as_json["stories"] is None


def test_t3_none_line_covers_nothing(tmp_path: Path) -> None:
    """T3: `none: <why>` is listed with its reason and covers nothing."""
    mission = build(
        tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": "none: a carried fix"}
    )
    done = run(mission)
    assert done.returncode == 0, done.stdout
    assert "slice 02-b: covers nothing (none: a carried fix)" in done.stdout
    as_json = json.loads(run(mission, "--json").stdout)
    two = next(s for s in as_json["slices"] if s["slice"] == "02-b")
    assert two["none"] == "a carried fix"
    assert two["covers"] == []
    assert all("02-b" not in s["slices"] for s in as_json["stories"])
    # a none: slice needs no proof-contract item
    bare = build(
        tmp_path / "b",
        mission_spec(),
        {"01-a": "US1, US2, US3", "02-b": "none: x"},
        proof={"02-b": "no items here\n"},
    )
    assert run(bare).returncode == 0


def test_t3_unknown_id_fails(tmp_path: Path) -> None:
    """T3: a slice naming an id the mission does not have: exit 1, with the slice and the id."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3, US42"})
    done = run(mission)
    assert done.returncode == 1
    assert "slice 01-a: `## Covers` names US42, not a story here" in done.stdout
    assert json.loads(run(mission, "--json").stdout)["unknown"] == [{"slice": "01-a", "id": "US42"}]


def test_t3_a_token_that_is_not_an_id_is_unknown(tmp_path: Path) -> None:
    """A word where an id belongs is named as an id the mission does not have."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3, everything"})
    done = run(mission)
    assert done.returncode == 1
    assert "names everything, not a story here" in done.stdout


def test_t3_the_covers_line_is_the_first_non_empty_line(tmp_path: Path) -> None:
    """Later lines under `## Covers` are not read; blank lines before it are skipped."""
    mission = build(tmp_path, mission_spec(), {"01-a": "\n\nUS1, US2, US3\nUS42"})
    done = run(mission)
    assert done.returncode == 0, done.stdout


def test_t4_covering_slice_without_proof_item_fails(tmp_path: Path) -> None:
    """T4: a covering slice with no checkbox under `## Proof contract`: exit 1."""
    mission = build(
        tmp_path,
        mission_spec(),
        {"01-a": "US1, US2, US3", "02-b": "US1"},
        proof={"02-b": "Prose only, no checkbox.\n"},
    )
    done = run(mission)
    assert done.returncode == 1
    assert "covering slices with 0 proof-contract items: 02-b" in done.stdout
    assert json.loads(run(mission, "--json").stdout)["no_proof"] == ["02-b"]
    # one item is enough
    one = build(
        tmp_path / "one",
        mission_spec(),
        {"01-a": "US1, US2, US3"},
        proof={"01-a": "- [x] one\n"},
    )
    assert run(one).returncode == 0


def test_t4_a_checkbox_outside_the_proof_contract_is_not_counted(tmp_path: Path) -> None:
    """Task-list checkboxes elsewhere in the slice do not count as proof items."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3"}, proof={"01-a": "None.\n"})
    spec = mission / "slices" / "01-a" / "SPEC.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "## Mini-requirements\n", "## Mini-requirements\n\n- [ ] a task\n"
        ),
        encoding="utf-8",
    )
    assert run(mission).returncode == 1
    info = json.loads(run(mission, "--json").stdout)["slices"][0]
    assert info["proof_items"] == 0


def test_t5_no_covers_anywhere(tmp_path: Path) -> None:
    """T5: no `## Covers` in any slice: the line, exit 0; with --require, exit 1."""
    mission = build(tmp_path, mission_spec(), {"01-a": None, "02-b": None})
    done = run(mission)
    assert done.returncode == 0, done.stdout
    assert "no Covers lines (made before v0.6.18)" in done.stdout
    assert "uncovered stories" not in done.stdout
    as_json = json.loads(run(mission, "--json").stdout)
    assert as_json["status"] == "no Covers lines (made before v0.6.18)"
    assert as_json["exit"] == 0
    required = run(mission, "--require")
    assert required.returncode == 1
    assert "slices with no valid `## Covers` line: 01-a, 02-b" in required.stdout
    assert run(mission, "--require", "--json").returncode == 1
    assert as_json["no_covers"] == ["01-a", "02-b"]


def test_t5_one_slice_without_the_heading_under_require(tmp_path: Path) -> None:
    """T5: one slice without the heading under --require: exit 1 naming it; without it: exit 0."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": None})
    plain = run(mission)
    assert plain.returncode == 0, plain.stdout
    assert "slices with no valid `## Covers` line: 02-b" in plain.stdout
    required = run(mission, "--require")
    assert required.returncode == 1
    assert "slices with no valid `## Covers` line: 02-b" in required.stdout
    assert "01-a" not in required.stdout.split("slices with no valid `## Covers` line:")[1]


def test_t5_require_passes_when_every_slice_has_the_heading(tmp_path: Path) -> None:
    """--require on a complete mission exits 0."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": "none: x"})
    done = run(mission, "--require")
    assert done.returncode == 0, done.stdout
    assert "every story is covered" in done.stdout


@pytest.mark.parametrize("covers", ["", "none:", "none:   "])
def test_an_empty_covers_line_is_listed_with_the_slices_that_have_none(
    tmp_path: Path, covers: str
) -> None:
    """MR 3: an empty `## Covers`, or `none:` with no reason, is not a valid line (P427 (3))."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": covers})
    plain = run(mission)
    assert plain.returncode == 0, plain.stdout
    assert "slices with no valid `## Covers` line: 02-b" in plain.stdout
    assert "covers nothing" not in plain.stdout
    required = run(mission, "--require")
    assert required.returncode == 1
    assert "slices with no valid `## Covers` line: 02-b" in required.stdout
    assert json.loads(run(mission, "--json").stdout)["no_covers"] == ["02-b"]
    # alone, it is a slice naming nothing: its stories are uncovered
    alone = build(tmp_path / "alone", mission_spec(), {"01-a": covers})
    done = run(alone)
    assert "made before v0.6.18" not in done.stdout  # the heading is there: not pre-v0.6.18
    assert "uncovered stories: US1, US2, US3" in done.stdout
    assert "slices with no valid `## Covers` line: 01-a" in done.stdout
    assert done.returncode == 1
    assert run(alone, "--require").returncode == 1
    # a reason makes `none:` valid again
    valid = build(tmp_path / "ok", mission_spec(), {"01-a": "US1, US2, US3", "02-b": "none: why"})
    assert run(valid, "--require").returncode == 0


@pytest.mark.parametrize("covers", [",", ", ,", " , , "])
def test_t1_a_covers_line_of_only_commas_is_not_a_valid_line(tmp_path: Path, covers: str) -> None:
    """T1 (B88, P427 (3)): commas name no story: listed with the slices lacking a line, exit 1."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": covers})
    plain = run(mission)
    assert "slices with no valid `## Covers` line: 02-b" in plain.stdout
    assert plain.returncode == 0, plain.stdout
    required = run(mission, "--require")
    assert required.returncode == 1
    assert "slices with no valid `## Covers` line: 02-b" in required.stdout
    assert json.loads(run(mission, "--json").stdout)["no_covers"] == ["02-b"]
    valid = build(tmp_path / "ok", mission_spec(), {"01-a": "US1, US2, US3", "02-b": "US1,"})
    assert run(valid, "--require").returncode == 0


def test_t2_every_slice_has_the_heading_but_none_a_valid_line(tmp_path: Path) -> None:
    """T2: the heading is there, so the mission is not pre-v0.6.18: no "made before" line."""
    mission = build(tmp_path, mission_spec(), {"01-a": ",", "02-b": ""})
    for flags in ((), ("--require",)):
        done = run(mission, *flags)
        assert "made before v0.6.18" not in done.stdout
        assert "slices with no valid `## Covers` line: 01-a, 02-b" in done.stdout
        assert "uncovered stories: US1, US2, US3" in done.stdout
        assert done.returncode == 1
    as_json = json.loads(run(mission, "--json").stdout)
    assert as_json["status"] == "fix the lines above"
    assert as_json["no_covers"] == ["01-a", "02-b"]


def test_t3_no_slice_has_the_heading_is_made_before(tmp_path: Path) -> None:
    """T3: no slice has the heading at all: the "made before" line, exit 0 without --require."""
    mission = build(tmp_path, mission_spec(), {"01-a": None, "02-b": None})
    done = run(mission)
    assert done.returncode == 0, done.stdout
    assert "no Covers lines (made before v0.6.18)" in done.stdout
    assert json.loads(run(mission, "--json").stdout)["slices"][0]["has_heading"] is False
    assert run(mission, "--require").returncode == 1


def test_t4_none_with_no_reason_is_not_a_valid_line(tmp_path: Path) -> None:
    """T4: `none:` and `none:  ` name no reason: invalid, and the heading still counts."""
    for covers in ("none:", "none:   "):
        mission = build(tmp_path / str(len(covers)), mission_spec(), {"01-a": covers})
        done = run(mission, "--require")
        assert done.returncode == 1
        assert "slices with no valid `## Covers` line: 01-a" in done.stdout
        assert "made before v0.6.18" not in done.stdout
        info = json.loads(run(mission, "--json").stdout)["slices"][0]
        assert info["has_heading"] is True
        assert info["has_covers"] is False


def test_t5_the_help_says_no_valid_covers_line() -> None:
    """T5: `--require` says "no valid `## Covers` line", and the docstring says it too."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "no valid `## Covers` line" in " ".join(done.stdout.split())
    assert "no `## Covers` heading" not in " ".join(done.stdout.split())
    head = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
    assert "made before v0.6.18" in head
    assert "no `## Covers` heading" not in " ".join(head.split())


def test_the_first_covers_heading_wins_even_when_it_is_empty(tmp_path: Path) -> None:
    """An empty first `## Covers` is not replaced by a later one."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2, US3", "02-b": ""})
    spec = mission / "slices" / "02-b" / "SPEC.md"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace("## Status\n", "## Covers\n\nUS1\n\n## Status\n"),
        encoding="utf-8",
    )
    done = run(mission, "--require")
    assert done.returncode == 1
    assert "slices with no valid `## Covers` line: 02-b" in done.stdout


def test_t2_a_story_is_a_top_level_item_that_opens_its_line(tmp_path: Path) -> None:
    """MR 2: prose, a `- see US4` item and an indented sub-item are not stories."""
    stories = STORIES + "\nSee US4 for the long form.\n- see US4\n  - US5 a sub-item\n"
    mission = build(tmp_path, mission_spec(stories), {"01-a": "US1, US2, US3"})
    done = run(mission, "--json")
    assert done.returncode == 0, done.stdout
    assert [s["id"] for s in json.loads(done.stdout)["stories"]] == ["US1", "US2", "US3"]


def test_t2_only_the_first_user_stories_heading_counts(tmp_path: Path) -> None:
    """MR 2: a second `User stories` heading adds no story."""
    spec = mission_spec().replace(
        "## 5. Success metrics",
        "## User stories (more)\n\n- **US9 (late).** Not counted.\n\n## 5. Success metrics",
    )
    mission = build(tmp_path, spec, {"01-a": "US1, US2, US3"})
    done = run(mission, "--json")
    assert done.returncode == 0, done.stdout
    assert [s["id"] for s in json.loads(done.stdout)["stories"]] == ["US1", "US2", "US3"]


def test_t4_a_slice_whose_only_proof_item_is_unchecked_has_tests(tmp_path: Path) -> None:
    """MR 4: `- [ ]` alone counts as a proof-contract item; so does `- [x]` alone."""
    for name, proof in (("open", "- [ ] only open.\n"), ("done", "- [X] only done.\n")):
        mission = build(
            tmp_path / name, mission_spec(), {"01-a": "US1, US2, US3"}, proof={"01-a": proof}
        )
        assert run(mission).returncode == 0
        assert json.loads(run(mission, "--json").stdout)["slices"][0]["proof_items"] == 1


def test_usage_errors_exit_2(tmp_path: Path) -> None:
    """No --mission, a directory without SPEC.md, an unknown option: exit 2 each."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    bare = subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, check=False, env=env
    )
    assert bare.returncode == 2
    assert run(tmp_path / "nowhere").returncode == 2
    assert run(tmp_path).returncode == 2
    odd = subprocess.run(
        [sys.executable, str(SCRIPT), "--mission", str(tmp_path), "--bogus"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert odd.returncode == 2


def test_the_script_writes_nothing(tmp_path: Path) -> None:
    """The mission tree is byte-identical after a run in every mode."""
    mission = build(tmp_path, mission_spec(), {"01-a": "US1, US2", "02-b": None})

    def snap() -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}

    before = snap()
    for flags in ((), ("--json",), ("--require",), ("--require", "--json")):
        run(mission, *flags)
    assert snap() == before


def test_credit_is_in_the_help_and_the_docstring() -> None:
    """The idea and approach are credited where a reader looks first."""
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "Zbigniew Sobiecki (https://github.com/zbigniewsobiecki)" in " ".join(
        done.stdout.split()
    )
    head = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
    assert "Idea and approach: Zbigniew Sobiecki (https://github.com/zbigniewsobiecki)." in head


def test_the_script_is_stdlib_only_and_reads_no_toml() -> None:
    """Shipped-script rules: no `tomllib`, no lore id, no import outside the standard library."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "tomllib" not in text
    assert "ADR-" not in text
    assert "STORY-" not in text
    imports = {
        line.split()[1].split(".")[0]
        for line in text.splitlines()
        if line.startswith(("import ", "from "))
    }
    assert imports <= set(sys.stdlib_module_names), imports


LINT_BODY = """\
# MiniPRD: Covered

## Intent

One thing.

{covers}## 1. The Confidence Mandate

**Score: 9/10.** Read it.

## Mini-requirements

1. US-001: it works.

## 3. Implementation Plan (Task List)

- [ ] Task 1: write it.

## 4. The Negative Space (Constraints)

- **DO NOT** touch other modules.

## Proof contract

- [ ] test_covered passes.

## Source material

- (none)

## Intent visual

N/A

## Status

- compiled

## Dependencies

After nothing.
"""


def test_t7_lint_raises_nothing_for_a_covers_heading(tmp_path: Path) -> None:
    """T7 (O6): `hyper_spec.py lint --mission` says the same with `## Covers` as without it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    scripts = REPO_ROOT / ".agents" / "scripts"
    repo = tmp_path / "repo"
    repo.mkdir()

    def tool(script: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(scripts / script), *args],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    subprocess.run(["git", "init", "-q", "."], cwd=repo, check=True, env=env)
    assert tool("hyper_scope.py", "project", "init").returncode == 0
    assert (
        tool("hyper_scope.py", "mission", "create", "--name", "tm", "--intent", "One.").returncode
        == 0
    )
    for name, covers in (("01-with", "## Covers\n\nUS1\n\n"), ("02-without", "")):
        body = tmp_path / f"{name}.md"
        body.write_text(LINT_BODY.format(covers=covers), encoding="utf-8")
        made = tool(
            "hyper_scope.py", "slice", "create", "--mission", "missions/tm", "--name", name,
            "--intent", "One thing.", "--body-file", str(body),
        )  # fmt: skip
        assert made.returncode == 0, made.stderr
    lint = tool("hyper_spec.py", "lint", "--mission", "missions/tm", "--min-confidence", "9")
    assert lint.returncode == 0, lint.stdout + lint.stderr
    assert "Covers" not in lint.stdout + lint.stderr
