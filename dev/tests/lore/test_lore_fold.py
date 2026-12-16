"""The lore fold (v0617 slice 09: T1 to T9).

`hyper_lore_fold.fold(folder, base_ref)` turns the lore change files that have landed on a base
into records, in landing order, and marks stale every record whose proposal had not seen a mark.
Entries are written by the real `propose` and `stale` commands on branches of a throwaway
repository, which land by merge; the fold runs in a linked checkout of that repository, as slice
10's command will run it. Nothing here touches this repository's own lore, or a remote.

Producers are named by the test (`git config branch.<b>.hacf-producer`), so that a name that
sorts the same as the landing order cannot hide a wrong order.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import hyper_changes
import hyper_ledger
import hyper_lore
import hyper_lore_fold
import pytest
import yaml
from conftest import GitRepo
from test_lore_change_files import (
    APPLIED,
    CHANGES,
    GRAPH,
    LEDGER_SCRIPT,
    LORE,
    branch_repo,
    ok,
    put_in_ledger_applied,
    run,
)


class World:
    """A repository on `main` with change files on; branches land by merge; the fold runs apart."""

    def __init__(self, repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> None:
        """Seed the lore fixture, turn change files on, and add two files no record names."""
        for key, value in repo.env.items():
            if key.startswith("GIT_"):
                monkeypatch.setenv(key, value)
        self.repo = repo
        branch_repo(repo, branch="")
        repo.write("code.txt", "0\n")
        repo.write("other.txt", "0\n")
        repo.commit("two files that no record names")
        self.count = 0
        self.titles = 0

    # -- branches ------------------------------------------------------------------------

    def branch(self, name: str, *, producer: str | None = None, start: str = "main") -> str:
        """Check out a new branch, with a producer name of the test's choosing."""
        self.repo.git("checkout", "-q", "-b", name, start)
        self.repo.git("config", f"branch.{name}.hacf-producer", producer or name)
        return producer or name

    def propose(self, *extra: str, title: str | None = None, files: str = "") -> str:
        """Propose on the checked-out branch; return the change id."""
        self.titles += 1
        title = title or f"Rule number {self.titles}"
        before = set(self.files())
        body = self.repo.scratch / "body.md"
        body.write_text(f"# {title}\n\nA rule.\n", encoding="utf-8")
        args = ["propose", "--type", "decision", "--title", title, "--body-file", str(body)]
        if files:
            args += ["--anchors-files", files]
        ok(self.repo, LORE, *args, *extra)
        (name,) = set(self.files()) - before
        return name.removesuffix(".json")

    def stale(self, files: str, reason: str = "moved") -> str:
        """Mark files stale on the checked-out branch; return the change id."""
        before = set(self.files())
        ok(self.repo, LORE, "stale", "--files", files, "--reason", reason)
        (name,) = set(self.files()) - before
        return name.removesuffix(".json")

    def files(self) -> list[str]:
        """Return the change files of the checkout, relative to their folder."""
        folder = self.repo.path / CHANGES
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.json"))

    def push(self) -> None:
        """Commit the branch's files and go back to main."""
        self.repo.commit("work")
        self.repo.git("checkout", "-q", "main")

    def land(self, name: str) -> None:
        """Merge a branch into main, as the host does."""
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", f"land {name}", name)

    # -- folds ---------------------------------------------------------------------------

    def fold(self, base: str = "main") -> hyper_lore_fold.Fold:
        """Fold in a new linked checkout of `base`; the checkout stays at `self.last`."""
        self.count += 1
        self.last = self.repo.scratch / f"folder{self.count}"
        self.repo.git("worktree", "add", "-q", "--detach", str(self.last), base)
        return hyper_lore_fold.fold(self.last, base)

    def settle(self, result: hyper_lore_fold.Fold) -> None:
        """The lore pull request merges: main moves to the fold's commit."""
        assert result.commit
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--ff-only", result.commit)

    def fold_and_settle(self) -> hyper_lore_fold.Fold:
        """Fold and merge the result."""
        result = self.fold()
        if result.commit:
            self.settle(result)
        return result

    # -- reading -------------------------------------------------------------------------

    def graph(self, ref: str = "main") -> dict[str, dict]:
        """Return the graph's nodes by id, at a ref."""
        text = self.repo.git("show", f"{ref}:{GRAPH}")
        return {node["id"]: node for node in yaml.safe_load(text)["nodes"]}

    def applied(self, ref: str = "main") -> dict[str, str]:
        """Return {change id: result} of lore-applied.txt at a ref."""
        proc = self.repo.run(["git", "show", f"{ref}:{APPLIED}"])
        out = {}
        for line in proc.stdout.splitlines():
            change, _sha, result = line.split(" ", 2)
            out[change] = result
        return out

    def record_of(self, result: hyper_lore_fold.Fold, change: str) -> str:
        """Return the record id that a fold gave to a change id."""
        return next(r.id for r in result.records if r.change == change)


@pytest.fixture
def world(tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> World:
    """A World in a throwaway repository."""
    return World(tmp_git_repo, monkeypatch)


def two_branches(world: World) -> tuple[str, str]:
    """Cut x and y from main together: x proposes about code.txt, y marks code.txt stale."""
    world.branch("x")
    x = world.propose(files="code.txt")
    world.push()
    world.branch("y")
    y = world.stale("code.txt")
    world.push()
    return x, y


# -- T1 (G1): no stale mark is lost ------------------------------------------------------------


def test_a_mark_from_an_older_branch_reaches_a_record_it_never_saw(world: World) -> None:
    """T1: the red team's sequence: x's lore is folded after y was cut and before y lands."""
    x, y = two_branches(world)
    world.land("x")
    first = world.fold_and_settle()
    record = world.record_of(first, f"{x}")
    assert world.graph()[record]["stale"] is False
    world.land("y")
    second = world.fold_and_settle()
    assert second.stale == [(record, [f"change:{y}"])]
    node = world.graph()[record]
    assert (node["stale"], node["stale_reason"]) == (True, "moved")
    assert world.applied()[y] == "stale"


def test_a_mark_folded_first_still_reaches_an_older_proposal(world: World) -> None:
    """T1: z's record is fresh; x's, made after the mark was folded, meets it all the same."""
    world.branch("z")
    z = world.propose(files="other.txt")
    world.push()
    world.branch("y")
    y = world.stale("code.txt")
    world.push()
    world.branch("x")
    x = world.propose(files="code.txt")
    world.push()
    world.land("y")
    world.land("z")
    first = world.fold_and_settle()
    assert first.stale == []  # y's mark touched nothing yet
    assert world.applied()[y] == "stale"
    world.land("x")
    second = world.fold_and_settle()
    nodes = world.graph()
    assert nodes[world.record_of(first, z)]["stale"] is False
    assert nodes[world.record_of(second, x)]["stale"] is True
    assert second.stale == [(world.record_of(second, x), [f"change:{y}"])]


def test_a_mark_reaches_an_earlier_proposal_of_its_own_branch(world: World) -> None:
    """T1: the branch proposed, then changed the file; the mark is newer than its own `seen`."""
    world.branch("x")
    x = world.propose(files="code.txt")
    mark = world.stale("code.txt")
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    assert result.stale == [(world.record_of(result, x), [f"change:{mark}"])]


@pytest.mark.parametrize("in_ledger", [False, True], ids=["unapplied", "in the ledger"])
def test_a_proposal_that_had_seen_the_mark_stays_fresh(world: World, in_ledger: bool) -> None:
    """T1: x was cut after y's mark landed, so its checkout held the mark and `seen` says so."""
    world.branch("y")
    y = world.stale("code.txt")
    world.push()
    world.land("y")
    if in_ledger:
        put_in_ledger_applied(world.repo, y)
    world.branch("x")
    x = world.propose(files="code.txt")
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    record = world.record_of(result, x)
    assert result.stale == []
    assert world.graph()[record]["stale"] is False
    assert world.applied()[y] == "stale"


# -- T2 -----------------------------------------------------------------------------------------


def test_a_record_reviewed_after_the_mark_was_applied_is_not_marked_again(world: World) -> None:
    """T2: an answered mark never comes back to a record that was there before."""
    x, y = two_branches(world)
    world.land("x")
    first = world.fold_and_settle()
    record = world.record_of(first, x)
    world.land("y")
    assert world.fold_and_settle().stale
    # a person reviewed the record: its stale flag is cleared on main
    world.repo.git("checkout", "-q", "main")
    hyper_lore.write_graph(
        world.repo.path,
        lambda data, _t: (
            [n.update(stale=False, stale_reason=None) for n in data["nodes"] if n["id"] == record],
            "review",
        )[1],
    )
    world.repo.commit("reviewed")
    world.branch("w")
    w = world.propose(files="other.txt")
    world.push()
    world.land("w")
    result = world.fold_and_settle()
    assert [r.change for r in result.records] == [w]
    assert result.stale == []
    assert world.graph()[record]["stale"] is False


def test_a_mark_that_touches_nothing_is_nothing_and_a_later_proposal_meets_it(
    world: World,
) -> None:
    """T2: no pull request for it; it goes on waiting, and a later proposal is still marked."""
    before = world.repo.git("rev-parse", "main").strip()
    world.branch("y")
    y = world.stale("code.txt")
    world.push()
    world.land("y")
    head = world.repo.git("rev-parse", "main").strip()
    result = world.fold()
    assert (result.outcome, result.commit, result.records, result.stale) == (
        "nothing",
        None,
        [],
        [],
    )
    assert world.repo.git("rev-parse", "main").strip() == head
    assert world.repo.git("status", "--porcelain", "--untracked-files=no") == ""
    assert (world.last / APPLIED).exists() is False
    world.branch("x")  # cut after y landed: it has seen the mark
    x = world.propose(files="code.txt")
    world.push()
    world.branch("old", start=before)  # cut before y landed: it has not
    old = world.propose(files="code.txt")
    world.push()
    world.land("x")
    world.land("old")
    result = world.fold_and_settle()
    assert world.graph()[world.record_of(result, x)]["stale"] is False
    assert world.graph()[world.record_of(result, old)]["stale"] is True
    assert world.applied()[y] == "stale"


# -- T3 (G7): the ids follow the landing order -------------------------------------------------


def cut_x_and_a(world: World) -> tuple[str, str]:
    """Cut x and a together; a's producer name sorts first, and x lands first."""
    world.branch("x", producer="zz-x")
    x = world.propose(files="code.txt")
    world.push()
    world.branch("a", producer="aa-a")
    a = world.propose(files="other.txt")
    world.push()
    world.land("x")
    world.land("a")
    return x, a


@pytest.mark.parametrize("how", ["once", "twice", "again", "all in the ledger", "diffMerges off"])
def test_ids_follow_the_landing_order(world: World, how: str) -> None:
    """T3: x lands before a, so x has the first id, whatever the names and git's settings."""
    x, a = cut_x_and_a(world)
    if how == "all in the ledger":
        put_in_ledger_applied(world.repo, x, a)
    if how == "diffMerges off":
        world.repo.git("config", "log.diffMerges", "off")
    if how == "twice":
        world.repo.git("checkout", "-q", "main")
        # only x has landed when the first fold runs
        world.repo.git("checkout", "-q", "-B", "main", "HEAD~1")
        first = world.fold_and_settle()
        world.repo.git("merge", "-q", "--no-ff", "-m", "land a", "a")
        second = world.fold_and_settle()
        ids = {
            **{r.change: r.id for r in first.records},
            **{r.change: r.id for r in second.records},
        }
    else:
        if how == "again":
            thrown_away = world.fold()
            world.repo.git("worktree", "remove", "--force", str(world.last))
            assert thrown_away.commit
        result = world.fold_and_settle()
        ids = {r.change: r.id for r in result.records}
    assert sorted(ids) == sorted([x, a])
    assert ids[x] < ids[a], ids
    assert (ids[x], ids[a]) == ("ADR-0002", "ADR-0003")


# -- T4: links -----------------------------------------------------------------------------------


def test_a_chain_of_two_links_in_one_fold(world: World) -> None:
    """T4: the second names the first by its change id, and gets the record id."""
    world.branch("x")
    first = world.propose(files="code.txt")
    second = world.propose("--relates-to", f"change:{first}", "--supersedes", f"change:{first}")
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    one, two = world.record_of(result, first), world.record_of(result, second)
    node = world.graph()[two]
    assert (node["relates_to"], node["supersedes"]) == ([one], [one])
    assert result.dropped == []


def test_a_link_to_a_record_folded_earlier(world: World) -> None:
    """T4: lore-applied.txt gives the id of an entry that an earlier fold made a record."""
    world.branch("x")
    first = world.propose(files="code.txt")
    world.push()
    world.land("x")
    earlier = world.fold_and_settle()
    world.branch("w")
    later = world.propose("--relates-to", f"change:{first}")
    world.push()
    world.land("w")
    result = world.fold_and_settle()
    assert world.graph()[world.record_of(result, later)]["relates_to"] == [
        world.record_of(earlier, first)
    ]


def edit_entry(world: World, change: str, **args: object) -> None:
    """Change arguments of a change file by hand (a file the commands would never write)."""
    path = world.repo.path / CHANGES / f"{change}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["args"].update(args)
    path.write_text(json.dumps(document, indent=1), encoding="utf-8")


def test_a_dead_link_is_dropped_and_named(world: World) -> None:
    """T4: the entry it names is not on the base."""
    world.branch("x")
    gone = world.propose(files="other.txt")
    kept = world.propose("--relates-to", f"change:{gone}")
    (world.repo.path / CHANGES / f"{gone}.json").unlink()
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    node = world.graph()[world.record_of(result, kept)]
    assert node["relates_to"] == []
    assert result.dropped == [
        f"{kept}: relates_to change:{gone} dropped: that entry is not on the base"
    ]
    assert result.dropped[0] in world.repo.git("log", "-1", "--format=%B", "main")


def test_a_link_to_a_refused_entry_is_dropped_and_named(world: World) -> None:
    """T4: the entry has no record, because its arguments fail the normalizers."""
    world.branch("x")
    bad = world.propose(files="other.txt")
    good = world.propose("--relates-to", f"change:{bad}")
    edit_entry(world, bad, body="  ")
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    assert world.applied()[bad] == "refused: the body is empty"
    assert world.graph()[world.record_of(result, good)]["relates_to"] == []
    assert result.dropped == [f"{good}: relates_to change:{bad} dropped: that entry was refused"]


# -- T5 ------------------------------------------------------------------------------------------


def test_an_unknown_component_is_dropped_and_named(world: World) -> None:
    """T5: do_propose would refuse the whole record for it."""
    world.branch("x")
    entry = world.propose("--anchors-components", "alpha_engine,no_such_component")
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    node = world.graph()[world.record_of(result, entry)]
    assert node["anchors"]["components"] == ["alpha_engine"]
    assert result.dropped == [f"{entry}: anchors_components no_such_component dropped: unknown"]


def test_bad_arguments_are_refused_beside_a_good_entry(world: World) -> None:
    """T5: `refused: <reason>`, and the fold goes on."""
    world.branch("x")
    bad = world.propose(files="other.txt")
    good = world.propose(files="code.txt")
    edit_entry(world, bad, anchors_symbols=["two\nlines"])
    world.push()
    world.land("x")
    result = world.fold_and_settle()
    assert [r.change for r in result.records] == [good]
    (line,) = result.refused
    assert line.startswith(f"{bad}: refused: ") and "anchors_symbols" in line
    assert world.applied() == {bad: line.removeprefix(f"{bad}: "), good: result.records[0].id}


def test_a_clash_with_a_file_that_exists_stops_the_fold(world: World) -> None:
    """T5: no line is written, nothing is committed, and the entry is not called refused."""
    world.branch("x")
    entry = world.propose("--title", "Keep one writer", files="code.txt")
    world.push()
    world.land("x")
    clash = world.repo.path / "lore" / "ADRs" / "ADR-0002-keep-one-writer.md"
    clash.write_text("in the way\n", encoding="utf-8")
    world.repo.commit("a file in the way")
    head = world.repo.git("rev-parse", "main").strip()
    world.count += 1
    folder = world.repo.scratch / f"folder{world.count}"
    world.repo.git("worktree", "add", "-q", "--detach", str(folder), "main")
    with pytest.raises(hyper_ledger.Refused, match="the fold stopped at") as stopped:
        hyper_lore_fold.fold(folder, "main")
    assert entry.split("/")[0] in str(stopped.value)
    assert not (folder / APPLIED).exists()
    assert world.repo.git("-C", str(folder), "rev-parse", "HEAD").strip() == head


# -- T6: a kill -----------------------------------------------------------------------------------


def three_proposals(world: World) -> list[str]:
    """One branch with three proposals, landed."""
    world.branch("x")
    entries = [world.propose(files=f"{n}.txt") for n in ("one", "two", "three")]
    world.push()
    world.land("x")
    return entries


@pytest.mark.parametrize("after", [1, 2, 3, "the validation"])
def test_a_kill_leaves_nothing_and_the_next_fold_gives_the_same_ids(
    world: World, monkeypatch: pytest.MonkeyPatch, after: object
) -> None:
    """T6: the folder is thrown away; the clone's tree is as it was; the ids are the same."""
    entries = three_proposals(world)
    reference = world.fold()
    ids = {r.change: r.id for r in reference.records}
    world.repo.git("worktree", "remove", "--force", str(world.last))
    clean = world.repo.git("status", "--porcelain")
    head = world.repo.git("rev-parse", "HEAD").strip()
    real = hyper_lore.do_propose
    calls: list[int] = []

    def killed(top: Path, args: dict):
        done = real(top, args)
        calls.append(1)
        if len(calls) == after:
            raise KeyboardInterrupt("killed after a proposal")
        return done

    with monkeypatch.context() as patch:
        if after == "the validation":
            patch.setattr(
                hyper_lore_fold,
                "_validate",
                lambda folder: (_ for _ in ()).throw(KeyboardInterrupt()),
            )
        else:
            patch.setattr(hyper_lore, "do_propose", killed)
        with pytest.raises(KeyboardInterrupt):
            world.fold()
    world.repo.git("worktree", "remove", "--force", str(world.last))
    assert world.repo.git("status", "--porcelain") == clean
    assert world.repo.git("rev-parse", "HEAD").strip() == head
    again = world.fold()
    assert {r.change: r.id for r in again.records} == ids
    assert sorted(ids) == sorted(entries)


# -- T7 (G16) -----------------------------------------------------------------------------------


def test_folds_that_give_one_id_to_different_entries_stop_with_a_conflict(world: World) -> None:
    """T7: two clones with different bases hand ADR-0002 to different entries; git stops."""
    x, a = cut_x_and_a(world)
    world.repo.git("branch", "other", "main~1")  # main without a's landing
    world.repo.git("branch", "alone", "main~2")
    world.repo.git("checkout", "-q", "-B", "second", "alone")
    world.repo.git("merge", "-q", "--no-ff", "-m", "land a only", "a")
    one = world.fold("other")  # x only
    two = world.fold("second")  # a only
    assert (one.records[0].id, two.records[0].id) == ("ADR-0002", "ADR-0002")
    assert (one.records[0].change, two.records[0].change) == (x, a)
    proc = subprocess.run(
        ["git", "merge", "--no-ff", "-m", "both", one.commit],
        cwd=world.last,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "CONFLICT" in proc.stdout


def test_a_file_with_a_doubled_id_is_refused(world: World) -> None:
    """T7: a hand-joined lore-applied.txt; nothing is written."""
    x, a = cut_x_and_a(world)
    sha = "0" * 64
    for lines, what in (
        ([f"{x} {sha} ADR-0002", f"{x} {sha} ADR-0003"], f"change id {x}"),
        ([f"{x} {sha} ADR-0002", f"{a} {sha} ADR-0002"], "record id ADR-0002"),
    ):
        (world.repo.path / APPLIED).write_text("".join(f"{line}\n" for line in lines))
        world.repo.commit("joined by hand")
        with pytest.raises(hyper_ledger.Refused, match="names 1 id") as refused:
            world.fold()
        assert what in "\n".join(refused.value.details)
        assert not any(
            str(path).endswith("lore_hypergraph.yml.new") for path in world.last.iterdir()
        )
        assert (
            world.repo.git("-C", str(world.last), "rev-parse", "HEAD").strip()
            == world.repo.git("rev-parse", "main").strip()
        )
        world.repo.git("worktree", "remove", "--force", str(world.last))


def test_a_record_id_the_fold_would_double_is_refused_and_nothing_changes(world: World) -> None:
    """T7 (MR 6): lore-applied.txt already names the id the fold is about to hand out."""
    x, a = cut_x_and_a(world)
    other = "zz-gone/000001-propose"  # an applied entry that is no longer on the base
    (world.repo.path / APPLIED).write_text(f"{other} {'0' * 64} ADR-0002\n")
    world.repo.commit("ADR-0002 is already named")
    before = (world.repo.path / APPLIED).read_bytes()
    with pytest.raises(hyper_ledger.Refused, match="names 1 id") as refused:
        world.fold()
    assert "twice: record id ADR-0002" in refused.value.details
    assert (world.last / APPLIED).read_bytes() == before
    assert (
        world.repo.git("-C", str(world.last), "rev-parse", "HEAD").strip()
        == world.repo.git("rev-parse", "main").strip()
    )
    assert world.repo.git("-C", str(world.last), "status", "--porcelain", "--", APPLIED) == ""
    assert {x, a}.isdisjoint(world.applied())


def test_an_applied_entry_whose_bytes_differ_is_named_and_gets_no_new_line(world: World) -> None:
    """T7 (MR 6): its line stays as it was; the entry that waits is folded without it."""
    x, a = cut_x_and_a(world)
    (world.repo.path / APPLIED).write_text(f"{x} {'0' * 64} stale\n")
    world.repo.commit("x was applied, with other bytes")
    result = world.fold()
    assert [r.change for r in result.records] == [a]
    assert len(result.changed) == 1 and result.changed[0].startswith(f"{x}: its bytes")
    assert not any(line.startswith(f"{x} ") for line in result.lines)
    text = world.repo.git("show", f"{result.commit}:{APPLIED}")
    assert [line.split(" ")[0] for line in text.splitlines()] == [x, a]
    assert text.splitlines()[0] == f"{x} {'0' * 64} stale"


# -- T8: the same entries, the same bytes -------------------------------------------------------


def test_the_same_entries_in_two_checkouts_give_identical_bytes(world: World) -> None:
    """T8: graph, records and lines are byte for byte the same."""
    x, a = cut_x_and_a(world)
    world.branch("m")
    world.stale("code.txt")
    world.push()
    world.land("m")
    one, two = world.fold(), world.fold()
    assert one.commit == two.commit  # the same bytes, so the same commit
    assert world.repo.git("rev-parse", f"{one.commit}^{{tree}}") == world.repo.git(
        "rev-parse", f"{two.commit}^{{tree}}"
    )
    assert one.lines == two.lines and len(one.lines) == 3
    assert [r.id for r in one.records] == ["ADR-0002", "ADR-0003"]
    assert world.repo.git("log", "-1", "--format=%s", one.commit).strip() == (
        "lore: 2 record(s), 1 made stale"
    )
    assert [r.change for r in one.records] == [x, a]


# -- T9: off and status -------------------------------------------------------------------------


def status_line(world: World) -> str:
    """Return the lore line of `change-files status` on main."""
    out = ok(world.repo, LEDGER_SCRIPT, "change-files", "status").stdout.splitlines()
    return next(line for line in out if line.startswith("lore: "))


def test_off_and_status_count_only_what_needs_the_fold(world: World) -> None:
    """T9: a proposal waits; a mark that touches nothing does not; a mark that touches does."""
    world.branch("m")
    nothing = world.stale("code.txt")
    world.push()
    world.land("m")
    assert status_line(world) == "lore: 0 proposal(s) and 0 stale mark(s) wait"
    world.branch("t")
    touching = world.stale("src/alpha.py")
    world.push()
    world.land("t")
    assert status_line(world) == "lore: 0 proposal(s) and 1 stale mark(s) wait"
    put_in_ledger_applied(world.repo, nothing)  # what `land` records for it
    refused = run(world.repo, LEDGER_SCRIPT, "change-files", "off")
    assert refused.returncode == 5
    assert f"not applied: {touching}" in refused.stdout + refused.stderr
    assert hyper_changes.LORE_WAITS_NEXT in refused.stdout + refused.stderr
    assert f"not applied: {nothing}" not in refused.stdout + refused.stderr
    world.branch("p")
    world.propose(files="other.txt")
    world.push()
    world.land("p")
    assert status_line(world) == "lore: 1 proposal(s) and 1 stale mark(s) wait"
    result = world.fold_and_settle()
    assert result.stale == [("CANON-0001", [f"change:{touching}"])]
    assert status_line(world) == "lore: 0 proposal(s) and 0 stale mark(s) wait"
    ok(world.repo, LEDGER_SCRIPT, "change-files", "off")


def test_off_is_refused_for_a_mark_that_touches_nothing_and_was_never_applied(
    world: World,
) -> None:
    """T9 (P394): off must not strand the project; `on` after a refused `off` still works."""
    world.branch("m")
    nothing = world.stale("code.txt")
    world.push()
    world.land("m")
    assert status_line(world) == "lore: 0 proposal(s) and 0 stale mark(s) wait"
    refused = run(world.repo, LEDGER_SCRIPT, "change-files", "off")
    assert refused.returncode == 5
    assert f"not applied: {nothing}" in refused.stdout + refused.stderr
    put_in_ledger_applied(world.repo, nothing)  # what `land` records
    ok(world.repo, LEDGER_SCRIPT, "change-files", "off")
    ok(world.repo, LEDGER_SCRIPT, "change-files", "on")
