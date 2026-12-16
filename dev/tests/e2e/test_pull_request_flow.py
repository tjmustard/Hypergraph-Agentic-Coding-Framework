"""One feature after another, through a protected main, with the commands of docs/PULL_REQUESTS.md.

The project is a temporary clone under `tmp_path`. Its only remote is a local bare repository
whose `pre-receive` refuses `refs/heads/main`, so the only way onto main is the host's merge,
which the fixture plays. Nothing here contacts a real host. Two features each edit one node and
each propose one record; one of them also marks the other's file stale. Both are opened before
either is merged, one is squashed and the other merged, `land` names the conflict, a third branch
settles it, `lore` carries the records, the person approves one, and the lore pull request is
merged. The assertions are sentences of the commands' own, never a bare word that the temporary
path or the terminal's echo can carry.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import hyper_changes
import pytest
from pr.conftest import World
from pr.test_land import conflict_ids, data, land, open_and_merge, person_pr
from pr.test_lore_pr import (
    APPLIED,
    GRAPH,
    NOTHING,
    PROVISIONAL,
    TRAILER,
    approve,
    decide,
    finish,
    graph_at,
    hyper_lore,
    ids_at,
    lore,
    lore_project,
    the_branch,
    validates,
)
from pr.test_open import ledger

CHANGES = ".agents/ledger/changes"


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """A project clone with a protected-main bare remote, the real hook and a host clone."""
    return World(tmp_path, monkeypatch)


def feature(world: World, name: str, title: str, file: str, *edge: str, stale: str = "") -> None:
    """A branch from main: one source file, one node edit, one proposal, an optional stale mark."""
    world.git("checkout", "-q", "-b", name, "main")
    (world.top / file).parent.mkdir(parents=True, exist_ok=True)
    (world.top / file).write_text(f"# {title}\n", encoding="utf-8")
    done = ledger(world, "set-edges", "--id", "beta_store", *edge)
    assert done.returncode == 0, done.stdout + done.stderr
    body = world.tmp / f"body-{name.rpartition('/')[2]}.md"
    body.write_text(f"# {title}\n\nA rule.\n", encoding="utf-8")
    args = ["--type", "decision", "--title", title, "--body-file", str(body)]
    done = hyper_lore(world, "propose", *args, "--anchors-files", file)
    assert done.returncode == 0, done.stdout + done.stderr
    if stale:
        done = hyper_lore(world, "stale", "--files", stale, "--reason", "moved")
        assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", CHANGES, file)
    world.git("commit", "-q", "-m", f"{title}\n\n{TRAILER}\n")
    world.git("checkout", "-q", "main")


def test_t1_two_features_one_conflict_one_approval_two_merge_methods(world: World) -> None:
    """T1: the whole flow ends with ledger, graph and code in step, and nothing left to do."""
    lore_project(world)
    feature(world, "feature/a", "Rule A", "src/a.py", "--add-depends-on", "orchestration_layer")
    feature(
        world,
        "feature/b",
        "Rule B",
        "src/b.py",
        "--remove-depends-on",
        "alpha_engine",
        stale="src/a.py",
    )
    # both are put up before either merges; the host squashes one and merges the other
    for name in ("feature/a", "feature/b"):
        code, out = person_pr(world, "open", name)
        assert code == 0 and "Open a pull request from hacf/pr/" in out, out
    world.host("hacf/pr/a", "squash")
    world.host("hacf/pr/b", "merge")

    # the second merge brought a conflict on beta_store: `land` names it and says how to settle it
    code, out = land(world)
    assert code == 1, out
    ids = conflict_ids(out)
    assert len(ids) == 1 and "changed on the base branch: beta_store" in out, out
    assert f"apply-review --settles {ids[0]}, commit, then open" in out, out
    assert out.rstrip("\n").endswith("land: done, but see above"), out

    world.git("checkout", "-q", "-b", "feature/settle", "main")
    patch = world.tmp / "patch.json"
    patch.write_text(json.dumps({"beta_store": {}}), encoding="utf-8")
    done = ledger(
        world, "apply-review", "--patch", str(patch), "--slice", "S1", "--settles", ids[0]
    )
    assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", CHANGES)
    world.git("commit", "-q", "-m", f"settle the conflict\n\n{TRAILER}\n")
    world.git("checkout", "-q", "main")
    open_and_merge(world, "feature/settle", "merge")
    code, out = land(world)
    assert code == 0 and "land: done" in out, out

    # the records wait for their own pull request; the stale mark has reached Rule A
    code, out = lore(world)
    assert code == 0, out
    assert PROVISIONAL in out and "Rule A" in out and "Rule B" in out, out
    name = the_branch(world)
    assert f"Open a pull request from {name} into main on your host" in out, out
    ids_here = ids_at(world, name)
    assert graph_at(world, name)[ids_here["Rule A"]]["stale"] is True

    # the person decides one record in the same pull request
    code, out = decide(world, name)
    assert code == 0, out
    approve(world, ids_here["Rule B"])
    code, out = lore(world, same=False)
    assert code == 0 and re.search(rf"{ids_here['Rule B']} 'Rule B': approve by ", out), out
    world.host(name, "merge")

    # `land` and `lore` have nothing left to do
    finish(world)
    code, last_land = land(world)
    assert code == 0 and "land: done" in last_land, last_land
    code, last_lore = lore(world)
    assert code == 0 and NOTHING in last_lore, last_lore
    print("last land:\n" + last_land)
    print("last lore:\n" + last_lore)

    # ledger, graph and code agree on main
    validates(world, "origin/main")
    final = graph_at(world, "origin/main")
    assert final[ids_here["Rule B"]]["status"] == "CANON", final[ids_here["Rule B"]]
    assert final[ids_here["Rule A"]]["stale"] is True
    assert world.git("rev-parse", "main").strip() == world.git("rev-parse", "origin/main").strip()
    tree = world.git("ls-tree", "-r", "--name-only", "origin/main").split("\n")
    assert "src/a.py" in tree and "src/b.py" in tree and APPLIED in tree and GRAPH in tree, tree
    # the person's own ledger, read from disk, agrees with the remote's main
    view = data(world)
    tip = world.git("rev-parse", "origin/main").strip()
    assert view["changes"]["landed"] == tip, (view["changes"]["landed"], tip)
    in_main = {
        path.removeprefix(f"{CHANGES}/").removesuffix(".json")
        for path in world.git("ls-tree", "-r", "--name-only", "origin/main", "--", CHANGES).split()
    }
    assert len(in_main) == 6 and set(view["changes"]["applied"]) == in_main, in_main
    assert hyper_changes.open_items(view, "conflict") == {}, view["changes"].get("open")
    (beta,) = [node for node in view["nodes"] if node["id"] == "beta_store"]
    # the first to land keeps its edge; the later removal was a conflict that the settle closed
    assert beta["edges"]["depends_on"] == ["alpha_engine", "orchestration_layer"], beta["edges"]
    assert beta["status"] == "clean" and beta["review"]["reviewed_by"] == "audit:S1", beta
    # the lore graph on main: the checkout is main, and `validate` passes there
    assert world.git("rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    done = hyper_lore(world, "validate")
    assert done.returncode == 0 and "validate: ok" in done.stdout, done.stdout + done.stderr
    # nothing was pushed outside hacf/pr/
    assert all(
        ref == "refs/heads/main" or ref.startswith("refs/heads/hacf/pr/")
        for ref in world.remote_refs()
    ), world.remote_refs()
