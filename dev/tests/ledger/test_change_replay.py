"""The replay rule of change files (v0617 slice 02: T6 the table, T7 random branches, T8 order).

`Branch` writes entries the way a routed write does (the product's `check_write` and
`document`), without git, so the rule runs as the pure function it is. T7 is a port of the
model that resolve ran (`missions/v0617/replay-rule/fuzz.py.txt`); every assertion is kept.
`HACF_REPLAY_SEEDS` overrides the number of seeds.
"""

from __future__ import annotations

import copy
import json
import os
import random
import re
from pathlib import Path

import _runtime
import hyper_changes as hc
import hyper_ledger as L
import pytest
from conftest import GitRepo

SEEDS = int(os.environ.get("HACF_REPLAY_SEEDS", "300"))


@pytest.fixture(autouse=True)
def replay_without_a_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every replay in this file with a clock that raises (writes still have theirs)."""
    real = hc.replay

    def no_clock() -> str:
        raise AssertionError("a replay read the clock")

    def replay(*args: object, **kwargs: object) -> dict:
        with monkeypatch.context() as patch:
            patch.setattr(_runtime, "utc_now_iso", no_clock)
            return real(*args, **kwargs)

    monkeypatch.setattr(hc, "replay", replay)


def node(node_id: str, depends_on: tuple = ()) -> dict:
    """Return a clean Module node owning src/<id>.py."""
    return {
        "id": node_id,
        "dimension": "Module",
        "status": "clean",
        "files": [f"src/{node_id}.py"],
        "description": "d",
        "inputs": [],
        "outputs": [],
        "edges": {"depends_on": list(depends_on), "implements": [], "member_of": []},
    }


def ledger(*nodes: dict) -> dict:
    """Return a ledger in changes mode holding nodes (default: aa, bb, cc, nn)."""
    nodes = nodes or tuple(node(i) for i in ("aa", "bb", "cc", "nn"))
    return {
        "schema": L.SCHEMA_V2,
        "nodes": list(copy.deepcopy(nodes)),
        "changes": {"enabled": True, "applied": {}, "open": {}},
    }


class Branch:
    """One producer writing on its own view: the base ledger plus the files it can see."""

    def __init__(self, base: dict, producer: str, files: list | None = None) -> None:
        """Start from base, seeing the given files."""
        self.base = base
        self.producer = producer
        self.files: list[tuple[str, bytes]] = list(files or [])

    def entries(self) -> list:
        """Return the files as the replay reads them."""
        return [hc.parse_entry(identifier, raw) for identifier, raw in self.files]

    def view(self, landed: dict | None = None) -> dict:
        """Return the ledger as this branch sees it."""
        return hc.replay(L, self.base, self.entries(), landed)

    def write(self, op: str, args: dict, landed: dict | None = None, settles: tuple = ()) -> str:
        """Check a write on the view and add its file; return its id."""
        entries = self.entries()
        seen = hc.replay(L, self.base, entries, landed)
        args = L.normalize_args(op, args)
        hc.check_write(L, seen, op, args, Path(), settles)
        payload = hc.document(
            L, self.base, seen, entries, self.producer, op, args,
            slice_id=args.get("slice"), settles=settles,
        )  # fmt: skip
        identifier = f"{self.producer}/{hc.next_number(entries, self.producer):06d}-{op}"
        self.files.append((identifier, hc.serialized(payload).encode("utf-8")))
        return identifier


def land(groups: list[list]) -> tuple[list, dict]:
    """Land each group of files in turn; return the base branch's files and their indexes."""
    files: list = []
    index: dict[str, int] = {}
    for position, group in enumerate(groups, 1):
        for identifier, raw in group:
            if identifier not in index:
                index[identifier] = position
                files.append((identifier, raw))
    return files, index


def fold(base: dict, *groups: list) -> dict:
    """Replay the groups, landed in the given order, in one step."""
    files, index = land(list(groups))
    return hc.replay(L, base, [hc.parse_entry(i, raw) for i, raw in files], index)


def conflicts(data: dict, nodes: object = None) -> dict:
    """Return the open conflicts."""
    return hc.open_items(data, "conflict", nodes)


def flags(data: dict) -> dict:
    """Return the open flags."""
    return hc.open_items(data, "flag")


def get(data: dict, node_id: str) -> dict:
    """Return one node."""
    return L.node_index(data)[node_id]


def edges(node_id: str, **change: list) -> tuple[str, dict]:
    """Return a set-edges operation."""
    return "set-edges", {"id": node_id, **change}


def review(*ids: str, **descriptions: str) -> tuple[str, dict]:
    """Return an apply-review operation."""
    patch = {i: {} for i in ids}
    patch.update({i: {"description": text} for i, text in descriptions.items()})
    return "apply-review", {"patch": patch, "slice": "S"}


def mark(status: str, *ids: str) -> tuple[str, dict]:
    """Mark a node dirty."""
    return "mark", {"status": status, "ids": list(ids)}


def remove(node_id: str) -> tuple[str, dict]:
    """Return a remove-node operation."""
    return "remove-node", {"id": node_id, "reason": "x"}


def ensure(node_id: str, **fields: object) -> tuple[str, dict]:
    """Return an ensure-node operation."""
    return "ensure-node", {"id": node_id, **fields}


def two(base: dict, first: list, second: list) -> tuple[dict, list[str]]:
    """Write first and second on two branches cut from base and fold them in that order."""
    x, y = Branch(base, "x-1"), Branch(base, "y-1")
    for op, args in first:
        x.write(op, args)
    ids = [y.write(op, args) for op, args in second]
    return fold(base, x.files, y.files), ids


# -- T6: one test for each cell of the table ------------------------------------------------


@pytest.mark.parametrize(
    "op, args",
    [ensure("aa", description="new text"), edges("aa", add_depends_on=["bb"])],
)
def test_structure_base_matches_is_applied(op: str, args: dict) -> None:
    """Structure base matches is applied."""
    base = ledger()
    branch = Branch(base, "x-1")
    branch.write(op, args)
    data = fold(base, branch.files)
    assert not conflicts(data) and get(data, "aa") != get(base, "aa")
    assert get(data, "aa")["status"] == "clean" and not flags(data)


def test_new_node_opens_a_flag_and_is_never_clean() -> None:
    """New node opens a flag and is never clean."""
    base = ledger()
    branch = Branch(base, "x-1")
    new = branch.write(*ensure("pp", dimension="Module", files=["src/pp.py"]))
    data = fold(base, branch.files)
    assert flags(data)[new] == {"kind": "flag", "nodes": ["pp"], "reason": "new"}
    assert get(data, "pp")["status"] == "dirty"


@pytest.mark.parametrize(
    "op, args",
    [ensure("aa", description="mine"), edges("aa", add_depends_on=["cc"])],
)
def test_structure_base_differs_is_a_conflict(op: str, args: dict) -> None:
    """Structure base differs is a conflict."""
    base = ledger()
    data, (mine,) = two(base, [ensure("aa", description="theirs")], [(op, args)])
    assert conflicts(data)[mine]["nodes"] == ["aa"]
    assert get(data, "aa")["description"] == "theirs"
    assert get(data, "aa")["edges"]["depends_on"] == []
    assert get(data, "aa")["status"] == "needs_review"


@pytest.mark.parametrize(
    "op, args",
    [ensure("nn", description="mine"), edges("nn", add_depends_on=["cc"])],
)
def test_structure_node_gone_is_a_conflict(op: str, args: dict) -> None:
    """Structure node gone is a conflict."""
    data, (mine,) = two(ledger(), [remove("nn")], [(op, args)])
    assert conflicts(data)[mine]["reason"].startswith("node gone")
    assert "nn" not in L.node_index(data)


def test_structure_that_adds_an_error_is_a_conflict() -> None:
    """F1a: each branch adds one half of a cycle."""
    first = [edges("aa", add_depends_on=["bb"])]
    data, (mine,) = two(ledger(), first, [edges("bb", add_depends_on=["aa"])])
    assert conflicts(data)[mine]["reason"].startswith("adds an error")
    assert get(data, "bb")["edges"]["depends_on"] == []


def test_remove_base_matches_closes_the_flags() -> None:
    """Remove base matches closes the flags."""
    base = ledger()
    branch = Branch(base, "x-1")
    branch.write(*mark("dirty", "nn", "cc"))
    branch.write(*remove("nn"))
    data = fold(base, branch.files)
    assert "nn" not in L.node_index(data) and not conflicts(data)
    assert [item["nodes"] for item in flags(data).values()] == [["cc"]]


def test_remove_base_differs_keeps_the_node() -> None:
    """Remove base differs keeps the node."""
    data, (mine,) = two(ledger(), [ensure("nn", description="used")], [remove("nn")])
    assert conflicts(data)[mine]["nodes"] == ["nn"] and get(data, "nn")["description"] == "used"


def test_remove_of_a_removed_node_has_nothing_to_do() -> None:
    """Remove of a removed node has nothing to do."""
    data, _ = two(ledger(), [remove("nn")], [remove("nn")])
    assert not conflicts(data) and [t["id"] for t in data["removed_nodes"]] == ["nn"]


def test_remove_of_a_node_that_was_never_there_is_a_conflict() -> None:
    """Remove of a node that was never there is a conflict."""
    base = ledger()
    writer = Branch(ledger(node("aa"), node("zz")), "x-1")
    mine = writer.write(*remove("zz"))
    assert conflicts(fold(base, writer.files))[mine]["nodes"] == ["zz"]


def test_remove_that_direct_mode_would_refuse_is_a_conflict() -> None:
    """F1b: an inbound edge arrived from the other branch."""
    first = [edges("aa", add_depends_on=["nn"])]
    data, (mine,) = two(ledger(), first, [remove("nn")])
    assert conflicts(data)[mine]["reason"].startswith("refused") and "nn" in L.node_index(data)


@pytest.mark.parametrize("status", ["dirty", "needs_review"])
def test_lowering_trust_applies_whatever_the_base(status: str) -> None:
    """Lowering trust applies whatever the base."""
    base = ledger()
    data, (mine,) = two(base, [ensure("aa", description="theirs")], [mark(status, "aa")])
    assert not conflicts(data)
    assert flags(data)[mine] == {"kind": "flag", "nodes": ["aa"], "reason": status}
    assert get(data, "aa")["status"] == status


def test_mark_of_a_gone_node_flags_the_rest() -> None:
    """Mark of a gone node flags the rest."""
    data, (mine,) = two(ledger(), [remove("nn")], [mark("dirty", "nn", "cc")])
    assert flags(data)[mine]["nodes"] == ["cc"]
    assert conflicts(data)[f"{mine}!"]["nodes"] == ["nn"]


def test_review_closes_the_flags_it_saw() -> None:
    """Review closes the flags it saw."""
    base = ledger()
    branch = Branch(base, "x-1")
    branch.write(*mark("dirty", "aa", "bb"))
    branch.write(*review("aa"))
    data = fold(base, branch.files)
    assert [item["nodes"] for item in flags(data).values()] == [["bb"]]
    assert get(data, "aa")["status"] == "clean" and get(data, "bb")["status"] == "dirty"


@pytest.mark.parametrize("clear", [review("aa"), mark("clean", "aa")])
def test_clearing_on_a_changed_node_is_a_conflict_and_closes_nothing(clear: tuple) -> None:
    """Clearing on a changed node is a conflict and closes nothing."""
    base = ledger()
    base["nodes"][0]["status"] = "dirty"
    data, (mine,) = two(base, [ensure("aa", description="theirs")], [clear])
    assert conflicts(data)[mine]["nodes"] == ["aa"] and get(data, "aa")["status"] == "dirty"


@pytest.mark.parametrize("clear", [review("nn"), mark("clean", "nn")])
def test_clearing_a_gone_node_is_a_conflict(clear: tuple) -> None:
    """Clearing a gone node is a conflict."""
    data, (mine,) = two(ledger(), [remove("nn")], [clear])
    assert conflicts(data)[mine]["nodes"] == ["nn"]


def test_review_that_adds_an_error_is_a_conflict() -> None:
    """Review that adds an error is a conflict."""
    cyclic = "apply-review", {"patch": {"bb": {"edges": {"depends_on": ["aa"]}}}, "slice": "S"}
    base = ledger()
    x, y = Branch(base, "x-1"), Branch(base, "y-1")
    x.write(*edges("aa", add_depends_on=["bb"]))
    mine = y.write(*cyclic)
    assert conflicts(fold(base, x.files, y.files))[mine]["reason"].startswith("adds an error")


def good_document(**change: object) -> bytes:
    """Return a valid change file's bytes with some keys replaced."""
    branch = Branch(ledger(), "g-1")
    branch.write(*mark("dirty", "aa"))
    document = json.loads(branch.files[0][1])
    document.update(change)
    return json.dumps(document).encode("utf-8")


GARBAGE = {
    "not json": b"{",
    "not utf-8": b"\xff\xfe",
    "a list": b"[]",
    "deep": b"[" * 100_000,
    "no schema": b"{}",
    "unknown op": good_document(op="fold"),
    "args not an object": good_document(args=[1]),
    "bad status": good_document(args={"status": "zz", "ids": ["aa"]}),
    "ids a string": good_document(args={"status": "dirty", "ids": "aa"}),
    "after not numbers": good_document(after={"h": "9"}),
    "saw not a list": good_document(saw=3),
    "lone surrogate": good_document(at="\ud800"),
    "patch not an object": good_document(op="apply-review", args={"patch": 3, "slice": "S"}),
    "bad files": good_document(op="ensure-node", args={"id": "aa", "files": 5}),
    "empty at": good_document(at=""),
}


@pytest.mark.parametrize("name", sorted(GARBAGE))
def test_a_garbage_file_is_a_conflict_with_no_node(name: str) -> None:
    """A garbage file is a conflict with no node."""
    base = ledger()
    entry = hc.parse_entry("g-1/000001-mark", GARBAGE[name])
    data = hc.replay(L, base, [entry])
    assert conflicts(data) == {entry.id: conflicts(data)[entry.id]}
    assert conflicts(data)[entry.id]["nodes"] == [] and data["nodes"] == base["nodes"]
    assert hc.replay(L, data, [entry]) == data


def test_a_file_name_that_is_not_a_change_file_name_is_a_conflict() -> None:
    """A file name that is not a change file name is a conflict."""
    entry = hc.parse_entry("g-1/notes", good_document())
    assert conflicts(hc.replay(L, ledger(), [entry]))["g-1/notes"]["nodes"] == []


def test_an_entry_of_another_tool_is_left_out() -> None:
    """An entry of another tool is left out."""
    assert hc.parse_entry("g-1/000001-note", good_document(tool="hyper_lore")) is None


def test_an_empty_at_never_reads_the_clock() -> None:
    """A review with an empty `at` is unreadable, so no replay has to make a time up."""
    base = ledger()
    branch = Branch(base, "g-1")
    mine = branch.write(*review("aa"))
    document = json.loads(branch.files[0][1])
    document["at"] = ""
    data = hc.replay(L, base, [hc.parse_entry(mine, json.dumps(document).encode("utf-8"))])
    assert conflicts(data)[mine]["nodes"] == [] and data["nodes"] == base["nodes"]


NEL = "\x85"  # loads back as a line break, or not at all
NOT_LOADABLE = {
    "ensure description": (ensure("aa", description="new"), ("args", "description")),
    "review description": (review("aa", aa="new"), ("args", "patch", "aa", "description")),
    "remove reason": (remove("aa"), ("args", "reason")),
    "review at": (review("aa"), ("at",)),
    "mark slice": (mark("dirty", "aa"), ("slice",)),
    "remove commit": (remove("aa"), ("commit",)),
}


def loads_back(data: dict) -> bool:
    """Return True when the ledger dumps and loads to the same data."""
    return L.parse_ledger(L.dump_ledger(data), "<dump>") == data


@pytest.mark.parametrize("case", sorted(NOT_LOADABLE))
def test_a_result_that_does_not_load_back_is_a_conflict(case: str) -> None:
    """One text that cannot be saved costs its own entry, and nothing else."""
    (op, args), where = NOT_LOADABLE[case]
    base = ledger()
    branch = Branch(base, "g-1")
    mine = branch.write(op, args)
    document = json.loads(branch.files[0][1])
    holder = document
    for key in where[:-1]:
        holder = holder[key]
    holder[where[-1]] = f"bad{NEL}text"
    good = Branch(base, "h-1")
    other = good.write(*mark("dirty", "bb"))
    raw = json.dumps(document).encode("utf-8")
    data = hc.replay(L, base, [hc.parse_entry(mine, raw), *good.entries()])
    assert loads_back(data)
    assert conflicts(data)[mine]["nodes"] == ["aa"]
    assert "bad" not in conflicts(data)[mine]["reason"]
    assert hc.structure_digest(L, data, "aa") == hc.structure_digest(L, base, "aa")
    assert "removed_nodes" not in data
    assert "provenance" not in get(data, "aa") and "review" not in get(data, "aa")
    assert other in flags(data) and get(data, "bb")["status"] == "dirty"


def test_a_file_name_that_cannot_be_saved_is_recorded_escaped(tmp_path: Path) -> None:
    r"""The one function that makes ids writes anything but printable ASCII as \uXXXX."""
    path = tmp_path / hc.CHANGES_DIR / "g-1" / f"000001-mark{NEL}.json"
    identifier = hc.entry_id(tmp_path, path)
    assert identifier == "g-1/000001-mark\\u0085"
    data = hc.replay(L, ledger(), [hc.parse_entry(identifier, good_document())])
    assert loads_back(data) and conflicts(data)[identifier]["nodes"] == []


def test_a_forged_after_cycle_ends() -> None:
    """A forged after cycle ends."""
    entries = [
        hc.parse_entry("g-1/000001-mark", good_document(after={"h-1": 9})),
        hc.parse_entry("h-1/000001-mark", good_document(after={"g-1": 9})),
    ]
    data = hc.replay(L, ledger(), entries)
    assert sorted(data["changes"]["applied"]) == ["g-1/000001-mark", "h-1/000001-mark"]


def test_an_applied_file_whose_bytes_changed_is_a_conflict_and_the_effect_stays() -> None:
    """An applied file whose bytes changed is a conflict and the effect stays."""
    base = ledger()
    branch = Branch(base, "x-1")
    mine = branch.write(*ensure("aa", description="first"))
    landed = fold(base, branch.files)
    document = json.loads(branch.files[0][1])
    document["args"]["description"] = "second"
    changed = hc.parse_entry(mine, json.dumps(document).encode("utf-8"))
    data = hc.replay(L, landed, [changed])
    assert get(data, "aa")["description"] == "first"
    assert conflicts(data)[f"{mine}+changed"]["nodes"] == ["aa"]
    assert hc.replay(L, data, [changed]) == data


def test_an_unchanged_applied_file_is_not_applied_again() -> None:
    """An unchanged applied file is not applied again."""
    base = ledger()
    branch = Branch(base, "x-1")
    branch.write(*mark("dirty", "aa"))
    landed = fold(base, branch.files)
    assert hc.replay(L, landed, branch.entries()) == landed


def test_review_time_tombstone_commit_and_last_slice_come_from_the_file() -> None:
    """Review time tombstone commit and last slice come from the file."""
    base = ledger()
    branch = Branch(base, "x-1")
    branch.write("mark", {"status": "dirty", "ids": ["aa"]})
    document = json.loads(branch.files[0][1])
    document["slice"] = "OPR.1"
    branch.files[0] = (branch.files[0][0], json.dumps(document).encode("utf-8"))
    branch.write(*review("aa"))
    branch.write(*remove("nn"))
    document = json.loads(branch.files[2][1])
    document["commit"] = "abc"
    branch.files[2] = (branch.files[2][0], json.dumps(document).encode("utf-8"))
    data = fold(base, branch.files)
    assert get(data, "aa")["provenance"]["last_slice"] == "OPR.1"
    assert get(data, "aa")["review"]["reviewed_at"] == json.loads(branch.files[1][1])["at"]
    assert data["removed_nodes"][0]["commit"] == "abc"
    assert fold(base, branch.files) == data


# -- the red team's cases ---------------------------------------------------------------------


def test_f1c_removed_then_marked_and_reviewed() -> None:
    """F1c removed then marked and reviewed."""
    data, _ = two(ledger(), [remove("nn")], [mark("dirty", "nn", "cc"), review("nn", "cc")])
    assert "nn" not in L.node_index(data) and conflicts(data, ["nn"])
    # the review is whole: it names a gone node, so it closes nothing and cc stays flagged
    assert get(data, "cc")["status"] == "dirty" and flags(data)


def test_f1d_two_owners_of_one_path() -> None:
    """F1d two owners of one path."""
    new = {"dimension": "Module", "files": ["src/new.py"]}
    data, (mine,) = two(ledger(), [ensure("pp", **new)], [ensure("qq", **new)])
    assert conflicts(data)[mine]["nodes"] == ["qq"] and "qq" not in L.node_index(data)


def test_f2_two_reviews_of_one_node() -> None:
    """F2 two reviews of one node."""
    first = [edges("aa", add_depends_on=["cc"]), mark("dirty", "aa"), review(aa="x text")]
    second = [edges("aa", add_depends_on=["bb"]), mark("dirty", "aa"), review(aa="y text")]
    data, ids = two(ledger(), first, second)
    assert get(data, "aa")["description"] == "x text"
    assert get(data, "aa")["edges"]["depends_on"] == ["cc"]
    assert set(conflicts(data)) == {ids[0], ids[2]} and get(data, "aa")["status"] != "clean"


def test_an_older_review_does_not_clear_a_flag_it_never_saw() -> None:
    """An older review does not clear a flag it never saw."""
    data, _ = two(ledger(), [mark("dirty", "aa")], [mark("dirty", "aa"), review("aa")])
    assert flags(data) and get(data, "aa")["status"] == "needs_review"


def test_a_review_settles_only_the_conflicts_it_names() -> None:
    """A review settles only the conflicts it names."""
    base = ledger()
    x, y = Branch(base, "x-1"), Branch(base, "y-1")
    x.write(*ensure("aa", description="theirs"))
    mine = y.write(*ensure("aa", description="mine"))
    files, index = land([x.files, y.files])
    after = Branch(base, "y-1", files)
    with pytest.raises(L.Refused) as refused:
        after.write(*review("aa"), landed=index)
    assert mine in refused.value.details[0]
    after.write(*review("aa"), landed=index, settles=(mine,))
    data = after.view(index)
    assert not conflicts(data) and get(data, "aa")["status"] == "clean"


# -- T7: random branches ----------------------------------------------------------------------

IDS = ["aa", "bb", "cc", "dd"]
NEW = ["nn", "pp"]


def random_op(r: random.Random) -> tuple[str, dict]:
    """Return one random operation."""
    kind = r.choice(["dep", "undep", "desc", "new", "mark", "review", "review", "remove", "files"])
    a, b = r.sample(IDS + NEW, 2)
    if kind == "dep":
        return edges(a, add_depends_on=[b])
    if kind == "undep":
        return edges(a, remove_depends_on=[b])
    if kind == "desc":
        return ensure(a, description=f"t{r.randrange(99)}")
    if kind == "new":
        path = r.choice(["src/n.py", "src/p.py"])
        return ensure(r.choice(NEW), dimension="Module", description="new", files=[path])
    if kind == "mark":
        return mark(r.choice(["dirty", "needs_review"]), a, b)
    if kind == "review":
        chosen = r.sample([a, b], r.choice([1, 2]))
        patch = {
            x: ({"description": f"r{r.randrange(99)}"} if r.random() < 0.5 else {}) for x in chosen
        }
        return "apply-review", {"patch": patch, "slice": "S"}
    if kind == "remove":
        return remove(a)
    return ensure(a, files=[f"src/{a}.py", f"src/x{r.randrange(3)}.py"])


def canon(data: dict) -> dict:
    """Drop what two folds may differ in: review times, tombstone commits, node order."""
    data = copy.deepcopy(data)
    for item in data["nodes"]:
        if isinstance(item.get("review"), dict):
            item["review"].pop("reviewed_at", None)
    data["nodes"].sort(key=lambda item: item["id"])
    for tombstone in data.get("removed_nodes") or []:
        tombstone.pop("commit", None)
    return data


def text(data: dict) -> str:
    """Return a ledger's comparable text."""
    return json.dumps(canon(data), sort_keys=True)


def structures(data: dict) -> dict:
    """Return each node's structure as text."""
    return {
        item["id"]: json.dumps(
            {k: v for k, v in item.items() if k not in hc.STRUCTURE_SKIP}, sort_keys=True
        )
        for item in data["nodes"]
    }


def grow(r: random.Random, branch: Branch, count: int, landed: dict | None = None) -> None:
    """Make random writes on a branch; its own view never refuses one."""
    for _ in range(count):
        op, args = random_op(r)
        try:
            mine = branch.write(op, args, landed=landed)
        except L.LedgerError:
            continue
        seen = branch.view(landed)
        assert mine not in conflicts(seen) and f"{mine}!" not in conflicts(seen), (
            "own write refused in its own view",
            mine,
            seen["changes"]["open"],
        )


def folded(base: dict, files: list, index: dict) -> dict:
    """Replay files with their landing indexes."""
    return hc.replay(L, base, [hc.parse_entry(i, raw) for i, raw in files], index)


def check(data: dict, files: list) -> None:
    """Assert what holds after any fold."""
    for identifier, _ in files:
        assert identifier in data["changes"]["applied"]
    busy = {n for item in data["changes"]["open"].values() for n in item["nodes"]}
    for item in data["nodes"]:
        assert not (item["status"] == "clean" and item["id"] in busy)
    plain = {k: v for k, v in data.items() if k != "changes"}
    empty = {"schema": L.SCHEMA_V2, "nodes": []}
    assert not L.check_non_regression(empty, plain)[0], "fold left a ledger error"
    assert loads_back(data), "fold left a ledger that does not load back"


def settle(branch: Branch, index: dict) -> None:
    """The remedy: review every open conflict, named, on the branch."""
    for _ in range(50):
        seen = branch.view(index)
        found = conflicts(seen)
        if not found:
            return
        first = sorted(found)[0]
        nodes = [n for n in found[first]["nodes"] if n in L.node_index(seen)]
        named = {first, *(conflicts(seen, nodes) if nodes else [])}
        cover = {n for j in named for n in found[j]["nodes"] if n in L.node_index(seen)}
        while True:
            named = {first, *conflicts(seen, cover)}
            wider = {n for j in named for n in found[j]["nodes"] if n in L.node_index(seen)}
            if wider == cover:
                break
            cover = wider
        branch.write(*review(*sorted(cover)), landed=index, settles=tuple(sorted(named)))
    raise AssertionError("remedy does not converge")


def one(seed: int, stats: dict) -> None:
    """Run one seed: two landing orders, the remedy and a stacked third branch."""
    r = random.Random(seed)
    px, py, pz = (f"p{r.randrange(10**6)}-{n}" for n in r.sample(range(3), 3))
    base = ledger(
        node("aa"), node("bb", ("cc",) if r.random() < 0.5 else ()), node("cc"), node("dd")
    )
    x, y = Branch(base, px), Branch(base, py)
    grow(r, x, r.randrange(1, 6))
    grow(r, y, r.randrange(1, 6))
    # 1. X lands, then Y: folded one by one, or together
    m1, i1 = land([x.files])
    m2, i2 = land([x.files, y.files])
    a = folded(folded(base, m1, i1), m2, i2)
    b = folded(base, m2, i2)
    check(a, m2)
    assert text(a) == text(b), ("one land != two lands", seed)
    stats["conflicts"] += bool(conflicts(a))
    # 2. the other landing order
    w2, j2 = land([y.files, x.files])
    c = folded(base, w2, j2)
    check(c, w2)
    ka, kc = structures(a), structures(c)
    differ = {n for n in ka.keys() | kc.keys() if ka.get(n) != kc.get(n)}
    named = {n for d in (a, c) for item in conflicts(d).values() for n in item["nodes"]}
    assert not differ - named, ("a difference no conflict names", seed, differ - named)
    # 3. the remedy: Y merges main while X may or may not be folded, settles, lands
    led = folded(base, m1, i1) if r.random() < 0.5 else base
    merged = y.files + [f for f in m1 if f[0] not in dict(y.files)]
    y2 = Branch(led, py, merged)
    settle(y2, i1)
    stats["remedies"] += len(y2.files) > len(merged)
    grow(r, y2, r.randrange(0, 3), i1)
    m3, i3 = land([m1, y2.files])
    f1 = folded(base, m3, i3)
    f2 = folded(folded(base, m1, i1), m3, i3)
    assert text(f1) == text(f2), ("refresh: one land != two", seed)
    assert not conflicts(f1), ("remedy leaves a conflict at land", seed, conflicts(f1))
    # 4. a third branch, cut early and stacked on Y half-way
    z = Branch(base, pz, y.files)
    grow(r, z, 3)
    m4, i4 = land([m1, y2.files, z.files])
    g1 = folded(base, m4, i4)
    g2 = folded(f2, m4, i4)
    check(g1, m4)
    assert text(g1) == text(g2), ("three branches", seed)


def test_random_branches() -> None:
    """Random branches keep every property of the model."""
    stats = {"conflicts": 0, "remedies": 0}
    for seed in range(SEEDS):
        one(seed, stats)
    assert stats["conflicts"] > SEEDS // 10 and stats["remedies"] > SEEDS // 10, stats


# -- T8: the landing order comes from git -----------------------------------------------------


DIFF_MERGES = (
    None, "on", "separate", "first-parent", "combined", "dense-combined", "remerge", "off",
)  # fmt: skip


def plant(repo: GitRepo, producer: str, subject: str) -> None:
    """Commit one change file of producer on the checked-out branch."""
    writer = Branch(ledger(), producer)
    writer.write(*mark("dirty", "aa"))
    identifier, raw = writer.files[0]
    repo.write(f"{hc.CHANGES_DIR}/{identifier}.json", raw.decode("utf-8"))
    repo.commit(subject)


def landing_order(repo: GitRepo, base: str) -> list[str]:
    """Return the producers in the order the base branch got their files."""
    data = ledger()
    data["changes"].update(base=base, remote=None)
    index = hc.landing_index(L, repo.path, data, hc.read_entries(repo.path))
    assert len(set(index.values())) == len(index)
    return [i.split("/")[0] for i in sorted(index, key=index.get)]


@pytest.mark.parametrize("setting", DIFF_MERGES)
def test_git_order_is_the_order_of_landing(tmp_git_repo: GitRepo, setting: str | None) -> None:
    """Three --no-ff merges, one branch refreshed from main, whatever the producers' names."""
    repo = tmp_git_repo
    if setting:
        repo.git("config", "log.diffMerges", setting)
    for branch, producer in {"one": "z-1", "two": "a-1", "three": "m-1"}.items():
        repo.git("checkout", "-q", "-b", branch, "main")
        plant(repo, producer, f"change on {branch}")
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--no-ff", "-m", "land one", "one")
    repo.git("checkout", "-q", "two")
    repo.git("merge", "-q", "--no-ff", "-m", "refresh two", "main")
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--no-ff", "-m", "land two", "two")
    repo.git("merge", "-q", "--no-ff", "-m", "land three", "three")
    assert landing_order(repo, "main") == ["z-1", "a-1", "m-1"]


def test_git_order_counts_the_root_commit(tmp_git_repo: GitRepo) -> None:
    """log.showRoot=false does not hide a file that the first commit added."""
    repo = tmp_git_repo
    repo.git("checkout", "-q", "--orphan", "trunk")
    plant(repo, "z-1", "root")
    repo.git("checkout", "-q", "-b", "next")
    plant(repo, "a-1", "next")
    repo.git("checkout", "-q", "trunk")
    repo.git("merge", "-q", "--no-ff", "-m", "land next", "next")
    repo.git("config", "log.showRoot", "false")
    assert landing_order(repo, "trunk") == ["z-1", "a-1"]


ID_TEXT = re.compile(r"(?:[A-Za-z0-9._/-]|\\u[0-9a-f]{4}|\\U[0-9a-f]{8})+")


def test_different_file_names_never_share_an_id(tmp_path: Path) -> None:
    r"""Ids hold A-Z a-z 0-9 . _ - / and the \uXXXX and \UXXXXXXXX escapes, and nothing else."""
    names = ["\\u0085", "\x85", "\U0001f600", "ὠ0", ",", "+", "!", "\udcff", "\\udcff"]
    ids = [
        hc.entry_id(tmp_path, tmp_path / hc.CHANGES_DIR / "g-1" / f"000001-mark{name}.json")
        for name in names
    ]
    assert len(set(ids)) == len(names), ids
    assert all(ID_TEXT.fullmatch(identifier) for identifier in ids), ids


GPG_STUB = """#!/bin/sh
case "$*" in
*--verify*)
    echo "gpg: planted signature text" >&2
    echo "[GNUPG:] NEWSIG"
    ;;
*)
    cat >/dev/null
    echo "[GNUPG:] SIG_CREATED D 1 8 00 0 ABCDEF" >&2
    printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nstub\\n-----END PGP SIGNATURE-----\\n'
    ;;
esac
"""


def test_git_order_with_signed_merges_shown_in_the_log(
    tmp_git_repo: GitRepo, tmp_path: Path
) -> None:
    """log.showSignature=true prints nothing before `commit:`."""
    repo = tmp_git_repo
    stub = tmp_path / "gpg-stub"
    stub.write_text(GPG_STUB, encoding="utf-8")
    stub.chmod(0o700)
    for key, value in (("gpg.program", str(stub)), ("user.signingkey", "stub")):
        repo.git("config", key, value)
    repo.git("config", "log.showSignature", "true")
    for branch, name in {"one": "z-1", "two": "a-1", "three": "m-1"}.items():
        repo.git("checkout", "-q", "-b", branch, "main")
        plant(repo, name, f"change on {branch}")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "-S", "-m", f"land {branch}", branch)
    assert "planted signature text" in repo.git("log", "-1", "main")
    assert landing_order(repo, "main") == ["z-1", "a-1", "m-1"]


def test_git_order_of_a_folder_name_that_git_quotes(tmp_git_repo: GitRepo) -> None:
    """A name with a double quote keeps its landing position."""
    repo = tmp_git_repo
    for branch, name in (("one", 'first"x'), ("two", "a-1")):
        repo.git("checkout", "-q", "-b", branch, "main")
        plant(repo, name, f"change on {branch}")
        repo.git("checkout", "-q", "main")
        repo.git("merge", "-q", "--no-ff", "-m", f"land {branch}", branch)
    assert landing_order(repo, "main") == ["first\\u0022x", "a-1"]
