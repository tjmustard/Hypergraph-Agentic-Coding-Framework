"""The four carried pull-request fixes (v0618 slice 08, OPR.99.0.33.8: T1 to T6).

Every test runs the command itself, in a temporary project under `tmp_path` whose only remote is a
local bare repository (see conftest.py). Nothing here touches a real remote, a real `ssh` or the
network; `hyper_pr.py` is never run on this repository.
"""

from __future__ import annotations

import ast
import json
import os
import posixpath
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
FOLDER = ".agents/state/pr"
# What a state expression may have read from it, and the calls it may be an argument of. Anything
# else done with one is refused.
ATTRS = ("exists", "glob", "is_dir", "is_symlink", "mkdir", "parent", "read_text", "unlink")
PASSES = ("str", "os.path.realpath")  # the result still names the same path
TAKES = ("P._write_file", "_write_file", "shutil.rmtree")
GIT_CALLS = ("_read", "C.git_bytes")  # a list of git arguments may hold one
NAME_AFTER = re.compile(r"[\s)\u2026]")


def dotted(node: ast.AST) -> str:
    """`a.b.c` for a name or an attribute chain, else an empty string."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and dotted(node.value):
        return f"{dotted(node.value)}.{node.attr}"
    return ""


def reserved_value(node: ast.AST) -> str | None:
    """The reserved name a `STATE_*` constant stands for, or None."""
    value = getattr(hyper_pr, dotted(node).removeprefix("P."), None)
    return value if value in hyper_pr.STATE_NAMES else None


def render(parts: list[ast.expr]) -> str:
    """An f-string's parts as text: `{slug}`, `{suffix}`, a reserved name's value, else `{?}`."""
    out = []
    for part in parts:
        if isinstance(part, ast.Constant):
            out.append(str(part.value))
        elif dotted(part.value) in ("slug", "suffix"):
            out.append("{%s}" % dotted(part.value))
        else:
            out.append(reserved_value(part.value) or "{?}")
    return "".join(out)


def is_state_name(text: str) -> bool:
    """A reserved name, with or without one extension, or `{slug}.<ext>`."""
    reserved = "|".join(map(re.escape, hyper_pr.STATE_NAMES))
    form = rf"(?:{reserved})(?:\.\w+)?|\{{slug\}}\.(?:\w+|\{{suffix\}})"
    return re.fullmatch(form, text) is not None


def is_message(node: ast.JoinedStr) -> bool:
    """An f-string with white space in its own text: words for a person, not a path."""
    return any(
        c.isspace() for v in node.values if isinstance(v, ast.Constant) for c in str(v.value)
    )


def tail_is_accepted(parts: list[ast.expr], prose: bool) -> bool:
    """What an f-string says after a state expression: nothing, or `/<name>`.

    In a message (an f-string with white space in it) the name ends at white space, `)` or an
    ellipsis, and `{slug}` before an ellipsis stands for that branch's files.
    """
    tail = render(parts)
    end = NAME_AFTER.search(tail) if prose else None
    if end:
        if end.group() == "\u2026" and tail[: end.start()] == "/{slug}":
            return True
        tail = tail[: end.start()]
    return tail == "" or (tail.startswith("/") and is_state_name(tail[1:]))


class Source:
    """One script's syntax tree, and the names in it that hold a path into the state folder."""

    def __init__(self, name: str, text: str) -> None:
        """Parse `text` and collect the aliases of each scope."""
        self.name = name
        self.tree = ast.parse(text)
        self.parents = {c: p for p in ast.walk(self.tree) for c in ast.iter_child_nodes(p)}
        self.aliases: dict[ast.AST, set[str]] = {}
        imported = {
            a.asname or a.name
            for n in ast.walk(self.tree)
            if isinstance(n, ast.ImportFrom)
            for a in n.names
            if a.name == "STATE_DIR"
        }
        self.aliases[self.tree] = {"STATE_DIR"} | imported
        # outermost first, so a function sees the names of the scopes around it
        kinds = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)
        for scope in [n for n in ast.walk(self.tree) if isinstance(n, kinds)]:
            self.collect(scope)

    def scope_of(self, node: ast.AST) -> ast.AST:
        """The function or module that `node` is in."""
        node = self.parents.get(node, self.tree)
        while not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)):
            node = self.parents[node]
        return node

    def collect(self, scope: ast.AST) -> None:
        """Add the names that `scope` binds to a state expression, until no more turn up."""
        if scope is not self.tree:
            self.aliases[scope] = set(self.aliases[self.scope_of(scope)])
        binds = [
            n
            for n in ast.walk(scope)
            if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and n.value
            if self.scope_of(n) is scope
        ]
        found = -1
        while found != len(self.aliases[scope]):
            found = len(self.aliases[scope])
            for bind in binds:
                if self.is_state(bind.value, scope):
                    targets = bind.targets if isinstance(bind, ast.Assign) else [bind.target]
                    self.aliases[scope] |= {t.id for t in targets if isinstance(t, ast.Name)}

    def is_state(self, node: ast.AST, scope: ast.AST) -> bool:
        """True when `node` is a path that holds the state folder; a message is not one."""
        if isinstance(node, ast.Name):
            return node.id in self.aliases[scope]
        if isinstance(node, ast.Attribute):
            return node.attr == "STATE_DIR" or (
                node.attr == "parent" and self.is_state(node.value, scope)
            )
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return self.is_state(node.left, scope) or self.is_state(node.right, scope)
        if isinstance(node, ast.JoinedStr):
            return not is_message(node) and any(
                isinstance(v, ast.FormattedValue) and self.is_state(v.value, scope)
                for v in node.values
            )
        if isinstance(node, ast.Call) and dotted(node.func) in PASSES and node.args:
            return self.is_state(node.args[0], scope)
        return False

    def use_is_accepted(self, node: ast.expr, scope: ast.AST) -> bool:
        """What is done with one state expression."""
        parent = self.parents[node]
        if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Div):
            if node is parent.right and not self.is_state(parent.left, scope):
                return True
            if node is parent.right:
                return False
            right = parent.right
            if isinstance(right, ast.Constant):
                return is_state_name(str(right.value))
            if isinstance(right, ast.JoinedStr):
                return is_state_name(render(right.values))
            return reserved_value(right) is not None
        if isinstance(parent, ast.FormattedValue):
            joined = self.parents[parent]
            rest = joined.values[joined.values.index(parent) + 1 :]
            return tail_is_accepted(rest, is_message(joined))
        if isinstance(parent, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            return self.may_bind(parent)
        if isinstance(parent, ast.Attribute):
            return parent.attr in ATTRS or (
                parent.attr == "startswith" and isinstance(node, ast.Call)
            )
        if isinstance(parent, ast.List):
            call = self.parents[parent]
            return isinstance(call, ast.Call) and dotted(call.func) in GIT_CALLS
        if isinstance(parent, ast.Call):
            return dotted(parent.func) in PASSES + TAKES and parent.args[:1] == [node]
        return isinstance(parent, ast.Return)

    def may_bind(self, bind: ast.Assign | ast.AnnAssign | ast.NamedExpr) -> bool:
        """True when the names bound are ones the check can follow.

        Not an attribute or an item, not a class body's name (read through `self`), and not a
        `global` or `nonlocal` name (read in another function).
        """
        shared = {
            name
            for n in ast.walk(self.tree)
            if isinstance(n, (ast.Global, ast.Nonlocal))
            for name in n.names
        }
        targets = bind.targets if isinstance(bind, ast.Assign) else [bind.target]
        if not all(isinstance(t, ast.Name) and t.id not in shared for t in targets):
            return False
        node = self.parents[bind]
        while not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)):
            if isinstance(node, ast.ClassDef):
                return False
            node = self.parents[node]
        return True

    def is_definition(self, node: ast.AST) -> bool:
        """True for the string of `STATE_DIR`'s own assignment."""
        parent = self.parents[node]
        return (
            self.name == "hyper_pr.py"
            and isinstance(parent, ast.Assign)
            and parent in self.tree.body
            and [dotted(t) for t in parent.targets] == ["STATE_DIR"]
        )

    def check(self) -> tuple[list[str], int]:
        """`file:line: reason` for each refused use, and how many state expressions were read."""
        bad, seen = [], 0
        for node in ast.walk(self.tree):
            why = ""
            if isinstance(node, ast.Call) and dotted(node.func).split(".")[-1] == "_state_path":
                given = node.args[1:2] + [k.value for k in node.keywords if k.arg == "slug"]
                if not given or not (dotted(given[0]) == "slug" or reserved_value(given[0])):
                    why = "_state_path of a name that is neither slug nor reserved"
            if isinstance(node, ast.AugAssign) and self.is_state(node.target, self.scope_of(node)):
                why = "a state path changed in place"
            if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
                text = node.value if isinstance(node.value, str) else node.value.decode("latin-1")
                path = posixpath.normpath(text)
                if (path + "/").startswith(FOLDER + "/") and not self.is_definition(node):
                    why = "a second literal of the state folder"
            if isinstance(node, ast.expr) and not isinstance(getattr(node, "ctx", None), ast.Store):
                scope = self.scope_of(node)
                if self.is_state(node, scope):
                    seen += 1
                    if not self.use_is_accepted(node, scope):
                        why = "a use of the state folder that is not a reserved or slug name"
            if why:
                bad.append(f"{self.name}:{node.lineno}: {why}")
        return bad, seen


def check_sources(folder: Path) -> list[str]:
    """`file:line: reason` for each use in the three scripts that the check refuses.

    It reads syntax trees. It follows a name that one function or module binds to a path into the
    folder. It does not reach:

    - an alias passed to or returned from another function, or imported from another kit module
      (only `STATE_DIR` itself is followed);
    - `getattr`, and names built at run time from data;
    - what `slug` or `suffix` holds (the third argument of `_state_path` is not read), or a
      `STATE_*` name bound again;
    - `_state_path` under another name, and what is done with the result of a call
      (`_state_path(...).with_name(...)`, `.relative_to(...)`);
    - a folder path assembled from pieces (`".agents/state" + "/pr"`);
    - an f-string with white space: it is read as a message, so the name after the folder is
      checked up to the first white space, `)` or ellipsis, and the message is not followed as a
      path;
    - what a git command does with a folder it is given in its arguments (`git mv x <folder>`):
      a state path in a list passed to `_read` or `C.git_bytes` is allowed, and so is whatever
      another function of either name does with it.

    A state path may also be returned, passed to `_write_file`, `shutil.rmtree`, `str` or
    `os.path.realpath`, and have `exists`, `glob`, `is_dir`, `is_symlink`, `mkdir`, `parent`,
    `read_text` or `unlink` read from it (what `glob` matches is not checked).
    """
    bad = []
    for name in SOURCES:
        bad += Source(name, (folder / name).read_text(encoding="utf-8")).check()[0]
    return bad


def read_source(name: str) -> str:
    """One kit script's text."""
    return (Path(hyper_pr.__file__).with_name(name)).read_text(encoding="utf-8")


def test_t5_every_use_of_the_state_folder_is_reserved_or_a_slug_form(tmp_path: Path) -> None:
    """T5 (F16, B87): the real sources pass, and the check reads the uses that are there."""
    assert hyper_pr.STATE_NAMES == ("checks", "lore", "lore-tree")
    assert check_sources(Path(hyper_pr.__file__).parent) == []
    seen = sum(Source(name, read_source(name)).check()[1] for name in SOURCES)
    assert seen >= 20, "the check found almost nothing: it no longer matches the code"


# ---- T1 to T4: the four constructions of B87 --------------------------------------------------


def planted(tmp_path: Path, name: str, code: str) -> tuple[Path, int]:
    """A copy of the three scripts with `code` added to `name`; the line of its marked statement."""
    for source in SOURCES:
        (tmp_path / source).write_text(read_source(source), encoding="utf-8")
    text = read_source(name) + "\n\n" + code
    (tmp_path / name).write_text(text, encoding="utf-8")
    [line] = [n for n, ln in enumerate(text.split("\n"), 1) if ln.endswith("# planted")]
    return tmp_path, line


def refuses(tmp_path: Path, name: str, code: str) -> None:
    """The check on the planted copy names the planted file and line."""
    folder, line = planted(tmp_path, name, code)
    found = check_sources(folder)
    assert any(bad.startswith(f"{name}:{line}: ") for bad in found), (name, line, found)


def test_t1_a_name_joined_to_an_alias_of_the_folder_is_refused(tmp_path: Path) -> None:
    """T1, rule (a)."""
    code = 'def _planted(top):\n    folder = top / STATE_DIR\n    return folder / "x"  # planted\n'
    refuses(tmp_path, "hyper_pr.py", code)


def test_t2_a_state_path_of_another_name_is_refused(tmp_path: Path) -> None:
    """T2, rule (b)."""
    code = 'def _planted(top):\n    return P._state_path(top, "extra")  # planted\n'
    refuses(tmp_path, "hyper_pr_check.py", code)


def test_t3_an_f_string_below_a_folder_of_a_reserved_stem_is_refused(tmp_path: Path) -> None:
    """T3, rule (c)."""
    code = 'EXTRA = f"{P.STATE_DIR}/lore.d/extra.json"  # planted\n'
    refuses(tmp_path, "hyper_pr_lore.py", code)


def test_t4_a_second_literal_of_the_folder_is_refused(tmp_path: Path) -> None:
    """T4, rule (d)."""
    code = (
        'OTHER = ".agents/state/pr"  # planted\n\n\n'
        'def _planted(top):\n    return top / OTHER / "x"\n'
    )
    refuses(tmp_path, "hyper_pr.py", code)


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
    # aliases: of the module, of a function, imported, of a whole name, of the parent
    'HERE = P.STATE_DIR\nEXTRA = f"{HERE}/extra.json"',
    'def f(top):\n    a = top / STATE_DIR\n    b = a\n    b /= "x"',
    'def f(top):\n    if (a := top / STATE_DIR):\n        return a / "x"',
    'from hyper_pr import STATE_DIR as HERE\nEXTRA = top / HERE / "x"',
    'EXTRA = f"{STATE}.bak"\nSTATE = f"{P.STATE_DIR}/{P.STATE_LORE}.json"',
    'def f(top):\n    a = top / STATE_DIR / "lore-tree"\n    return a.parent / "x"',
    # other things done with the folder
    'EXTRA = (top / STATE_DIR).joinpath("x")',
    'EXTRA = "{}/x".format(P.STATE_DIR)',
    "EXTRA = [P.STATE_DIR]",
    'EXTRA = str(top / STATE_DIR) + "/x"',
    # a message still names only reserved files
    'EXTRA = f"see {STATE_DIR}/extra.json now"',
    'EXTRA = f"see {STATE_DIR}/extra\u2026"',
    # `_state_path` by keyword, and a second literal with a name after it
    'EXTRA = _state_path(top, slug="extra")',
    'EXTRA = top / ".agents/state/pr/extra.json"',
    # a list is allowed for git's arguments only
    'EXTRA = "/".join([STATE_DIR, "x"])',
    'EXTRA = os.sep.join([STATE_DIR, "x"])',
    'def f(top):\n    return "/".join([str(top / STATE_DIR), "x"])',
    'subprocess.run(["touch", STATE_DIR, "x"])',
    # other spellings of the folder's literal
    'EXTRA = "./.agents/state/pr"',
    'EXTRA = b".agents/state/pr"',
    # bound where another function reads it
    'class C:\n    D = top / STATE_DIR\n\n    def f(self):\n        return self.D / "x"',
    'def f(top):\n    global G\n    G = top / STATE_DIR\n\ndef g():\n    return G / "x"',
    "def f(top):\n    a = 0\n\n    def g():\n        nonlocal a\n        a = top / STATE_DIR\n\n"
    '    g()\n    return a / "x"',
]


@pytest.mark.parametrize("line", MUTANT_LINES)
def test_t3_a_new_unreserved_use_turns_the_scan_red(line: str) -> None:
    """One added construction that no reserved name or slug form covers is found."""
    for name in SOURCES:
        mutant = read_source(name) + "\n" + line + "\n"
        assert Source(name, mutant).check()[0], (name, line)


@pytest.mark.parametrize(
    "line",
    [
        'OK = f"{P.STATE_DIR}/{P.STATE_CHECKS}.json"',
        'OK = f"{P.STATE_DIR}/{P.STATE_TREE}"',
        'OK = top / STATE_DIR / f"{slug}.{suffix}"',
        'OK = f"{STATE_DIR}/{slug}.md"',
        'OK = top / STATE_DIR / "lore.json"',
        "OK = top / P.STATE_DIR / P.STATE_TREE",
        'OK = f"see {STATE_DIR}/{slug}\u2026 (or {STATE_DIR}/{slug}.md)"',
        "OK = P._state_path(top, P.STATE_CHECKS)",
    ],
)
def test_t3_the_accepted_forms_stay_green(line: str) -> None:
    """The check is strict, not blind: a reserved constant, a reserved name and a slug pass."""
    assert Source("x.py", line + "\n").check()[0] == []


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
