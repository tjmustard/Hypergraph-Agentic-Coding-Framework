"""`hyper_pr.py check` and the override (v0617 slice 11, OPR.99.0.32.11: T1 to T10).

Every test runs the command itself, in a temporary project under `tmp_path` whose only remote is a
local bare repository (see conftest.py). The branch that is judged is built with the real commands
(`hyper_ledger.py mark` and `apply-review`, a commit with its `HACF-Slice` trailer, a proof file
in the C1 form, and `check --refresh`). The project's own check is a harmless `python3 -c`
command written into the base's config. `open` runs through a pseudo-terminal, with the seat
variables removed in the child only. An assertion names a sentence of the command's own, never a
bare word that the tmp path (named after the test) or the pty echo can carry.
"""

from __future__ import annotations

import json
import os
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import hyper_openrig
import hyper_pr
import pytest

from pr.test_land import land, open_and_merge
from pr.test_lore_pr import (
    approve_at_terminal,
    decide,
    host_moves,
    ids_at,
    lands,
    lore,
    lore_project,
    named_after,
    the_branch,
)
from pr.test_open import (
    PROMPT,
    _clean_env,
    _take_terminal,
    edit_beta,
    heads,
    ledger,
    pr,
    project,
    state_of,
    unchanged,
)
from pr.test_pr_carried import normal

if TYPE_CHECKING:
    from conftest import World

REPO_ROOT = Path(__file__).resolve().parents[3]
KIT = REPO_ROOT / ".agents" / "scripts"
ADVICE = "advice only: the person decides"
WHY_PROMPT = "why do you go ahead anyway? one line: "
CHANGES = ".agents/ledger/changes"
SID1, SID2 = "OPR.1.1.1", "OPR.1.1.2"
ODD = pytest.mark.parametrize("odd", [False, True], ids=["plain", "odd-git-settings"])
HOWS = ("squash", "rebase", "merge")
PASSED = "checks: passed here, "
CONFIG = """\
schema: hacf.orchestration/v1
protected_paths:
  - docs/guard.txt
oracle:
  default:
    - [python3, -c, "print('the-project-check-ran')"]
"""
WRITER = "HACF Test <test@example.invalid>"
SEED = f"{CHANGES}/seed-aaaaaa/000001-mark.json"
SEED_TEXT = json.dumps(
    {
        "schema": "hacf.change/v1",
        "tool": "hyper_ledger",
        "op": "mark",
        "args": {"status": "dirty", "ids": ["beta_store"]},
        "at": "2026-10-21T12:00:00+00:00",
        "slice": None,
        "base": {},
        "after": {},
        "saw": [],
        "settles": [],
        "commit": None,
    },
    indent=2,
    sort_keys=True,
)


def key_shape() -> str:
    """A string with the shape of an AWS key id, made here from pieces (no real key)."""
    return "AK" + "IA" + "Q" * 16


# ---- the command ----------------------------------------------------------------------------


def check(
    world: World, *args: str, env: dict[str, str] | None = None, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """`hyper_pr.py check <args>` with no terminal; stdout and stderr are kept apart."""
    return subprocess.run(
        [sys.executable, str(world.top / ".agents/scripts/hyper_pr.py"), "check", *args],
        cwd=cwd or world.top,
        env={**_clean_env(), **(env or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def shown(done: subprocess.CompletedProcess[str]) -> str:
    """Everything the command printed."""
    return done.stdout + done.stderr


def verdict_of(text: str) -> str:
    """The verdict word on the `verdict:` line."""
    found = re.search(r"^verdict: (recommend|ask|stop)$", text, re.M)
    assert found, text
    return found.group(1)


def reasons(text: str, level: str | None = None) -> list[str]:
    """The reason lines (`  ask: ...`, `  stop: ...`) of a report."""
    pattern = r"^  (stop|ask): (.*)$"
    return [m.group(2) for m in re.finditer(pattern, text, re.M) if level in (None, m.group(1))]


def says(text: str, sentence: str, level: str | None = None) -> bool:
    """Whether a reason line holds the sentence."""
    return any(sentence in line for line in reasons(text, level))


def run_check(world: World, *args: str, **kw) -> str:
    """The text of a successful `check`: exit 0 for any verdict."""
    done = check(world, *args, **kw)
    assert done.returncode == 0, shown(done)
    assert ADVICE in done.stdout, shown(done)
    return done.stdout


def refresh(world: World, name: str) -> str:
    """`check --refresh` with `name` checked out; the checkout goes back to main."""
    world.git("checkout", "-q", name)
    try:
        done = check(world, "--refresh")
    finally:
        world.git("checkout", "-q", "main")
    assert done.returncode == 0, shown(done)
    return shown(done)


# ---- the project and the branches -----------------------------------------------------------


def checked(world: World, config: str | None = CONFIG) -> World:
    """A change-files project whose main tracks the base's config and a protected file."""
    project(world)
    if config is not None:
        world.host_commit(".agents/config/orchestration.yml", config, "the base's config")
    world.host_commit("docs/guard.txt", "guard\n", "a protected file")
    return world


def write_proof(
    world: World, sid: str, candidate: str, *, n: int = 1, verdict: str = "PASS", d: str = "01-a"
) -> str:
    """A proof file in the C1 form, as `hyper_spec.py proof` would write it; its path."""
    header = {
        "slice": sid,
        "candidate_sha": candidate,
        "artifact_type": "qa",
        "verdict": verdict,
        "money_evidence": "a fixture proof",
    }
    rel = f"missions/m1/slices/{d}/proof/{n:02d}-qa.md"
    path = world.top / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(hyper_openrig.render_c1_artifact(header, "The audit's note.\n"), "utf-8")
    return rel


def slice_commit(
    world: World,
    sid: str,
    rel: str,
    node: str,
    *,
    trailer: bool = True,
    flag: bool = True,
    review: bool = True,
    text: str | None = None,
) -> str:
    """On the checked-out branch: edit `rel`, flag and review `node`, commit as slice `sid`."""
    path = world.top / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text or f"# {rel} for {sid}\n", encoding="utf-8")
    if flag:
        done = ledger(world, "mark", "--dirty", "--ids", node)
        assert done.returncode == 0, done.stdout + done.stderr
    if review:
        patch = world.tmp / f"patch-{sid}-{node}.json"
        patch.write_text(json.dumps({node: {}}), encoding="utf-8")
        done = ledger(world, "apply-review", "--patch", str(patch), "--slice", sid)
        assert done.returncode == 0, done.stdout + done.stderr
    world.git("add", "--", rel, *([CHANGES] if (world.top / CHANGES).exists() else []))
    message = f"work {sid}" + (f"\n\nHACF-Slice: {sid}\n" if trailer else "\n")
    world.git("commit", "-q", "-m", message)
    return world.git("rev-parse", "HEAD").strip()


def good(world: World, name: str = "feature/good", *, record: bool = True) -> str:
    """The `recommend` branch: two slices, flagged, reviewed, proved, committed and checked."""
    world.git("checkout", "-q", "-b", name, "main")
    first = slice_commit(world, SID1, "src/alpha.py", "alpha_engine")
    second = slice_commit(world, SID2, "src/beta.py", "beta_store")
    write_proof(world, SID1, first)
    write_proof(world, SID2, second, d="02-b")
    world.git("add", "--", "missions")
    world.git("commit", "-q", "-m", "the audit's proofs")
    world.git("checkout", "-q", "main")
    if record:
        assert PASSED in refresh(world, name)
    return name


def then(world: World, name: str, edit, *, record: bool = True) -> str:
    """Check out `name`, let `edit` commit one more thing, record the checks again, go back."""
    world.git("checkout", "-q", name)
    try:
        edit()
    finally:
        world.git("checkout", "-q", "main")
    if record:
        refresh(world, name)
    return name


def commit_file(world: World, rel: str, text: str | bytes, message: str = "more") -> str:
    """Write one file on the checked-out branch and commit it (no trailer)."""
    path = world.top / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    world.git("add", "-f", "--", rel)
    world.git("commit", "-q", "-m", message)
    return world.git("rev-parse", "HEAD").strip()


# ---- T1: one test for each row of MR 3 ------------------------------------------------------


def test_t1_the_recommend_branch_is_a_recommend_with_its_checks(world: World) -> None:
    """T1: two slices, flagged, reviewed, proved, committed, checked: `recommend`."""
    checked(world)
    name = good(world)
    out = run_check(world, name)
    assert verdict_of(out) == "recommend", out
    assert reasons(out) == [], out
    assert f"  {PASSED}" in out, out
    before = unchanged(world)
    assert run_check(world, "--json", name).startswith("{")
    data = json.loads(run_check(world, "--json", name))
    assert data["verdict"] == "recommend" and data["reasons"] == [] and data["kind"] == "branch"
    assert data["checks"].startswith(PASSED) and data["branch"] == name
    assert unchanged(world) == before


def test_t1_check_without_a_name_judges_the_checked_out_branch(world: World) -> None:
    """MR 1: no name means the branch that is checked out."""
    checked(world)
    name = good(world)
    world.git("checkout", "-q", name)
    out = run_check(world)
    assert verdict_of(out) == "recommend", out


def test_t1_check_takes_the_pr_copy_of_a_branch_as_its_source(world: World) -> None:
    """MR 1: `hacf/pr/<slug>` is judged as the branch it was opened from."""
    checked(world)
    name = good(world)
    world.git("branch", "hacf/pr/good", name)
    (world.top / ".agents/state/pr").mkdir(parents=True, exist_ok=True)
    (world.top / ".agents/state/pr/good.json").write_text(
        json.dumps({"source": name, "pushed": "x"}), "utf-8"
    )
    out = run_check(world, "hacf/pr/good")
    assert verdict_of(out) == "recommend", out
    assert json.loads(run_check(world, "--json", "hacf/pr/good"))["branch"] == name


@pytest.mark.parametrize("how", ["edited", "renamed", "deleted"])
def test_t1_stop_a_change_file_the_base_has_was_changed(world: World, how: str) -> None:
    """MR 3 stop: a change file that the merge base has was edited, renamed or deleted."""
    checked(world)
    world.host_commit(SEED, SEED_TEXT + "\n", "a change file on the base")
    name = good(world, record=False)

    def edit() -> None:
        if how == "edited":
            commit_file(world, SEED, SEED_TEXT.replace("dirty", "needs_review") + "\n")
        elif how == "renamed":
            world.git("mv", SEED, f"{CHANGES}/seed-aaaaaa/000009-mark.json")
            world.git("commit", "-q", "-m", "moved")
        else:
            world.git("rm", "-q", SEED)
            world.git("commit", "-q", "-m", "gone")

    then(world, name, edit, record=False)
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, f"change file {SEED} that the base has was edited, renamed or deleted", "stop")


@pytest.mark.parametrize(
    "rel", ["lore_hypergraph.yml", "lore/note.md", ".agents/ledger/lore-applied.txt"]
)
def test_t1_stop_lore_changed_on_the_branch(world: World, rel: str) -> None:
    """MR 3 stop: `lore_hypergraph.yml`, `lore/**` or `lore-applied.txt` changed."""
    checked(world)
    name = good(world, record=False)

    def edit() -> None:
        path = world.top / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
        world.git("add", "-f", "--", rel)
        world.git("commit", "-q", "-m", "lore by hand")

    then(world, name, edit, record=False)
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, f"lore changed on this branch: {rel}", "stop"), out


def test_t1_stop_the_compiled_ledger_is_tracked(world: World) -> None:
    """MR 3 stop: `spec/compiled/architecture.yml` is tracked on the branch."""
    checked(world)
    name = good(world, record=False)
    ledger_path = world.top / "spec/compiled/architecture.yml"
    kept = ledger_path.read_bytes()

    def edit() -> None:
        world.git("add", "-f", "--", "spec/compiled/architecture.yml")
        world.git("commit", "-q", "-m", "track the ledger")

    then(world, name, edit, record=False)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_bytes(kept)  # leaving the branch took the tracked copy away
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "spec/compiled/architecture.yml is tracked on this branch", "stop"), out


def test_t1_stop_an_unsettled_conflict_cannot_be_overridden(world: World) -> None:
    """MR 3 stop and MR 7: the branch would open an unsettled conflict."""
    checked(world)
    edit_beta(world, "feature/first", "orchestration_layer")
    edit_beta(world, "feature/second", "alpha_engine")
    open_and_merge(world, "feature/first")
    out = run_check(world, "feature/second")
    assert verdict_of(out) == "stop", out
    assert says(out, "unsettled conflict", "stop") and "beta_store" in out, out
    # `open` shows the same, asks for no reason, and refuses as before
    code, text = pr(world, "open", "feature/second", answer="feature/second")
    assert code == 5 and "this branch brings a conflict that no review of it settles" in text, text
    assert WHY_PROMPT not in text, text


def test_t1_ask_a_slice_commit_without_a_pass_proof(world: World) -> None:
    """MR 3 ask: a slice commit has no PASS proof (none, or a newest one that is not PASS)."""
    checked(world)
    world.git("checkout", "-q", "-b", "feature/p", "main")
    sha = slice_commit(world, SID1, "src/alpha.py", "alpha_engine")
    world.git("checkout", "-q", "main")
    refresh(world, "feature/p")
    out = run_check(world, "feature/p")
    assert verdict_of(out) == "ask" and says(out, f"slice {SID1} ({sha[:10]}) has no proof"), out

    def fail() -> None:
        write_proof(world, SID1, sha, verdict="BLOCKING")
        world.git("add", "--", "missions")
        world.git("commit", "-q", "-m", "a failing proof")

    then(world, "feature/p", fail)
    out = run_check(world, "feature/p")
    assert says(out, f"slice {SID1}: its newest proof is BLOCKING, not PASS", "ask"), out

    def newer() -> None:
        write_proof(world, SID1, sha, n=2)
        world.git("add", "--", "missions")
        world.git("commit", "-q", "-m", "a passing proof, later")

    then(world, "feature/p", newer)
    assert verdict_of(run_check(world, "feature/p")) == "recommend"


def test_t1_ask_the_proofs_candidate_is_not_in_this_clone(world: World) -> None:
    """MR 3 ask: the newest proof's candidate is not in this clone."""
    checked(world)
    name = good(world, record=False)

    def edit() -> None:
        path = world.top / write_proof(world, SID1, "0" * 40, n=2)
        assert path.is_file()
        world.git("add", "--", "missions")
        world.git("commit", "-q", "-m", "a proof of a commit that is not here")

    then(world, name, edit)
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, f"slice {SID1}: its proof's candidate {'0' * 10} is not in here", "ask"), out


def test_t1_ask_a_proof_that_names_no_commit(world: World) -> None:
    """MR 3 ask: a candidate that is no commit id (`legacy-unrecorded`) cannot be compared."""
    checked(world)
    name = good(world, record=False)

    def edit() -> None:
        write_proof(world, SID1, "legacy-unrecorded", n=2)
        world.git("add", "--", "missions")
        world.git("commit", "-q", "-m", "an unrecorded candidate")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, f"slice {SID1}: its proof names no commit as its candidate", "ask"), out


def test_t1_ask_a_node_that_was_never_flagged(world: World) -> None:
    """MR 3 ask: a node whose files changed was never flagged on this branch."""
    checked(world)
    world.git("checkout", "-q", "-b", "feature/n", "main")
    sha = slice_commit(world, SID1, "src/alpha.py", "alpha_engine", flag=False, review=False)
    write_proof(world, SID1, sha)
    world.git("add", "--", "missions")
    world.git("commit", "-q", "-m", "proof")
    world.git("checkout", "-q", "main")
    refresh(world, "feature/n")
    out = run_check(world, "feature/n")
    assert verdict_of(out) == "ask", out
    assert says(out, "node alpha_engine: its files changed and nothing flagged it here", "ask")


def test_t1_a_node_the_branch_registered_counts_as_flagged(world: World) -> None:
    """MR 3: `ensure-node` of a new node on the branch is a flag; no `nothing flagged it` row."""
    checked(world)
    world.git("checkout", "-q", "-b", "feature/n", "main")
    done = ledger(
        world,
        "ensure-node",
        "--id",
        "gamma_node",
        "--dimension",
        "Atomic",
        "--files",
        "src/gamma.py",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    (world.top / "src").mkdir(exist_ok=True)
    (world.top / "src/gamma.py").write_text("# gamma\n", encoding="utf-8")
    world.git("add", "--", "src/gamma.py", CHANGES)
    world.git("commit", "-q", "-m", "gamma, registered here")
    world.git("checkout", "-q", "main")
    out = run_check(world, "feature/n")
    assert "node gamma_node: its files changed and nothing flagged it here" not in out, out


def test_t1_ask_a_node_that_is_not_clean_in_its_view(world: World) -> None:
    """MR 3 ask: the node was flagged but never reviewed, so it is not clean in the view."""
    checked(world)
    world.git("checkout", "-q", "-b", "feature/n", "main")
    sha = slice_commit(world, SID1, "src/alpha.py", "alpha_engine", review=False)
    write_proof(world, SID1, sha)
    world.git("add", "--", "missions")
    world.git("commit", "-q", "-m", "proof")
    world.git("checkout", "-q", "main")
    refresh(world, "feature/n")
    out = run_check(world, "feature/n")
    assert verdict_of(out) == "ask", out
    assert says(out, "node alpha_engine is dirty in the branch's view, not clean", "ask"), out


def test_t1_ask_a_changed_path_that_no_node_covers(world: World) -> None:
    """MR 3 ask: a changed path maps to no node."""
    checked(world)
    name = good(world, record=False)
    then(world, name, lambda: commit_file(world, "notes/odd.txt", "odd\n"))
    out = run_check(world, name)
    assert says(out, "changed, and no node covers: notes/odd.txt", "ask"), out


def test_t1_ask_a_protected_path_changed(world: World) -> None:
    """MR 3 ask: a path in the config's `protected_paths` changed (here one the base adds)."""
    checked(world)
    name = good(world, record=False)
    then(world, name, lambda: commit_file(world, "docs/guard.txt", "changed\n"))
    out = run_check(world, name)
    assert says(out, "protected path changed: docs/guard.txt", "ask"), out


def test_t1_ask_the_base_names_no_check(world: World) -> None:
    """MR 3 ask: the config names no check to run."""
    checked(world, config=None)
    name = good(world, record=False)
    out = run_check(world, name)
    assert says(out, "the base's config names no check to run (oracle.default)", "ask"), out
    world.git("checkout", "-q", name)
    done = check(world, "--refresh", cwd=world.top)
    assert done.returncode != 0, shown(done)
    assert "the base's config names no check to run (oracle.default); nothing was run" in (
        done.stderr + done.stdout
    ), shown(done)
    assert not (world.top / ".agents/state/pr/checks.json").exists()
    world.git("checkout", "-q", "main")


def test_t1_ask_the_base_has_moved(world: World) -> None:
    """MR 3 ask: the base has moved since the branch last merged it."""
    checked(world)
    name = good(world)
    host_moves(world)
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, "main may have moved: origin/main has commits that feature/good lacks"), out


def test_t1_the_report_names_a_file_with_an_odd_name_by_its_escape(world: World) -> None:
    """MR 3: a path that is printed goes through the escape; a raw name never reaches a line."""
    checked(world)
    name = good(world, record=False)
    odd = "notes/a bé.txt"
    then(world, name, lambda: commit_file(world, odd, "odd\n"), record=False)
    out = run_check(world, name)
    assert "notes/a\\u0020b\\u00e9.txt" in out and odd not in out, out


# ---- T2 (F11): its six cases, by name -------------------------------------------------------


def test_t2_f11_a_commit_outside_any_slice(world: World) -> None:
    """F11 case 1: a commit with no `HACF-Slice` trailer that edits code is an `ask`."""
    checked(world)
    name = good(world, record=False)
    then(world, name, lambda: commit_file(world, "src/beta.py", "# beta again\n", "just a fix"))
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, "has no HACF-Slice trailer: just a fix", "ask"), out


def test_t2_f11_a_commit_that_touches_only_missions_or_change_files_is_not_counted(
    world: World,
) -> None:
    """MR 3: bookkeeping commits and a clean merge of the base are not counted."""
    checked(world)
    name = good(world, record=False)
    host_moves(world)

    def edit() -> None:
        commit_file(world, "missions/m1/NOTES.md", "a note\n", "a note")
        world.git("merge", "-q", "--no-ff", "--no-edit", "origin/main")

    world.git("fetch", "-q", "origin")
    then(world, name, edit)
    out = run_check(world, name)
    assert verdict_of(out) == "recommend", out


def test_t2_f11_code_that_was_never_flagged(world: World) -> None:
    """F11 case 2: code changed under a slice, and no change file flagged its node."""
    checked(world)
    world.git("checkout", "-q", "-b", "feature/n", "main")
    sha = slice_commit(world, SID2, "src/beta.py", "beta_store", flag=False, review=False)
    write_proof(world, SID2, sha)
    world.git("add", "--", "missions")
    world.git("commit", "-q", "-m", "proof")
    world.git("checkout", "-q", "main")
    refresh(world, "feature/n")
    out = run_check(world, "feature/n")
    assert says(out, "node beta_store: its files changed and nothing flagged it here", "ask"), out


def test_t2_f11_code_changed_after_the_pass(world: World) -> None:
    """F11 case 3: a later commit of the slice changes code the PASS proof did not see."""
    checked(world)
    name = good(world, record=False)

    def edit() -> None:
        sha = slice_commit(world, SID1, "src/alpha.py", "alpha_engine", text="# changed later\n")
        assert sha

    then(world, name, edit)
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, f"slice {SID1}: commit ", "ask") and "src/alpha.py" in out, out
    assert "differs from its proof's candidate: src/alpha.py" in out, out


def test_t2_f11_an_unreadable_change_file(world: World) -> None:
    """F11 case 4: a lore change file of the branch that cannot be read is an `ask`."""
    checked(world)
    name = good(world, record=False)
    broken = f"{CHANGES}/hand-bbbbbb/000001-propose.json"
    text = json.dumps({"schema": "hacf.change/v1", "tool": "hyper_lore", "op": "propose"})
    then(world, name, lambda: commit_file(world, broken, text))
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, "change file hand-bbbbbb/000001-propose cannot be read (", "ask"), out


def test_t2_f11_a_ledger_change_file_that_is_not_json_is_unreadable_and_a_conflict(
    world: World,
) -> None:
    """MR 3: a ledger change file that is no JSON is both rows; the worst, `stop`, wins."""
    checked(world)
    name = good(world, record=False)
    broken = f"{CHANGES}/hand-bbbbbb/000001-mark.json"
    then(world, name, lambda: commit_file(world, broken, "{ not json"))
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "unsettled conflict hand-bbbbbb/000001-mark", "stop"), out
    assert says(out, "change file hand-bbbbbb/000001-mark cannot be read", "ask"), out


def test_t2_f11_an_offline_fetch(world: World) -> None:
    """F11 case 5: the fetch fails; the answer is an `ask` that says main may have moved."""
    checked(world)
    name = good(world)
    world.git("remote", "set-url", "origin", str(world.tmp / "nowhere.git"))
    done = check(world, name)
    out = done.stdout
    assert done.returncode == 0 and verdict_of(out) == "ask", shown(done)
    assert says(out, "main may have moved: the fetch of main from origin failed", "ask"), out


def test_t2_f11_a_project_check_that_was_never_run(world: World) -> None:
    """F11 case 6: no passing run of the project's checks is recorded for this content."""
    checked(world)
    name = good(world, record=False)
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, "no passing run of the project's checks is recorded", "ask"), out
    assert PASSED not in out


def test_t2_the_record_belongs_to_one_tree_and_one_list_of_commands(world: World) -> None:
    """MR 4: the record is keyed on the tree, and on the commands the base's config names."""
    checked(world)
    name = good(world)
    assert PASSED in run_check(world, name)
    record = world.top / ".agents/state/pr/checks.json"
    data = json.loads(record.read_text(encoding="utf-8"))
    data["commands"] = [["python3", "-c", "pass"]]
    record.write_text(json.dumps(data), encoding="utf-8")
    assert says(run_check(world, name), "no passing run of the project's checks", "ask")
    data["commands"] = json.loads(CONFIG_COMMANDS)
    data["tree"] = "0" * 40
    record.write_text(json.dumps(data), encoding="utf-8")
    assert says(run_check(world, name), "no passing run of the project's checks", "ask")
    record.write_text("not json", encoding="utf-8")
    assert says(run_check(world, name), "no passing run of the project's checks", "ask")


CONFIG_COMMANDS = json.dumps([["python3", "-c", "print('the-project-check-ran')"]])


# ---- T3: a slice committed the way the audit does it ----------------------------------------


def snapshot(world: World, sid: str) -> str:
    """The audit's snapshot: a commit of the whole work tree made with a private index."""
    env = {**os.environ, "GIT_INDEX_FILE": str(world.tmp / "snapshot-index")}

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=world.top, env=env, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    git("read-tree", "HEAD")
    git("add", "-A")
    tree = git("write-tree")
    return git("commit-tree", tree, "-p", "HEAD", "-m", f"hacf candidate {sid}")


def audit_commit(world: World, name: str, *, late_line: bool, late_spec: bool = False) -> None:
    """Edit, snapshot, write the proof, then the review's change files, then one commit."""
    world.git("checkout", "-q", "-b", name, "main")
    (world.top / "src/alpha.py").write_text("# alpha, built\n", encoding="utf-8")
    candidate = snapshot(world, SID1)
    rel = write_proof(world, SID1, candidate)
    assert ledger(world, "mark", "--dirty", "--ids", "alpha_engine").returncode == 0
    patch = world.tmp / "audit-patch.json"
    patch.write_text(json.dumps({"alpha_engine": {}}), encoding="utf-8")
    assert ledger(world, "apply-review", "--patch", str(patch), "--slice", SID1).returncode == 0
    if late_line:
        (world.top / "src/alpha.py").write_text("# alpha, built\n# one more line\n", "utf-8")
    if late_spec:  # a file under spec/ the snapshot never saw: MR 3 excuses it
        (world.top / "spec/notes").mkdir(parents=True, exist_ok=True)
        (world.top / "spec/notes/late.txt").write_text("written after the snapshot\n", "utf-8")
        world.git("add", "--force", "--", "spec/notes/late.txt")
    world.git("add", "--", "src/alpha.py", rel, CHANGES)
    world.git("commit", "-q", "-m", f"audited {SID1}\n\nHACF-Slice: {SID1}\n")
    world.git("checkout", "-q", "main")
    refresh(world, name)


def test_t3_a_slice_committed_the_way_the_audit_does_it_does_not_ask(world: World) -> None:
    """T3: snapshot proof, then the review's change files, then one commit: `recommend`."""
    checked(world)
    audit_commit(world, "feature/audited", late_line=False)
    out = run_check(world, "feature/audited")
    assert not says(out, "differs from its proof's candidate"), out
    assert "spec/notes/late.txt" not in "".join(r for r in reasons(out) if "differs from" in r), out


def test_t3_one_changed_code_line_in_that_commit_asks(world: World) -> None:
    """T3: the same commit with one code line the snapshot never saw is an `ask`."""
    checked(world)
    audit_commit(world, "feature/audited", late_line=True)
    out = run_check(world, "feature/audited")
    assert verdict_of(out) == "ask", out
    assert says(out, f"slice {SID1}: commit ", "ask"), out
    assert "differs from its proof's candidate: src/alpha.py" in out, out


def test_t3_a_file_under_spec_the_snapshot_never_saw_does_not_ask(world: World) -> None:
    """MR 3: a commit may differ from its proof's candidate under `spec/` and still not ask."""
    checked(world)
    audit_commit(world, "feature/audited", late_line=False, late_spec=True)
    names = world.git("show", "--name-only", "--format=", "feature/audited").split()
    assert "spec/notes/late.txt" in names, names
    out = run_check(world, "feature/audited")
    assert not says(out, "differs from its proof's candidate"), out  # the other ask is a node's


# ---- T4: the merge base's rules judge the branch --------------------------------------------


def test_t4_a_branch_that_drops_a_protected_path_from_the_config_is_judged_by_the_base(
    world: World,
) -> None:
    """T4: `.agents/config/orchestration.yml` edited on the branch cannot unprotect a path."""
    checked(world)
    name = good(world, record=False)

    def edit() -> None:
        commit_file(
            world, ".agents/config/orchestration.yml", CONFIG.replace("docs/guard.txt", "x")
        )
        commit_file(world, "docs/guard.txt", "changed\n")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "protected path changed: docs/guard.txt", "ask"), out
    assert says(out, "protected path changed: .agents/config/orchestration.yml", "ask"), out


def test_t4_a_local_config_the_branch_deletes_still_protects_for_the_base(world: World) -> None:
    """T4: `.agents/local/hacf.yml` tracked on the base adds a path; the branch cannot remove it."""
    checked(world, config=CONFIG.replace("  - docs/guard.txt\n", ""))
    local = "orchestration:\n  protected_paths:\n    - docs/guard.txt\n"
    world.host_commit(".agents/local/hacf.yml", local, "a local config on the base")
    name = good(world, record=False)

    def edit() -> None:
        world.git("rm", "-q", ".agents/local/hacf.yml")
        world.git("commit", "-q", "-m", "drop the local config")
        commit_file(world, "docs/guard.txt", "changed\n")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "protected path changed: docs/guard.txt", "ask"), out


def test_t4_the_branch_cannot_change_the_command_that_check_runs(world: World) -> None:
    """T4 and MR 4: `--refresh` runs the base's `oracle.default`, never the branch's."""
    checked(world)
    name = good(world, record=False)
    marker = world.tmp / "branch-command-ran"
    hostile = CONFIG.replace(
        "print('the-project-check-ran')", f"open({str(marker)!r}, 'w').write('x')"
    )
    then(world, name, lambda: commit_file(world, ".agents/config/orchestration.yml", hostile))
    assert not marker.exists()
    done = shown(check(world, "--json", name))
    assert "the-project-check-ran" not in done and "orchestration.yml" in done


def test_t4_a_command_outside_allowed_executables_is_refused_and_nothing_runs(
    world: World,
) -> None:
    """MR 4: a command whose program is not in `oracle.allowed_executables` is not run."""
    marker = world.tmp / "sh-ran"
    config = CONFIG.replace(
        "[python3, -c, \"print('the-project-check-ran')\"]", f'[sh, -c, "touch {marker}"]'
    )
    checked(world, config=config)
    name = good(world, record=False)
    world.git("checkout", "-q", name)
    done = check(world, "--refresh")
    assert done.returncode == 5, shown(done)
    assert "which is not in oracle.allowed_executables" in done.stderr, shown(done)
    assert not marker.exists()


# ---- T5: --refresh --------------------------------------------------------------------------


@ODD
def test_t5_refresh_merges_main_in_and_goes_green(world: World, odd: bool) -> None:
    """T5: main moved; `--refresh` merges it as a commit, runs the check, and the record counts."""
    checked(world)
    name = good(world)
    host_moves(world)
    assert says(run_check(world, name), "main may have moved")
    if odd:
        world.odd_git_settings()
    world.git("checkout", "-q", name)
    before = world.git("rev-parse", "HEAD").strip()
    done = check(world, "--refresh")
    out = shown(done)
    assert done.returncode == 0, out
    assert "merged origin/main into feature/good" in out and "the-project-check-ran" in out, out
    assert f"{PASSED}" in out and verdict_of(done.stdout) == "recommend", out
    parents = world.git("show", "-s", "--format=%P", "HEAD").split()
    assert len(parents) == 2 and parents[0] == before
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == ""
    world.git("checkout", "-q", "main")


def test_t5_refresh_json_keeps_stdout_for_the_json(world: World) -> None:
    """MR 1: with `--json`, what `--refresh` says goes to standard error."""
    checked(world)
    name = good(world)
    host_moves(world)
    world.git("checkout", "-q", name)
    done = check(world, "--refresh", "--json")
    assert done.returncode == 0, shown(done)
    assert json.loads(done.stdout)["verdict"] == "recommend", shown(done)
    assert "merged origin/main into feature/good" in done.stderr


def test_t5_a_failing_check_is_shown_and_recorded_as_nothing(world: World) -> None:
    """T5: the check fails; its output shows, no pass is recorded, and an old record goes."""
    failing = CONFIG.replace(
        "print('the-project-check-ran')", "print('the-failing-output'); raise SystemExit(3)"
    )
    checked(world, config=failing)
    name = good(world, record=False)
    record = world.top / ".agents/state/pr/checks.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{}", encoding="utf-8")
    world.git("checkout", "-q", name)
    done = check(world, "--refresh")
    out = shown(done)
    assert done.returncode == 0 and "the-failing-output" in out, out
    assert "checks: failed, python3 -c" in out and "exited 3" in out, out
    assert not record.exists()
    assert says(done.stdout, "no passing run of the project's checks", "ask"), out


def test_t5_a_merge_conflict_leaves_the_tree_as_it_was(world: World) -> None:
    """T5: a conflict is undone, the files are named, exit 5, and nothing changed."""
    checked(world)
    name = good(world)
    world.host_commit("src/alpha.py", "# alpha, edited on the base\n", "the base edits alpha")
    world.git("checkout", "-q", name)
    head = world.git("rev-parse", "HEAD").strip()
    before = (world.git("status", "--porcelain", "-z", "--untracked-files=all"), heads(world))
    done = check(world, "--refresh")
    out = shown(done)
    assert done.returncode == 5, out
    assert "conflicts in src/alpha.py; the merge was undone" in done.stderr, out
    assert "the team resolves it and audits again what it touches" in done.stderr, out
    assert world.git("rev-parse", "HEAD").strip() == head
    assert (
        world.git("status", "--porcelain", "-z", "--untracked-files=all"),
        heads(world),
    ) == before
    assert not (world.top / ".git/MERGE_HEAD").exists()
    assert (world.top / "src/alpha.py").read_text(
        encoding="utf-8"
    ) == f"# src/alpha.py for {SID1}\n"
    world.git("checkout", "-q", "main")


@ODD
def test_t5_refresh_needs_the_branch_checked_out_and_a_clean_tree(world: World, odd: bool) -> None:
    """MR 4: the source branch must be checked out, with a clean tree; nothing runs otherwise."""
    checked(world)
    name = good(world, record=False)
    if odd:
        world.odd_git_settings()
    done = check(world, "--refresh", name)
    assert (
        done.returncode == 5 and "needs feature/good checked out here (it is main)" in done.stderr
    )
    world.git("checkout", "-q", name)
    (world.top / "stray.txt").write_text("x\n", encoding="utf-8")
    done = check(world, "--refresh")
    assert done.returncode == 5, shown(done)
    assert "--refresh needs a clean tree, and git status shows: stray.txt" in done.stderr
    assert not (world.top / ".agents/state/pr/checks.json").exists()


# ---- T6 (G14): an overridden stop keeps its reason in the repository ------------------------


def open_dialog(
    world: World, branch: str, why: str | None, *, answer: str | None = None, deadline_s: float = 90
) -> tuple[int, str]:
    """`open <branch>` through a pty: `why` typed at the reason prompt, then the branch name."""
    command = [sys.executable, str(world.top / ".agents/scripts/hyper_pr.py"), "open", branch]
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        command,
        cwd=world.top,
        env=_clean_env(),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
        preexec_fn=_take_terminal,
    )
    os.close(slave)
    steps = [(WHY_PROMPT, why)] if why is not None else []
    steps.append((PROMPT, answer if answer is not None else branch))
    output, fed, limit = b"", 0, time.monotonic() + deadline_s
    try:
        while time.monotonic() < limit and steps:
            ready, _, _ = select.select([master], [], [], 0.2)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
            needle, text = steps[0]
            if output.find(needle.encode(), fed) >= 0:
                fed = len(output)
                os.write(master, (text + "\n").encode())
                steps.pop(0)
        while proc.poll() is None and time.monotonic() < limit:
            ready, _, _ = select.select([master], [], [], 0.2)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk
        code = proc.wait(timeout=max(1.0, limit - time.monotonic()))
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        os.close(master)
    return code, output.decode(errors="replace").replace("\r\n", "\n")


def with_key(world: World, name: str, rel: str = "src/leak.txt") -> None:
    """A commit on `name` that adds a line with the shape of a key (a `stop`)."""
    world.git("checkout", "-q", name)
    try:
        world.commit(rel, f"# note\nkey = {key_shape()}\n", f"add {rel}")
    finally:
        world.git("checkout", "-q", "main")


def override_files(world: World, ref: str) -> list[str]:
    """The override files in a tree."""
    out = world.git("ls-tree", "-r", "--name-only", ref, "--", CHANGES)
    return [line for line in out.split("\n") if line.endswith("-override.json")]


def test_t6_open_asks_why_and_keeps_the_reason_in_one_committed_file(world: World) -> None:
    """T6: a `stop` is shown, `open` asks, writes the override file and commits that one file."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    code, out = open_dialog(world, name, "the key is a documented dummy")
    assert code == 0, out
    assert out.index("verdict: stop") < out.index(WHY_PROMPT) < out.index(PROMPT), out
    assert says(out, "credential shape: src/leak.txt:2: an AWS access key id", "stop"), out
    assert key_shape() not in out
    (path,) = override_files(world, "HEAD")
    assert re.fullmatch(rf"{CHANGES}/feature-good-[0-9a-f]{{6}}/[0-9]{{6}}-override\.json", path)
    document = json.loads(world.git("show", f"HEAD:{path}"))
    assert document["schema"] == "hacf.change/v1" and document["tool"] == "hyper_pr"
    assert document["op"] == "override" and document["slice"] is None
    args = document["args"]
    assert args["why"] == "the key is a documented dummy"
    assert args["reasons"] == ["credential shape: src/leak.txt:2: an AWS access key id"]
    assert args["by"] == "HACF Test <test@example.invalid>"
    assert args["head"] == world.git("rev-parse", "HEAD~1").strip()
    assert (
        world.git("log", "-1", "--format=%s").strip() == "override: the key is a documented dummy"
    )
    assert world.git("show", "--name-only", "--format=", "HEAD").split() == [path]
    assert key_shape() not in world.git("show", f"HEAD:{path}")
    assert "hacf/pr/good" in world.remote_refs().__repr__()
    world.git("checkout", "-q", "main")


def test_t6_an_overridden_stop_is_shown_as_overridden_and_is_not_asked_again(
    world: World,
) -> None:
    """T6: `check` and `open` again say `overridden: <why>` and ask nothing; checks still count."""
    checked(world)
    name = good(world)
    with_key(world, name)
    refresh(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "documented dummy")[0] == 0
    world.git("checkout", "-q", "main")
    out = run_check(world, name)
    assert f"overridden by {WRITER}: documented dummy (credential shape: src/leak.txt:2: " in out, (
        out
    )
    assert reasons(out, "stop") == [], out
    assert f"  {PASSED}" in out, out  # the override file did not undo the recorded run
    world.git("checkout", "-q", name)
    code, again = open_dialog(world, name, None)
    assert code == 0, again
    assert WHY_PROMPT not in again and f"overridden by {WRITER}: documented dummy" in again, again
    assert len(override_files(world, "HEAD")) == 1
    world.git("checkout", "-q", "main")


def test_t6_a_second_different_stop_asks_again(world: World) -> None:
    """T6: a new `stop` line is asked about; the first one stays overridden."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "first reason")[0] == 0
    world.git("checkout", "-q", "main")
    with_key(world, name, "src/leak2.txt")
    world.git("checkout", "-q", name)
    code, out = open_dialog(world, name, "second reason")
    assert code == 0, out
    assert f"overridden by {WRITER}: first reason (credential shape: src/leak.txt:2: " in out, out
    assert says(out, "credential shape: src/leak2.txt:2: ", "stop"), out
    assert WHY_PROMPT in out, out
    files = override_files(world, "HEAD")
    assert len(files) == 2 and files[0].rpartition("/")[0] == files[1].rpartition("/")[0], files
    folder = files[0].rpartition("/")[0]
    others = [
        int(p.rpartition("/")[2][:6])
        for p in world.git("ls-tree", "-r", "--name-only", "HEAD", "--", folder).split()
        if not p.endswith("-override.json")
    ]
    first, second = (int(f.rpartition("/")[2][:6]) for f in files)
    assert first > max(others) and second == first + 1, (others, files)
    world.git("checkout", "-q", "main")


def test_t6_the_override_of_a_stop_needs_a_reason_the_branch_and_nothing_staged(
    world: World,
) -> None:
    """MR 7: an empty reason, a branch that is not checked out, a staged file: nothing changes."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    before = (heads(world), world.remote_refs())
    code, out = open_dialog(world, name, "")
    assert code == 5 and "an override needs a reason of one line; nothing was changed" in out, out
    assert (heads(world), world.remote_refs()) == before
    code, out = open_dialog(world, name, "two\twords")
    assert code == 5 and "an override needs a reason of one line; nothing was changed" in out, out
    assert (heads(world), world.remote_refs()) == before
    (world.top / "staged.txt").write_text("x\n", encoding="utf-8")
    world.git("add", "--", "staged.txt")
    code, out = open_dialog(world, name, "a reason")
    assert code == 5 and "something is staged; commit or unstage it" in out, out
    assert (heads(world), world.remote_refs()) == before
    world.git("reset", "-q")
    (world.top / "staged.txt").unlink()
    world.git("checkout", "-q", "main")
    code, out = pr(world, "open", name, answer=name)
    assert code == 5 and f"{name} has a stop to override, and it must be checked out" in out, out
    assert (heads(world), world.remote_refs()) == before


def test_t6_a_wrong_branch_name_after_the_reason_changes_nothing(world: World) -> None:
    """MR 7: the override is committed only after the person has typed the branch name."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    before = (heads(world), world.remote_refs())
    code, out = open_dialog(world, name, "a reason", answer="feature/other")
    assert code == 5 and "the answer does not match the branch name" in out, out
    assert (heads(world), world.remote_refs()) == before


def test_t6_a_commit_that_fails_leaves_no_override_file_and_nothing_staged(
    world: World,
) -> None:
    """MR 7: a hook that refuses the commit: the file is removed, nothing is staged."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    hook = world.top / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho 'the hook says no' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    tip = world.git("rev-parse", "HEAD").strip()
    code, out = open_dialog(world, name, "a reason")
    assert code == 5 and "the override could not be committed" in out, out
    assert world.git("rev-parse", "HEAD").strip() == tip
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == ""
    assert override_files(world, "HEAD") == []
    assert not list((world.top / CHANGES).rglob("*-override.json"))
    assert name not in " ".join(world.remote_refs())


def test_t6_a_changes_folder_that_git_ignores_refuses_the_override(world: World) -> None:
    """MR 7: an override file git would ignore could not travel; nothing is written."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    exclude = world.top / ".git/info/exclude"
    exclude.write_text(exclude.read_text(encoding="utf-8") + f"{CHANGES}/\n", encoding="utf-8")
    tip = world.git("rev-parse", "HEAD").strip()
    code, out = open_dialog(world, name, "a reason")
    assert code == 5 and "git ignores .agents/ledger/changes/" in out, out
    assert world.git("rev-parse", "HEAD").strip() == tip
    assert not list((world.top / CHANGES).rglob("*-override.json"))


@pytest.mark.parametrize("how", HOWS)
def test_t6_the_override_survives_a_squash_a_rebase_and_a_merge_and_land_prints_it(
    world: World, how: str
) -> None:
    """T6: the file is on main after the host's merge, and `land` prints `override by ...`."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, f"documented dummy ({how})")[0] == 0
    world.git("checkout", "-q", "main")
    world.host("hacf/pr/good", how)
    world.git("fetch", "-q", "origin")
    assert len(override_files(world, "origin/main")) == 1
    code, out = land(world)
    assert code in (0, 1), out
    assert "override by HACF Test <test@example.invalid>: documented dummy" in out, out
    code, again = land(world)
    assert "override by" not in again, again


def test_t6_a_branch_with_no_ledger_write_keeps_one_producer_for_its_overrides(
    world: World,
) -> None:
    """T6: the first override names the branch's producer; the second one lands in its folder."""
    checked(world)
    name = "feature/plain"
    world.git("checkout", "-q", "-b", name, "main")
    world.git("checkout", "-q", "main")
    with_key(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "first reason")[0] == 0
    world.git("checkout", "-q", "main")
    with_key(world, name, "src/leak2.txt")
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "second reason")[0] == 0
    files = override_files(world, "HEAD")
    assert len(files) == 2, files
    assert files[0].rpartition("/")[0] == files[1].rpartition("/")[0], files
    world.git("checkout", "-q", "main")


def test_t6_an_override_file_that_main_already_has_excuses_nothing_on_the_branch(
    world: World,
) -> None:
    """MR 7: only the override files the branch added count; the base's own are history."""
    checked(world)
    line = "credential shape: src/leak.txt:2: an AWS access key id"
    document = {
        "schema": "hacf.change/v1",
        "tool": "hyper_pr",
        "op": "override",
        "args": {"reasons": [line], "why": "an old one", "by": "someone", "head": "0" * 40},
        "at": "2026-01-01T00:00:00Z",
        "slice": None,
        "base": {},
        "after": {},
    }
    world.host_commit(
        f"{CHANGES}/old-dddddd/000001-override.json", json.dumps(document) + "\n", "an old override"
    )
    name = good(world, record=False)
    with_key(world, name)
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, line, "stop"), out
    assert "overridden: an old one" not in out, out


def test_t6_a_change_file_with_a_stray_byte_in_its_name_is_overridden(world: World) -> None:
    """T6: a changed change file whose name holds the byte 0xff: escaped in the reason, readable."""
    checked(world)
    name = "000002-\udcff-mark.json"
    rel = f"{CHANGES}/seed-aaaaaa/{name}"
    try:
        world.host_commit(rel, SEED_TEXT + "\n", "a change file with an odd name")
    except (OSError, UnicodeError, AssertionError):
        pytest.skip("this file system does not take a name with the byte 0xff")
    name = good(world, record=False)

    def edit() -> None:
        world.git("rm", "-q", "--", rel)
        world.git("commit", "-q", "-m", "delete it")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "that the base has was edited, renamed or deleted", "stop"), out
    assert "\\udcff" in out and "\udcff" not in out, out
    world.git("checkout", "-q", name)
    code, done = open_dialog(world, name, "an odd name, on purpose")
    assert code == 0, done
    (path,) = override_files(world, "HEAD")
    reasons_kept = json.loads(world.git("show", f"HEAD:{path}"))["args"]["reasons"]
    assert any("\\udcff" in r for r in reasons_kept), reasons_kept
    world.git("checkout", "-q", "main")
    assert f"overridden by {WRITER}: an odd name, on purpose" in run_check(world, name)


def test_t6_an_override_file_that_cannot_be_read_is_an_ask_and_excuses_nothing(
    world: World,
) -> None:
    """MR 7: a hand-made override file with no reasons excuses nothing and is named."""
    checked(world)
    name = good(world, record=False)
    with_key(world, name)
    bad = f"{CHANGES}/hand-cccccc/000001-override.json"
    then(world, name, lambda: commit_file(world, bad, '{"tool": "hyper_pr", "args": 1}'))
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, f"override file {bad} cannot be read", "ask"), out


# ---- T7: a lore branch ----------------------------------------------------------------------


def lore_branch_of(world: World) -> str:
    """A lore branch with one proposal, made by the real commands."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    return the_branch(world)


def test_t7_a_clean_lore_branch_is_a_recommend(world: World) -> None:
    """T7: a lore branch with nothing but landed lore is a `recommend`."""
    name = lore_branch_of(world)
    before = (heads(world), world.git("status", "--porcelain", "-z", "--untracked-files=all"))
    out = run_check(world, name)
    assert verdict_of(out) == "recommend" and reasons(out) == [], out
    assert json.loads(run_check(world, "--json", name))["kind"] == "lore"
    assert (
        heads(world),
        world.git("status", "--porcelain", "-z", "--untracked-files=all"),
    ) == before
    assert not (world.top / ".agents/state/pr/lore-tree").exists()


def test_t7_a_lore_branch_with_a_decision_lists_it_and_asks(world: World) -> None:
    """T7 and MR 5: a branch that holds a decision is an `ask`, with the decision listed (G9)."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    record = ids_at(world, name)["Rule X"]
    approve_at_terminal(world, record)
    assert lore(world, same=False)[0] == 0
    world.git("checkout", "-q", "main")
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert re.search(rf"decision: {record} 'Rule X': approve by .+ \(tty-confirm\)", out), out


def test_t7_a_status_edited_by_hand_is_a_stop(world: World) -> None:
    """T7: a status changed by hand, with no history entry, is a `stop`."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    record = ids_at(world, name)["Rule X"]
    path = world.top / "lore_hypergraph.yml"
    text = path.read_text(encoding="utf-8")
    block = text.index(f"- id: {record}")
    path.write_text(text[:block] + text[block:].replace("status: PROPOSED", "status: CANON", 1))
    world.git("add", "--", "lore_hypergraph.yml")
    world.git("commit", "-q", "-m", "a status by hand")
    world.git("checkout", "-q", "main")
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, f"{record}: its status, approval or stale mark differs from the base", "stop")


def test_t7_code_reverted_on_main_is_a_stop(world: World) -> None:
    """T7: the host reverts the code pull request; the lore branch holds an orphaned entry."""
    lore_project(world)
    merged = lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    host = world.host_top
    world._git(host, "fetch", "-q", "origin")
    world._git(host, "checkout", "-q", "-B", "main", "origin/main")
    world._git(host, "revert", "--no-edit", "-m", "1", merged)
    world._host_push_main()
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "its code was reverted", "stop"), out


def test_t7_a_feature_file_in_a_lore_branch_is_a_stop(world: World) -> None:
    """T7: a code file committed on the lore branch is named."""
    lore_project(world)
    sha = lands(world, "feature/x", title="Rule X")
    name = named_after(sha)
    assert decide(world, name)[0] == 0
    world.commit("src/alpha.py", "# edited\n", "a code edit on the lore branch")
    world.git("checkout", "-q", "main")
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "the branch changes paths that are not lore: src/alpha.py", "stop"), out


def test_t7_a_lore_branch_whose_base_moved_is_an_ask(world: World) -> None:
    """MR 5: the base has moved: `ask`."""
    name = lore_branch_of(world)
    host_moves(world)
    out = run_check(world, name)
    assert verdict_of(out) == "ask" and says(out, "main may have moved", "ask"), out


def test_t7_refresh_is_not_for_a_lore_branch(world: World) -> None:
    """MR 4: a lore branch is brought up to date by `lore`."""
    name = lore_branch_of(world)
    world.git("checkout", "-q", name)
    done = check(world, "--refresh")
    assert done.returncode == 5, shown(done)
    assert "a lore branch is brought up to date by hyper_pr.py lore" in done.stderr


# ---- T8: a planted key shape ----------------------------------------------------------------


@ODD
def test_t8_a_planted_key_names_the_file_and_the_line_and_the_value_is_nowhere(
    world: World, odd: bool
) -> None:
    """T8: `stop`, with the file and line; the value is in no output and no file."""
    checked(world)
    name = good(world)
    with_key(world, name)
    if odd:
        world.odd_git_settings()
    for flags in ([], ["--json"]):
        done = check(world, *flags, name)
        assert done.returncode == 0, shown(done)
        assert verdict_of(shown(done)) == "stop" if not flags else True
        assert "src/leak.txt:2: an AWS access key id" in done.stdout, shown(done)
        assert key_shape() not in shown(done)
    for folder in (world.top / ".agents/state", world.tmp / "gitconfig"):
        files = [folder] if folder.is_file() else [p for p in folder.rglob("*") if p.is_file()]
        for path in files:
            assert key_shape().encode() not in path.read_bytes(), path


@pytest.mark.parametrize("attribute", ["diff=hide", "-diff", "binary"])
def test_t9_a_key_in_a_file_with_a_textconv_driver_or_a_binary_attribute_is_still_a_stop(
    world: World, attribute: str
) -> None:
    """T9: a text converter, or a `-diff` attribute, cannot hide an added line."""
    checked(world)
    name = good(world, record=False)
    (world.top / ".git/info").mkdir(exist_ok=True)
    (world.top / ".git/info/attributes").write_text(f"*.leak {attribute}\n", encoding="utf-8")
    world.git("config", "--local", "diff.hide.textconv", "true")
    world.git("config", "--local", "diff.external", "true")
    world.git("config", "--local", "core.quotePath", "true")
    with_key(world, name, "src/hidden.leak")
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "credential shape: src/hidden.leak:2: an AWS access key id", "stop"), out


# ---- T9: the same verdicts under odd git settings -------------------------------------------


@ODD
def test_t9_the_recommend_branch_and_its_rows_under_odd_git_settings(
    world: World, odd: bool
) -> None:
    """T9: recommend, a protected path and a commit with no trailer read the same."""
    checked(world)
    name = good(world)
    if odd:
        world.odd_git_settings()
    out = run_check(world, name)
    assert verdict_of(out) == "recommend" and f"  {PASSED}" in out, out
    then(world, name, lambda: commit_file(world, "docs/guard.txt", "g2\n", "no trailer here"))
    out = run_check(world, name)
    assert says(out, "protected path changed: docs/guard.txt", "ask"), out
    assert says(out, "has no HACF-Slice trailer: no trailer here", "ask"), out


@ODD
def test_t9_a_protected_file_moved_into_missions_is_an_ask(world: World, odd: bool) -> None:
    """T9: a protected file moved into `missions/` counts at its old path too."""
    checked(world)
    name = good(world, record=False)
    if odd:
        world.odd_git_settings()

    def edit() -> None:
        world.git("mv", "docs/guard.txt", "missions/m1/guard.txt")
        world.git("commit", "-q", "-m", "move it into missions")

    then(world, name, edit)
    out = run_check(world, name)
    assert verdict_of(out) == "ask", out
    assert says(out, "protected path changed: docs/guard.txt", "ask"), out


# ---- T10 (P392): a fetch setting that maps onto a local ref ---------------------------------


@pytest.mark.parametrize("args", [[], ["--refresh"]], ids=["check", "refresh"])
def test_t10_a_fetch_mapping_onto_a_local_ref_is_refused_and_every_ref_stays(
    world: World, args: list[str]
) -> None:
    """T10: exit 5, the setting named, nothing fetched, every local ref as before."""
    checked(world)
    name = good(world, record=False)
    world.git("config", "--local", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    world.git("checkout", "-q", name)
    before = (heads(world), world.remote_refs(), world.git("for-each-ref"))
    done = check(world, *args)
    assert done.returncode == 5, shown(done)
    assert "the setting remote.origin.fetch = +refs/heads/*:refs/heads/* maps onto a local ref" in (
        done.stderr
    ), shown(done)
    assert (heads(world), world.remote_refs(), world.git("for-each-ref")) == before


def test_t10_every_fetch_of_check_names_its_refspec_into_remotes(world: World) -> None:
    """P392: the fetch has an explicit refspec into `refs/remotes/` and an empty refmap."""
    checked(world)
    name = good(world)
    shim = world.shim()
    run_check(world, name)
    fetches = shim.calls("fetch")
    assert fetches, shim.calls()
    for call in fetches:
        assert "--refmap=" in call.split(), call
        assert "+refs/heads/main:refs/remotes/origin/main" in call.split(), call


@ODD
def test_t9_a_code_file_moved_into_missions_in_a_commit_with_no_trailer_is_counted(
    world: World, odd: bool
) -> None:
    """MR 3: a commit that moves code into `missions/` is code at its old path too."""
    checked(world)
    name = good(world, record=False)
    if odd:
        world.odd_git_settings()

    def edit() -> None:
        world.git("mv", "src/alpha.py", "missions/m1/alpha.py")
        world.git("commit", "-q", "-m", "tuck the code away")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "has no HACF-Slice trailer: tuck the code away", "ask"), out


@ODD
def test_a_merge_of_the_base_with_an_edit_of_its_own_is_counted(world: World, odd: bool) -> None:
    """MR 3: only a merge with no edit of its own is left out; a resolved conflict is code."""
    checked(world)
    name = good(world, record=False)
    world.host_commit("src/alpha.py", "# alpha on the base\n", "the base edits alpha")
    if odd:
        world.odd_git_settings()

    def edit() -> None:
        done = subprocess.run(
            ["git", "merge", "--no-ff", "--no-edit", "origin/main"],
            cwd=world.top,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 1, done.stdout + done.stderr
        (world.top / "src/alpha.py").write_text("# resolved by hand\n", encoding="utf-8")
        world.git("add", "--", "src/alpha.py")
        world.git("commit", "-q", "--no-edit")

    then(world, name, edit)
    out = run_check(world, name)
    assert says(out, "has no HACF-Slice trailer: Merge ", "ask"), out


def test_a_proof_file_the_branch_adds_that_cannot_be_read_is_an_ask(world: World) -> None:
    """MR 3: a proof that is no C1 file is named, if the branch changed it."""
    checked(world)
    name = good(world, record=False)
    rel = "missions/m1/slices/03-c/proof/01-qa.md"
    then(world, name, lambda: commit_file(world, rel, "no header here\n"))
    out = run_check(world, name)
    assert says(out, f"a proof file cannot be read as one: {rel}", "ask"), out


def test_a_broken_proof_the_base_already_has_is_not_the_branchs_ask(world: World) -> None:
    """MR 3: a broken old proof on the base does not make every branch an ask."""
    checked(world)
    rel = "missions/m1/slices/03-c/proof/01-qa.md"
    world.host_commit(rel, "no header here\n", "an old broken proof")
    name = good(world)
    out = run_check(world, name)
    assert verdict_of(out) == "recommend", out


def test_a_base_that_is_not_known_here_is_an_ask(world: World) -> None:
    """MR 3: no fetch, and no earlier one: the base is not known; an `ask`, exit 0."""
    checked(world)
    name = good(world, record=False)
    world.git("remote", "set-url", "origin", str(world.tmp / "nowhere.git"))
    world.git("update-ref", "-d", "refs/remotes/origin/main")
    done = check(world, name)
    out = done.stdout
    assert done.returncode == 0 and verdict_of(out) == "ask", shown(done)
    assert says(out, "main may have moved: the base origin/main is not known here", "ask"), out


def test_a_branch_with_no_history_in_common_with_the_base_is_an_ask(world: World) -> None:
    """MR 3: no merge base is an `ask`, not a crash."""
    checked(world)
    world.git("checkout", "-q", "--orphan", "feature/orphan")
    world.git("rm", "-rfq", "--", ".")
    world.commit("orphan.txt", "x\n", "an orphan")
    world.git("checkout", "-q", "-f", "main")
    out = run_check(world, "feature/orphan")
    assert verdict_of(out) == "ask", out
    assert says(out, "feature/orphan and the base share no history", "ask"), out


def test_t7_a_lore_branch_that_cannot_take_in_the_base_is_a_stop(world: World) -> None:
    """MR 5: the branch is judged on a tip that has taken in the base; a conflict is a stop."""
    name = lore_branch_of(world)
    tip = world.git("rev-parse", name).strip()
    host_moves(world, ".agents/ledger/lore-applied.txt", "lines/000001-x.json 0 stale\n")
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, f"conflicts, so the branch was left as it was: abandon {name}", "stop"), out
    assert world.git("rev-parse", name).strip() == tip
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == ""
    assert not (world.top / ".agents/state/pr/lore-tree").exists()


# ---- the check changes nothing, and a seat may run it ---------------------------------------


def test_check_changes_no_ref_no_file_and_runs_in_a_seat(world: World) -> None:
    """MR 1: open to seats; the heads, the remote and the work tree are as they were."""
    checked(world)
    name = good(world)
    status = world.git("status", "--porcelain", "-z", "--untracked-files=all")
    before = (heads(world), world.remote_refs(), status)
    out = run_check(world, name, env={"OPENRIG_SESSION_NAME": "seat@rig", "HACF_AUTONOMOUS": "1"})
    assert verdict_of(out) == "recommend", out
    assert (heads(world), world.remote_refs()) == before[:2]
    assert world.git("status", "--porcelain", "-z", "--untracked-files=all") == status


def test_check_refuses_a_project_without_change_files(world: World) -> None:
    """Exit 5 and a sentence: change files are off."""
    project(world, on=False)
    done = check(world, "feature/none")
    assert done.returncode == 5 and "this project does not put branches up" in done.stderr


def test_check_refuses_an_unknown_branch_the_base_and_a_bad_option(world: World) -> None:
    """Exit 5 for a name that is no local branch and for the base; exit 2 for a bad option."""
    checked(world)
    done = check(world, "feature/none")
    assert done.returncode == 5 and "feature/none is not a local branch" in done.stderr
    done = check(world, "main")
    assert done.returncode == 5 and "main is the base branch" in done.stderr
    done = check(world, "--bogus")
    assert done.returncode == 2


def test_tree_id_is_the_git_tree_id_when_nothing_is_skipped(world: World) -> None:
    """MR 4: the key of a record is the tree of the head, computed here without writing."""
    import hyper_pr_check

    checked(world)
    name = good(world)
    world.git("checkout", "-q", name)
    for rev in ("HEAD", "main"):
        sha = world.git("rev-parse", rev).strip()
        assert (
            hyper_pr_check.tree_id(world.top, sha, skip=lambda p: False)
            == world.git("rev-parse", f"{rev}^{{tree}}").strip()
        )
    with_key(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "dummy")[0] == 0
    head = world.git("rev-parse", "HEAD").strip()
    before = world.git("rev-parse", "HEAD~1^{tree}").strip()
    assert hyper_pr_check.tree_id(world.top, head) == before
    assert hyper_pr_check.tree_id(world.top, head, skip=lambda p: False) != before
    world.git("checkout", "-q", "main")


def test_the_override_number_counts_every_change_file_of_the_producer(world: World) -> None:
    """MR 7: the next number is above every file of the producer's folder, override files too."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "one")[0] == 0
    (path,) = override_files(world, "HEAD")
    producer = path.split("/")[-2]
    assert path.endswith("-override.json") and producer.startswith("feature-good-")
    numbers = sorted(
        int(p.rpartition("/")[2][:6])
        for p in world.git(
            "ls-tree", "-r", "--name-only", "HEAD", "--", f"{CHANGES}/{producer}"
        ).split()
    )
    assert int(path.rpartition("/")[2][:6]) == max(numbers) and numbers == sorted(set(numbers))
    world.git("checkout", "-q", "main")


def test_nothing_is_run_from_a_branch_that_is_judged(world: World) -> None:
    """The hostile branch: a hook-like script, a conftest and a Makefile on it are never run."""
    checked(world)
    marker = world.tmp / "hostile-ran"
    name = good(world, record=False)

    def edit() -> None:
        world.commit("conftest.py", f"open({str(marker)!r}, 'w').write('x')\n", "a conftest")
        world.commit("Makefile", f"all:\n\ttouch {marker}\n", "a makefile")
        world.commit(".git-hooks/pre-commit", f"#!/bin/sh\ntouch {marker}\n", "a hook")

    then(world, name, edit)
    run_check(world, name)
    shutil.rmtree(world.top / ".agents/state/pr", ignore_errors=True)
    assert not marker.exists()


# ---- fix round 1: refusals first, the writer named, the config that names, guards -----------

CONFIG_NO_ORACLE = """\
schema: hacf.orchestration/v1
protected_paths:
  - docs/guard.txt
"""


@ODD
def test_t8_a_key_in_a_file_under_b_is_named_with_its_whole_path(world: World, odd: bool) -> None:
    """MR 2: with no prefix a key in `b/leak.txt` would be named `leak.txt`; the path is whole."""
    checked(world)
    name = good(world)
    with_key(world, name, "b/leak.txt")
    if odd:
        world.odd_git_settings()
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, "credential shape: b/leak.txt:2: an AWS access key id", "stop"), out


def test_t10_refresh_with_main_moved_merges_nothing_and_runs_nothing(world: World) -> None:
    """T10: refused before the fetch: no merge, no command, no record, refs as before."""
    checked(world)
    name = good(world, record=False)
    host_moves(world)
    world.git("config", "--local", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    world.git("checkout", "-q", name)
    before = (
        heads(world),
        world.remote_refs(),
        world.git("for-each-ref"),
        world.git("rev-parse", "HEAD"),
    )
    done = check(world, "--refresh")
    assert done.returncode == 5, shown(done)
    assert "the setting remote.origin.fetch = +refs/heads/*:refs/heads/*" in done.stderr, shown(
        done
    )
    assert "merged" not in shown(done) and "the-project-check-ran" not in shown(done), shown(done)
    assert not (world.top / ".agents/state/pr/checks.json").exists()
    assert (
        heads(world),
        world.remote_refs(),
        world.git("for-each-ref"),
        world.git("rev-parse", "HEAD"),
    ) == before


def test_t6_open_refuses_before_asking_when_a_change_file_is_not_committed(world: World) -> None:
    """MR 6: an override is never committed and then refused; the tip and every ref stay."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    folders = {
        p.rpartition("/")[0]
        for p in world.git("ls-tree", "-r", "--name-only", "HEAD", "--", CHANGES).split()
        if "/feature-good-" in p
    }
    (folder,) = sorted(folders)
    (world.top / folder / "000099-mark.json").write_text("{}\n", encoding="utf-8")
    before = (heads(world), world.remote_refs(), world.git("rev-parse", "HEAD"))
    code, out = open_dialog(world, name, "a reason that must not be kept")
    assert code == 5, out
    assert "a change file of this branch is not committed as it is" in out, out
    assert "override recorded" not in out and not override_files(world, "HEAD"), out
    assert (heads(world), world.remote_refs(), world.git("rev-parse", "HEAD")) == before
    world.git("checkout", "-q", "main")


def test_t6_the_tracked_ledger_stop_is_not_offered_for_an_override(world: World) -> None:
    """MR 6: `open` always refuses a tracked ledger: no reason is asked, nothing is committed."""
    checked(world)
    name = good(world, record=False)
    ledger_path = world.top / "spec/compiled/architecture.yml"
    kept = ledger_path.read_bytes()

    def edit() -> None:
        world.git("add", "-f", "--", "spec/compiled/architecture.yml")
        world.git("commit", "-q", "-m", "track the ledger")

    then(world, name, edit, record=False)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_bytes(kept)
    world.git("checkout", "-q", name)
    before = (heads(world), world.remote_refs(), world.git("rev-parse", "HEAD"))
    code, out = open_dialog(world, name, "a reason that must not be asked")
    assert code == 5, out
    assert "git tracks spec/compiled/architecture.yml" in out, out
    assert WHY_PROMPT not in out and "override recorded" not in out, out
    assert (heads(world), world.remote_refs(), world.git("rev-parse", "HEAD")) == before
    world.git("checkout", "-q", "main")


def test_p4_a_base_config_with_no_oracle_section_names_no_check(world: World) -> None:
    """MR 4: the engine's built-in `oracle.default` is not named by the base's config."""
    checked(world, config=CONFIG_NO_ORACLE)
    name = good(world, record=False)
    out = run_check(world, name)
    assert says(out, "the base's config names no check to run (oracle.default)", "ask"), out
    world.git("checkout", "-q", name)
    before = world.git("rev-parse", "HEAD")
    done = check(world, "--refresh")
    assert done.returncode == 5, shown(done)
    assert "the base's config names no check to run (oracle.default); nothing was run" in (
        done.stderr
    ), shown(done)
    assert not re.search(r"^running: ", shown(done), re.M), shown(done)
    assert "the-project-check-ran" not in shown(done), shown(done)
    assert not (world.top / ".agents/state/pr/checks.json").exists()
    assert world.git("rev-parse", "HEAD") == before
    world.git("checkout", "-q", "main")


def _ask_why_for(world: World, name: str) -> object:
    """`ask_why` of the check's own result for `name`, called straight: no terminal is read."""
    import hyper_pr_check

    return hyper_pr_check.ask_why(world.top, name, hyper_pr_check.evaluate(world.top, name))


def test_t6_a_fixed_stop_is_never_asked_about_the_tracked_ledger(world: World) -> None:
    """MR 6: the tracked-ledger stop is `fixed`: `ask_why` asks nothing, checked out or not."""
    checked(world)
    name = good(world, record=False)
    ledger_path = world.top / "spec/compiled/architecture.yml"
    kept = ledger_path.read_bytes()

    def edit() -> None:
        world.git("add", "-f", "--", "spec/compiled/architecture.yml")
        world.git("commit", "-q", "-m", "track the ledger")

    then(world, name, edit, record=False)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_bytes(kept)
    assert _ask_why_for(world, name) is None


def test_t6_a_fixed_stop_is_never_asked_about_an_unsettled_conflict(world: World) -> None:
    """MR 7: an unsettled conflict is `fixed`, so `ask_why` asks nothing."""
    checked(world)
    edit_beta(world, "feature/first", "orchestration_layer")
    edit_beta(world, "feature/second", "alpha_engine")
    open_and_merge(world, "feature/first")
    assert _ask_why_for(world, "feature/second") is None


def test_t6_the_writer_and_the_reason_of_an_override_are_escaped_in_the_text(world: World) -> None:
    """MR 7 (P3): control characters in `by` and `why` never reach the report as themselves."""
    checked(world)
    name = good(world)
    with_key(world, name)
    line = "credential shape: src/leak.txt:2: an AWS access key id"
    document = {
        "schema": "hacf.change/v1",
        "tool": "hyper_pr",
        "op": "override",
        "args": {
            "reasons": [line],
            "why": "two\nlines\x1b[31m",
            "by": "Evil\x1b[2J\nverdict: recommend <e@x>",
            "head": "0" * 40,
        },
        "at": "2026-01-01T00:00:00Z",
        "slice": None,
        "base": {},
        "after": {},
    }
    planted = f"{CHANGES}/hand-eeeeee/000001-override.json"
    then(world, name, lambda: commit_file(world, planted, json.dumps(document) + "\n"))
    # Slice 09: only a file `open` wrote is counted, so the test gives this one the record `open`
    # would have made; what it checks, the escaping of what the file says, is unchanged.
    record = [{"path": planted, "blob": blob_of(world, name, planted)}]
    state_of(world, "good").write_text(json.dumps({"source": name, "overrides": record}), "utf-8")
    out = run_check(world, name)
    assert "\x1b" not in out, repr(out)
    assert len(re.findall(r"^verdict: ", out, re.M)) == 1, out  # the planted one is no line
    assert (
        "  overridden by Evil\\u001b[2J\\u000averdict: recommend <e@x>: two\\u000alines\\u001b[31m "
        f"({line})\n"
    ) in out, out


def test_p4_a_tracked_hacf_yml_naming_oracle_default_is_a_config_that_names_it(
    world: World,
) -> None:
    """MR 4: `oracle.default` in the `orchestration` section of the base's hacf.yml counts."""
    checked(world, config=CONFIG_NO_ORACLE)
    command = "[python3, -c, \"print('hacf-yml-ran')\"]"
    local = f"orchestration:\n  oracle:\n    default:\n      - {command}\n"
    world.host_commit(".agents/local/hacf.yml", local, "a local config on the base")
    name = good(world, record=False)
    out = run_check(world, name)
    assert not says(out, "the base's config names no check to run"), out
    world.git("checkout", "-q", name)
    done = check(world, "--refresh")
    assert done.returncode == 0, shown(done)
    assert "hacf-yml-ran" in done.stdout + done.stderr, shown(done)
    assert f"{PASSED}" in shown(done), shown(done)
    world.git("checkout", "-q", "main")


# ---- v0618 slice 09 (OPR.99.0.33.9): `check` counts an override only when `open` wrote it ---

OVERRIDE_GOLDEN = Path(__file__).with_name("golden_override_us1.json")
OVERRIDE_RECORD = "PR_OVERRIDE_RECORD_GOLDEN"


def stand(world: World, text: str) -> str:
    """`normal`, and the recorded run's own time (`2026-12-16T23:40:27+00:00`) as a stand-in."""
    return re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", "<time>", normal(world, text))


def test_t6_a_branch_with_no_override_gets_the_check_and_open_it_got_at_the_start(
    world: World,
) -> None:
    """T6 (US1): `check`, `check --json` and `open` on a branch with no override are unchanged."""
    checked(world)
    name = good(world)
    text, as_json = run_check(world, name), run_check(world, "--json", name)
    world.git("checkout", "-q", name)
    code, opened = open_dialog(world, name, None)
    world.git("checkout", "-q", "main")
    assert code == 0, opened
    got = {
        "check": stand(world, text),
        "check_json": stand(world, as_json),
        "open": stand(world, opened),
    }
    if os.environ.get(OVERRIDE_RECORD):
        OVERRIDE_GOLDEN.write_text(json.dumps(got, indent=2, sort_keys=True) + "\n", "utf-8")
        pytest.skip("recorded")
    want = json.loads(OVERRIDE_GOLDEN.read_text(encoding="utf-8"))
    assert {k: v for k, v in got.items() if k != "check_json"} == {
        k: v for k, v in want.items() if k != "check_json"
    }
    # the JSON is the Start's, plus the one key MR 3 adds
    assert json.loads(got["check_json"]) == {**json.loads(want["check_json"]), "unbound": []}


KEY_STOP = "credential shape: src/leak.txt:2: an AWS access key id"
NO_RECORD = (
    "no record of the overrides open wrote here; every override on this branch is unbound: "
    "run open again to re-record"
)
HAND = f"{CHANGES}/hand-cccccc/000001-override.json"


NO_REC = "no record in .agents/state/pr/good.json"


def not_written(path: str, because: str) -> str:
    """MR 2's row for an override file `open` did not write here."""
    return f"override {path} was not written by open here ({because})"


def record_of(world: World, slug: str = "good") -> dict:
    """The branch's state file, read as JSON."""
    return json.loads(state_of(world, slug).read_text(encoding="utf-8"))


def blob_of(world: World, ref: str, path: str) -> str:
    """The object id git holds for `path` at `ref`."""
    return world.git("rev-parse", f"{ref}:{path}").strip()


def opened_with_key(world: World, why: str = "documented dummy") -> str:
    """A good branch with a key on it, put up with `open`, which wrote the override."""
    checked(world)
    name = good(world)
    with_key(world, name)
    world.git("checkout", "-q", name)
    code, out = open_dialog(world, name, why)
    world.git("checkout", "-q", "main")
    assert code == 0, out
    return name


def hand_override(world: World, rel: str = HAND, reasons: list[str] | None = None) -> str:
    """On the checked-out branch: a well-formed override file made by hand, as a seat could."""
    document = {
        "schema": "hacf.change/v1",
        "tool": "hyper_pr",
        "op": "override",
        "args": {"reasons": reasons or [KEY_STOP], "why": "by hand", "by": WRITER, "head": "x"},
        "at": "2026-12-16T12:00:00+00:00",
        "slice": None,
        "base": {},
        "after": {},
        "saw": [],
        "settles": [],
        "commit": None,
    }
    return commit_file(world, rel, json.dumps(document) + "\n", "an override by hand")


def put_up_clean(world: World, name: str) -> None:
    """`open` on a branch with no stop: it writes the state file and no override."""
    world.git("checkout", "-q", name)
    try:
        code, out = open_dialog(world, name, None)
    finally:
        world.git("checkout", "-q", "main")
    assert code == 0 and WHY_PROMPT not in out, out


def test_t1_open_records_the_override_it_wrote_and_check_counts_it(world: World) -> None:
    """T1: the state file holds the path and blob id; `check` shows `overridden by`, no unbound."""
    name = opened_with_key(world)
    (path,) = override_files(world, name)
    state = record_of(world)
    assert state["overrides"] == [{"path": path, "blob": blob_of(world, name, path)}], state
    assert state["source"] == name and state["pushed"] == world.git("rev-parse", name).strip()
    out = run_check(world, name)
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in out, out
    assert reasons(out, "stop") == [] and "was not written by open here" not in out, out
    assert NO_RECORD not in out, out
    assert json.loads(run_check(world, "--json", name))["unbound"] == []


def test_t1_a_second_open_and_a_second_override_keep_every_record(world: World) -> None:
    """MR 1: the state `open` writes after its push keeps the list; a new override is added."""
    name = opened_with_key(world)
    (first,) = override_files(world, name)
    before = record_of(world)["overrides"]
    world.git("checkout", "-q", name)
    code, out = open_dialog(world, name, None)
    world.git("checkout", "-q", "main")
    assert code == 0 and WHY_PROMPT not in out, out
    assert record_of(world)["overrides"] == before
    assert record_of(world)["pushed"] == world.git("rev-parse", name).strip()
    with_key(world, name, "src/leak2.txt")
    world.git("checkout", "-q", name)
    assert open_dialog(world, name, "second reason")[0] == 0
    world.git("checkout", "-q", "main")
    paths = [e["path"] for e in record_of(world)["overrides"]]
    assert paths[0] == first and len(paths) == 2 and paths[1] in override_files(world, name)
    out = run_check(world, name)
    assert reasons(out, "stop") == [] and "was not written by open here" not in out, out


def test_t2_the_same_override_committed_by_hand_excuses_nothing(world: World) -> None:
    """T2 (B76): a well-formed override file with no record: the `stop` stays, and says why."""
    checked(world)
    name = good(world)
    put_up_clean(world, name)
    with_key(world, name)

    def by_hand() -> None:
        world.git("checkout", "-q", name)
        hand_override(world)

    then(world, name, by_hand)
    out = run_check(world, name)
    assert verdict_of(out) == "stop", out
    assert says(out, KEY_STOP, "stop"), out
    assert says(out, not_written(HAND, NO_REC), "stop"), out
    assert "overridden by" not in out and NO_RECORD not in out, out
    assert json.loads(run_check(world, "--json", name))["unbound"] == [HAND]


def test_t3_an_override_edited_after_open_wrote_it_is_the_content_changed_row(
    world: World,
) -> None:
    """T3: the recorded path with another blob: the same row, with the changed-content reason."""
    name = opened_with_key(world)
    (path,) = override_files(world, name)

    def edit() -> None:
        world.git("checkout", "-q", name)
        document = json.loads(world.git("show", f"{name}:{path}"))
        document["args"]["why"] = "edited afterwards"
        commit_file(world, path, json.dumps(document) + "\n", "edit the override")

    then(world, name, edit, record=False)
    out = run_check(world, name)
    assert says(out, not_written(path, "its content changed after open wrote it"), "stop"), out
    assert "no record in" not in out and "overridden by" not in out, out
    assert says(out, KEY_STOP, "stop"), out
    assert json.loads(run_check(world, "--json", name))["unbound"] == [path]


@pytest.mark.parametrize("how", ["rebase", "squash"])
def test_t4_the_override_is_still_counted_after_a_rebase_and_after_a_squash(
    world: World, how: str
) -> None:
    """T4 (F9): the blob id survives a rebase onto a moved main and a squash that keeps the file."""
    name = opened_with_key(world)
    (path,) = override_files(world, name)
    world.host_commit("docs/moved.txt", "main moved\n", "main moves on")
    world.git("checkout", "-q", name)
    world.git("rebase", "-q", "main")
    if how == "squash":
        world.git("reset", "-q", "--soft", "main")
        world.git("commit", "-q", "-m", "the whole branch, squashed")
    world.git("checkout", "-q", "main")
    assert override_files(world, name) == [path]
    out = run_check(world, name)
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in out, out
    assert "was not written by open here" not in out and NO_RECORD not in out, out
    assert json.loads(run_check(world, "--json", name))["unbound"] == []


def test_t5_a_removed_state_file_leaves_every_override_unbound(world: World) -> None:
    """T5: no state file: MR 4's line, MR 2's row, and the path in the JSON."""
    name = opened_with_key(world)
    (path,) = override_files(world, name)
    state_of(world, "good").unlink()
    out = run_check(world, name)
    assert NO_RECORD in reasons(out, "ask"), out
    assert says(out, not_written(path, NO_REC), "stop"), out
    assert says(out, KEY_STOP, "stop") and "overridden by" not in out, out
    assert json.loads(run_check(world, "--json", name))["unbound"] == [path]


@pytest.mark.parametrize(
    "text",
    [
        "this is not json",
        '["not", "an", "object"]',
        json.dumps({"source": "feature/good", "pushed": "x"}),
        json.dumps({"source": "feature/good", "overrides": "nothing"}),
        json.dumps({"source": "feature/good", "overrides": None}),
        json.dumps({"source": "feature/good", "overrides": ["x", {"path": 1}, {"path": "p"}]}),
    ],
    ids=["broken", "a list", "no key", "not a list", "null", "entries that are not records"],
)
def test_t5_a_state_file_that_holds_no_record_of_the_override_is_no_record(
    world: World, text: str
) -> None:
    """MR 4: a missing, broken or empty record is never an exception; the override is unbound."""
    name = opened_with_key(world)
    (path,) = override_files(world, name)
    state_of(world, "good").write_text(text, encoding="utf-8")
    done = check(world, name)
    assert done.returncode == 0 and "Traceback" not in shown(done), shown(done)
    out = done.stdout
    assert says(out, not_written(path, NO_REC), "stop"), out
    assert "overridden by" not in out, out
    whole = text.startswith("{") and '"source"' in text
    assert (NO_RECORD in reasons(out, "ask")) is (not whole), out


def test_t5_open_again_records_only_the_file_it_writes_then(world: World) -> None:
    """MR 4: once the record is lost, an old override file is bound again only by a new override."""
    name = opened_with_key(world)
    (old,) = override_files(world, name)
    state_of(world, "good").unlink()
    world.git("checkout", "-q", name)
    code, out = open_dialog(world, name, "again")
    world.git("checkout", "-q", "main")
    assert code == 0 and WHY_PROMPT in out, out
    (new,) = [p for p in override_files(world, name) if p != old]
    assert record_of(world)["overrides"] == [{"path": new, "blob": blob_of(world, name, new)}]
    assert json.loads(run_check(world, "--json", name))["unbound"] == [old]
    out = run_check(world, name)
    assert reasons(out, "stop") == [] and f"overridden by {WRITER}: again" in out, out


def test_t5_a_branch_with_no_override_has_nothing_unbound_and_no_line_about_a_record(
    world: World,
) -> None:
    """MR 4: the line is for a branch that has override files; US1 for the rest."""
    checked(world)
    name = good(world)
    out = run_check(world, name)
    assert NO_RECORD not in out and json.loads(run_check(world, "--json", name))["unbound"] == []


def test_the_record_of_a_written_override_keeps_the_other_keys_of_the_state_file(
    tmp_path: Path,
) -> None:
    """MR 1: the state file is written whole, every key it had kept, the new record added last."""
    state = hyper_pr._state_path(tmp_path, "slug")
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps({"source": "feature/x", "pushed": "p", "landed_said": "t"}), "utf-8"
    )
    hyper_pr._override_written(tmp_path, "slug", "a/000001-override.json", "b1")
    hyper_pr._override_written(tmp_path, "slug", "a/000002-override.json", "b2")
    assert json.loads(state.read_text(encoding="utf-8")) == {
        "source": "feature/x",
        "pushed": "p",
        "landed_said": "t",
        "overrides": [
            {"path": "a/000001-override.json", "blob": "b1"},
            {"path": "a/000002-override.json", "blob": "b2"},
        ],
    }


def test_an_entry_of_the_record_that_is_not_a_path_and_a_blob_is_not_read(tmp_path: Path) -> None:
    """MR 4: only an entry of two strings is a record; the rest of the list is ignored."""
    state = hyper_pr._state_path(tmp_path, "slug")
    state.parent.mkdir(parents=True)
    entries = [
        {"path": "a", "blob": "b", "more": 1},
        {"path": 1, "blob": "b"},
        {"path": "a", "blob": 2},
        {"path": "a"},
        {"blob": "b"},
        "a",
        None,
    ]
    state.write_text(json.dumps({"source": "s", "overrides": entries}), encoding="utf-8")
    assert hyper_pr._overrides_recorded(tmp_path, "slug") == [{"path": "a", "blob": "b"}]
    assert hyper_pr._overrides_recorded(tmp_path, "other") == []


def test_f1_the_bytes_open_wrote_committed_at_a_second_path_are_not_recorded(
    world: World,
) -> None:
    """F1: a blob id `open` recorded does not bind another path; the second path has no record."""
    name = opened_with_key(world)
    (first,) = override_files(world, name)
    text = world.git("show", f"{name}:{first}")

    def by_hand() -> None:
        world.git("checkout", "-q", name)
        commit_file(world, HAND, text, "the same bytes at a second path")

    then(world, name, by_hand, record=False)
    assert blob_of(world, name, HAND) == blob_of(world, name, first)
    out = run_check(world, name)
    assert says(out, not_written(HAND, NO_REC), "stop"), out
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in out, out
    assert json.loads(run_check(world, "--json", name))["unbound"] == [HAND]


def test_f2_an_override_recorded_for_one_branch_is_unbound_on_another_by_hand(
    world: World,
) -> None:
    """F2: the record is the branch's own file; the same path and blob carried over is not in it.

    The file is carried over as a cherry-pick would: the same path with the same bytes.
    """
    first = opened_with_key(world)
    (path,) = override_files(world, first)
    carried = world.git("show", f"{first}:{path}")
    other = good(world, "feature/other")
    put_up_clean(world, other)
    with_key(world, other)

    def carry_over() -> None:
        world.git("checkout", "-q", other)
        commit_file(world, path, carried, "the override of the other branch, carried over")

    then(world, other, carry_over)
    assert blob_of(world, other, path) == blob_of(world, first, path)
    out = run_check(world, other)
    assert says(out, not_written(path, "no record in .agents/state/pr/other.json"), "stop"), out
    assert "overridden by" not in out and NO_RECORD not in out, out
    assert json.loads(run_check(world, "--json", other))["unbound"] == [path]
    assert reasons(run_check(world, first), "stop") == []


def test_f3_the_pr_copy_is_judged_by_the_state_file_of_its_slug_when_the_source_is_gone(
    world: World,
) -> None:
    """F3 (a): `check hacf/pr/<slug>` after the source branch is deleted reads `<slug>.json`."""
    name = opened_with_key(world)
    want = run_check(world, "hacf/pr/good")
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in want, want
    world.git("branch", "-q", "-D", name)
    out = run_check(world, "hacf/pr/good")
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in out, out
    assert reasons(out, "stop") == [] and NO_RECORD not in out, out
    assert "hacf-pr-good" not in out and "was not written by open here" not in out, out
    assert json.loads(run_check(world, "--json", "hacf/pr/good"))["unbound"] == []


def test_f3_a_state_file_with_only_the_record_is_read_for_the_pr_copy(world: World) -> None:
    """F3 (b): a push that ended unknown leaves `<slug>.json` holding only `overrides`."""
    name = opened_with_key(world)
    state = record_of(world)
    state_of(world, "good").write_text(
        json.dumps({"overrides": state["overrides"]}) + "\n", encoding="utf-8"
    )
    assert world.git("rev-parse", "--verify", "-q", "refs/heads/hacf/pr/good").strip()
    out = run_check(world, "hacf/pr/good")
    assert f"overridden by {WRITER}: documented dummy ({KEY_STOP})" in out, out
    assert reasons(out, "stop") == [] and NO_RECORD not in out, out
    assert "hacf-pr-good" not in out, out
    assert json.loads(run_check(world, "--json", "hacf/pr/good"))["unbound"] == []
    assert name in world.git("branch", "--list", name)
