"""The CANON re-check, the terminal list and the issue list (v0619 slice 03).

Every repository and lore store here is written by the test under `tmp_path`.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest
import yaml
from conftest import SCRIPTS_DIR

sys.path.append(str(Path(__file__).resolve().parent))

import test_librarian as base  # noqa: E402

sys.path.append(str(SCRIPTS_DIR))

import hyper_lore  # noqa: E402

project = base.project  # the fixture

RUN = "Run in your lore session"
FIRST = "Approve the successor first"
ISSUES = "Issues for the person"
LONG = "CANON-" + "0" * 70 + "9"


def command(node_id: str, new: str) -> str:
    """The two lines the terminal list prints for one node."""
    return (
        f"    python3 .agents/scripts/hyper_lore.py approval-request {node_id}"
        f" --supersede-by {new}\n"
        f"    then /hyper-lore-approve's Supersede step for {node_id} (by {new})\n"
    )


def canon(project: base.Project, node_id: str, **more: object) -> None:
    """A CANON node."""
    project.node(node_id, "CANON", **more)


def supersede(successor: str) -> dict:
    """A supersede verdict."""
    return {"value": "supersede", "successor": successor}


def said(value: str, reason: str = "The rule names a removed flag.") -> dict:
    """A replace or retire verdict."""
    return {"value": value, "reason": reason}


def markdown(project: base.Project, tag: str = "v1", **values: dict) -> str:
    """Release, judge and report; return the report's text."""
    project.release(tag)
    project.do_pass(tag, **values)
    return (project.top / f"lore/librarian/{tag}.md").read_text(encoding="utf-8")


def section(text: str, name: str) -> str:
    """The body of one `##` section."""
    assert f"\n## {name}\n" in text
    return text.split(f"\n## {name}\n")[1].split("\n## ")[0]


def items(text: str) -> list[str]:
    """The numbered items of the issue list, each with its options."""
    body = section(text, ISSUES)
    found = re.split(r"(?m)^(?=\d+\. )", body.strip("\n"))
    found = [item for item in found if item]
    assert [item.split(".")[0] for item in found] == [str(n) for n in range(1, len(found) + 1)]
    return found


def labels(item: str) -> list[tuple[str, bool, str]]:
    """(letter, recommended, label) of an item's options."""
    rows = re.findall(r"(?m)^   - ([AB])( \(Recommended\))?: (.*)$", item)
    return [(letter, bool(mark), label) for letter, mark, label in rows]


def one_item(text: str, start: str) -> str:
    """The one item that starts with `start` after its number."""
    found = [i for i in items(text) if i.split(". ", 1)[1].startswith(start)]
    assert len(found) == 1, (start, items(text))
    return found[0]


# T1 -------------------------------------------------------------------------


def four_canon(project: base.Project) -> list[str]:
    """Four CANON nodes, the last listing the second."""
    ids = [f"CANON-000{n}" for n in range(1, 5)]
    for node_id in ids[:3]:
        canon(project, node_id)
    canon(project, ids[3], supersedes=[ids[1]])
    project.release("v1")
    return ids


def test_t1_a_full_pass_gives_each_canon_node_one_value(project: base.Project) -> None:
    """T1: four CANON nodes, one value each."""
    ids = four_canon(project)
    doc = project.do_pass(
        "v1",
        CANON_0002=supersede(ids[3]),
        CANON_0003=said("replace"),
        CANON_0004=said("retire"),
    )
    assert doc["mode"] == "full"
    assert {i: v["value"] for i, v in doc["verdicts"].items()} == dict(
        zip(ids, ["keep", "supersede", "replace", "retire"], strict=True)
    )


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        ({"value": "keep", "draft": base.DRAFT}, "only approve has a draft"),
        ({"value": "keep", "missing": "a report"}, "keep has no missing"),
        ({"value": "supersede"}, "CANON-0001: supersede needs successor"),
    ],
)
def test_t1_check_refuses_a_bad_canon_verdict(project: base.Project, entry, says: str) -> None:
    """T1: a CANON verdict with a draft, a missing, or a supersede without successor."""
    ids = four_canon(project)
    verdicts = project.verdicts(ids, CANON_0001=entry)
    done = base.check_doc(project, verdicts)
    assert done.returncode == 1, done.stdout + done.stderr
    assert says in done.stdout


# T2 -------------------------------------------------------------------------


def successor_store(project: base.Project) -> dict[str, dict]:
    """One superseded node for each way the terminal list treats its successor."""
    decided = {"origin": "user-decision"}
    for node_id, more in (
        ("CANON-0001", {}),  # listed by CANON-0011: a command
        ("CANON-0002", {}),  # CANON-0012 does not list it
        ("CANON-0003", decided),  # a user decision
        ("CANON-0004", {}),  # successor PROPOSED, approve
        ("CANON-0005", {}),  # successor PROPOSED, wait
        ("CANON-0006", {}),  # successor PROPOSED, approve, does not list it
        ("CANON-0007", {}),  # successor REJECTED
        ("CANON-0008", {"supersedes": ["CANON-0008"]}),  # names itself
    ):
        canon(project, node_id, **more)
    canon(project, "CANON-0011", supersedes=["CANON-0001", "CANON-0003"])
    canon(project, "CANON-0012")
    project.node("ADR-0014", supersedes=["CANON-0004"])
    project.node("ADR-0015", supersedes=["CANON-0005"])
    project.node("ADR-0016")
    project.node("ADR-0017", "REJECTED", supersedes=["CANON-0007"])
    pairs = {1: "CANON-0011", 2: "CANON-0012", 3: "CANON-0011", 4: "ADR-0014"}
    pairs |= {5: "ADR-0015", 6: "ADR-0016", 7: "ADR-0017", 8: "CANON-0008"}
    values = {f"CANON_000{n}": supersede(new) for n, new in pairs.items()}
    values["ADR_0014"] = base.approve()
    values["ADR_0016"] = base.approve()
    return values


REFUSED = {
    "CANON-0002": ("CANON-0012", "CANON-0012 does not list it in supersedes"),
    "CANON-0003": ("CANON-0011", "it is a user decision; it is never superseded"),
    "CANON-0005": ("ADR-0015", "ADR-0015 is PROPOSED and its value is wait, not approve"),
    "CANON-0006": ("ADR-0016", "ADR-0016 does not list it in supersedes"),
    "CANON-0007": ("ADR-0017", "ADR-0017 is REJECTED"),
    "CANON-0008": ("CANON-0008", "it names itself as successor"),
}


def test_t2_the_terminal_list(project: base.Project) -> None:
    """T2: commands only where `approval-request --supersede-by` would accept them."""
    text = markdown(project, **successor_store(project))
    listed = section(text, RUN)
    assert command("CANON-0001", "CANON-0011") in listed
    assert text.count("approval-request") == 1
    assert re.findall(r"CANON-\d+", listed) == ["CANON-0001", "CANON-0011"] * 2
    assert section(text, FIRST).strip() == "- ADR-0014 (approving it supersedes CANON-0004)"
    for node_id, (new, why) in REFUSED.items():
        item = one_item(text, f"{node_id} (")
        assert f"supersede by {new} was left out: {why}" in item
        assert labels(item) == [
            ("A", True, "Leave it for your lore session"),
            ("B", False, "Skip it this release"),
        ]
    assert len(items(text)) == len(REFUSED) + 1  # ADR-0015 is itself a wait node


def test_t2_the_refusals_are_the_scripts_own(project: base.Project) -> None:
    """T2: a CANON successor gets a command exactly when `_check_successor` accepts it."""
    values = successor_store(project)
    data = yaml.safe_load((project.top / base.GRAPH).read_text(encoding="utf-8"))
    index = hyper_lore.node_map(data)
    listed = section(markdown(project, **values), RUN)
    checked = 0
    for key, entry in values.items():
        new = entry.get("successor")
        node_id = key.replace("_", "-")
        if new is None or index[new]["status"] != "CANON":
            continue
        checked += 1
        try:
            hyper_lore._check_successor(data, index[node_id], new)
        except hyper_lore.Refused:
            assert command(node_id, new) not in listed
        else:
            assert command(node_id, new) in listed
    assert checked == 4


# T3, T5 ---------------------------------------------------------------------


def issue_store(project: base.Project) -> dict[str, dict]:
    """One node for each kind of issue, and one id long enough to cut a label."""
    canon(project, "CANON-0001")
    canon(project, "CANON-0002")
    canon(project, "CANON-0003")
    canon(project, "CANON-0004")
    canon(project, LONG)
    canon(project, "CANON-0005", origin="user-decision")
    project.node("ADR-0009", "REJECTED", origin="user-decision")  # not binding: no call needed
    split = "Zq title\n  ADR-0001"  # an item is one line
    project.node("ADR-0001", supersedes=["ADR-0009", "ADR-9999"], title=split)
    project.node("ADR-0002", supersedes=["CANON-0005"])
    project.node("ADR-0003", supersedes=["CANON-0005"])
    project.node("ADR-0004", supersedes=["CANON-0005"])
    pair = {"value": "keep", "with": ["CANON-0004"]}
    return {
        "CANON_0001": said("replace"),
        "CANON_0002": said("retire", "Following it now would delete the report."),
        "CANON_0003": pair,
        "CANON_0004": {"value": "keep", "with": ["CANON-0003"]},
        LONG.replace("-", "_"): {"value": "keep", "with": ["CANON-0003"]},
        "CANON_0005": {"value": "keep", "with": ["CANON-0005"]},
        "ADR_0001": base.wait("a field report, produced by the first run"),
        "ADR_0002": base.wait("the person's call"),
        "ADR_0003": base.approve(),
        "ADR_0004": base.obsolete(),
    }


def test_t3_one_item_per_kind(project: base.Project) -> None:
    """T3: each kind's text and options."""
    text = markdown(project, **issue_store(project))
    wait = one_item(text, "ADR-0001 (Zq title ADR-0001): ")
    assert "missing: a field report, produced by the first run\n" in wait
    assert labels(wait) == [
        ("A", True, "Wait for it (stays PROPOSED)"),
        ("B", False, "Decide it now on the next page"),
    ]
    replace = one_item(text, "CANON-0001 (")
    assert "replace: The rule names a removed flag." in replace
    assert labels(replace) == [
        ("A", True, "Have a replacement for CANON-0001 written; CANON-0001 stays binding"),
        ("B", False, "Keep CANON-0001 as written"),
    ]
    for node_id in ("ADR-0002", "ADR-0003"):
        call = one_item(text, f"{node_id} (")
        assert "needs your call: approving it would supersede CANON-0005" in call
        assert labels(call) == [
            ("A", True, "Leave it for your lore session"),
            ("B", False, "Skip it this release"),
        ]
    conflict = one_item(text, "CANON-0003, CANON-0004: ")
    assert labels(conflict) == [
        ("A", True, "Decide CANON-0003, CANON-0004 together on one page"),
        ("B", False, "Decide each on its own"),
    ]
    assert len(items(text)) == 7  # wait, replace, retire, two calls, two conflicts


def test_t3_every_label_is_short_and_one_is_recommended(project: base.Project) -> None:
    """T3: A and B, one Recommended, at most 75 characters; a long one is cut at a word."""
    text = markdown(project, **issue_store(project))
    for item in items(text):
        rows = labels(item)
        assert [(letter, mark) for letter, mark, _ in rows] == [("A", True), ("B", False)]
        assert all(0 < len(label) <= 75 for _, _, label in rows), item
    cut = one_item(text, f"CANON-0003, {LONG}: ")
    assert labels(cut)[0][2] == "Decide CANON-0003,"
    full = f"Decide CANON-0003, {LONG} together on one page"
    assert f"(Recommended): Decide CANON-0003,\n     In full: {full}\n" in cut


@pytest.mark.parametrize(
    ("size", "kept"),
    [(75, "x" * 75), (76, "x" * 75)],
)
def test_t3_a_label_of_one_long_word(size: int, kept: str) -> None:
    """T3: a text with no space is cut at 75, and 75 characters are left whole."""
    import hyper_librarian

    lines = hyper_librarian.option("A", "x" * size, True)
    assert lines[0] == f"   - A (Recommended): {kept}"
    assert lines[1:] == ([] if size == 75 else [f"     In full: {'x' * size}"])


def test_t3_a_word_ending_at_75_is_kept() -> None:
    """T3: the cut keeps a word that ends exactly at the limit."""
    import hyper_librarian

    text = "a" * 70 + " bbbb cc"
    assert hyper_librarian.option("B", text, False)[0] == f"   - B: {'a' * 70} bbbb"


def test_t3_no_issue_says_none(project: base.Project) -> None:
    """T3: nothing to ask leaves each list at none."""
    canon(project, "CANON-0001")
    text = markdown(project)
    for name in (ISSUES, RUN, FIRST):
        assert section(text, name).strip() == "- none"
    assert "The librarian decides nothing" in text


def test_t5_a_retire_item_says_the_rule_lapses(project: base.Project) -> None:
    """T5: the retire item says what retiring does, with its two options."""
    text = markdown(project, **issue_store(project))
    retire = one_item(text, "CANON-0002 (")
    assert "retire: Following it now would delete the report." in retire
    assert "The rule lapses on retire until a replacement is approved." in retire
    assert labels(retire) == [
        ("A", True, "Have a replacement written first; CANON-0002 stays binding"),
        ("B", False, "Retire CANON-0002 in your lore session now"),
    ]


# T4 -------------------------------------------------------------------------


def lore_bytes(project: base.Project) -> dict[str, bytes]:
    """The graph and every file under lore/ but the librarian's own."""
    paths = [project.top / base.GRAPH, *(project.top / "lore").rglob("*")]
    return {
        str(p.relative_to(project.top)): p.read_bytes()
        for p in paths
        if p.is_file() and "librarian" not in p.parts
    }


def test_t4_report_decides_nothing(project: base.Project) -> None:
    """T4: the store is byte-identical after `report`, and no command is run."""
    values = successor_store(project)
    project.release("v1")
    before = lore_bytes(project)
    project.do_pass("v1", **values)
    assert lore_bytes(project) == before
    tree = ast.parse(base.SCRIPT.read_text(encoding="utf-8"))
    runs = [
        ast.unparse(n)
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and ast.unparse(n.func).startswith("subprocess.")
    ]
    assert len(runs) == 1 and "hyper_lore" not in runs[0]


@pytest.mark.parametrize("reason", ["   ", "\t"])
def test_a_blank_override_reason_is_refused(project: base.Project, reason: str) -> None:
    """A reason of only whitespace is refused like an empty one."""
    canon(project, "CANON-0001")
    project.release("v1")
    plan = project.plan("v1")
    batch = project.batch("batch.json", project.verdicts(list(plan["read"])))
    done = project.run(
        "report", "--tag", "v1", batch,
        "--override", "CANON-0001=keep", "--override-reason", reason,
    )  # fmt: skip
    assert done.returncode == 2, done.stdout + done.stderr
    assert "one line of at most" in done.stderr
    assert not (project.top / "lore/librarian").exists()
