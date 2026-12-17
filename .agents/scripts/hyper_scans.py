#!/usr/bin/env python3
"""hyper_scans.py: checks that run before work lands, local and offline (v0.6.18).

One module holds each rule's source. This slice holds the credential shapes and the one walker
over the added lines of a diff, which the engine's scope gate and `hyper_pr.py check` use. The
subcommand `secrets` scans a staged diff, a range or the whole tracked tree. The subcommand
`home-paths` looks for this machine's home path (the pre-commit hook runs it on the staged diff,
in a clone that sets `hacf.homePaths`). The subcommand `licences` judges each package of `uv.lock`
by the licence its installed METADATA declares, against the one safe list, and installs nothing.
The subcommand `migrations` finds destructive SQL on the added lines of the files a project names.

Exit codes: 0 clean, 1 found, 3 cannot tell, 2 usage. It never prints a matched value, only a
file, a line and the rule's label. Python 3.10, standard library only (`licences` also needs PyYAML,
through `hyper_licences`, and says so with exit 3 when it is missing).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

EXIT_CLEAN, EXIT_FOUND, EXIT_USAGE, EXIT_UNKNOWN = 0, 1, 2, 3
TIMEOUT = 600  # seconds for one git call

# R20.4: shapes the scan looks for on the added lines of a slice diff (never printed). These are the
# engine's own, moved here byte for byte.
CORE_SHAPES = (
    ("an AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a PEM private-key header", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("an Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,})")),
)

# The wider set: each row is the format its issuer publishes, with the page and the date it was
# read. A row without a page is not written (slice 02, FILL-1).
WIDE_SHAPES = CORE_SHAPES + (
    # PyPI API token: "a prefix (`pypi`), a separator (`-`) and a string representing a Macaroon
    # `base64` serialized", "not shorter than 85 characters".
    # https://docs.pypi.org/api/secrets/ (read 2026-12-16).
    ("PyPI API token", re.compile(r"\bpypi-[A-Za-z0-9_-]{85,}")),
)

SETS = {"core": CORE_SHAPES, "wide": WIDE_SHAPES}
SETS_DEFAULT = "wide"

# The generic Linux and macOS home roots, built from fragments so this file holds neither. The one
# source: `dev/release_export.py` builds its strict literals from it, and a test pins the copy in
# `hacf-payload-scan.py` equal to it.
HOME_ROOTS = ("/" + "home/", "/" + "Users/")
HOME_LABEL = "this machine's home path"
# What may follow a home path: the end of the line, or a character a login name cannot hold.
_NAME_END = r"(?![A-Za-z0-9._-])"

# The options a scan of a diff uses: the engine's own, with both prefixes named, and `--text` so a
# `-diff` attribute cannot turn a file's lines into "Binary files differ".
DIFF_OPTIONS = (
    "-c",
    "core.quotePath=false",
    "diff",
    "--no-renames",
    "--no-ext-diff",
    "--no-textconv",
    "--no-color",
    "--text",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "-U0",
)

_C_ESCAPES = {b"a": 7, b"b": 8, b"t": 9, b"n": 10, b"v": 11, b"f": 12, b"r": 13}
_UNREADABLE = "(unreadable path)"


class CannotTell(Exception):
    """A scan that could not be made: git said no, or there is no repository."""


def diff_path(spec: str) -> str | None:
    """Return the path of a diff `+++` header (b/ stripped, C-quoting decoded), or None."""
    spec = spec.rstrip("\t")  # git ends a name holding a space with a tab
    if len(spec) >= 2 and spec[0] == spec[-1] == '"':

        def unescape(match: re.Match) -> bytes:
            code = match.group(1)
            if len(code) == 3:
                return bytes([int(code, 8) & 0xFF])
            return bytes([_C_ESCAPES[code]]) if code in _C_ESCAPES else code

        raw = re.sub(rb"\\([0-7]{3}|.)", unescape, spec[1:-1].encode("utf-8"))
        spec = raw.decode("utf-8", errors="replace")
    if spec.startswith("b/"):
        return spec[2:]
    return None if spec == "/dev/null" else spec


def added_lines(diff: str) -> Iterator[tuple[str, int, str]]:
    """Yield `(path, line number, text)` for each added line of a `-U0` diff.

    The diff is split at a newline only (B64): `str.splitlines` also splits at a carriage return,
    a vertical tab, a form feed, `x1c` to `x1e`, `x85`, U+2028 and U+2029, which cut an added line
    in two and hid a shape after them. A carriage return that ends a line (a CRLF file) is dropped;
    one inside a line stays. A `+++` name git quotes is decoded, and a name that cannot be read is
    `(unreadable path)`. A `+++` header is read only outside a hunk, whose length the `@@` line
    gives (B85): an added line that reads `++ text` is `+++ text` in the diff, not a file name.
    """
    path, number = _UNREADABLE, 0
    old_left = new_left = 0  # lines of the current hunk not yet read, from its `@@ -a,b +c,d @@`
    for line in diff.split("\n"):
        if old_left > 0 or new_left > 0:  # inside a hunk: a line is body whatever it starts with
            if line.startswith("+"):
                new_left -= 1
                yield path, number, line[1:-1] if line.endswith("\r") else line[1:]
                number += 1
            elif line.startswith("-"):
                old_left -= 1
            elif line.startswith(" "):
                old_left -= 1
                new_left -= 1
                number += 1
            continue  # `\ No newline at end of file` and anything else counts for neither side
        if line.startswith("+++ "):  # a header is read only outside a hunk (B85)
            path = diff_path(line.rstrip("\r")[4:]) or _UNREADABLE
        elif line.startswith("@@"):
            match = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if match:
                old_left = 1 if match.group(1) is None else int(match.group(1))
                number = int(match.group(2))
                new_left = 1 if match.group(3) is None else int(match.group(3))
            else:
                number = 0


Hit = tuple[str, int, str]  # file, line, the shape's label


def diff_hits(diff: str, shapes=CORE_SHAPES) -> list[Hit]:
    """Each credential shape on an added line of a -U0 diff, as (file, line, label)."""
    return [
        (path, number, label)
        for path, number, text in added_lines(diff)
        for label, rx in shapes
        if rx.search(text)
    ]


def credential_hits(diff: str, shapes=CORE_SHAPES) -> list[str]:
    """Return '<file>:<line>: <shape>' per credential shape on an added line of a -U0 diff.

    The report never holds the matched value (R20.4).
    """
    return [f"{path}:{number}: {label}" for path, number, label in diff_hits(diff, shapes)]


def text_hits(path: str, data: bytes, shapes=CORE_SHAPES) -> list[Hit]:
    """Each shape on each line of a file's bytes, as (file, line, label).

    The bytes are read as text with `surrogateescape`, so a binary file is scanned too, and split
    at a newline only, as `added_lines` does.
    """
    hits: list[Hit] = []
    for number, line in enumerate(data.decode("utf-8", "surrogateescape").split("\n"), start=1):
        hits += [(path, number, label) for label, rx in shapes if rx.search(line)]
    return hits


def safe(text: str) -> str:
    """A name or a line that is safe to print: no control character, no line separator."""
    clean = text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return "".join(c if c.isprintable() else "?" for c in clean)


def _git(top: Path, *args: str, stdin: bytes | None = None) -> bytes:
    """Run git in `top`; the output bytes, or `CannotTell`."""
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=top,
            input=stdin,
            capture_output=True,
            check=False,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise CannotTell(f"git could not run ({type(exc).__name__})") from None
    if done.returncode != 0:
        reason = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no message"]
        raise CannotTell(f"git {args[0]} failed: {safe(reason[0])}")
    return done.stdout


def _top() -> Path:
    """The top of the work tree the command runs in."""
    return Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip())


def scan_diff(top: Path, args: list[str], shapes, renames: bool = False) -> list[Hit]:
    """Hits on the added lines of `git diff <args>`, with the safe diff options.

    `renames` says `-M` in place of `--no-renames`, so a file moved with no edit adds no line; it is
    explicit, so `diff.renames` in the repository's config cannot change what is read.
    """
    options = tuple("-M" if renames and opt == "--no-renames" else opt for opt in DIFF_OPTIONS)
    text = _git(top, *options, *args, "--").decode("utf-8", "replace")
    return diff_hits(text, shapes)


def scan_head(top: Path, shapes) -> list[Hit]:
    """Hits in every tracked file's blob at HEAD, read by object id."""
    listed = _git(top, "ls-tree", "-r", "-z", "HEAD").split(b"\0")
    entries = []
    for row in filter(None, listed):
        meta, _, name = row.partition(b"\t")
        _mode, kind, oid = meta.decode("ascii", "replace").split(" ")
        if kind == "blob":
            entries.append((name.decode("utf-8", "surrogateescape"), oid))
    if not entries:
        return []
    asked = "".join(f"{oid}\n" for _, oid in entries).encode("ascii")
    out = _git(top, "cat-file", "--batch", stdin=asked)
    hits: list[Hit] = []
    at = 0
    for name, oid in entries:
        end = out.index(b"\n", at)
        head = out[at:end].split(b" ")
        if len(head) != 3 or head[0].decode("ascii", "replace") != oid:
            raise CannotTell(f"git cat-file did not read {oid[:12]}")
        size = int(head[2])
        hits += text_hits(name, out[end + 1 : end + 1 + size], shapes)
        at = end + 1 + size + 1
    return hits


def scan_worktree(top: Path, shapes) -> list[Hit]:
    """Hits in the tracked files as they are on disk; a tracked file that is gone is skipped."""
    hits: list[Hit] = []
    for raw in filter(None, _git(top, "ls-files", "-z").split(b"\0")):
        name = raw.decode("utf-8", "surrogateescape")
        path = top / name
        try:
            if path.is_symlink():
                data = str(path.readlink()).encode("utf-8", "surrogateescape")
            elif path.is_file():
                data = path.read_bytes()
            else:
                continue
        except OSError:
            continue
        hits += text_hits(name, data, shapes)
    return hits


def _collect(ns: argparse.Namespace, top: Path, shapes, renames: bool) -> tuple[str, list[Hit]]:
    """The scan `ns` asks for: its mode's name and its hits. A bad `--range` is `ValueError`."""
    if ns.staged:
        return "staged", scan_diff(top, ["--cached"], shapes, renames)
    if ns.range:
        first, dots, last = ns.range.partition("..")
        if not dots or not first or not last or "-" in (first[0], last[0]):
            raise ValueError(f"--range wants a..b, not {safe(ns.range)}")
        return "range", scan_diff(top, [first, last], shapes, renames)
    if ns.tree == "head":
        return "tree head", scan_head(top, shapes)
    return "tree worktree", scan_worktree(top, shapes)


def _report(ns: argparse.Namespace, name: str, mode: str, hits: list[Hit], extra: dict) -> int:
    """Print the hits (file, line, label; never the text) and return the exit code."""
    hits = [(safe(path), number, label) for path, number, label in hits]
    if ns.json:
        rows = [{"file": path, "line": number, "label": label} for path, number, label in hits]
        print(json.dumps({**extra, "mode": mode, "hits": rows}, indent=2))
    else:
        for path, number, label in hits:
            print(f"{path}:{number}: {label}")
        shown = f"{name} ({extra['set']}, {mode})" if "set" in extra else f"{name} ({mode})"
        print(f"{shown}: {len(hits)} hit(s)", file=sys.stderr)
    return EXIT_FOUND if hits else EXIT_CLEAN


def cmd_secrets(ns: argparse.Namespace) -> int:
    """`secrets`: scan added lines or the tree; print file, line and label, never the value."""
    try:
        mode, hits = _collect(ns, _top(), SETS[ns.set], renames=False)
    except ValueError as exc:
        print(f"hyper_scans: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except CannotTell as exc:
        print(f"hyper_scans: cannot tell: {exc}", file=sys.stderr)
        return EXIT_UNKNOWN
    return _report(ns, "secrets", mode, hits, {"set": ns.set})


def home_shapes(login: str | None, homes: tuple[str, ...] | list[str]) -> tuple:
    """The shape of this machine's home path, or `()` when there is nothing to match against.

    A hit is a home root and the login name, or a home directory when it is absolute and not `/`
    (a trailing slash is dropped), each followed by the end of the line or a character a name
    cannot hold. Case is as written.
    """
    literals = [root + login for root in HOME_ROOTS] if login else []
    for home in homes:
        home = home.rstrip("/")
        if home.startswith("/") and home:
            literals.append(home)
    if not literals:
        return ()
    ordered = sorted(set(literals), key=lambda text: (-len(text), text))
    pattern = "(?:" + "|".join(re.escape(text) for text in ordered) + ")" + _NAME_END
    return ((HOME_LABEL, re.compile(pattern)),)


def this_machine() -> tuple[str | None, tuple[str, ...]]:
    """This user's login name and home directory (as `$HOME` says, and resolved), at run time."""
    try:
        import pwd

        login: str | None = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError, OSError):
        login = None
    home = os.environ.get("HOME", "")
    if not home.startswith("/"):  # a relative HOME names no place; its realpath would be the cwd's
        return login, ()
    return login, (home, os.path.realpath(home))


def allowed_prefixes(top: Path) -> list[str]:
    """The literal path prefixes `git config hacf.homePathAllow` lists; an empty one is dropped."""
    try:
        done = subprocess.run(
            ["git", "config", "-z", "--get-all", "hacf.homePathAllow"],
            cwd=top,
            capture_output=True,
            check=False,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise CannotTell(f"git could not run ({type(exc).__name__})") from None
    if done.returncode not in (0, 1):  # 1: the key is unset
        raise CannotTell("git could not read hacf.homePathAllow")
    values = done.stdout.decode("utf-8", "surrogateescape").split("\0")
    return [value for value in values if value]


def cmd_home_paths(ns: argparse.Namespace) -> int:
    """`home-paths`: this machine's home path on added lines or in the tree, never its text."""
    try:
        shapes = home_shapes(*this_machine())
        if not shapes:
            raise CannotTell("no login name and no absolute home directory to look for")
        top = _top()
        mode, hits = _collect(ns, top, shapes, renames=True)
        allowed = allowed_prefixes(top)
    except ValueError as exc:
        print(f"hyper_scans: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except CannotTell as exc:
        print(f"hyper_scans: cannot tell: {exc}", file=sys.stderr)
        return EXIT_UNKNOWN
    hits = [hit for hit in hits if not any(hit[0].startswith(prefix) for prefix in allowed)]
    return _report(ns, "home-paths", mode, hits, {})


# ---- licences (v0.6.18, slice 04) ---------------------------------------------------------------
# Each locked package's declared licence, judged from `uv.lock` and the METADATA files already in a
# venv. Nothing is synced, installed or fetched, and no process is started: the section is a
# function of those files. The one safe list is `hyper_licences`; this section holds a
# grammar and a table of six classifier names, and no list of its own. It prints an id, a verdict
# and where the id came from, and never a line of licence text.

VERDICT_SAFE, VERDICT_NOT_SAFE = "safe", "not safe"
VERDICT_CANNOT, VERDICT_ABSENT = "cannot tell", "not installed here"
LEFT_OUT = ("virtual", "editable")  # a package's `source` kinds that are the project itself
READ_LIMIT = 1 << 20  # bytes of one METADATA file: its headers come first
EXPRESSION_LIMIT, DEPTH_LIMIT = 500, 20
ABSENT_LINE = (
    "cannot tell: {name} {version} is not installed here (or another version is); "
    "read its licence before installing it"
)
# F7: the OSI classifiers that name one licence, and the id each stands for. Anything else (a
# `BSD License` is any of three) is not told.
CLASSIFIERS = {
    "MIT License": "MIT",
    "ISC License (ISCL)": "ISC",
    "The Unlicense (Unlicense)": "Unlicense",
    "Boost Software License 1.0 (BSL-1.0)": "BSL-1.0",
    "Zero-Clause BSD (0BSD)": "0BSD",
    "CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
}


class NoYaml(CannotTell):
    """PyYAML is not importable, which `hyper_licences` and a hacf.yml read both need."""


class Pkg(NamedTuple):
    """A `[[package]]` of `uv.lock`: its name, locked version and the kind of its source."""

    name: str
    version: str | None
    kind: str  # the first key of its `source` table: registry, virtual, editable, git, path, ...


class Dist(NamedTuple):
    """The licence fields of one installed `*.dist-info/METADATA`."""

    name: str
    version: str
    expression: str | None  # License-Expression
    field: str | None  # License
    classifiers: tuple[str, ...]  # the `License ::` classifiers


class Row(NamedTuple):
    """One package's verdict, the id it rests on (never text) and where that id came from."""

    name: str
    version: str | None
    verdict: str
    source: str  # expression, field, classifier, record or none
    licence: str | None
    note: str


def norm(name: str) -> str:
    """A package name as PEP 503 compares it."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _tomllib():
    """The `tomllib` module (Python 3.11 and later), or None where Python has none."""
    import importlib

    try:
        return importlib.import_module("tomllib")
    except ImportError:
        return None


def read_lock_toml(text: str) -> list[Pkg]:
    """The packages of a `uv.lock` read with `tomllib` (Python 3.11 and later)."""
    tomllib = _tomllib()
    if tomllib is None:
        raise CannotTell("tomllib is not available")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise CannotTell("uv.lock is not valid TOML") from None
    rows = data.get("package")
    found: list[Pkg] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        version, source = row.get("version"), row.get("source")
        kind = next(iter(source), "") if isinstance(source, dict) else ""
        found.append(Pkg(row["name"], version if isinstance(version, str) else None, kind))
    return found


_LOCK_NAME = re.compile(r'name = "([^"\\]*)"\s*$')
_LOCK_VERSION = re.compile(r'version = "([^"\\]*)"\s*$')
_LOCK_SOURCE = re.compile(r"source = \{ ([A-Za-z0-9_-]+) = ")


def read_lock_narrow(text: str) -> list[Pkg]:
    """The same list as `read_lock_toml`, read without `tomllib` (Python 3.10).

    Only the `name`, `version` and `source` lines at the start of a line in each `[[package]]`
    table count, and only before its first sub-table.
    """
    rows: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if line.startswith("[["):
            current = {} if line.strip() == "[[package]]" else None
            if current is not None:
                rows.append(current)
        elif line.startswith("["):
            current = None  # a sub-table: its keys are not the package's
        elif current is not None:
            for key, rx in (("name", _LOCK_NAME), ("version", _LOCK_VERSION)):
                match = rx.match(line) if line.startswith(f"{key} = ") else None
                if match and key not in current:
                    current[key] = match.group(1)
            match = _LOCK_SOURCE.match(line)
            if match and "kind" not in current:
                current["kind"] = match.group(1)
    return [Pkg(r["name"], r.get("version"), r.get("kind", "")) for r in rows if "name" in r]


def read_lock(text: str) -> list[Pkg]:
    """Every package of a `uv.lock`: `tomllib` when Python has it, else the narrow reader."""
    if _tomllib() is None:
        return read_lock_narrow(text)
    return read_lock_toml(text)


def locked_packages(text: str) -> list[Pkg]:
    """The packages to judge: the project itself and editable or virtual sources are left out."""
    seen: set[tuple[str, str | None]] = set()
    kept: list[Pkg] = []
    for pkg in read_lock(text):
        if pkg.kind in LEFT_OUT or (norm(pkg.name), pkg.version) in seen:
            continue
        seen.add((norm(pkg.name), pkg.version))
        kept.append(pkg)
    return kept


def new_packages(old: str | None, new: str) -> list[Pkg]:
    """The packages `new` locks that `old` (or no lock at all) does not lock at that version."""
    before = {(norm(p.name), p.version) for p in locked_packages(old)} if old else set()
    return [p for p in locked_packages(new) if (norm(p.name), p.version) not in before]


def _text(value: object) -> str:
    """A header value as one line of text."""
    return " ".join(str(value).split())


def installed_dists(venv: Path) -> dict[tuple[str, str], Dist]:
    """The `*.dist-info/METADATA` headers under `<venv>/lib/python*/site-packages`.

    Only the headers are parsed (the long description after them is never read), and only the
    licence fields are kept. Keyed by the PEP 503 name and the version.
    """
    from email.parser import BytesHeaderParser

    found: dict[tuple[str, str], Dist] = {}
    for meta in sorted(venv.glob("lib/python*/site-packages/*.dist-info/METADATA")):
        try:
            with meta.open("rb") as handle:
                head = BytesHeaderParser().parsebytes(handle.read(READ_LIMIT))
        except OSError:
            continue
        name, version = head.get("Name"), head.get("Version")
        if name is None or version is None:
            continue
        expression, field = head.get("License-Expression"), head.get("License")
        labels = tuple(
            _text(c) for c in head.get_all("Classifier", []) if _text(c).startswith("License ::")
        )
        dist = Dist(
            _text(name),
            _text(version),
            None if expression is None else _text(expression),
            None if field is None else _text(field),
            labels,
        )
        found.setdefault((norm(dist.name), dist.version), dist)
    return found


class _Bad(Exception):
    """An expression that is not one."""


_TOKEN = re.compile(r"\(|\)|[^\s()]+")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+:_-]*\Z")
_WORDS = ("AND", "OR", "WITH")
_UNJUDGED = ("LicenseRef-", "DocumentRef-")

Node = tuple  # ("id", s) | ("with", s, e) | ("and", [nodes]) | ("or", [nodes])


def parse_expression(text: str) -> Node:
    """An SPDX expression as a tree: ids, `AND`, `OR`, `WITH` and parentheses; else `_Bad`.

    `AND` binds tighter than `OR`. An operator is spelled in capitals; anything else that is not an
    id is not an expression.
    """
    if len(text) > EXPRESSION_LIMIT:
        raise _Bad
    tokens = _TOKEN.findall(text)
    at = 0

    def peek() -> str | None:
        return tokens[at] if at < len(tokens) else None

    def take_id() -> str:
        nonlocal at
        word = peek()
        if word is None or word in _WORDS or not _ID.match(word):
            raise _Bad
        at += 1
        return word

    def factor(depth: int) -> Node:
        nonlocal at
        if depth > DEPTH_LIMIT:
            raise _Bad
        if peek() == "(":
            at += 1
            inner = expr(depth + 1)
            if peek() != ")":
                raise _Bad
            at += 1
            return inner
        name = take_id()
        if peek() == "WITH":
            at += 1
            return ("with", name, take_id())
        return ("id", name)

    def chain(word: str, kind: str, item, depth: int) -> Node:
        nonlocal at
        parts = [item(depth)]
        while peek() == word:
            at += 1
            parts.append(item(depth))
        return parts[0] if len(parts) == 1 else (kind, parts)

    def term(depth: int) -> Node:
        return chain("AND", "and", factor, depth)

    def expr(depth: int) -> Node:
        return chain("OR", "or", term, depth)

    tree = expr(0)
    if at != len(tokens):
        raise _Bad
    return tree


def _leaves(node: Node) -> Iterator[Node]:
    """Each `id` and `with` leaf of a tree."""
    if node[0] in ("and", "or"):
        for part in node[1]:
            yield from _leaves(part)
    else:
        yield node


def _licence_source() -> tuple:
    """`(hyper_licences, its parsed list)`; the one place PyYAML and the safe list are asked for."""
    import importlib

    try:
        importlib.import_module("yaml")
    except ImportError:
        raise NoYaml("PyYAML is missing") from None
    try:
        import hyper_licences

        return hyper_licences, hyper_licences.load()
    except (ImportError, SystemExit):
        raise CannotTell("hyper_licences cannot be read") from None
    except hyper_licences.LicenceSourceError as exc:
        raise CannotTell(f"the safe-licence list cannot be read ({safe(str(exc))[:80]})") from None


def _known_ids(data: dict) -> set[str]:
    """The ids the list names, safe or not (its code and not-safe rows)."""
    return {i for key in ("code_and_data", "not_safe") for row in data[key] for i in row["ids"]}


def _evaluate(node: Node, ask: Callable[[str], bool]) -> bool | None:
    """True (safe), False (not safe) or None (cannot tell) for a tree; `ask` judges one id."""
    kind = node[0]
    if kind == "id":
        return None if node[1].startswith(_UNJUDGED) else ask(node[1])
    if kind == "with":
        return None
    values = [_evaluate(part, ask) for part in node[1]]
    if kind == "and":
        if any(v is False for v in values):
            return False
        return None if any(v is None for v in values) else True
    if any(v is True for v in values):
        return True
    return None if any(v is None for v in values) else False


def judge_expression(expression: str, source: tuple | None = None) -> str:
    """`safe`, `not safe` or `cannot tell` for an SPDX expression (F7).

    Each id is asked once through `hyper_licences.is_safe(id, "code")`; `OR` is safe when one side
    is, `AND` when both are. `WITH`, a `LicenseRef-*`, an empty or a broken expression: not told.
    """
    module, data = source or _licence_source()
    try:
        tree = parse_expression(expression)
    except _Bad:
        return VERDICT_CANNOT
    asked: dict[str, bool] = {}

    def ask(licence_id: str) -> bool:
        if licence_id not in asked:
            asked[licence_id] = module.is_safe(licence_id, "code", data)
        return asked[licence_id]

    result = _evaluate(tree, ask)
    return VERDICT_CANNOT if result is None else VERDICT_SAFE if result else VERDICT_NOT_SAFE


def _named(expression: str, data: dict) -> str | None:
    """The expression when every id in it is one the list names (so it is an id, never text)."""
    try:
        leaves = list(_leaves(parse_expression(expression)))
    except _Bad:
        return None
    known = _known_ids(data)
    if all(leaf[0] == "id" and leaf[1] in known for leaf in leaves):
        return _text(expression)
    return None


def _classifier_expression(labels: tuple[str, ...]) -> tuple[str | None, str]:
    """`(expression, why not)` from the `License ::` classifiers, through the six-row table only."""
    ids: list[str] = []
    for label in labels:
        mapped = CLASSIFIERS.get(label.rsplit(" :: ", 1)[-1])
        if mapped is None:
            return None, "its classifiers name no licence the table knows"
        if mapped not in ids:
            ids.append(mapped)
    if not ids:
        return None, "no licence in its metadata"
    return " AND ".join(ids), ""


def _field_is_expression(field: str, data: dict) -> bool:
    """MR 3: `License:` counts when it is an expression whose every id the list names."""
    return _named(field, data) is not None


def judge_dist(dist: Dist, source: tuple) -> Row:
    """The verdict for an installed package: expression first, then the field, then classifiers."""
    data = source[1]
    why = "no licence in its metadata"
    if dist.expression is not None:
        text, label = dist.expression, "expression"
    elif dist.field is not None and _field_is_expression(dist.field, data):
        text, label = dist.field, "field"
    else:
        mapped, why = _classifier_expression(dist.classifiers)
        if mapped is None:
            if not dist.classifiers and dist.field is not None:
                why = "its License field names no licence the list knows"
            return Row(dist.name, dist.version, VERDICT_CANNOT, "none", None, why)
        text, label = mapped, "classifier"
    verdict = judge_expression(text, source)
    shown = _named(text, data)
    if verdict == VERDICT_CANNOT:
        return Row(dist.name, dist.version, verdict, label, shown, "its licence cannot be judged")
    note = "" if shown else "an id the list does not name"
    return Row(dist.name, dist.version, verdict, label, shown, note)


def judge_packages(pkgs: list[Pkg], venv: Path, source: tuple | None = None) -> list[Row]:
    """One verdict per locked package, read from `venv`'s METADATA only; none is installed."""
    source = source or _licence_source()
    have = installed_dists(venv)
    rows: list[Row] = []
    for pkg in pkgs:
        dist = have.get((norm(pkg.name), pkg.version)) if pkg.version else None
        if dist is None:
            rows.append(Row(pkg.name, pkg.version, VERDICT_ABSENT, "none", None, ""))
        else:
            row = judge_dist(dist, source)
            rows.append(row._replace(name=pkg.name, version=pkg.version))
    return rows


RECORD_KEYS = ("name", "version", "licence", "how_read")


def load_records(path: Path) -> list[dict[str, str]]:
    """The `licence_records:` of a YAML file: each exactly `{name, version, licence, how_read}`.

    A package whose metadata cannot tell is judged by the record's licence instead, when the name
    and the locked version match. A bad file or row is `ValueError` (a usage error).
    """
    import yaml

    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise ValueError(f"--records {safe(str(path))} cannot be read") from None
    rows = doc.get("licence_records", []) if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError("--records: licence_records is not a list")
    for row in rows:
        ok = isinstance(row, dict) and set(row) == set(RECORD_KEYS)
        if not ok or not all(isinstance(row[k], str) and row[k].strip() for k in RECORD_KEYS):
            raise ValueError(f"--records: a record is exactly {', '.join(RECORD_KEYS)}, all text")
    return rows


def apply_records(rows: list[Row], records: list[dict[str, str]], source: tuple) -> list[Row]:
    """Judge by its record each package whose metadata could not tell (not told, not installed)."""
    by_name = {(norm(r["name"]), r["version"]): r for r in records}
    out: list[Row] = []
    for row in rows:
        record = by_name.get((norm(row.name), row.version))
        if record is None or row.verdict not in (VERDICT_CANNOT, VERDICT_ABSENT):
            out.append(row)
            continue
        verdict = judge_expression(record["licence"], source)
        shown = _named(record["licence"], source[1])
        note = "" if verdict != VERDICT_CANNOT else "its recorded licence cannot be judged"
        out.append(Row(row.name, row.version, verdict, "record", shown, note))
    return out


def exit_code(rows: list[Row]) -> int:
    """0 when every package is safe, 1 when one is not safe, else 3 when one cannot be told."""
    verdicts = {row.verdict for row in rows}
    if VERDICT_NOT_SAFE in verdicts:
        return EXIT_FOUND
    return EXIT_UNKNOWN if verdicts & {VERDICT_CANNOT, VERDICT_ABSENT} else EXIT_CLEAN


def row_line(row: Row) -> str:
    """One package's report line: an id, a verdict and a source; never licence text."""
    if row.verdict == VERDICT_ABSENT:
        return ABSENT_LINE.format(name=safe(row.name), version=safe(str(row.version)))
    head = f"{safe(row.name)} {safe(str(row.version))}: {row.verdict}"
    if row.verdict == VERDICT_CANNOT:
        return f"{head} ({row.note})"
    return f"{head} ({row.source}: {row.licence or row.note})"


def cmd_licences(ns: argparse.Namespace) -> int:
    """`licences`: judge each package of `uv.lock` by the venv's METADATA; install none."""
    try:
        source = _licence_source()
        records = load_records(Path(ns.records)) if ns.records else []
        try:
            text = Path(ns.lock).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise CannotTell(f"{safe(ns.lock)} cannot be read") from None
        rows = apply_records(
            judge_packages(locked_packages(text), Path(ns.venv), source), records, source
        )
    except NoYaml as exc:
        print(f"hyper_scans: {exc}", file=sys.stderr)
        return EXIT_UNKNOWN
    except ValueError as exc:
        print(f"hyper_scans: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except CannotTell as exc:
        print(f"hyper_scans: cannot tell: {exc}", file=sys.stderr)
        return EXIT_UNKNOWN
    counts = {
        v: sum(1 for r in rows if r.verdict == v)
        for v in (VERDICT_SAFE, VERDICT_NOT_SAFE, VERDICT_CANNOT, VERDICT_ABSENT)
    }
    if ns.json:
        packages = [
            {
                "name": r.name,
                "version": r.version,
                "verdict": r.verdict,
                "source": r.source,
                "licence": r.licence,
                "note": r.note,
            }
            for r in rows
        ]
        print(json.dumps({"packages": packages, "counts": counts}, indent=2))
    else:
        for row in rows:
            print(row_line(row))
        tally = ", ".join(f"{n} {v}" for v, n in counts.items())
        print(f"licences ({len(rows)} package(s)): {tally}", file=sys.stderr)
    return exit_code(rows)


# ---- migrations (v0.6.18, slice 06) -------------------------------------------------------------
# Destructive SQL in the paths a project names. A small tokenizer removes comments, strings and
# quoted names in one pass, so each hides the other's marks; the rules then read what is left. It is
# not a SQL parser: a statement form not listed in `destructive_labels` is not found. A statement's
# text is never printed, only its file, its line and its rule's label.

MARKER = re.compile(r"--[ \t]*hacf:[ \t]*expand-contract[ \t]+(\S.*)\Z")
_DOLLAR_TAG = re.compile(r"\$(?:[^\W\d]\w*)?\$")
# What follows ADD, DROP or RENAME when it names something other than a column.
_NOT_A_COLUMN = frozenset(
    "CONSTRAINT PRIMARY FOREIGN UNIQUE CHECK INDEX KEY PARTITION EXCLUDE FULLTEXT SPATIAL PERIOD "
    "SYSTEM".split()
)
_RENAMED = frozenset({"CONSTRAINT", "INDEX", "KEY"})
_ALTER_TABLE = re.compile(r"ALTER TABLE (?:(?:IF EXISTS|ONLY) )*\S+(?: \*)?(?: (.*))?\Z", re.S)
_COLUMN_TYPE = re.compile(r"ALTER (?:COLUMN )?\S+ (?:SET DATA )?TYPE\b")
_COLUMN_NOT_NULL = re.compile(r"ALTER (?:COLUMN )?\S+ SET NOT NULL\b")
_NOT_NULL = re.compile(r"\bNOT\s+NULL\b")
_DEFAULT = re.compile(r"\bDEFAULT\b")
_IS_BEFORE = re.compile(r"\bIS\s*\Z")


class Unterminated(CannotTell):
    """A string, name or comment that is not closed: the file cannot be told."""

    def __init__(self, line: int, what: str) -> None:
        """Remember the line it opened on and what it was."""
        super().__init__(f"unterminated {what} at line {line}")
        self.line = line
        self.what = what


class SqlStatement(NamedTuple):
    """One statement: its first line, the lines holding any of it, its text (upper case, spaced)."""

    line: int
    lines: frozenset
    text: str


class MigrationHit(NamedTuple):
    """One destructive statement: file, line, rule label, and the marker's reason if excused."""

    file: str
    line: int
    label: str
    excused: str | None


class Untold(NamedTuple):
    """A file that cannot be told: its name, the line a string or comment opened on, and why."""

    file: str
    line: int
    reason: str


def path_matches(path: str, globs) -> bool:
    """Whether a path matches a glob: the rule `hyper_engine._matches` gives `protected_paths`."""
    return any(fnmatch.fnmatchcase(path, glob) for glob in globs)


def _clean_sql(text: str) -> tuple[str, list[tuple[int, str, bool]]]:
    """The text with comments and strings blanked, and its `--` comments.

    Blanks keep every newline, so a line number is the same before and after. A quoted name is
    filled with `_`, so it stays one word: `DROP COLUMN "a"` still has a column and `"s"."t"` is
    still one table name. Comments are `(line, text from the dashes, whether the line starts with
    it)`. An unclosed string, name or comment raises `Unterminated`, with the line it opened on.
    """
    out = list(text)
    comments: list[tuple[int, str, bool]] = []
    size, i, line = len(text), 0, 1

    def blank(start: int, end: int) -> None:
        for k in range(start, end):
            if out[k] != "\n":
                out[k] = " "

    while i < size:
        char = text[i]
        if char == "\n":
            line += 1
            i += 1
        elif text.startswith("--", i):
            end = text.find("\n", i)
            end = size if end < 0 else end
            before = text[text.rfind("\n", 0, i) + 1 : i]
            comments.append((line, text[i:end], not before.strip()))
            blank(i, end)
            i = end
        elif text.startswith("/*", i):
            depth, end = 1, i + 2
            while end < size and depth:
                if text.startswith("/*", end):
                    depth, end = depth + 1, end + 2
                elif text.startswith("*/", end):
                    depth, end = depth - 1, end + 2
                else:
                    end += 1
            if depth:
                raise Unterminated(line, "comment")
            blank(i, end)
            line += text.count("\n", i, end)
            i = end
        elif char in "'\"":
            end = i + 1
            while True:
                close = text.find(char, end)
                if close < 0:
                    raise Unterminated(line, "string" if char == "'" else "identifier")
                if text.startswith(char * 2, close):
                    end = close + 2
                    continue
                end = close + 1
                break
            blank(i, end)
            if char == '"':  # a name stays one token, whatever it holds: `"s"."t"` is `__.__`
                for k in range(i, end):
                    if out[k] != "\n":
                        out[k] = "_"
            line += text.count("\n", i, end)
            i = end
        elif char == "$" and not (i and (text[i - 1].isalnum() or text[i - 1] in "_$")):
            tag = _DOLLAR_TAG.match(text, i)
            if tag is None:
                i += 1
                continue
            close = text.find(tag.group(), tag.end())
            if close < 0:
                raise Unterminated(line, "dollar-quoted string")
            end = close + len(tag.group())
            blank(i, end)
            line += text.count("\n", i, end)
            i = end
        else:
            i += 1
    return "".join(out), comments


def sql_statements(text: str) -> tuple[list[SqlStatement], str | None]:
    """The statements of a file, split at `;` outside strings and comments, and its marker's reason.

    The marker is a `-- hacf: expand-contract <why>` comment that starts its line, with a reason,
    anywhere in the file; the first one is the reason. Lines are counted at a newline only. A
    leading byte-order mark (U+FEFF) is not part of the text.
    """
    cleaned, comments = _clean_sql(text.removeprefix("\ufeff"))
    why = None
    for _line, comment, starts_line in comments:
        found = MARKER.match(comment.rstrip()) if starts_line else None
        if found:
            why = found.group(1).strip()
            break
    statements: list[SqlStatement] = []
    line = 1
    for piece in cleaned.split(";"):
        rows = piece.split("\n")
        held = [line + n for n, row in enumerate(rows) if row.strip()]
        if held:
            statements.append(
                SqlStatement(held[0], frozenset(held), " ".join(piece.upper().split()))
            )
        line += len(rows) - 1
    return statements, why


def _actions(rest: str) -> list[str]:
    """The comma-separated actions of an ALTER TABLE, split outside parentheses."""
    parts, depth, start = [], 0, 0
    for at, char in enumerate(rest):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            parts.append(rest[start:at])
            start = at + 1
    parts.append(rest[start:])
    return [part.strip() for part in parts if part.strip()]


def _action_label(action: str) -> str | None:
    """The rule an ALTER TABLE action breaks, or None."""
    words = action.split()
    head, second = words[0], (words[1] if len(words) > 1 else "")
    if head == "DROP":
        if second == "COLUMN" or (second and second not in _NOT_A_COLUMN):
            return "drops a column"
    elif head == "RENAME":
        if second not in _RENAMED:
            return "renames a table or column"
    elif head == "ALTER":
        if _COLUMN_TYPE.match(action):
            return "changes a column's type"
        if _COLUMN_NOT_NULL.match(action):
            return "sets a column NOT NULL"
    elif head == "ADD":
        named = words[2] if second == "COLUMN" and len(words) > 2 else second
        if named in _NOT_A_COLUMN or _DEFAULT.search(action):
            return None
        for found in _NOT_NULL.finditer(action):
            if not _IS_BEFORE.search(action[: found.start()]):  # `IS NOT NULL` is a test
                return "adds a NOT NULL column with no default"
    return None


def destructive_labels(statement: str) -> list[str]:
    """The rules one statement (upper case, spaces folded) breaks, in order, without repeats."""
    if re.match(r"DROP TABLE\b", statement):
        return ["drops a table"]
    if re.match(r"TRUNCATE\b", statement):
        return ["truncates a table"]
    found = _ALTER_TABLE.match(statement)
    if not found or not found.group(1):
        return []
    labels = [_action_label(action) for action in _actions(found.group(1))]
    return list(dict.fromkeys(label for label in labels if label))


def file_findings(
    text: str, added: set[int] | None = None
) -> tuple[list[tuple[int, str]], str | None]:
    """`([(line, label)], marker reason)` of one file; `added` is its added lines (None: all).

    A statement counts only when one of its lines is added. Raises `Unterminated`.
    """
    statements, why = sql_statements(text)
    rows = []
    for statement in statements:
        if added is not None and not (statement.lines & added):
            continue
        labels = destructive_labels(statement.text)
        if labels:
            rows.append((statement.line, ", ".join(labels)))
    return rows, why


def _wanted_blobs(top: Path, rev: str | None, names: set[str]) -> dict[str, str]:
    """{path: object id} of the named files, at `rev` or in the index when `rev` is None."""
    wanted: dict[str, str] = {}
    if rev is None:
        listing = _git(top, "ls-files", "-s", "-z")
    else:
        listing = _git(top, "ls-tree", "-r", "-z", rev)
    for row in filter(None, listing.split(b"\0")):
        meta, _, name = row.partition(b"\t")
        fields = meta.decode("ascii", "replace").split(" ")
        path = name.decode("utf-8", "replace")
        if path not in names:
            continue
        if rev is None:
            mode, oid, stage = fields[0], fields[1], fields[2]
            if stage == "0" and mode != "120000":
                wanted[path] = oid
        elif len(fields) == 3 and fields[1] == "blob" and fields[0] != "120000":
            wanted[path] = fields[2]
    return wanted


def _read_blobs(top: Path, oids: list[str]) -> list[bytes]:
    """The bytes of each object id, in order."""
    if not oids:
        return []
    out = _git(
        top, "cat-file", "--batch", stdin="".join(f"{oid}\n" for oid in oids).encode("ascii")
    )
    blobs, at = [], 0
    for oid in oids:
        end = out.index(b"\n", at)
        head = out[at:end].split(b" ")
        if len(head) != 3 or head[0].decode("ascii", "replace") != oid:
            raise CannotTell(f"git cat-file did not read {oid[:12]}")
        size = int(head[2])
        blobs.append(out[end + 1 : end + 1 + size])
        at = end + 1 + size + 1
    return blobs


def scan_migrations(
    top: Path, diff_args: list[str], globs, rev: str | None
) -> tuple[list[MigrationHit], list[Untold]]:
    """Destructive statements on the lines `git diff <diff_args>` adds, in the files `globs` name.

    The file is read as it is at `rev` (the index when None), by object id. The diff is the one
    walker's, with an explicit rename mode, so a moved file adds no line.
    """
    added: dict[str, set[int]] = {}
    for path, number, _text in added_lines(_diff_text(top, diff_args)):
        if path != _UNREADABLE and path_matches(path, globs):
            added.setdefault(path, set()).add(number)
    blobs = _wanted_blobs(top, rev, set(added))
    names = sorted(added)
    hits: list[MigrationHit] = []
    untold: list[Untold] = []
    contents = _read_blobs(top, [blobs[name] for name in names if name in blobs])
    reads = iter(contents)
    for name in names:
        if name not in blobs:
            untold.append(Untold(name, 0, "the file is not at the head"))
            continue
        text = next(reads).decode("utf-8", "surrogateescape")
        try:
            rows, why = file_findings(text, added[name])
        except Unterminated as exc:
            untold.append(Untold(name, exc.line, f"unterminated {exc.what}"))
            continue
        hits += [MigrationHit(name, line, label, why) for line, label in rows]
    return hits, untold


def _diff_text(top: Path, args: list[str]) -> str:
    """`git diff <args>` with the safe options and `-M`, as text."""
    options = tuple("-M" if opt == "--no-renames" else opt for opt in DIFF_OPTIONS)
    return _git(top, *options, *args, "--").decode("utf-8", "replace")


def cmd_migrations(ns: argparse.Namespace) -> int:
    """`migrations`: destructive SQL on added lines in the named paths; never the SQL."""
    globs = ns.paths or []
    if ns.staged:
        mode, args, rev = "staged", ["--cached"], None
    else:
        first, dots, last = ns.range.partition("..")
        if not dots or not first or not last or "-" in (first[0], last[0]):
            print(f"hyper_scans: --range wants a..b, not {safe(ns.range)}", file=sys.stderr)
            return EXIT_USAGE
        mode, args, rev = "range", [first, last], last
    hits: list[MigrationHit] = []
    untold: list[Untold] = []
    if globs:
        try:
            hits, untold = scan_migrations(_top(), args, globs, rev)
        except CannotTell as exc:
            print(f"hyper_scans: cannot tell: {exc}", file=sys.stderr)
            return EXIT_UNKNOWN
    found = [h for h in hits if h.excused is None]
    if ns.json:
        print(
            json.dumps(
                {
                    "mode": mode,
                    "paths": list(globs),
                    "hits": [
                        {
                            "file": safe(h.file),
                            "line": h.line,
                            "label": h.label,
                            "excused": h.excused,
                        }
                        for h in hits
                    ],
                    "untold": [
                        {"file": safe(u.file), "line": u.line, "reason": u.reason} for u in untold
                    ],
                },
                indent=2,
            )
        )
    else:
        rows = [(h.file, h.line, h, None) for h in hits] + [
            (u.file, u.line, None, u) for u in untold
        ]
        for name, number, hit, lost in sorted(rows, key=lambda row: (row[0], row[1])):
            if hit is not None:
                tail = "" if hit.excused is None else f": excused: {safe(hit.excused)}"
                print(f"{safe(name)}:{number}: {hit.label}{tail}")
            else:
                print(f"{safe(name)}:{number}: cannot tell: {lost.reason}")
        if not globs:
            print("no migration paths set", file=sys.stderr)
        else:
            print(
                f"migrations ({mode}): {len(found)} found, {len(hits) - len(found)} excused, "
                f"{len(untold)} cannot tell",
                file=sys.stderr,
            )
    if found:
        return EXIT_FOUND
    return EXIT_UNKNOWN if untold else EXIT_CLEAN


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "secrets": cmd_secrets,
    "home-paths": cmd_home_paths,
    "licences": cmd_licences,
    "migrations": cmd_migrations,
}


def _add_modes(parser: argparse.ArgumentParser) -> None:
    """The three places a scan can look."""
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="the staged diff against HEAD")
    mode.add_argument("--range", metavar="A..B", help="the lines a branch adds between A and B")
    mode.add_argument("--tree", choices=("head", "worktree"), help="every tracked file")


def _add_json(parser: argparse.ArgumentParser) -> None:
    """`--json`, the last option of a scan."""
    parser.add_argument("--json", action="store_true", help="a JSON report on stdout")


def _parser() -> argparse.ArgumentParser:
    """The command line: one subcommand per check, registered in `COMMANDS`."""
    parser = argparse.ArgumentParser(prog="hyper_scans.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    secrets = sub.add_parser("secrets", help="credential shapes on added lines, or in the tree")
    _add_modes(secrets)
    secrets.add_argument("--set", choices=sorted(SETS), default=SETS_DEFAULT, help="the shapes")
    _add_json(secrets)
    homes = sub.add_parser(
        "home-paths", help="this machine's home path on added lines, or in the tree"
    )
    _add_modes(homes)
    _add_json(homes)
    licences = sub.add_parser(
        "licences", help="each locked package's declared licence against the one safe list"
    )
    licences.add_argument("--lock", default="uv.lock", help="the lock file (default uv.lock)")
    licences.add_argument("--venv", default=".venv", help="the venv to read (default .venv)")
    licences.add_argument(
        "--records",
        metavar="FILE",
        help="a YAML file whose licence_records stand in for a package its metadata cannot tell",
    )
    _add_json(licences)
    migrations = sub.add_parser(
        "migrations", help="destructive SQL on added lines, in the paths a project names"
    )
    mode = migrations.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="the staged diff against HEAD")
    mode.add_argument("--range", metavar="A..B", help="the lines a branch adds between A and B")
    migrations.add_argument("--paths", nargs="+", metavar="GLOB", help="the migration files")
    _add_json(migrations)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand; its exit code (argparse itself exits 2 on a usage error)."""
    ns = _parser().parse_args(argv)
    return COMMANDS[ns.command](ns)


if __name__ == "__main__":
    sys.exit(main())
