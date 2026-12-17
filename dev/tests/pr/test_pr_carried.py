"""The four carried pull-request fixes (v0618 slice 08, OPR.99.0.33.8: T1 to T6).

Every test runs the command itself, in a temporary project under `tmp_path` whose only remote is a
local bare repository (see conftest.py). Nothing here touches a real remote, a real `ssh` or the
network; `hyper_pr.py` is never run on this repository.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import hyper_pr
import hyper_pr_check
import hyper_pr_lore
import pytest
from hyper_pr import NotKnown

from pr.test_land import land
from pr.test_lore_pr import (
    decide,
    lands,
    lore,
    lore_names,
    lore_project,
    named_after,
    the_branch,
)
from pr.test_open import add_node, person_pr, pr, project, state_of, unchanged
from pr.test_push import BRANCH, REF, push

if TYPE_CHECKING:
    from conftest import World

GOLDEN = Path(__file__).with_name("golden_us1.json")
RECORD = "PR_CARRIED_RECORD_GOLDEN"
VERBS = ("land", "lore", "status", "open")


# ---- T6: the output of a project that turns nothing on ----------------------------------------


def normal(world: World, text: str) -> str:
    """The output with this run's temporary path, commit ids and clock time made stand-ins."""
    text = text.replace(str(world.tmp), "<tmp>").replace("\x1b[K", "").replace("\r", "\n")
    # git's own transfer progress (counts, sizes, speeds, threads) is not this command's text
    noise = r"(remote: |Enumerating |Counting |Compressing |Writing |Delta compression |Total |Unp"
    noise += r"acking )"
    text = "\n".join(ln for ln in text.split("\n") if not re.match(noise, ln))
    text = re.sub(r"\b[0-9a-f]{6,40}\b", "<sha>", text)
    return re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}Z", "<time>", text)


def scenario(world: World, verb: str) -> str:
    """One landed pull-request branch, one still open, and the first run of `verb`."""
    project(world)
    add_node(world, "feature/gone")
    add_node(world, "feature/open")
    code, out = person_pr(world, "open", "feature/gone")
    assert code == 0, out
    world.host("hacf/pr/gone", "merge")
    if verb == "open":
        code, out = person_pr(world, "open", "feature/open")
    else:
        code, out = pr(world, verb)
    return f"exit {code}\n{normal(world, out)}"


@pytest.mark.parametrize("verb", VERBS)
def test_t6_the_first_run_of_each_verb_is_what_it_was_at_the_start(world: World, verb: str) -> None:
    """T6 (US1): `land`, `lore`, `open` and `status` print, on a first run, what the Start did."""
    got = scenario(world, verb)
    if os.environ.get(RECORD):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
        golden[verb] = got
        GOLDEN.write_text(json.dumps(golden, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip("recorded")
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))[verb]
    assert got == want


# ---- T1: an earlier landed branch is printed once per tip (B78) --------------------------------


def landed_lines(out: str) -> list[str]:
    """The lines of a report that say a branch landed (a sentence of the command's own)."""
    return re.findall(r"^landed(?: \([a-z ]+\))?: .*$", out, flags=re.M)


def two_landed(world: World) -> None:
    """Two branches are opened and merged on the host; nothing has run `land` yet."""
    project(world)
    for name in ("one", "two"):
        add_node(world, f"feature/{name}")
        code, out = person_pr(world, "open", f"feature/{name}")
        assert code == 0, out
    world.host("hacf/pr/one", "merge")
    world.host("hacf/pr/two", "merge")


def test_t1_land_prints_each_earlier_landed_branch_once(world: World) -> None:
    """T1 (B78): the first `land` prints both; the second prints neither; a new tip prints once."""
    two_landed(world)
    code, out = land(world)
    assert code == 0 and len(landed_lines(out)) == 2, out
    code, out = land(world)
    assert code == 0 and landed_lines(out) == [], out
    assert "land: done" in out
    base = world.git("rev-parse", "refs/remotes/origin/main").strip()
    world.git("update-ref", "refs/heads/hacf/pr/one", base)
    code, out = land(world)
    shown = landed_lines(out)
    assert code == 0 and len(shown) == 1 and "hacf/pr/one" in shown[0], out
    code, out = land(world)
    assert code == 0 and landed_lines(out) == [], out


def test_t1_the_record_is_in_the_branchs_own_state_file(world: World) -> None:
    """MR 1: `landed_said` is the branch's tip, in `<slug>.json`, next to its other keys."""
    two_landed(world)
    assert land(world)[0] == 0
    state = json.loads(state_of(world, "one").read_text(encoding="utf-8"))
    tip = world.git("rev-parse", "refs/heads/hacf/pr/one").strip()
    assert state["landed_said"] == tip and state["source"] == "feature/one", state


@pytest.mark.parametrize("damage", ["garbage", "missing", "wrong-type"])
def test_t1_a_broken_or_missing_record_is_printed_again_and_is_no_error(
    world: World, damage: str
) -> None:
    """T1: a state file that cannot be read says nothing was said, and the run goes on."""
    two_landed(world)
    assert land(world)[0] == 0
    path = state_of(world, "one")
    if damage == "garbage":
        path.write_text("{not json", encoding="utf-8")
    elif damage == "missing":
        path.unlink()
    else:
        path.write_text(json.dumps({"source": "feature/one", "landed_said": 7}), encoding="utf-8")
    code, out = land(world)
    shown = landed_lines(out)
    assert code == 0 and len(shown) == 1 and "hacf/pr/one" in shown[0], out
    assert "Traceback" not in out and "land: done" in out


def test_t1_status_lists_every_landed_branch_on_every_run(world: World) -> None:
    """T1: `status` is unchanged: it names each branch, run after run."""
    two_landed(world)
    assert land(world)[0] == 0
    for _ in range(2):
        code, out = pr(world, "status")
        assert code == 0, out
        assert "hacf/pr/one: source feature/one; remote same tip; landed" in out, out
        assert "hacf/pr/two: source feature/two; remote same tip; landed" in out, out


def test_t1_lore_prints_each_earlier_landed_lore_branch_once(world: World) -> None:
    """T1 (B78) for `lore`: a landed lore branch's line comes once, then no more."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.host(name, "merge")
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" in out, out
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" not in out, out
    assert lore_names(world) == []
    record = json.loads((world.top / hyper_pr_lore.STATE).read_text(encoding="utf-8"))
    assert [e["branch"] for e in record["landed_said"]] == [name], record
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" not in out, out


def test_t1_lore_prints_a_landed_lore_branch_again_at_a_new_tip(world: World) -> None:
    """T1: the same branch name at another tip is another landing."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.host(name, "merge")
    assert lore(world)[0] == 0
    path = world.top / hyper_pr_lore.STATE
    record = json.loads(path.read_text(encoding="utf-8"))
    record["landed_said"][0]["tip"] = "0" * 40
    path.write_text(json.dumps(record), encoding="utf-8")
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" in out, out


@pytest.mark.parametrize("damage", ["garbage", "wrong-type"])
def test_t1_a_broken_lore_record_is_printed_again_and_is_no_error(
    world: World, damage: str
) -> None:
    """T1: an unreadable `lore.json` is "not said yet", never an error."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    name = the_branch(world)
    world.host(name, "merge")
    assert lore(world)[0] == 0
    path = world.top / hyper_pr_lore.STATE
    path.write_text(
        "{not json" if damage == "garbage" else json.dumps({"landed_said": "x"}), encoding="utf-8"
    )
    code, out = lore(world)
    assert code == 0 and f"landed: {name}" in out and "Traceback" not in out, out


# ---- T2: open refuses a slug that a state file uses -------------------------------------------


@pytest.mark.parametrize("name", ["checks", "lore"])
def test_t2_open_refuses_a_slug_that_is_the_name_of_a_state_file(world: World, name: str) -> None:
    """T2 (F16): `feature/checks` and `feature/lore` are refused; nothing is pushed or written."""
    project(world)
    add_node(world, f"feature/{name}")
    folder = world.top / hyper_pr.STATE_DIR
    before = unchanged(world), sorted(folder.glob("*")) if folder.exists() else None
    code, out = person_pr(world, "open", f"feature/{name}")
    assert code == 5, out
    assert (
        f"the slug {name} is the name of a state file ({hyper_pr.STATE_DIR}/{name}"
        "\u2026); rename the branch"
    ) in out, out
    after = unchanged(world), sorted(folder.glob("*")) if folder.exists() else None
    assert after == before


def test_t2_the_other_slugs_still_open(world: World) -> None:
    """A slug that merely starts with a reserved name is no state file's name."""
    project(world)
    add_node(world, "feature/checks-more")
    code, out = person_pr(world, "open", "feature/checks-more")
    assert code == 0, out


# ---- T3: every name under the state folder is reserved or a slug form -------------------------

SOURCES = ("hyper_pr.py", "hyper_pr_lore.py", "hyper_pr_check.py")
BY_NAME = re.compile(r"STATE_DIR\}/([^\"'\s]+)")
BY_JOIN = re.compile(r"STATE_DIR\s*/\s*f?[\"']([^\"']+)[\"']")
FIRST = re.compile(r"\{(?:P\.)?(slug|STATE_[A-Z]+)\}(?P<rest>.*)")
BASE_ENDS = re.compile(r"(?:$|[^\w{\-])")
# The two lines that name the folder without building a name under it: its definition, and the
# folder itself (the glob of what is there). Any other line that names it is a form below.
BARE_USES = ('STATE_DIR = ".agents/state/pr"', "folder = top / STATE_DIR")


def is_reserved_or_slug(literal: str, reserved: tuple[str, ...]) -> bool:
    """True when the first part of a name under `STATE_DIR` is `{slug}` or a reserved name."""
    if literal.startswith("{"):
        got = FIRST.match(literal)
        if got is None or not BASE_ENDS.match(got.group("rest")):
            return False
        word = got.group(1)
        # a constant counts only if it is one of the reserved names itself
        return word == "slug" or getattr(hyper_pr, word, None) in reserved
    return literal.split(".")[0] in reserved


def unreserved(text: str, reserved: tuple[str, ...]) -> list[str]:
    """Each line naming `STATE_DIR` that is not a bare use or a form with an accepted name.

    A line passes when it is one of `BARE_USES` or a comment, or when every `STATE_DIR` on it is
    followed by `}/<name>` or ` / "<name>"` and the name is a reserved one or `{slug}`. Anything
    else (`os.path.join`, `Path(...) /`, `+` concatenation, a name that is not reserved) is bad.
    """
    bad = []
    for line in text.split("\n"):
        if "STATE_DIR" not in line or line.strip().startswith("#"):
            continue
        if line.strip() in BARE_USES:
            continue
        found = BY_NAME.findall(line) + BY_JOIN.findall(line)
        if len(found) != line.count("STATE_DIR") or not all(
            is_reserved_or_slug(literal, reserved) for literal in found
        ):
            bad.append(line.strip())
    return bad


def read_source(name: str) -> str:
    """One kit script's text."""
    return (Path(hyper_pr.__file__).with_name(name)).read_text(encoding="utf-8")


def test_t3_every_use_of_the_state_folder_is_reserved_or_a_slug_form() -> None:
    """T3 (F16): each `hyper_pr*.py` line naming `STATE_DIR` is a bare use or an accepted form."""
    assert hyper_pr.STATE_NAMES == ("checks", "lore", "lore-tree")
    seen = 0
    for name in SOURCES:
        text = read_source(name)
        seen += len(BY_NAME.findall(text)) + len(BY_JOIN.findall(text))
        assert unreserved(text, hyper_pr.STATE_NAMES) == [], name
    assert seen >= 4, "the scan found almost nothing: its patterns no longer match the code"


MUTANT_LINES = [
    'EXTRA = f"{P.STATE_DIR}/extra.json"',
    'EXTRA = top / STATE_DIR / "extra.json"',
    'EXTRA = top / STATE_DIR / f"extra-{slug}"',
    'EXTRA = f"{P.STATE_DIR}/{other}.json"',
    # scan-const: a new constant that no `STATE_NAMES` entry stands behind
    'STATE_EXTRA = "extra"\nEXTRA = f"{P.STATE_DIR}/{STATE_EXTRA}.json"',
    # a constant that exists but is not a reserved name
    'EXTRA = f"{P.STATE_DIR}/{STATE_DIR}.json"',
    # a reserved constant glued to more letters is another name
    'EXTRA = f"{P.STATE_DIR}/{P.STATE_CHECKS}x.json"',
    # scan-join, scan-path, scan-concat (P424: any other way to build a name under the folder)
    'EXTRA = os.path.join(P.STATE_DIR, "extra.json")',
    'EXTRA = Path(P.STATE_DIR) / "extra.json"',
    'EXTRA = P.STATE_DIR + "/extra.json"',
    'EXTRA = top / STATE_DIR / "checks.json" / str(STATE_DIR)',
]


@pytest.mark.parametrize("line", MUTANT_LINES)
def test_t3_a_new_unreserved_use_turns_the_scan_red(line: str) -> None:
    """T3's mutants: one added line that no reserved name or slug form covers is found."""
    for name in SOURCES:
        mutant = read_source(name) + "\n" + line + "\n"
        assert unreserved(mutant, hyper_pr.STATE_NAMES), (name, line)


@pytest.mark.parametrize(
    "line",
    [
        'OK = f"{P.STATE_DIR}/{P.STATE_CHECKS}.json"',
        'OK = f"{P.STATE_DIR}/{P.STATE_TREE}"',
        'OK = top / STATE_DIR / f"{slug}.{suffix}"',
        'OK = f"{STATE_DIR}/{slug}.md"',
        'OK = top / STATE_DIR / "lore.json"',
    ],
)
def test_t3_the_accepted_forms_stay_green(line: str) -> None:
    """The scan is strict, not blind: a reserved constant, a reserved name and a slug pass."""
    assert unreserved(line + "\n", hyper_pr.STATE_NAMES) == []


def test_t3_the_state_paths_are_built_from_the_reserved_names() -> None:
    """MR 2: `CHECKS`, `STATE` and `TREE` come from `STATE_NAMES`, and say what they said."""
    assert hyper_pr_check.CHECKS == ".agents/state/pr/checks.json"
    assert hyper_pr_lore.STATE == ".agents/state/pr/lore.json"
    assert hyper_pr_lore.TREE == ".agents/state/pr/lore-tree"


# ---- T5: a push that ends unknown says what works (B74) ----------------------------------------

HINT = (
    "; a push that needs a typed passphrase or password cannot ask for it here: "
    "use an SSH agent or a stored credential"
)
SENTENCE = hyper_pr.NOT_KNOWN


def ssh_shim(world: World, *, pushes: bool) -> None:
    """An `ssh` under tmp_path that never asks anyone anything.

    Fetching and `ls-remote` run the local `git upload-pack` on the bare repository; a push
    (receive-pack) prints a passphrase prompt on standard error and fails, as an `ssh` would
    that has no terminal to ask on. With `pushes` off, every call fails.
    """
    folder = world.tmp / "sshshim"
    folder.mkdir()
    shim = folder / "ssh"
    shim.write_text(
        "#!/bin/sh\n"
        "for a; do last=$a; done\n"
        'case "$last" in\n'
        '  *upload-pack*) [ "%s" = yes ] && eval "git ${last#git-}" && exit 0 ;;\n'
        "esac\n"
        "echo \"Enter passphrase for key 'id_stand_in': \" >&2\n"
        "exit 255\n" % ("yes" if pushes else "no"),
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    world.monkeypatch.setenv("GIT_SSH_COMMAND", str(shim))
    world.git("config", "--local", "remote.origin.pushurl", f"ssh://stand-in.invalid{world.bare}")


def test_t5_a_push_that_needs_a_password_ends_with_the_hint(world: World) -> None:
    """T5 (B74): the ssh shim cannot ask for a passphrase; the message says what works."""
    world.branch("work")
    ssh_shim(world, pushes=True)
    with pytest.raises(NotKnown) as caught:
        hyper_pr.push_branch(world.top, "origin", "hacf/pr/work")
    assert str(caught.value) == SENTENCE + HINT, str(caught.value)
    assert "hacf/pr/work" not in world.remote_refs()


def test_t5_an_ls_remote_failure_carries_no_hint(world: World) -> None:
    """T5: the question that fails before any push is not a push that could not ask."""
    world.branch("work")
    ssh_shim(world, pushes=False)
    with pytest.raises(NotKnown) as caught:
        hyper_pr.push_branch(world.top, "origin", "hacf/pr/work")
    assert "git ls-remote failed" in str(caught.value), str(caught.value)
    assert "passphrase" not in str(caught.value)


def test_t5_the_other_messages_and_the_sentence_itself_are_unchanged() -> None:
    """T5: `NOT_KNOWN` is the text it was."""
    assert SENTENCE == "it is not known that the push arrived; run the same command again"


# ---- T5 (MR 4, F3, F4): which failures carry the hint -------------------------------------------


def no_start(monkeypatch: pytest.MonkeyPatch, verb: str) -> None:
    """Every `git <verb>` the product starts fails to start; every other call runs as it did."""
    real = subprocess.Popen

    def popen(args, *rest, **kw):
        if verb in args:
            raise OSError("no git here")
        return real(args, *rest, **kw)

    monkeypatch.setattr(subprocess, "Popen", popen)


def test_t5_a_push_that_ran_past_its_time_carries_the_hint(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MR 4 (F3): the push that the time limit ended is a push that may not have arrived."""
    world.branch("work")
    monkeypatch.setenv("PR_SLEEP", "30")
    with pytest.raises(NotKnown) as caught:
        push(world, timeout=1)
    assert str(caught.value) == f"git push ran past 1 s; {SENTENCE}{HINT}", str(caught.value)


def test_t5_a_push_that_could_not_start_carries_the_hint(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MR 4 (F3): a `git push` that never started says the same thing."""
    world.branch("work")
    no_start(monkeypatch, "push")
    with pytest.raises(NotKnown) as caught:
        push(world)
    assert str(caught.value) == f"git push could not start; {SENTENCE}{HINT}", str(caught.value)


def test_t5_a_question_that_could_not_start_carries_no_hint(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MR 4 (F3): `ls-remote` is not a push, so its start failure has no hint."""
    world.branch("work")
    no_start(monkeypatch, "ls-remote")
    with pytest.raises(NotKnown) as caught:
        push(world)
    assert str(caught.value) == f"git ls-remote could not start; {SENTENCE}", str(caught.value)


def test_t5_a_delete_that_ends_unknown_carries_the_hint(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """US1 (F4, P424): `delete_branch` is a push too: refused, past its time, or not started."""
    world.branch("work")
    assert push(world) == "pushed"
    tip = world.git("rev-parse", REF).strip()
    monkeypatch.setenv("PR_REFUSE", "1")
    with pytest.raises(NotKnown) as caught:
        hyper_pr.delete_branch(world.top, "origin", BRANCH, tip)
    assert str(caught.value) == SENTENCE + HINT, str(caught.value)
    monkeypatch.delenv("PR_REFUSE")
    monkeypatch.setenv("PR_SLEEP", "30")
    with pytest.raises(NotKnown) as caught:
        hyper_pr.delete_branch(world.top, "origin", BRANCH, tip, timeout=1)
    assert str(caught.value) == f"git push ran past 1 s; {SENTENCE}{HINT}", str(caught.value)
    monkeypatch.delenv("PR_SLEEP")
    no_start(monkeypatch, "push")
    with pytest.raises(NotKnown) as caught:
        hyper_pr.delete_branch(world.top, "origin", BRANCH, tip)
    assert str(caught.value) == f"git push could not start; {SENTENCE}{HINT}", str(caught.value)
    assert REF in world.remote_refs()


# ---- F5 (P423 (3)): abandon refuses the names of state files -----------------------------------


@pytest.mark.parametrize("name", ["checks", "lore"])
def test_abandon_refuses_a_reserved_slug_and_leaves_the_state_file_alone(
    world: World, name: str
) -> None:
    """P423 (3): `abandon hacf/pr/checks` would delete `checks.json`; it is refused instead."""
    project(world)
    world.branch(name)
    state = world.top / hyper_pr.STATE_DIR / f"{name}.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_bytes(b'{"kept": "as it was"}\n')
    before = unchanged(world)
    code, out = person_pr(world, "abandon", f"hacf/pr/{name}")
    assert code == 5, out
    assert "is not a pull-request branch this command handles" in out, out
    assert state.read_bytes() == b'{"kept": "as it was"}\n'
    assert unchanged(world) == before


# ---- N1 (P424): the landed record outlives `lore --decide` and the switch back ------------------


def test_n1_the_landed_record_survives_decide_and_the_switch_back(world: World) -> None:
    """The lore state file holds the branch to return to; the landed record stays in it."""
    lore_project(world)
    lands(world, "feature/x", title="Rule X")
    assert lore(world)[0] == 0
    first = the_branch(world)
    world.host(first, "merge")
    code, out = lore(world)
    assert code == 0 and f"landed: {first}" in out, out
    path = world.top / hyper_pr_lore.STATE
    said = json.loads(path.read_text(encoding="utf-8"))["landed_said"]
    assert [e["branch"] for e in said] == [first], said
    sha = lands(world, "feature/y", title="Rule Y")
    assert decide(world, named_after(sha))[0] == 0
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["landed_said"] == said and {"left", "tip"} <= set(record), record
    code, out = lore(world, same=False)
    assert code == 0 and f"landed: {first}" not in out, out
    assert json.loads(path.read_text(encoding="utf-8")) == {"landed_said": said}
