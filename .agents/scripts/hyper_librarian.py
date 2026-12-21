#!/usr/bin/env python3
"""hyper_librarian.py: what a lore librarian pass reads, and the report it leaves.

CLI:
    hyper_librarian.py plan --tag <tag> [--full] [--selector symbols|files] [--again <row-id>]
                            [--budget <tokens> --row <row-id>]
    hyper_librarian.py plan --tag <tag> --place <id>... [--budget <tokens> --row <row-id>]
    hyper_librarian.py packet <id>...
    hyper_librarian.py check <verdicts.json> [--plan <plan.json>]
    hyper_librarian.py report --tag <tag> [--place <n>] <batch.json>...
                              [--override <ID>=<value> --override-reason <text>]...

It never writes a lore node, body, graph or index. It writes `.agents/state/librarian/<tag>/`
(the plan and merged verdicts) and, from `report` only, new files under `lore/librarian/`.

Selection. The last report is the newest `lore/librarian/*.json` that is not a place report; its
tag is the diff base. Without one (or with --full) every PROPOSED and CANON node is read.
Otherwise a node is read when it is new, its content, status or stale flag changed, it is newly
named in a `supersedes` or `relates_to`, or the release changed something it describes
(selector `symbols`: a function, class, shell function or heading it names, or an identifier it
quotes; selector `files`: any anchored file). Twenty nodes read longest ago are added. The rest
carry their last verdict.

Place mode (--place) reads only the named PROPOSED ids, to say where records written after a
pass fit. Its plan and report are `<tag>-place-<n>`; a node takes one place round per tag, and
a place report is never a later pass's base.

Exit codes: 0 ok, 1 a problem (over budget, refused, a check failure), 2 usage, 3 cannot tell.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

import _runtime
import hyper_ledger
from hyper_lore import (
    AUTONOMOUS_ENV,
    GRAPH_REL,
    ID_RE,
    USER_DECISION,
    VERDICT_REASONED,
    VERDICT_SELECTORS,
    VERDICT_VALUES,
    VERDICTS_SCHEMA,
    load_verdicts,
    node_map,
    page_shas,
    read_graph,
)

try:
    import yaml
except ImportError:  # main() calls _runtime.require_runtime() first, which reports it
    yaml = None  # type: ignore[assignment]

REFUSED_AUTONOMOUS = "refused: the librarian runs only for a person (HACF_AUTONOMOUS=1)"
PLAN_SCHEMA = "hacf.lore-librarian-plan/v1"
REPORT_DIR = "lore/librarian"
STATE_DIR = ".agents/state/librarian"
LOCAL_REL = ".agents/local/hacf.yml"
DRAFT_DIRS = (".agents/state/lore/remote", ".agents/state/lore/pending")
READ_STATUSES = ("PROPOSED", "CANON")
ROTATION = 20
NODE_TOKENS = 2480
BUDGETS = {"incremental": 150_000, "full": 450_000, "place": 150_000}
SUMMARY_MAX = 200
LABEL_MAX = 75  # an option label of the person's question row
LAPSES = "The rule lapses on retire until a replacement is approved."
LEAVE = ("Leave it for your lore session", "Skip it this release")
GIT_TIMEOUT = 120
TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ROW_RE = re.compile(r"qitem-[A-Za-z0-9-]{1,80}")

# the blast radius: what a record's body says against what a release changed
QUOTE_RE = re.compile(r"`([^`\n]{4,200})`")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{3,}$")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
SH_FN = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{")
MD_H = re.compile(r"^(#{1,6})\s+(.*\S)")


class Stop(Exception):
    """A run that ends here with one message and one exit code."""

    def __init__(self, code: int, message: str) -> None:
        """Keep the exit code beside the message."""
        super().__init__(message)
        self.code = code


def stop(code: int, message: str) -> NoReturn:
    """End the run with this exit code and message."""
    raise Stop(code, message)


# ---------------------------------------------------------------------------
# reading the repository
# ---------------------------------------------------------------------------


def git(top: Path, *args: str) -> str | None:
    """Run git in `top`; its stdout, or None when it fails."""
    try:
        done = subprocess.run(
            ["git", *args], cwd=top, capture_output=True, timeout=GIT_TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def repo_top() -> Path:
    """The work tree the caller stands in."""
    out = git(Path.cwd(), "rev-parse", "--show-toplevel")
    if out is None:
        stop(3, "cannot tell: not inside a git work tree")
    return Path(out.removesuffix("\n")).resolve()


def load_graph(top: Path) -> tuple[str, dict, dict[str, dict]]:
    """Return (graph text, graph, {id: node}); a node id that does not parse is refused."""
    try:
        text, data = read_graph(top)
    except Exception as exc:  # hyper_lore's own errors: the graph cannot be read
        stop(3, f"cannot tell: {exc}")
    if data is None:
        stop(3, f"cannot tell: no lore graph ({GRAPH_REL} missing)")
    index = node_map(data)
    for node_id in index:
        if not ID_RE.fullmatch(node_id):
            stop(3, f"cannot tell: {node_id!r} is not a lore id")
    return text, data, index


def id_key(node_id: str) -> tuple[str, int]:
    """Sort by prefix, then by number (not as text)."""
    prefix, _, number = node_id.partition("-")
    return (prefix, int(number)) if number.isdigit() else (node_id, 0)


def body_of(top: Path, node: dict) -> str:
    """The node's body exactly as the page reads it."""
    pointer = node.get("pointer")
    rel = pointer.get("path") if isinstance(pointer, dict) else None
    if isinstance(rel, str) and rel.startswith("lore/") and ".." not in rel.split("/"):
        path = top / rel
        if path.resolve() == path and path.is_file():
            try:
                return path.read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                pass
    stop(3, f"cannot tell: the body of {node.get('id')} cannot be read")


def sha256(data: bytes) -> str:
    """Hex sha256."""
    return hashlib.sha256(data).hexdigest()


def node_shas(top: Path, data: dict, index: dict[str, dict]) -> dict[str, str]:
    """Every PROPOSED and CANON node's content sha256.

    `page_shas` lists only what a review page shows (not current CANON nodes, nor members of a
    consolidated node), so the same hash of the body fills the rest.
    """
    shas = {
        node_id: sha256(body_of(top, node).encode("utf-8"))
        for node_id, node in index.items()
        if node.get("status") in READ_STATUSES
    }
    try:
        shas.update(page_shas(top, data))
    except Exception as exc:  # hyper_lore's own errors
        stop(3, f"cannot tell: {exc}")
    return shas


def text_list(value: Any) -> list[str]:
    """The strings of a list, or nothing."""
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def refs_of(node: dict) -> list[str]:
    """The ids a node names in supersedes and relates_to."""
    return sorted({*text_list(node.get("supersedes")), *text_list(node.get("relates_to"))})


def lore_hashes(top: Path) -> dict[str, str]:
    """The sha256 of the graph and of every file under lore/ except the librarian's own."""
    found: dict[str, str] = {}
    paths = [top / GRAPH_REL]
    for folder, dirs, files in os.walk(top / "lore"):
        here = Path(folder)
        if here == top / "lore" and "librarian" in dirs:
            dirs.remove("librarian")
        paths += [here / name for name in files]
        paths += [here / name for name in dirs if (here / name).is_symlink()]
    for path in paths:
        rel = path.relative_to(top).as_posix()
        if path.is_symlink():
            found[rel] = "link:" + os.readlink(path)
        elif path.is_file():
            found[rel] = sha256(path.read_bytes())
    return found


# ---------------------------------------------------------------------------
# signal b: the functions, classes, headings and identifiers a release changed
# ---------------------------------------------------------------------------


def quotes(body: str) -> set[str]:
    """The backticked strings of a body, six characters or more, that are not lore references."""
    found = (q.strip() for q in QUOTE_RE.findall(body))
    return {q for q in found if len(q) >= 6 and not q.startswith(("lore/", "ADR-", "STORY-"))}


def py_symbols(source: str, lines: set[int]) -> set[str]:
    """The names of the functions and classes around the changed lines."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return set()
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {
        n.name
        for n in ast.walk(tree)
        if isinstance(n, kinds)
        and any(n.lineno <= line <= (n.end_lineno or n.lineno) for line in lines)
    }


def text_symbols(path: str, source: str, lines: set[int]) -> set[str]:
    """The shell function or Markdown heading above each changed line."""
    if path.endswith(".sh"):
        pattern, group = SH_FN, 1
    elif path.endswith(".md"):
        pattern, group = MD_H, 2
    else:
        return set()
    found: set[str] = set()
    current = None
    for number, row in enumerate(source.split("\n"), 1):
        match = pattern.match(row)
        if match:
            current = match.group(group).strip("# ").strip()
        if number in lines and current:
            found.add(current)
    return found


def whole_word(word: str, text: str) -> bool:
    """Whether `word` stands in `text` as one identifier."""
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])", text) is not None


def mentions(body: str, symbol: str) -> bool:
    """Whether a body names a symbol; a heading counts only when long enough to be specific."""
    if IDENT_RE.match(symbol):
        return whole_word(symbol, body)
    return len(symbol) >= 12 and symbol.lower() in body.lower()


class Diff:
    """What changed between the last report's tag and this one."""

    def __init__(self, top: Path, base: str, tag: str) -> None:
        """List the changed paths; a tag git cannot resolve ends the run."""
        self.top, self.base, self.tag = top, base, tag
        for ref in (base, tag):
            if git(top, "rev-parse", "--verify", "-q", f"refs/tags/{ref}^{{commit}}") is None:
                stop(3, f"cannot tell: no tag {ref}")
        out = git(top, "diff", "--no-renames", "--name-only", "-z", self.old, self.new)
        if out is None:
            stop(3, "cannot tell: git diff failed")
        self.changed = sorted(p for p in out.split("\0") if p)
        self._seen: dict[str, tuple[set[str], str]] = {}

    @property
    def old(self) -> str:
        """The base tag as a ref."""
        return f"refs/tags/{self.base}"

    @property
    def new(self) -> str:
        """This tag as a ref."""
        return f"refs/tags/{self.tag}"

    def look(self, path: str) -> tuple[set[str], str]:
        """Return (symbols around the changed lines, the changed lines) of one path."""
        if path in self._seen:
            return self._seen[path]
        out = git(
            self.top,
            "diff",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "-U0",
            self.old,
            self.new,
            "--",
            f":(literal){path}",
        )
        if out is None:
            stop(3, f"cannot tell: git diff failed for {path}")
        old_lines: set[int] = set()
        new_lines: set[int] = set()
        removed: list[str] = []
        added: list[str] = []
        for line in out.split("\n"):
            hunk = HUNK_RE.match(line)
            if hunk:
                a, b = int(hunk.group(1)), int(hunk.group(2) or 1)
                c, d = int(hunk.group(3)), int(hunk.group(4) or 1)
                old_lines.update(range(a, a + b) if b else {a})
                new_lines.update(range(c, c + d) if d else {c})
            elif line.startswith("-") and not line.startswith("---"):
                removed.append(line[1:])
            elif line.startswith("+") and not line.startswith("+++"):
                added.append(line[1:])
        symbols: set[str] = set()
        for ref, lines in ((self.old, old_lines), (self.new, new_lines)):
            source = git(self.top, "show", f"{ref}:{path}")
            if source is None:  # the path is absent on that side
                continue
            if path.endswith(".py"):
                symbols |= py_symbols(source, lines)
            else:
                symbols |= text_symbols(path, source, lines)
        self._seen[path] = (symbols, "\n".join(removed + added))
        return self._seen[path]


def component_globs(top: Path, nodes: list[dict]) -> dict[str, list[str]]:
    """The ledger's `files` globs by component; asked only when a node anchors a component."""
    if not any(anchors(n, "components") for n in nodes):
        return {}
    try:
        _, ledger = hyper_ledger.load_ledger(top / hyper_ledger.LEDGER_REL)
    except (OSError, hyper_ledger.LedgerError) as exc:
        stop(3, f"cannot tell: the ledger does not load ({exc})")
    return {
        name: text_list(node.get("files")) for name, node in hyper_ledger.node_index(ledger).items()
    }


def anchors(node: dict, key: str) -> list[str]:
    """The node's `anchors.files` or `anchors.components`."""
    value = node.get("anchors")
    return text_list(value.get(key)) if isinstance(value, dict) else []


def release_reasons(
    diff: Diff, node: dict, body: str, globs: dict[str, list[str]], selector: str
) -> list[str]:
    """Why what the release changed can have made this record wrong."""
    patterns = anchors(node, "files")
    for component in anchors(node, "components"):
        patterns += globs.get(component, [])
    patterns = [p for p in patterns if hyper_ledger.glob_problem(p) is None]
    hits = [f for f in diff.changed if any(hyper_ledger.glob_match(p, f) for p in patterns)]
    if selector == "files":
        return [f"file {path}" for path in hits]
    found: list[str] = []
    quoted = {q.rstrip("()") for q in quotes(body)}
    idents = sorted(q for q in quoted if IDENT_RE.match(q))
    for path in hits:
        symbols, changed = diff.look(path)
        found += [f"symbol {path}:{name}" for name in sorted(symbols) if mentions(body, name)]
        found += [f"ident {path}:{name}" for name in idents if whole_word(name, changed)]
    return found


# ---------------------------------------------------------------------------
# the last report, the plan
# ---------------------------------------------------------------------------


def unique_object(pairs: list[tuple[str, Any]]) -> dict:
    """A JSON object that names no key twice."""
    found: dict = {}
    for key, value in pairs:
        if key in found:
            raise KeyError(key)
        found[key] = value
    return found


def read_json(path: Path, code: int) -> Any:
    """Parse a JSON file, refusing a duplicate key; `code` is the exit when it cannot."""
    try:
        return json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=unique_object)
    except KeyError as exc:
        stop(1, f"refused: {path.name} names {exc.args[0]!r} twice")
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        stop(code, f"{path.name} is not a readable UTF-8 JSON file")


def last_report(top: Path) -> dict | None:
    """The newest report that is not a place report (the one with the highest sequence)."""
    best = None
    for path in sorted((top / REPORT_DIR).glob("*.json")):
        doc = read_json(path, 3)
        if isinstance(doc, dict) and doc.get("mode") == "place":
            continue
        try:
            seq = int(doc["report"]["seq"])
            usable = isinstance(doc["report"]["state"], dict) and TAG_RE.fullmatch(doc["tag"])
            usable = usable and isinstance(doc["verdicts"], dict)
        except (KeyError, TypeError, ValueError):
            usable = False
        if not usable:
            stop(3, f"cannot tell: {REPORT_DIR}/{path.name} is not a librarian report")
        if best is None or seq > best["report"]["seq"]:
            best = doc
    return best


def chosen_selector(top: Path, flag: str | None) -> tuple[str, str]:
    """(selector, where it came from): the flag, else the project's setting, else symbols."""
    if flag:
        return flag, "--selector"
    path = top / LOCAL_REL
    if path.is_file():
        try:
            config = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            stop(3, f"cannot tell: {LOCAL_REL} does not load")
        block = config.get("librarian") if isinstance(config, dict) else None
        value = block.get("selector") if isinstance(block, dict) else None
        if value is not None:
            if value not in VERDICT_SELECTORS:
                stop(2, f"{LOCAL_REL}: librarian.selector is not symbols or files")
            return value, LOCAL_REL
    return "symbols", "default"


def fits(verdict: Any, status: str, index: dict[str, dict]) -> bool:
    """Whether a carried verdict still fits its node and names only nodes that exist."""
    if not isinstance(verdict, dict) or verdict.get("value") not in VERDICT_VALUES[status]:
        return False
    named = text_list(verdict.get("with"))
    if "successor" in verdict:
        named.append(verdict["successor"])
    return all(name in index for name in named)


def estimate(bodies: dict[str, str], ids: list[str]) -> int:
    """Tokens a pass over these nodes is expected to cost."""
    return sum(NODE_TOKENS + math.ceil(len(bodies[i]) / 4) for i in ids)


def build_plan(top: Path, args: argparse.Namespace) -> dict:
    """Select what to read and what to carry; write nothing."""
    text, data, index = load_graph(top)
    live = sorted((i for i, n in index.items() if n.get("status") in READ_STATUSES), key=id_key)
    previous = last_report(top)
    full = args.full or previous is None
    selector, source = chosen_selector(top, args.selector)
    shas = node_shas(top, data, index)
    bodies = {i: body_of(top, index[i]) for i in live}
    before = previous["report"]["state"] if previous else {}
    verdicts = previous["verdicts"] if previous else {}
    reasons: dict[str, list[str]] = {}

    def add(node_id: str, why: str) -> None:
        if node_id in bodies and why not in reasons.setdefault(node_id, []):
            reasons[node_id].append(why)

    if full:
        for node_id in live:
            add(node_id, "full")
    else:
        for node_id, node in sorted(index.items(), key=lambda item: id_key(item[0])):
            old = before.get(node_id, {})
            for target in refs_of(node):
                if target not in old.get("refs", []):
                    add(target, f"named in supersedes/relates_to of {node_id}")
        diff = Diff(top, previous["tag"], args.tag)
        globs = component_globs(top, [index[i] for i in live])
        for node_id in live:
            node, old = index[node_id], before.get(node_id)
            if old is None:
                add(node_id, "new")
                continue
            if old.get("sha") != shas[node_id]:
                add(node_id, "sha changed")
            if old.get("status") != node.get("status"):
                add(node_id, "status changed")
            if old.get("stale") != (node.get("stale") is True):
                add(node_id, "stale changed")
            for why in release_reasons(diff, node, bodies[node_id], globs, selector):
                add(node_id, why)
            if not reasons.get(node_id) and not fits(verdicts.get(node_id), node["status"], index):
                add(node_id, "no verdict to carry")
        rest = [i for i in live if not reasons.get(i)]
        rest.sort(key=lambda i: (before[i].get("read_seq", 0), id_key(i)))
        for node_id in rest[:ROTATION]:
            add(node_id, "rotation")

    read = {i: reasons[i] for i in live if reasons.get(i)}
    carried = {}
    for node_id in live:
        if node_id not in read:
            entry = dict(verdicts[node_id])
            entry.setdefault("carried_from", previous["tag"])
            carried[node_id] = entry
    dropped = [
        {
            "id": node_id,
            "reason": f"status {index[node_id].get('status')}"
            if node_id in index
            else "not in the graph (removed or renumbered)",
        }
        for node_id in sorted(verdicts)
        if node_id not in bodies
    ]
    seq = previous["report"]["seq"] + 1 if previous else 1
    state = {
        node_id: {
            "status": node.get("status"),
            "stale": node.get("stale") is True,
            "sha": shas.get(node_id),
            "refs": refs_of(node),
            "read_seq": seq if node_id in read else before.get(node_id, {}).get("read_seq", 0),
        }
        for node_id, node in index.items()
    }
    mode = "full" if full else "incremental"
    cost = estimate(bodies, list(read))
    budget = args.budget if args.budget is not None else BUDGETS[mode]
    return {
        "schema": PLAN_SCHEMA,
        "tag": args.tag,
        "base": previous["tag"] if previous else None,
        "mode": mode,
        "selector": selector,
        "selector_source": source,
        "graph_sha256": sha256(text.encode("utf-8")),
        "read": read,
        "carried": carried,
        "dropped": dropped,
        "estimate": cost,
        "budget": budget,
        "budget_row": args.row,
        "again_row": args.again,
        "over_budget": cost > budget,
        "seq": seq,
        "state": state,
        "lore_hashes": lore_hashes(top),
    }


def placed_already(top: Path, tag: str) -> dict[str, str]:
    """{id: report name} of every node a place report for this tag already holds."""
    held: dict[str, str] = {}
    for path in sorted((top / REPORT_DIR).glob("*.json")):
        if not re.fullmatch(rf"{re.escape(tag)}-place-\d+", path.stem):
            continue
        doc = read_json(path, 3)
        found = doc.get("verdicts") if isinstance(doc, dict) else None
        if not isinstance(found, dict):
            stop(3, f"cannot tell: {REPORT_DIR}/{path.name} is not a librarian report")
        for node_id in found:
            held.setdefault(node_id, path.stem)
    return held


def next_round(top: Path, tag: str) -> int:
    """The first place number with no report file."""
    number = 1
    while any(
        os.path.lexists(top / REPORT_DIR / f"{tag}-place-{number}.{suffix}")
        for suffix in ("json", "md")
    ):
        number += 1
    return number


def build_place_plan(top: Path, args: argparse.Namespace) -> dict:
    """Read exactly the named PROPOSED nodes and carry nothing; write nothing."""
    text, _, index = load_graph(top)
    ids = sorted(set(args.place), key=id_key)
    bad = [i for i in ids if index.get(i, {}).get("status") != "PROPOSED"]
    if bad:
        stop(2, f"--place takes PROPOSED ids only: {', '.join(bad)}")
    held = placed_already(top, args.tag)
    again = [f"{i} is in {held[i]}" for i in ids if i in held]
    if again:
        stop(1, f"refused: one place round per node and tag: {'; '.join(again)}")
    selector, source = chosen_selector(top, None)
    cost = estimate({i: body_of(top, index[i]) for i in ids}, ids)
    budget = args.budget if args.budget is not None else BUDGETS["place"]
    pairs = [
        f"{i} supersedes {old} (PROPOSED): name it in --place too, or {i} cannot be approve"
        for i in ids
        for old in text_list(index[i].get("supersedes"))
        if old not in ids and index.get(old, {}).get("status") == "PROPOSED"
    ]
    return {
        "schema": PLAN_SCHEMA,
        "tag": args.tag,
        "place": next_round(top, args.tag),
        "base": None,
        "mode": "place",
        "selector": selector,
        "selector_source": source,
        "graph_sha256": sha256(text.encode("utf-8")),
        "read": {i: ["place"] for i in ids},
        "carried": {},
        "dropped": [],
        "notes": pairs,
        "estimate": cost,
        "budget": budget,
        "budget_row": args.row,
        "again_row": None,
        "over_budget": cost > budget,
        "seq": 0,
        "state": {},
        "lore_hashes": lore_hashes(top),
    }


def own_dir(top: Path, rel: str) -> Path:
    """Make a folder of the librarian's own; refuse one reached through a symlink."""
    path = top / rel
    path.mkdir(parents=True, exist_ok=True)
    if path.resolve() != path:
        stop(1, f"refused: {rel} goes through a symlink")
    return path


def write_state(top: Path, tag: str, name: str, document: dict) -> Path:
    """Write one working file under the state folder, replacing an earlier one."""
    path = own_dir(top, f"{STATE_DIR}/{tag}") / name
    if path.is_symlink():
        path.unlink()
    path.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    return path


def cmd_plan(top: Path, args: argparse.Namespace) -> int:
    """`plan`: select, estimate, record the lore hashes."""
    if (args.budget is None) != (args.row is None):
        stop(2, "--budget and --row go together: the row is the person's approval of the budget")
    if args.budget is not None and args.budget <= 0:
        stop(2, "--budget must be a positive number of tokens")
    for flag, row in (("--again", args.again), ("--row", args.row)):
        if row is not None and not ROW_RE.fullmatch(row):
            stop(2, f"{flag} takes the person's row id (qitem-...)")
    if args.place:
        if args.full or args.selector or args.again:
            stop(2, "--place takes no --full, --selector or --again: it reads the named ids")
        plan = build_place_plan(top, args)
        folder = f"{args.tag}-place-{plan['place']}"
    else:
        if (top / REPORT_DIR / f"{args.tag}.json").exists() and args.again is None:
            stop(1, f"refused: {REPORT_DIR}/{args.tag}.json exists; --again needs the person's row")
        plan = build_plan(top, args)
        folder = args.tag
    path = write_state(top, folder, "plan.json", plan)
    print(f"plan: {path.relative_to(top).as_posix()}")
    print(f"mode {plan['mode']}, selector {plan['selector']} ({plan['selector_source']})")
    for node_id, why in plan["read"].items():
        print(f"  read {node_id}: {'; '.join(why)}")
    for row in plan["dropped"]:
        print(f"  dropped {row['id']}: {row['reason']}")
    for note in plan.get("notes", []):
        print(f"  note: {note}")
    print(f"read {len(plan['read'])}, carried {len(plan['carried'])}")
    print(f"estimate {plan['estimate']} tokens, budget {plan['budget']}")
    if plan["over_budget"]:
        print(
            f"over budget: {plan['estimate']} > {plan['budget']}; "
            "the lead asks the person (no node is dropped)"
        )
        return 1
    return 0


# ---------------------------------------------------------------------------
# packet
# ---------------------------------------------------------------------------


def summary_of(body: str) -> str:
    """The first sentence of `## Decision`, else of the first paragraph, cut to 200 characters."""
    lines = body.split("\n")
    if lines and lines[0].strip() == "---":
        ends = [i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"]
        lines = lines[ends[0] + 1 :] if ends else lines
    if "## Decision" in [line.rstrip() for line in lines]:
        lines = lines[[line.rstrip() for line in lines].index("## Decision") + 1 :]
    paragraph: list[str] = []
    for line in lines:
        text = line.strip()
        if text and not text.startswith(("#", "<!--")):
            paragraph.append(text)
        elif paragraph:
            break
    joined = " ".join(" ".join(paragraph).split())
    sentence = re.match(r".*?[.!?](?=\s|$)", joined)
    return (sentence.group(0) if sentence else joined)[:SUMMARY_MAX]


def cmd_packet(top: Path, args: argparse.Namespace) -> int:
    """`packet`: what a fresh subagent is given about its nodes, and every CANON rule."""
    _, data, index = load_graph(top)
    unknown = [i for i in args.ids if i not in index]
    if unknown:
        stop(1, f"refused: not in the graph: {', '.join(unknown)}")
    shas = node_shas(top, data, index)
    nodes = []
    for node_id in args.ids:
        node = index[node_id]
        body = body_of(top, node)
        nodes.append(
            {
                "id": node_id,
                "type": node.get("type"),
                "status": node.get("status"),
                "title": node.get("title"),
                "origin": node.get("origin"),
                "stale": node.get("stale") is True,
                "body": body,
                "anchors": node.get("anchors"),
                "relates_to": text_list(node.get("relates_to")),
                "supersedes": text_list(node.get("supersedes")),
                "sha": shas.get(node_id, sha256(body.encode("utf-8"))),
            }
        )
    canon = [
        {"id": i, "title": n.get("title"), "summary": summary_of(body_of(top, n))}
        for i, n in sorted(index.items(), key=lambda item: id_key(item[0]))
        if n.get("status") == "CANON"
    ]
    print(json.dumps({"nodes": nodes, "canon": canon}, indent=1, default=str))
    return 0


# ---------------------------------------------------------------------------
# check, report
# ---------------------------------------------------------------------------


def read_plan(path: Path) -> dict:
    """A plan this script wrote."""
    plan = read_json(path, 2)
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        stop(2, f"{path.name} is not a librarian plan")
    return plan


def place_problems(doc: dict, verdicts: dict, plan: dict | None) -> list[str]:
    """A place file holds a verdict for exactly the place ids."""
    if plan is not None:
        ids = set(plan["read"])
    else:
        report = doc.get("report")
        named = report.get("read") if isinstance(report, dict) else None
        if not isinstance(named, dict) or not named:
            return ["a place file that does not name its ids is checked with --plan"]
        ids = set(named)
    return [f"{i}: a place id with no verdict" for i in sorted(ids - set(verdicts), key=id_key)] + [
        f"{i}: not one of the place ids" for i in sorted(set(verdicts) - ids, key=id_key)
    ]


def store_problems(top: Path, path: Path, plan: dict | None) -> list[str]:
    """The schema's own refusal, else every whole-store rule the file breaks."""
    doc = read_json(path, 1)  # a duplicate id
    _, data, index = load_graph(top)
    shas = node_shas(top, data, index)
    try:
        verdicts = load_verdicts(str(path), data, shas)
    except Exception as exc:  # hyper_lore's refusal
        return [str(exc)]
    if (plan if plan is not None else doc).get("mode") == "place":
        problems = place_problems(doc, verdicts, plan)
    else:
        problems = [
            f"{node_id}: a {node.get('status')} node has no verdict"
            for node_id, node in sorted(index.items(), key=lambda item: id_key(item[0]))
            if node.get("status") in READ_STATUSES and node_id not in verdicts
        ]
    read = {i for i, v in verdicts.items() if "carried_from" not in v.entry}
    problems += [
        f"{i}: the verdict's sha is not the node's current one"
        for i in sorted(read, key=id_key)
        if not verdicts[i].current
    ]
    problems += [
        f"{i}: supersede needs successor"
        for i in sorted(verdicts, key=id_key)
        if verdicts[i].entry["value"] == "supersede" and "successor" not in verdicts[i].entry
    ]
    if plan is not None:
        for name, got in (("read", read), ("carried", set(verdicts) - read)):
            want = set(plan[name])
            if got != want:
                difference = ", ".join(sorted(got ^ want, key=id_key))
                problems.append(f"the {name} set differs from the plan's: {difference}")
    return problems


def cmd_check(top: Path, args: argparse.Namespace) -> int:
    """`check`: the schema and the whole-store rules."""
    plan = read_plan(Path(args.plan)) if args.plan else None
    problems = store_problems(top, Path(args.verdicts), plan)
    for problem in problems:
        print(problem)
    if not problems:
        print("check: ok")
    return 1 if problems else 0


def merge_batches(plan: dict, paths: list[str]) -> tuple[dict, list[dict]]:
    """The batch verdicts, unchanged, and each file's name and sha256."""
    merged: dict = {}
    batches = []
    for name in paths:
        path = Path(name)
        doc = read_json(path, 1)
        found = doc.get("verdicts") if isinstance(doc, dict) else None
        if not isinstance(found, dict) or set(doc) != {"verdicts"}:
            stop(1, f'refused: {path.name} is not {{"verdicts": {{...}}}}')
        for node_id, entry in found.items():
            if node_id not in plan["read"]:
                stop(1, f"refused: {path.name}: {node_id} is not in the plan's read set")
            if node_id in merged:
                stop(1, f"refused: {node_id} is in two batch files")
            if isinstance(entry, dict) and "carried_from" in entry:
                stop(1, f"refused: {path.name}: {node_id}: only the plan carries a verdict")
            merged[node_id] = entry
        batches.append({"name": path.name, "sha256": sha256(path.read_bytes())})
    return merged, batches


def override(verdicts: dict, pairs: list[tuple[str, str]], index: dict) -> list[dict]:
    """Apply the lead's (change, reason) pairs; return what each one was and became."""
    done = []
    for pair, reason in pairs:
        node_id, _, value = pair.partition("=")
        entry = verdicts.get(node_id)
        if not isinstance(entry, dict):
            stop(1, f"refused: override: no verdict for {node_id}")
        changed = {k: entry[k] for k in ("sha", "evidence", "with", "carried_from") if k in entry}
        changed["value"] = value
        if value == "approve":
            if "draft" not in entry:
                stop(1, f"refused: override: {node_id} has no draft, and an override writes none")
            changed["draft"] = entry["draft"]
        if value in VERDICT_REASONED:
            changed["reason"] = reason
        if value == "wait":
            changed["missing"] = reason
        if value in ("obsolete", "supersede", "replace"):
            successors = [
                i
                for i, v in verdicts.items()
                if isinstance(v, dict)
                and v.get("value") == "approve"
                and node_id in text_list(index.get(i, {}).get("supersedes"))
            ]
            if "successor" in entry:
                changed["successor"] = entry["successor"]
            elif len(successors) == 1:
                changed["successor"] = successors[0]
        verdicts[node_id] = changed
        done.append({"id": node_id, "from": entry.get("value"), "to": value, "reason": reason})
    return done


def stored_drafts(top: Path) -> dict[str, list[str]]:
    """The drafts a review page or a pending approval holds today, by node id."""
    found: dict[str, list[str]] = {}
    for folder in DRAFT_DIRS:
        for path in sorted((top / folder).glob("*.json")):
            try:
                doc = json.loads(path.read_bytes().decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError, RecursionError):
                continue
            if not isinstance(doc, dict):
                continue
            if path.name.endswith(".manifest.json") and isinstance(doc.get("drafts"), dict):
                ids = list(doc["drafts"])
            else:
                ids = [doc.get("node_id") or path.stem] if "draft" in doc else []
            for node_id in ids:
                found.setdefault(node_id, []).append(f"{folder}/{path.name}")
    return found


def successors(verdicts: dict, index: dict) -> tuple[list, list, dict]:
    """Sort the CANON `supersede` values into (commands, approve first, {id: why neither}).

    A command is listed only where `approval-request --supersede-by` would accept it; the
    verdict already says the node is CANON.
    """
    commands: list[tuple[str, str]] = []
    first: list[tuple[str, str]] = []
    refused: dict[str, str] = {}
    for node_id in sorted(verdicts, key=id_key):
        if verdicts[node_id]["value"] != "supersede":
            continue
        new = verdicts[node_id]["successor"]
        status = index[new].get("status")
        why = None
        if index[node_id].get("origin") == USER_DECISION:
            why = "it is a user decision; it is never superseded"
        elif new == node_id:
            why = "it names itself as successor"
        elif status not in READ_STATUSES:
            why = f"{new} is {status}"
        elif node_id not in text_list(index[new].get("supersedes")):
            why = f"{new} does not list it in supersedes"
        elif status == "PROPOSED" and verdicts[new]["value"] != "approve":
            why = f"{new} is PROPOSED and its value is {verdicts[new]['value']}, not approve"
        if why:
            refused[node_id] = f"supersede by {new} was left out: {why}"
        elif status == "CANON":
            commands.append((node_id, new))
        else:
            first.append((node_id, new))
    return commands, first, refused


def option(letter: str, text: str, recommended: bool) -> list[str]:
    """One option of an issue; a label over the limit is cut at a word and then given in full."""
    label = text
    if len(text) > LABEL_MAX:
        head = text[: LABEL_MAX + 1]
        label = head.rsplit(" ", 1)[0] if " " in head else text[:LABEL_MAX]
    mark = " (Recommended)" if recommended else ""
    lines = [f"   - {letter}{mark}: {label}"]
    return lines if label == text else [*lines, f"     In full: {text}"]


def decided_targets(node_id: str, index: dict) -> list[str]:
    """The user decisions approving this node would supersede."""
    return [
        t
        for t in text_list(index[node_id].get("supersedes"))
        if index.get(t, {}).get("origin") == USER_DECISION
        and index[t].get("status") in READ_STATUSES
    ]


def issues(verdicts: dict, index: dict, refused: dict) -> list[str]:
    """The numbered items of the row the lead pastes to the person."""
    found: list[tuple[str, str, str]] = []  # (item text, option A (recommended), option B)

    def titled(node_id: str) -> str:
        return f"{node_id} ({' '.join(str(index[node_id].get('title')).split())})"

    conflicts: set[tuple[str, ...]] = set()
    for node_id in sorted(verdicts, key=id_key):
        entry = verdicts[node_id]
        value = entry["value"]
        targets = decided_targets(node_id, index) if value in ("approve", "wait") else []
        if targets:
            what = f"needs your call: approving it would supersede {', '.join(targets)}"
            found.append((f"{titled(node_id)}: {what} (your decision)", *LEAVE))
        elif value == "wait":
            found.append(
                (
                    f"{titled(node_id)}: missing: {entry['missing']}",
                    "Wait for it (stays PROPOSED)",
                    "Decide it now on the next page",
                )
            )
        elif value == "replace":
            found.append(
                (
                    f"{titled(node_id)}: replace: {entry['reason']}",
                    f"Have a replacement for {node_id} written; {node_id} stays binding",
                    f"Keep {node_id} as written",
                )
            )
        elif value == "retire":
            found.append(
                (
                    f"{titled(node_id)}: retire: {entry['reason']} {LAPSES}",
                    f"Have a replacement written first; {node_id} stays binding",
                    f"Retire {node_id} in your lore session now",
                )
            )
        if node_id in refused:
            found.append((f"{titled(node_id)}: {refused[node_id]}", *LEAVE))
        ids = tuple(sorted({node_id, *text_list(entry.get("with"))}, key=id_key))
        if len(ids) > 1 and ids not in conflicts:
            conflicts.add(ids)
            named = ", ".join(ids)
            found.append(
                (
                    f"{named}: they conflict",
                    f"Decide {named} together on one page",
                    "Decide each on its own",
                )
            )
    lines: list[str] = []
    for number, (text, first, second) in enumerate(found, 1):
        lines += [f"{number}. {text}", *option("A", first, True), *option("B", second, False)]
    return lines


def page_command(rel: str, doc: dict) -> str:
    """The review page's command; a place round's page holds only its own ids."""
    command = f"python3 .agents/scripts/hyper_lore.py review-page --remote --verdicts {rel}"
    if doc["mode"] == "place":
        command += "".join(f" --only {node_id}" for node_id in doc["verdicts"])
    return command


def markdown(tag: str, rel: str, doc: dict, index: dict, drafts: dict) -> str:
    """The report a person reads."""
    verdicts = doc["verdicts"]
    lines = [f"# Lore librarian report: {tag}", ""]
    lines += ["The librarian decides nothing: no record was changed and no command was run.", ""]
    lines += ["## Counts", ""]
    lines += [f"- {value}: {count}" for value, count in doc["report"]["counts"].items()]
    lines += ["", "## A stored draft, but not recommended for approval", ""]
    rows = [
        f"- {i}: {verdicts[i]['value']} (draft in {drafts[i][-1]})"
        for i in sorted(drafts, key=id_key)
        if i in verdicts and verdicts[i]["value"] != "approve"
    ]
    lines += rows or ["- none"]
    commands, first, refused = successors(verdicts, index)
    found = issues(verdicts, index, refused)
    if doc["mode"] == "place":  # raised with the next pass, so no options to paste
        lines += ["", "## For the next release", ""]
        lines += [line for line in found if not line.startswith(" ")] or ["- none"]
    else:
        lines += ["", "## Issues for the person", ""]
        lines += found or ["- none"]
    lines += ["", "## Run in your lore session", ""]
    terminal: list[str] = []
    for old, new in commands:
        terminal += [
            f"    python3 .agents/scripts/hyper_lore.py approval-request {old}"
            f" --supersede-by {new}",
            f"    then /hyper-lore-approve's Supersede step for {old} (by {new})",
        ]
    lines += terminal or ["- none"]
    lines += ["", "## Approve the successor first", ""]
    lines += [f"- {new} (approving it supersedes {old})" for old, new in first] or ["- none"]
    lines += [
        "",
        "## Next",
        "",
        "The review page:",
        "",
        f"    {page_command(rel, doc)}",
        "",
        "Commit this report in one commit that touches only `lore/librarian/`.",
        "",
    ]
    return "\n".join(lines)


def cmd_report(top: Path, args: argparse.Namespace) -> int:
    """`report`: guard the lore, merge the batches, check, then write the two new files."""
    changes, reasons = args.override or [], args.override_reason or []
    if len(changes) != len(reasons):
        stop(2, "--override and --override-reason go together: one reason for each override")
    if any(not r.strip() or r.splitlines() != [r] or len(r) > SUMMARY_MAX for r in reasons):
        stop(2, f"--override-reason is one line of at most {SUMMARY_MAX} characters")
    folder_name = args.tag if args.place is None else f"{args.tag}-place-{args.place}"
    path = top / STATE_DIR / folder_name / "plan.json"
    if not path.is_file():
        stop(2, f"no plan for {folder_name}: run plan first")
    plan = read_plan(path)
    if plan["tag"] != args.tag or plan.get("place") != args.place:
        stop(2, f"the plan is for {plan['tag']}")
    now = lore_hashes(top)
    moved = sorted(
        rel for rel in {*now, *plan["lore_hashes"]} if now.get(rel) != plan["lore_hashes"].get(rel)
    )
    if moved:
        stop(1, "refused: the lore changed since plan:\n" + "\n".join(f"  {m}" for m in moved))
    if plan["over_budget"]:
        stop(1, "refused: the plan is over budget; the lead asks the person")
    name = folder_name
    if plan["again_row"]:
        number = 1
        while (top / REPORT_DIR / f"{args.tag}-again-{number}.json").exists():
            number += 1
        name = f"{args.tag}-again-{number}"
    for suffix in ("json", "md"):
        if os.path.lexists(top / REPORT_DIR / f"{name}.{suffix}"):
            stop(1, f"refused: {REPORT_DIR}/{name}.{suffix} exists; a report is never replaced")
    _, _, index = load_graph(top)
    verdicts, batches = merge_batches(plan, args.batches)
    verdicts.update(plan["carried"])
    overrides = override(verdicts, list(zip(changes, reasons, strict=True)), index)
    counts: dict[str, int] = {}
    for entry in verdicts.values():
        value = entry.get("value") if isinstance(entry, dict) else None
        counts[str(value)] = counts.get(str(value), 0) + 1
    document = {
        "schema": VERDICTS_SCHEMA,
        "tag": args.tag,
        "mode": plan["mode"],
        "selector": plan["selector"],
        "graph_sha256": plan["graph_sha256"],
        "verdicts": {i: verdicts[i] for i in sorted(verdicts, key=id_key)},
        "report": {
            "counts": dict(sorted(counts.items())),
            "base": plan["base"],
            "selector_source": plan["selector_source"],
            "read": plan["read"],
            "dropped": plan["dropped"],
            "estimate": plan["estimate"],
            "budget": plan["budget"],
            "budget_row": plan["budget_row"],
            "again_row": plan["again_row"],
            "batches": batches,
            "overrides": overrides,
            "subagents_told_not_to_read": f"{REPORT_DIR}/",
            "seq": plan["seq"],
            "state": plan["state"],
        },
    }
    merged = write_state(top, folder_name, "merged.json", document)
    problems = store_problems(top, merged, plan)
    if problems:
        for problem in problems:
            print(problem)
        return 1
    folder = own_dir(top, REPORT_DIR)
    rel = f"{REPORT_DIR}/{name}.json"
    text = markdown(args.tag, rel, document, index, stored_drafts(top))
    with open(folder / f"{name}.json", "x", encoding="utf-8") as handle:
        handle.write(json.dumps(document, indent=1) + "\n")
    with open(folder / f"{name}.md", "x", encoding="utf-8") as handle:
        handle.write(text)
    print(f"report: {REPORT_DIR}/{name}.md")
    print(f"verdicts: {rel}")
    print(f"page: {page_command(rel, document)}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def tag_name(value: str) -> str:
    """A tag that is also a safe file name."""
    if not TAG_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("not a tag name the librarian can use")
    return value


def build_parser() -> argparse.ArgumentParser:
    """The four subcommands."""
    parser = argparse.ArgumentParser(prog="hyper_librarian.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="select the nodes to read and estimate the cost")
    plan.add_argument("--tag", required=True, type=tag_name)
    plan.add_argument("--full", action="store_true")
    plan.add_argument("--place", nargs="+", metavar="ID", help="read only these PROPOSED nodes")
    plan.add_argument("--selector", choices=VERDICT_SELECTORS)
    plan.add_argument("--again", help="the person's row id for a second pass on one tag")
    plan.add_argument("--budget", type=int)
    plan.add_argument("--row", help="the person's row id that allows --budget")
    plan.set_defaults(run=cmd_plan)
    packet = sub.add_parser("packet", help="print what a subagent is given about some nodes")
    packet.add_argument("ids", nargs="+")
    packet.set_defaults(run=cmd_packet)
    check = sub.add_parser("check", help="check a verdict file against the whole store")
    check.add_argument("verdicts")
    check.add_argument("--plan")
    check.set_defaults(run=cmd_check)
    report = sub.add_parser("report", help="merge the batches and write the report")
    report.add_argument("--tag", required=True, type=tag_name)
    report.add_argument("batches", nargs="+")
    report.add_argument("--place", type=int, metavar="N", help="report place round N")
    report.add_argument("--override", action="append")
    report.add_argument("--override-reason", action="append")
    report.set_defaults(run=cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand."""
    _runtime.require_runtime()
    args = build_parser().parse_args(argv)
    if os.environ.get(AUTONOMOUS_ENV, "") not in ("", "0"):
        print(REFUSED_AUTONOMOUS, file=sys.stderr)
        return 2
    try:
        return args.run(repo_top(), args)
    except Stop as exc:
        print(exc, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
