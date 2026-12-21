#!/usr/bin/env python3
"""The data guard's model and read-only judgements (HACF v0.6.14).

`SOURCES.yml` (schema `hacf.sources/v1`) records, per data file, who may publish it: a git object
id (or a private-store sha256), a verdict, the licence evidence and who checked. This module reads
it and answers questions; it never writes a tracked file, opens a data file, or touches a network.

A repo is adopted when its root SOURCES.yml parses with a `hacf.sources/v<n>` schema; a file of that
name without one is the project's own, and nothing here judges it. Removing the schema from an
adopted copy is refused like deleting the file, at commit and at push.

    hyper_data.py validate [--rev REV | --index]
    hyper_data.py verdict <path> [--oid OID] [--rev REV | --index]
    hyper_data.py attribution [--check] [--rev REV | --index]
    hyper_data.py mode
    hyper_data.py adopted
    hyper_data.py inventory [--rev REV | --index]
    hyper_data.py adopt [--from-ts FILE --repo-prefix PREFIX/]
    hyper_data.py release-lines [--mark-absent]

Exit codes: 0 ok, 1 refused or invalid, 2 usage or config error, 3 cannot tell (a git error,
PyYAML missing, a schema newer than this script). The hooks treat 3 as block.

An accepted-published record (a `published_path` entry) keeps a blob's true denying verdict and
adds the person's acceptance for named push URLs. Only `scan-push` relaxes. A record counts only
from the pushed ref's own tip. It is active when the push URL is one it records and its anchor,
which reaches every listed blob, is an ancestor of a value the destination holds now (the non-zero
`remote_sha` of a pushed ref, never a local tracking ref). Safety does not rest on the anchor walk
(R475): every occurrence of an accepted blob in `<tip> --not <those values>` that is not unchanged
from some parent is refused, so by induction a record cannot make a push deliver a blob the
destination does not already hold, whatever it lists. Nothing in the repository binds `by: person`.

Git LFS: in an adopted repo the kit's `pre-push` replaces the LFS one. `adopted` is the installer's
question before it does that: exit 0 if the index or any local branch tip adopts, 1 if none does,
3 if it cannot tell. `scan-push` then says how to upload the LFS objects, and `check --staged` says
when a clone's `pre-push` is still a Git LFS hook. Both are notices and change no exit code.
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import errno
import functools
import hashlib
import json
import locale
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("hyper_data: PyYAML is missing (exit 3)", file=sys.stderr)
    sys.exit(3)

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import hyper_licences  # noqa: E402  (after the path line, so the sibling is found)

OK, REFUSED, USAGE, CANNOT = 0, 1, 2, 3
SCHEMA = "hacf.sources/v1"
SOURCES = "SOURCES.yml"
SCHEMA_NAME = re.compile(r"hacf\.sources/v[0-9]+")
NOT_ADOPTED = f"notice: {SOURCES} does not declare the hacf.sources schema; not adopted"
NOT_YAML = f"{SOURCES} mentions hacf.sources but is not valid YAML"
TO_UNADOPT = "to un-adopt, the person sets git config --local hacf.dataGuard off first"
HACF_YML = ".agents/local/hacf.yml"
ATTRIBUTION_FILE = "DATA_ATTRIBUTION.md"
VERDICTS = ("covered", "own", "research-use", "not-covered", "unknown")
RANK = {"unknown": 0, "not-covered": 1, "research-use": 2, "covered": 3, "own": 3}
DENYING = ("research-use", "not-covered")
ENTRY_KEYS = frozenset(
    "path store glob git_oid sha256 verdict licence quote url doi attribution derived_from "
    "provenance allow_overlap cases checked published_path accepted_published".split()
)
PUBLISHED_KEYS = frozenset(
    "published_path git_oid verdict url doi licence quote provenance checked "
    "accepted_published".split()
)
ACCEPTED_KEYS = ("urls", "anchor", "by", "on", "row", "quote")
ROW = re.compile(r"qitem-[0-9]{14}-[0-9a-f]+")
URL_PASSWORD = re.compile(r"://[^/?#]*:[^/?#]*@")
ATTRIBUTION_KEYS = ("creator", "title", "licence_url", "modified")
CHECKED_KEYS = ("by", "on", "how")
DATA_KEYS = frozenset({"guard", "paths", "project_id"})
HEX = re.compile(r"[0-9a-f]+")
DATA_EXTS = (
    ".xyz .h5 .hdf5 .cif .sdf .mol .mol2 .pdb .npz .npy .parquet .csv .xlsx .json .zip .tar.gz .pdf"
).split()
TS_HEADER = ["Path under the root", "sha256"]


class SourcesError(Exception):
    """SOURCES.yml could not be read as a document (exit 1)."""


class NewerSchema(Exception):
    """SOURCES.yml names a schema newer than this script (exit 3)."""


class ConfigError(Exception):
    """A missing file or a bad configuration value (exit 2)."""


class GitError(Exception):
    """A git call failed, so the answer is unknown (exit 3)."""


# ---- git ----


def _git(
    cwd: Path,
    *args: str,
    ok: tuple[int, ...] = (0,),
    stdin: str | None = None,
    true_objects: bool = False,
    lossy: bool = False,
    keep_cr: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run one git command; a failure names the verb and the exit code, never git's output.

    `true_objects` turns replace refs off: a push sends the real objects. `lossy` replaces bytes
    that are not UTF-8, for reading a file that may not be ours. `keep_cr` decodes without
    newline translation, so a carriage return in a path stays in the path.
    """
    verb = args[2] if args[0] == "-c" else args[0]
    env = {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"} if true_objects else None
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=not keep_cr,
            errors="replace" if lossy else None,
            check=False,
            input=stdin,
            env=env,
        )
        if keep_cr:
            done.stdout = done.stdout.decode(locale.getpreferredencoding(False))
    except (OSError, UnicodeDecodeError) as exc:
        raise GitError(f"git {verb}: {_why(exc)}") from exc
    if done.returncode not in ok:
        raise GitError(f"git {verb} failed (exit {done.returncode})")
    return done


def _rows(text: str) -> list[str]:
    """Git output split at newlines only: a path or ref name may hold any other break."""
    return [row for row in text.split("\n") if row]


def _why(exc: BaseException) -> str:
    """The errno name of an OS error, or the exception's class: never its text."""
    if isinstance(exc, OSError) and exc.errno:
        return errno.errorcode.get(exc.errno, str(exc.errno))
    return type(exc).__name__


def repo_top() -> Path:
    """The repository top, from the current directory."""
    out = _git(Path.cwd(), "rev-parse", "--show-toplevel").stdout.strip()
    if not out:
        raise GitError("git rev-parse failed (no top)")
    return Path(out)


def object_format(top: Path) -> str:
    """`sha1` or `sha256`, as the repository says."""
    value = _git(top, "rev-parse", "--show-object-format").stdout.strip()
    if value not in ("sha1", "sha256"):
        raise GitError("git rev-parse gave an unknown object format")
    return value


# ---- reading SOURCES ----


def _yaml_load(text: str, label: str) -> Any:
    """Parse YAML; a failure names the label and the line, never the text."""
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}, column {mark.column + 1}" if mark else "an unknown place"
        raise SourcesError(f"{label}: YAML error at {where}") from None


def load_sources(text: str, origin: str = SOURCES) -> dict[str, Any]:
    """Parse a SOURCES.yml text (from the work tree, the index or a commit)."""
    data = _yaml_load(text, origin)
    if not isinstance(data, dict):
        raise SourcesError(f"{origin}: not a mapping")
    schema = data.get("schema")
    found = re.fullmatch(r"hacf\.sources/v([0-9]+)", schema) if isinstance(schema, str) else None
    if found and int(found.group(1)) > 1:
        raise NewerSchema(
            f"{origin} schema {schema} is newer than this script; upgrade the HACF kit"
        )
    return data


def adopted_text(text: str) -> bool | None:
    """Whether this SOURCES.yml text adopts the guard: its `schema` is `hacf.sources/v<n>`.

    True or False by the parsed document; None for text that mentions `hacf.sources/` and does not
    parse, which every caller treats as an error.
    """
    try:
        doc = _yaml_load(text, SOURCES)
    except (SourcesError, ValueError, TypeError, OverflowError, RecursionError):
        return None if "hacf.sources/" in text else False
    schema = doc.get("schema") if isinstance(doc, dict) else None
    return isinstance(schema, str) and SCHEMA_NAME.fullmatch(schema) is not None


def _adoption(top: Path, specs: list[str]) -> list[bool | None]:
    """`adopted_text` of the blob at each object spec; anything but a blob is not adopted."""
    if not specs:
        return []
    answers = _git(
        top, "cat-file", "--batch-check", stdin="".join(f"{spec}\n" for spec in specs)
    ).stdout.splitlines()
    if len(answers) != len(specs):
        raise GitError("git cat-file --batch-check answered a different number of lines")
    read: dict[str, bool | None] = {}
    found: list[bool | None] = []
    for answer in answers:
        fields = answer.split(" ")
        if len(fields) != 3 or fields[1] != "blob":
            found.append(False)
            continue
        if fields[0] not in read:
            read[fields[0]] = adopted_text(
                _git(top, "cat-file", "blob", fields[0], lossy=True).stdout
            )
        found.append(read[fields[0]])
    return found


def _sources_text(top: Path, rev: str | None, index: bool) -> str:
    """The text of the SOURCES.yml of the work tree, a revision or the index."""
    if rev is not None or index:
        spec = f"{rev}:{SOURCES}" if rev is not None else f":{SOURCES}"
        text = _git(top, "show", spec).stdout
    else:
        try:
            text = (top / SOURCES).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise ConfigError(f"{SOURCES}: not found") from None
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"{SOURCES}: {_why(exc)}") from None
    return text


def _read_sources(top: Path, rev: str | None, index: bool) -> dict[str, Any]:
    """The SOURCES.yml of the work tree, a revision or the index."""
    return load_sources(_sources_text(top, rev, index), SOURCES)


def _entries(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The entries that are mappings; the others are validate's to report."""
    raw = data.get("entries")
    return [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []


def _key(entry: dict[str, Any]) -> str | None:
    """An entry's identity: its path, store ref or glob."""
    for name in ("path", "store", "glob"):
        if isinstance(entry.get(name), str):
            return entry[name]
    return None


# ---- validate ----


def _rel_ok(value: Any) -> bool:
    """A repo-relative POSIX path: no `..`, not absolute, no empty segment."""
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/"):
        return False
    return all(seg not in ("", ".", "..") for seg in value.split("/"))


def _hex_ok(value: Any, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and bool(HEX.fullmatch(value))


def _oid_list(entry: dict[str, Any]) -> list[str]:
    """Every git_oid string an entry carries (one, or a list)."""
    raw = entry.get("git_oid")
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, str)]
    return []


def _date_ok(value: Any) -> bool:
    if isinstance(value, datetime.date):
        return True
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            return False
        return True
    return False


def _check_attribution(entry: dict[str, Any], problems: list[str], required: bool) -> None:
    """The CC BY attribution block (R413)."""
    attr = entry.get("attribution")
    if attr is None:
        if required:
            problems.append("attribution is required for this licence")
        return
    if not isinstance(attr, dict):
        problems.append("attribution must be a mapping")
        return
    for name in sorted(set(attr) - set(ATTRIBUTION_KEYS)):
        problems.append(f"attribution has unknown key '{name}'")
    for name in ("creator", "title", "licence_url"):
        if not isinstance(attr.get(name), str) or not attr[name].strip():
            problems.append(f"attribution needs {name} (a non-empty string)")
    modified = attr.get("modified")
    if not isinstance(modified, bool):
        problems.append("attribution.modified must be true or false")
    elif entry.get("derived_from") and not modified:
        problems.append("attribution.modified must be true when derived_from is set")


def _check_checked(entry: dict[str, Any], problems: list[str]) -> None:
    """The record of who checked the verdict, when and how."""
    checked = entry.get("checked")
    if not isinstance(checked, dict):
        problems.append("checked is required: {by, on, how}")
        return
    for name in sorted(set(checked) - set(CHECKED_KEYS)):
        problems.append(f"checked has unknown key '{name}'")
    for name in ("by", "how"):
        if not isinstance(checked.get(name), str) or not checked[name].strip():
            problems.append(f"checked needs {name} (a non-empty string)")
    if "on" not in checked:
        problems.append("checked needs on (an ISO date)")
    elif not _date_ok(checked["on"]):
        problems.append("checked.on must be an ISO date (YYYY-MM-DD)")


def _check_entry(entry: dict[str, Any], fmt: str, known: set[str]) -> list[str]:
    """Every problem with one entry, without the position prefix."""
    problems: list[str] = []
    for name in sorted(set(entry) - ENTRY_KEYS):
        problems.append(f"unknown key '{name}'")
    kinds = [k for k in ("path", "store", "glob", "published_path") if k in entry]
    if kinds == ["published_path"]:
        return _check_published(entry, fmt)
    if len(kinds) != 1:
        problems.append("exactly one of path, store, glob, published_path is required")
    if "accepted_published" in entry:
        problems.append("accepted_published belongs to published_path entries only")
    for kind in kinds:
        if not _rel_ok(entry[kind]):
            problems.append(
                f"{kind} must be a repo-relative POSIX path (no .., not absolute, no empty segment)"
            )
    kind = kinds[0] if len(kinds) == 1 else None
    verdict = entry.get("verdict")
    if verdict not in VERDICTS:
        problems.append(f"verdict must be one of {', '.join(VERDICTS)}")
    if kind == "glob" and verdict != "own":
        problems.append("a glob entry must have verdict own")
    length = 40 if fmt == "sha1" else 64
    if kind == "path" and "git_oid" not in entry:
        problems.append("git_oid is required on a path entry")
    if "git_oid" in entry:
        raw = entry["git_oid"]
        listed = isinstance(raw, list) and kind == "store"
        values = raw if listed else [raw]
        if listed and not raw:
            problems.append("git_oid must not be an empty list")
        if isinstance(raw, list) and kind != "store":
            problems.append("git_oid must be one id on a path entry")
        elif not all(_hex_ok(v, length) for v in values):
            problems.append(
                f"git_oid must be {length} lowercase hex characters (this repository is {fmt})"
            )
    if kind == "store" and "sha256" not in entry:
        problems.append("sha256 is required on a store entry")
    if "sha256" in entry and not _hex_ok(entry["sha256"], 64):
        problems.append("sha256 must be 64 lowercase hex characters")
    if verdict in ("covered", "research-use", "not-covered"):
        if not (isinstance(entry.get("doi"), str) or isinstance(entry.get("url"), str)):
            problems.append(f"{verdict} needs a doi or url")
    if verdict == "covered":
        _check_covered(entry, problems)
    if verdict in VERDICTS and verdict != "unknown":
        _check_checked(entry, problems)
    elif "checked" in entry:
        _check_checked(entry, problems)
    sources = entry.get("derived_from")
    if sources is not None:
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            problems.append("derived_from must be a list of paths or store refs")
        else:
            for src in sources:
                if src not in known:
                    problems.append(f"derived_from '{src}' names no entry")
    if "allow_overlap" in entry:
        if kind != "glob":
            problems.append("allow_overlap belongs to glob entries only")
        elif not isinstance(entry["allow_overlap"], bool):
            problems.append("allow_overlap must be true or false")
    if "cases" in entry and not (
        isinstance(entry["cases"], list) and all(isinstance(c, str) for c in entry["cases"])
    ):
        problems.append("cases must be a list of strings")
    for name in ("provenance", "quote", "url", "doi", "licence"):
        if name in entry and not isinstance(entry[name], str):
            problems.append(f"{name} must be a string")
    return problems


def _check_published(entry: dict[str, Any], fmt: str) -> list[str]:
    """Every problem with a `published_path` entry, the accepted-published record."""
    problems = [
        f"published_path entries do not take '{name}'"
        for name in sorted(set(entry) - PUBLISHED_KEYS, key=str)
    ]
    length = 40 if fmt == "sha1" else 64
    if not _rel_ok(entry["published_path"]):
        problems.append(
            "published_path must be a repo-relative POSIX path "
            "(no .., not absolute, no empty segment)"
        )
    raw = entry.get("git_oid")
    if "git_oid" not in entry:
        problems.append("git_oid is required on a published_path entry")
    elif not isinstance(raw, list):
        problems.append("git_oid must be a list on a published_path entry")
    elif not raw:
        problems.append("git_oid must not be an empty list")
    elif not all(_hex_ok(v, length) for v in raw):
        problems.append(
            f"git_oid must be {length} lowercase hex characters (this repository is {fmt})"
        )
    elif len(set(raw)) != len(raw):
        problems.append("git_oid must not list an id twice")
    verdict = entry.get("verdict")
    if verdict not in DENYING:
        problems.append(
            "a published_path entry keeps its true verdict: research-use or not-covered"
        )
    elif not (isinstance(entry.get("doi"), str) or isinstance(entry.get("url"), str)):
        problems.append(f"{verdict} needs a doi or url")
    _check_checked(entry, problems)
    for name in ("provenance", "quote", "url", "doi", "licence"):
        if name in entry and not isinstance(entry[name], str):
            problems.append(f"{name} must be a string")
    _check_accepted(entry.get("accepted_published"), length, problems)
    return problems


def _check_accepted(block: Any, length: int, problems: list[str]) -> None:
    """The person's acceptance. No message carries a URL: one may hold a secret."""
    if not isinstance(block, dict):
        problems.append(
            f"a published_path entry needs accepted_published: {{{', '.join(ACCEPTED_KEYS)}}}"
        )
        return
    for name in sorted(set(block) - set(ACCEPTED_KEYS), key=str):
        problems.append(f"accepted_published has unknown key '{name}'")
    for name in ACCEPTED_KEYS:
        if name not in block:
            problems.append(f"accepted_published needs {name}")
    if "urls" in block:
        urls = block["urls"]
        if not (
            isinstance(urls, list)
            and urls
            and all(
                isinstance(u, str) and u and u.isprintable() and not any(c.isspace() for c in u)
                for u in urls
            )
        ):
            problems.append(
                "accepted_published.urls must be a non-empty list of URLs without spaces or "
                "control characters"
            )
        elif any(URL_PASSWORD.search(u) for u in urls):
            problems.append(
                "accepted_published.urls: a URL must not hold a password (://<user>:<secret>@)"
            )
    if "anchor" in block and not _hex_ok(block["anchor"], length):
        problems.append(f"accepted_published.anchor must be a full commit id ({length} hex)")
    if "by" in block and block["by"] != "person":
        problems.append("accepted_published.by must be person")
    if "on" in block and not _date_ok(block["on"]):
        problems.append("accepted_published.on must be an ISO date (YYYY-MM-DD)")
    if "row" in block and not (isinstance(block["row"], str) and ROW.fullmatch(block["row"])):
        problems.append("accepted_published.row must be a queue row id (qitem-<14 digits>-<hex>)")
    if "quote" in block and not (isinstance(block["quote"], str) and block["quote"].strip()):
        problems.append("accepted_published.quote must be a non-empty string")


def _check_covered(entry: dict[str, Any], problems: list[str]) -> None:
    """What `covered` adds: a safe licence, a quote, a url, and CC BY attribution."""
    licence = entry.get("licence")
    for name in ("quote", "url"):
        if not isinstance(entry.get(name), str) or not entry[name].strip():
            problems.append(f"covered needs {name}")
    if not isinstance(licence, str) or not licence:
        problems.append("covered needs licence")
        return
    if not hyper_licences.is_safe(licence, "data"):
        problems.append(f"licence '{licence}' is not safe for data")
    needs = hyper_licences.needs_attribution(licence)
    if needs or "attribution" in entry:
        _check_attribution(entry, problems, needs)


def _reaches(start: str, by_key: dict[str, dict[str, Any]]) -> bool:
    """True if `start` is reachable from itself through derived_from."""
    seen: set[str] = set()
    stack = list(_sources_of(by_key.get(start, {})))
    while stack:
        key = stack.pop()
        if key == start:
            return True
        if key in seen or key not in by_key:
            continue
        seen.add(key)
        stack.extend(_sources_of(by_key[key]))
    return False


def _sources_of(entry: dict[str, Any]) -> list[str]:
    raw = entry.get("derived_from")
    return [s for s in raw if isinstance(s, str)] if isinstance(raw, list) else []


def validate_sources(data: dict[str, Any], fmt: str = "sha1") -> list[str]:
    """Every error of a SOURCES document, as `SOURCES.yml: entry <n> (<key>): <problem>` lines."""
    errs: list[str] = []
    for name in sorted(set(data) - {"schema", "entries"}):
        errs.append(f"{SOURCES}: unknown top-level key '{name}'")
    if data.get("schema") != SCHEMA:
        errs.append(f"{SOURCES}: schema must be {SCHEMA}")
    raw = data.get("entries")
    if not isinstance(raw, list):
        errs.append(f"{SOURCES}: entries is required and must be a list")
        return errs
    keyed = [e for e in raw if isinstance(e, dict) and (e.get("path") or e.get("store"))]
    known = {e.get("path") or e.get("store") for e in keyed}
    by_key = {e.get("path") or e.get("store"): e for e in keyed}
    seen: dict[tuple[str, str], int] = {}
    oid_owner: dict[str, list[tuple[int, str, bool]]] = {}
    published: dict[str, int] = {}
    for n, entry in enumerate(raw, 1):
        if not isinstance(entry, dict):
            errs.append(f"{SOURCES}: entry {n} (?): not a mapping")
            continue
        named = entry.get("published_path")
        label = _key(entry) or (named if isinstance(named, str) else "?")
        prefix = f"{SOURCES}: entry {n} ({label}): "
        errs.extend(
            prefix + p for p in _check_entry(entry, "sha256" if fmt == "sha256" else "sha1", known)
        )
        for kind in ("path", "store", "glob", "published_path"):
            if isinstance(entry.get(kind), str):
                if (kind, entry[kind]) in seen:
                    errs.append(prefix + f"duplicate {kind} (also entry {seen[kind, entry[kind]]})")
                seen.setdefault((kind, entry[kind]), n)
        if _key(entry) in by_key and _reaches(label, by_key):
            errs.append(prefix + "derived_from cycle")
        denies = "store" in entry or entry.get("verdict") in DENYING
        for value in _oid_list(entry):
            if "path" in entry or "store" in entry:
                oid_owner.setdefault(value, []).append(
                    (n, "store" if "store" in entry else "path", denies)
                )
            elif "published_path" in entry:
                first = published.setdefault(value, n)
                if first != n:
                    errs.append(prefix + f"git_oid also on a published_path entry (entry {first})")
    for value, owners in oid_owner.items():
        kinds = {kind for _n, kind, _d in owners}
        if kinds == {"path", "store"} and not all(d for _n, _k, d in owners):
            for n, kind, denies in owners:
                if kind == "path" and not denies:
                    entry = raw[n - 1]
                    errs.append(
                        f"{SOURCES}: entry {n} ({_key(entry)}): git_oid shared with a store entry "
                        "and not both deny (R406)"
                    )
    for value, owners in oid_owner.items():
        for n, _kind, denies in owners:
            if value in published and not denies:
                errs.append(
                    f"{SOURCES}: entry {n} ({_key(raw[n - 1])}): git_oid shared with a "
                    "published_path entry and not both deny"
                )
    return errs


def validate_data_block(block: Any) -> list[str]:
    """Problems in `.agents/local/hacf.yml`'s `data:` block."""
    if block is None:
        return []
    pre = f"{HACF_YML}: data: "
    if not isinstance(block, dict):
        return [pre + "must be a mapping"]
    errs = [pre + f"unknown key '{k}'" for k in sorted(set(block) - DATA_KEYS, key=str)]
    if "guard" in block and block["guard"] not in ("warn", "on"):
        errs.append(pre + "guard must be warn or on")
    if "paths" in block and not (
        isinstance(block["paths"], list) and all(isinstance(p, str) and p for p in block["paths"])
    ):
        errs.append(pre + "paths must be a list of glob strings")
    if "project_id" in block:
        pid = block["project_id"]
        if not isinstance(pid, str) or pid in ("", ".", "..") or "/" in pid or "\\" in pid:
            errs.append(pre + "project_id must be a single path segment")
    return errs


# ---- the effective verdict and the decision ----


def effective_verdicts(data: dict[str, Any]) -> dict[str, str]:
    """The worst of an entry's own verdict and every derived_from source's effective verdict."""
    by_key = {k: e for e in _entries(data) if (k := _key(e)) is not None}

    def rank(key: str, trail: frozenset[str]) -> int:
        entry = by_key.get(key)
        if entry is None:
            return 0
        worst = RANK.get(entry.get("verdict"), 0)
        for src in _sources_of(entry):
            if src != key and src not in trail:
                worst = min(worst, rank(src, trail | {key}))
        return worst

    out: dict[str, str] = {}
    for key, entry in by_key.items():
        final = rank(key, frozenset())
        own = entry.get("verdict")
        if own in VERDICTS and RANK[own] == final and not _sources_of(entry):
            out[key] = own
        else:
            out[key] = next(
                n for n in ("unknown", "not-covered", "research-use", "covered") if RANK[n] == final
            )
    return out


@functools.lru_cache(maxsize=1024)
def _glob_re(glob: str) -> re.Pattern[str]:
    """A glob as a regex: `**` crosses `/`, `*` and `?` stay inside a segment."""
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out))


def glob_match(glob: str, path: str) -> bool:
    """True if `path` matches `glob` whole."""
    return _glob_re(glob).fullmatch(path) is not None


def guarded(path: str, data: dict[str, Any], paths: tuple[str, ...]) -> bool:
    """A path is guarded if a data.paths glob matches it or an entry lists it."""
    if any(glob_match(g, path) for g in paths):
        return True
    return any(e.get("path") == path for e in _entries(data))


def published_records(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """git_oid -> the `published_path` entry that lists it."""
    out: dict[str, dict[str, Any]] = {}
    for entry in _entries(data):
        if "published_path" in entry:
            for oid in _oid_list(entry):
                out.setdefault(oid, entry)
    return out


def decide(
    data: dict[str, Any],
    path: str,
    oid: str | None = None,
    data_paths: tuple[str, ...] = (),
    deny_first: bool = False,
) -> tuple[str, str]:
    """The (effective verdict, how it was decided) for a path (R414's order).

    With `deny_first`, an `oid` in the deny set answers before the path entry: a published record
    first, then any other denying entry.
    """
    if deny_first and oid:
        record = published_records(data).get(oid)
        if record is not None:
            return record.get("verdict"), f"published_path entry {record.get('published_path')}"
        denied = _denying(data).get(oid)
        if denied is not None:
            return deny_map(data)[oid], f"deny entry {_key(denied)}"
    eff = effective_verdicts(data)
    entries = _entries(data)
    for entry in entries:
        if entry.get("path") == path:
            return eff[path], "path entry"
    record = published_records(data).get(oid) if oid else None
    if record is not None:
        return record.get("verdict"), f"published_path entry {record.get('published_path')}"
    if oid:
        for entry in entries:
            if oid in _oid_list(entry) and _key(entry) in eff and "glob" not in entry:
                return eff[_key(entry)], f"git_oid entry {_key(entry)}"
    under = any(glob_match(g, path) for g in data_paths)
    refused = ""
    for entry in entries:
        glob = entry.get("glob")
        if isinstance(glob, str) and entry.get("verdict") == "own" and glob_match(glob, path):
            if under and entry.get("allow_overlap") is not True:
                refused = (
                    f"; own glob {glob} not applied: the path is under data.paths and "
                    "allow_overlap is not set"
                )
                continue
            return "own", f"own glob {glob}"
    return "unlisted", "no entry" + refused


# ---- config, mode, deny set ----


def _hacf_doc(top: Path, index: bool = False) -> dict[str, Any]:
    """The project config as a mapping (empty when absent); `index` prefers the staged copy."""
    path = top / HACF_YML
    try:
        if index and _git(top, "ls-files", "-z", "--", HACF_YML).stdout:
            text = _git(top, "show", f":{HACF_YML}").stdout
        else:
            text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{HACF_YML}: {_why(exc)}") from None
    try:
        doc = _yaml_load(text, HACF_YML)
    except SourcesError as exc:
        raise ConfigError(str(exc)) from None
    return doc if isinstance(doc, dict) else {}


def _hacf_data(top: Path, index: bool = False) -> Any:
    """The `data:` block of the tracked project config, or None."""
    return _hacf_doc(top, index).get("data")


def data_paths(top: Path, index: bool = False) -> tuple[str, ...]:
    """The `data.paths` globs of the tracked config (none when absent)."""
    block = _hacf_data(top, index)
    raw = block.get("paths") if isinstance(block, dict) else None
    return tuple(p for p in raw if isinstance(p, str)) if isinstance(raw, list) else ()


def mode(top: Path, index: bool = False) -> tuple[str, str, str]:
    """`(commit_mode, push_mode, where)` from the tracked phase and the local switch (R402)."""
    block = _hacf_data(top, index)
    tracked = block.get("guard") if isinstance(block, dict) else None
    if tracked is None:
        tracked, source = "on", "default"
    elif tracked in ("warn", "on"):
        source = "tracked data.guard"
    else:
        raise ConfigError(f"{HACF_YML}: data.guard must be warn or on")
    done = _git(top, "config", "--local", "--get", "hacf.dataGuard", ok=(0, 1))
    local = done.stdout.strip() if done.returncode == 0 else None
    if local in ("on", "off"):
        return local, local, "git config --local hacf.dataGuard"
    if local is not None:
        return (
            tracked,
            "on",
            f"{source}; ignored git config --local hacf.dataGuard value '{local[:20]}'",
        )
    return tracked, "on", source


def _denying(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """git_oid -> the first research-use, not-covered or store entry that lists it."""
    out: dict[str, dict[str, Any]] = {}
    for entry in _entries(data):
        if "store" in entry or entry.get("verdict") in DENYING:
            for oid in _oid_list(entry):
                out.setdefault(oid, entry)
    return out


def deny_map(data: dict[str, Any]) -> dict[str, str]:
    """Every git_oid of a research-use, not-covered or store entry, with the verdict that denies."""
    return {oid: e.get("verdict") or "research-use" for oid, e in _denying(data).items()}


def deny_set(data: dict[str, Any]) -> set[str]:
    """Every git_oid of a research-use, not-covered or store entry."""
    return set(deny_map(data))


# ---- attribution ----


def render_attribution(data: dict[str, Any]) -> str:
    """The DATA_ATTRIBUTION.md text for the covered CC BY entries; empty if there are none."""
    source = hyper_licences.load()
    display = {i: row["display"] for row in source["data_only"] for i in row["ids"]}
    rows = [
        e
        for e in _entries(data)
        if e.get("verdict") == "covered"
        and isinstance(e.get("licence"), str)
        and hyper_licences.needs_attribution(e["licence"])
        and isinstance(e.get("attribution"), dict)
    ]
    if not rows:
        return ""
    lines = []
    for e in sorted(rows, key=lambda r: _key(r) or ""):
        a = e["attribution"]
        where = e.get("url") or e.get("doi") or ""
        name = display.get(e["licence"], e["licence"])
        line = f"- {a.get('title')} by {a.get('creator')}, {name} ({a.get('licence_url')}), {where}"
        lines.append(line + (", modified" if a.get("modified") is True else ""))
    return (
        "# Data attribution\n\n"
        + "\n".join(lines)
        + "\n\nGenerated by hyper_data.py attribution from SOURCES.yml; do not edit.\n"
    )


# ---- inventory, adopt, overlap and glob reports ----


def blob_sha256(top: Path, oid: str) -> str:
    """The sha256 of one blob, streamed from git: the only place a byte is read (R415)."""
    digest = hashlib.sha256()
    try:
        with subprocess.Popen(
            ["git", "cat-file", "blob", oid],
            cwd=top,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            assert proc.stdout is not None
            for chunk in iter(lambda: proc.stdout.read(65536), b""):
                digest.update(chunk)
            code = proc.wait()
    except OSError as exc:
        raise GitError(f"git cat-file: {_why(exc)}") from exc
    if code != 0:
        raise GitError(f"git cat-file failed (exit {code})")
    return digest.hexdigest()


def head_files(top: Path) -> list[tuple[str, int, str]]:
    """`(path, size, oid)` of every blob in HEAD, sorted; empty before the first commit."""
    if _git(top, "rev-parse", "--verify", "-q", "HEAD", ok=(0, 1)).returncode != 0:
        return []
    rows = []
    for record in _git(top, "ls-tree", "-r", "-l", "-z", "HEAD").stdout.split("\0"):
        meta, _, path = record.partition("\t")
        fields = meta.split()
        if len(fields) == 4 and fields[1] == "blob":
            rows.append((path, int(fields[3]), fields[2]))
    return sorted(rows)


def index_files(top: Path) -> list[tuple[str, str]]:
    """`(path, oid)` of every staged-or-committed blob, from `git ls-files -s`."""
    rows = []
    for record in _git(top, "ls-files", "-s", "-z").stdout.split("\0"):
        meta, _, path = record.partition("\t")
        fields = meta.split()
        if len(fields) == 3 and fields[2] == "0" and fields[0] != "160000":
            rows.append((path, fields[1]))
    return sorted(rows)


def history_blobs(top: Path, *revs: str) -> list[tuple[str, int, str]]:
    """`(path, size, oid)` of blobs reachable from `revs`, by object id and size only."""
    listed = _git(top, "rev-list", "--objects", *revs, keep_cr=True).stdout
    pairs = []
    for line in _rows(listed):
        oid, _, path = line.partition(" ")
        if path:
            pairs.append((oid, path))
    if not pairs:
        return []
    batch = _git(
        top,
        "cat-file",
        "--batch-check=%(objecttype) %(objectname) %(objectsize)",
        stdin="".join(f"{oid}\n" for oid, _ in pairs),
    ).stdout.splitlines()
    rows = set()
    for (oid, path), line in zip(pairs, batch, strict=True):
        kind, _, rest = line.partition(" ")
        size = rest.split(" ")[-1]
        if kind == "blob" and size.isdigit():
            rows.add((path, int(size), oid))
    return sorted(rows)


def data_extension(path: str) -> str | None:
    """The default data extension a path ends in, or None."""
    low = path.lower()
    return next((ext for ext in DATA_EXTS if low.endswith(ext)), None)


def is_candidate(path: str, data: dict[str, Any], paths: tuple[str, ...]) -> bool:
    """A file inventory looks at: guarded, or named like a data file."""
    return guarded(path, data, paths) or data_extension(path) is not None


KIT_OWNED = (".mcp.json", ".claude/**", ".agents/**")


def kit_owned(path: str) -> bool:
    """A path the HACF kit and the agent tools own (B33): adopt never lists it as data."""
    return any(glob_match(glob, path) for glob in KIT_OWNED)


def suggest_globs(paths: list[str], min_files: int = 1) -> list[str]:
    """One `**` glob per top directory and extension pair (P301: never a lone `*` segment).

    A top directory (or the root) is globbed only when at least `min_files` of its data files are
    in `paths` (B33: adopt asks for 2, so one root file never suggests `**/*.json`).
    """
    by_dir: dict[str | None, set[str]] = {}
    for path in paths:
        if data_extension(path) is not None:
            by_dir.setdefault(path.split("/")[0] if "/" in path else None, set()).add(path)
    out = set()
    for top_dir, members in by_dir.items():
        if len(members) < min_files:
            continue
        for path in members:
            ext = data_extension(path)
            out.add(f"{top_dir}/**/*{ext}" if top_dir else f"**/*{ext}")
    return sorted(out)


def inventory(top: Path, data: dict[str, Any]) -> dict[str, Any]:
    """HEAD files (hashed), published and local-only history (by object id), and the globs."""
    paths = data_paths(top)

    def verdict(path: str, oid: str) -> str:
        return decide(data, path, oid, paths, deny_first=True)[0]

    head = [
        (p, s, o, blob_sha256(top, o), verdict(p, o))
        for p, s, o in head_files(top)
        if is_candidate(p, data, paths)
    ]
    published = [
        (p, s, o, verdict(p, o))
        for p, s, o in history_blobs(top, "--remotes")
        if is_candidate(p, data, paths)
    ]
    local = [
        (p, s, o, verdict(p, o))
        for p, s, o in history_blobs(top, "--branches", "--tags", "--not", "--remotes")
        if is_candidate(p, data, paths)
    ]
    seen = [r[0] for r in head] + [r[0] for r in published] + [r[0] for r in local]
    return {
        "head": head,
        "published": published,
        "local": local,
        "globs": suggest_globs(seen),
    }


def overlap_report(raw_entries: list[Any], head: list[str], paths: tuple[str, ...]) -> list[str]:
    """P300 (R414): an own glob over a HEAD path that data.paths guards, without allow_overlap."""
    lines = []
    for n, entry in enumerate(raw_entries, 1):
        glob = entry.get("glob") if isinstance(entry, dict) else None
        if not isinstance(glob, str) or entry.get("allow_overlap") is True:
            continue
        for path in head:
            both = next((g for g in paths if glob_match(g, path)), None)
            if both is not None and glob_match(glob, path):
                lines.append(
                    f"{SOURCES}: entry {n} ({glob}): covers {path}, which data.paths glob {both} "
                    "also guards; set allow_overlap: true on that glob, or narrow the glob"
                )
    return lines


def glob_warnings(paths: tuple[str, ...], head: list[str]) -> list[str]:
    """P301: a data.paths glob ending in a lone `*` segment that misses files below it."""
    lines = []
    for glob in paths:
        if glob.split("/")[-1] != "*":
            continue
        prefix = glob[:-1]
        missed = [p for p in head if p.startswith(prefix) and not glob_match(glob, p)]
        if missed:
            lines.append(
                f"warning: {HACF_YML}: data.paths '{glob}' ends in a lone '*' segment, so "
                f"{len(missed)} HEAD file(s) below {prefix or './'} are not guarded "
                f"(first: {missed[0]}); use '{prefix}**'"
            )
    return lines


def _yaml_header(text: str) -> str:
    """The leading comment lines of a YAML text."""
    out = []
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        out.append(line)
    return "".join(f"{line}\n" for line in out)


def _write_sources(top: Path, entries: list[dict[str, Any]], header: str) -> None:
    body = yaml.safe_dump({"schema": SCHEMA, "entries": entries}, sort_keys=False)
    (top / SOURCES).write_text(header + body, encoding="utf-8")


def _cells(line: str) -> list[str] | None:
    """The cells of a Markdown table row, or None for a line that is not one."""
    text = line.strip()
    if not text.startswith("|"):
        return None
    text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in text.split("|")]


def parse_ts_table(text: str, label: str) -> list[tuple[str, str]]:
    """`(path, sha256)` rows of the first table headed `Path under the root | sha256`."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if _cells(ln) == TS_HEADER), None)
    if start is None:
        raise ConfigError(f"{label}: no table headed 'Path under the root | sha256'")
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    n = 0
    for line in lines[start + 2 :]:
        cells = _cells(line)
        if cells is None:
            break
        n += 1
        if len(cells) != 2:
            raise ConfigError(f"{label}: row {n}: expected 2 cells, found {len(cells)}")
        path = cells[0]
        if len(path) > 1 and path.startswith("`") and path.endswith("`"):
            path = path[1:-1]
        if not _rel_ok(path):
            raise ConfigError(f"{label}: row {n}: not a repo-relative POSIX path")
        if not _hex_ok(cells[1], 64):
            raise ConfigError(f"{label}: row {n}: sha256 must be 64 lowercase hex characters")
        if path in seen:
            raise ConfigError(f"{label}: row {n}: duplicate path")
        seen.add(path)
        rows.append((path, cells[1]))
    return rows


def history_oids(top: Path, repo_path: str) -> list[str]:
    """Every blob id ever at a path (the post-images of `git log --all --raw`), sorted."""
    out = _git(
        top,
        "log",
        "--all",
        "--diff-merges=separate",  # a merge shows nothing otherwise (P304 C)
        "--format=",
        "--raw",
        "--no-abbrev",
        "--",
        f":(literal){repo_path}",
    ).stdout
    found = set()
    for line in _rows(out):
        if line.startswith(":"):
            fields = line.split("\t")[0].split()
            if len(fields) >= 5 and set(fields[3]) != {"0"}:
                found.add(fields[3])
    return sorted(found)


def _adopt_from_ts(args: argparse.Namespace, top: Path) -> int:
    prefix = args.repo_prefix
    if prefix and not (prefix.endswith("/") and _rel_ok(prefix[:-1])):
        raise ConfigError("--repo-prefix must be a repo-relative path ending in /")
    try:
        text = Path(args.from_ts).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{args.from_ts}: {_why(exc)}") from None
    rows = parse_ts_table(text, args.from_ts)
    existing: list[dict[str, Any]] = []
    header = (
        "# SOURCES.yml (hacf.sources/v1). Entries from adopt --from-ts need a doi or url and a\n"
        "# licence-first check of the source's licence statement, never of the data file.\n"
    )
    target = top / SOURCES
    if target.exists():
        old = target.read_text(encoding="utf-8")
        data = load_sources(old, SOURCES)
        existing = [e for e in data.get("entries", []) if isinstance(e, dict)]
        header = _yaml_header(old)
        taken = {e["store"] for e in existing if isinstance(e.get("store"), str)}
        clash = [path for path, _ in rows if path in taken]
        if clash:
            for path in clash:
                print(f"store entry exists: {path}")
            return REFUSED
    today = datetime.date.today().isoformat()
    fresh: list[dict[str, Any]] = []
    notes: list[str] = []
    for path, digest in rows:
        entry: dict[str, Any] = {"store": path, "sha256": digest, "verdict": "research-use"}
        oids = history_oids(top, prefix + path)
        if oids:
            entry["git_oid"] = oids
        else:
            notes.append(
                f"not in history: {path}; run hyper_data.py hash-store when the store is set"
            )
        entry["checked"] = {
            "by": "hyper_data.py adopt --from-ts",
            "on": today,
            "how": "converted from the project's SOURCES.md table",
        }
        fresh.append(entry)
        notes.append(f"needs url or doi: {path}")
    _write_sources(top, existing + fresh, header)
    print(f"wrote {SOURCES}: {len(fresh)} research-use store entries")
    for note in notes:
        print(note)
    return OK


def _cmd_inventory(args: argparse.Namespace) -> int:
    top = repo_top()
    if args.rev is None and not args.index and not (top / SOURCES).exists():
        data: dict[str, Any] = {"schema": SCHEMA, "entries": []}
    else:
        data = _load(args, top)
    result = inventory(top, data)
    print("## HEAD")
    for row in result["head"]:
        print("\t".join(str(c) for c in row))
    print("## Published")
    for row in result["published"]:
        print("\t".join(str(c) for c in row))
    print("## Local only")
    for row in result["local"]:
        print("\t".join(str(c) for c in row))
    print("suggested data.paths:")
    for glob in result["globs"]:
        print(f"  {glob}")
    return OK


def _cmd_adopt(args: argparse.Namespace) -> int:
    top = repo_top()
    if args.from_ts:
        return _adopt_from_ts(args, top)
    if args.repo_prefix:
        raise ConfigError("--repo-prefix needs --from-ts")
    if (top / SOURCES).exists():
        print(f"hyper_data: {SOURCES} already exists; adopt wrote nothing", file=sys.stderr)
        return REFUSED
    doc = _hacf_doc(top)
    if "data" in doc:
        print(
            f"hyper_data: {HACF_YML} already has a data: key; adopt wrote nothing", file=sys.stderr
        )
        return REFUSED
    empty: dict[str, Any] = {"entries": []}
    entries = [
        {"path": p, "git_oid": o, "sha256": blob_sha256(top, o), "verdict": "unknown"}
        for p, o in index_files(top)
        if is_candidate(p, empty, ()) and not kit_owned(p)
    ]
    seen = [e["path"] for e in entries]
    for revs in (("--remotes",), ("--branches", "--tags", "--not", "--remotes")):
        seen += [p for p, _s, _o in history_blobs(top, *revs) if not kit_owned(p)]
    globs = suggest_globs(seen, min_files=2)
    header = (
        "# SOURCES.yml (hacf.sources/v1), written by hyper_data.py adopt.\n"
        "# Every verdict is `unknown` until someone checks the source's licence statement\n"
        "# (the dataset's landing page or the article's header), never the data file itself.\n"
    )
    _write_sources(top, entries, header)
    name = top.name
    pid = name if re.fullmatch(r"[A-Za-z0-9._-]+", name) else json.dumps(name)
    block = (
        f"data:\n  guard: warn\n  project_id: {pid}\n"
        f"  paths: [{', '.join(json.dumps(g) for g in globs)}]\n"
    )
    config = top / HACF_YML
    config.parent.mkdir(parents=True, exist_ok=True)
    old = config.read_text(encoding="utf-8") if config.exists() else ""
    sep = "" if not old or old.endswith("\n") else "\n"
    config.write_text(old + sep + block, encoding="utf-8")
    print(f"wrote {SOURCES} ({len(entries)} entries, all unknown)")
    print(f"wrote {HACF_YML} (data: guard warn)")
    print("next: record each verdict from the source's licence statement, never the file;")
    print(f"      git add {SOURCES} {HACF_YML}")
    print("      switch guard to on when `inventory` shows nothing unknown in HEAD")
    return OK


# ---- the command line ----


def _load(args: argparse.Namespace, top: Path) -> dict[str, Any]:
    return _read_sources(top, args.rev, args.index)


def stale_hooks(top: Path) -> list[str]:
    """One line per kit hook the clone lacks or has changed (R418); information only."""
    common = _git(top, "rev-parse", "--git-common-dir").stdout.strip()
    hooks = top / common / "hooks"
    out = []
    for name in ("pre-commit", "pre-push"):
        kit = top / ".agents" / "scripts" / name
        if not kit.is_file():
            continue
        try:
            same = (hooks / name).read_bytes() == kit.read_bytes()
        except OSError:
            same = False
        if not same:
            out.append(
                f"stale hooks: {name} differs from .agents/scripts/{name} "
                "(refresh with: bash .agents/state/hacf/installer/HACF-install.sh; "
                "--mode=repair keeps existing hooks)"
            )
    return out


def _cmd_validate(args: argparse.Namespace) -> int:
    top = repo_top()
    state = adopted_text(_sources_text(top, args.rev, args.index))
    if state is False:
        print(NOT_ADOPTED)
        return OK
    if state is None:
        print(NOT_YAML)  # the load below adds where it fails
    problems = validate_data_block(_hacf_data(top))
    data = _load(args, top)
    problems = validate_sources(data, object_format(top)) + problems
    paths = data_paths(top)
    head = [p for p, _s, _o in head_files(top)] if paths or _entries(data) else []
    raw = data.get("entries")
    problems += overlap_report(raw if isinstance(raw, list) else [], head, paths)
    for line in problems:
        print(line)
    for line in glob_warnings(paths, head):
        print(line)
    for line in stale_hooks(top):
        print(line)
    if problems:
        return REFUSED
    for entry in _entries(data):
        if "published_path" in entry:
            print(
                f"published: {entry['published_path']} ({len(_oid_list(entry))} blob(s), "
                f"row {entry['accepted_published']['row']})"
            )
    print(f"{SOURCES}: ok ({len(_entries(data))} entries)")
    return OK


def _cmd_verdict(args: argparse.Namespace) -> int:
    top = repo_top()
    data = _load(args, top)
    verdict, how = decide(data, args.path, args.oid, data_paths(top), deny_first=True)
    record = published_records(data).get(args.oid) if args.oid else None
    accepted = record.get("accepted_published") if record else None
    note = ""
    if isinstance(accepted, dict):
        note = f" (accepted-published record, row {accepted.get('row')})"
    print(f"{args.path}: {verdict} ({how}){note}")
    return OK if verdict in ("covered", "own") else REFUSED


def _cmd_attribution(args: argparse.Namespace) -> int:
    top = repo_top()
    text = render_attribution(_load(args, top))
    if not args.check:
        sys.stdout.write(text)
        return OK
    path = top / ATTRIBUTION_FILE
    try:
        have = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        have = ""
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{ATTRIBUTION_FILE}: {_why(exc)}") from None
    if have == text:
        return OK
    diff = difflib.unified_diff(
        have.splitlines(),
        text.splitlines(),
        fromfile=ATTRIBUTION_FILE,
        tofile="render",
        lineterm="",
    )
    print("\n".join(diff))
    return REFUSED


def _cmd_mode(_args: argparse.Namespace) -> int:
    commit, push, where = mode(repo_top())
    print(f"commit={commit} push={push} ({where})")
    return OK


# ---- the commit check ----

OFF_LINE = "⚠️  data guard off (git config --local hacf.dataGuard)"
WARN_LINE = "⚠️  data guard warn (data.guard in .agents/local/hacf.yml)"
LFS_COMMIT_LINE = (
    "⚠️  data guard: this clone's pre-push is a Git LFS hook, so pushes are not checked "
    "(refresh with: bash .agents/state/hacf/installer/HACF-install.sh)"
)


def _tracked(top: Path, rel: str) -> bool:
    """True if the index holds the path."""
    return bool(_git(top, "ls-files", "-z", "--", rel).stdout)


def staged_records(top: Path) -> list[tuple[str, str, str, str]]:
    """`(status, new mode, new oid, new path)` of every staged change (R408)."""
    raw = _git(
        top,
        "diff",
        "--cached",
        "--raw",
        "-z",
        "-M",
        "--no-abbrev",
        "--ignore-submodules=none",
    ).stdout
    parts = raw.split("\0")
    records, i = [], 0
    while i < len(parts) and parts[i]:
        meta = parts[i].lstrip(":").split()
        if len(meta) != 5:
            raise GitError("git diff gave a record this script cannot read")
        paths = 2 if meta[4][0] in "RC" else 1
        if i + paths >= len(parts):
            raise GitError("git diff ended inside a record")
        records.append((meta[4][0], meta[1], meta[3], parts[i + paths]))
        i += 1 + paths
    return records


def _staged_refusals(top: Path, index: bool | None, head: bool | None) -> list[str]:
    """Every reason the staged change set may not be committed (R401, R408, R409, R413).

    `index` and `head` are `_adoption` of the two copies of SOURCES.yml.
    """
    if index is not True:
        if index is None or head is None:
            return [NOT_YAML]
        if not head:
            return []  # not adopted: nothing to check
        if SOURCES in _git(top, "ls-files", "-z", "--", SOURCES).stdout.split("\0"):
            return [
                f"{SOURCES} no longer declares schema {SCHEMA} in an adopted repo; {TO_UNADOPT}"
            ]
        return [f"{SOURCES} is deleted in an adopted repo; {TO_UNADOPT}"]
    try:
        data = load_sources(_git(top, "show", f":{SOURCES}").stdout, SOURCES)
    except SourcesError as exc:
        return [str(exc)]
    paths = data_paths(top, index=True)
    problems = validate_sources(data, object_format(top))
    problems += validate_data_block(_hacf_data(top, index=True))
    raw = data.get("entries")
    staged_paths = [p for p, _oid in index_files(top)]
    problems += overlap_report(raw if isinstance(raw, list) else [], staged_paths, paths)
    if problems:
        return problems
    by_path = {e["path"]: e for e in _entries(data) if isinstance(e.get("path"), str)}
    lines: list[str] = []
    for status, new_mode, oid, path in staged_records(top):
        if status == "D" or new_mode == "160000" or not guarded(path, data, paths):
            continue
        entry = by_path.get(path)
        if entry is not None and oid not in _oid_list(entry):
            lines.append(f"object id changed: {path} (re-record its entry)")
            continue
        verdict, _how = decide(data, path, oid, paths)
        if verdict == "unlisted":
            lines.append(f"unlisted: {path} (add an entry: hyper_data.py inventory shows its oid)")
        elif verdict == "unknown":
            lines.append(f"{path}: unknown (record its verdict after a licence-first check)")
        elif verdict in DENYING:
            lines.append(
                f"{path}: {verdict}; keep it out of git "
                "(put it in the store: hyper_data.py resolve)"
            )
    rendered = render_attribution(data)
    if rendered:
        have = (
            _git(top, "show", f":{ATTRIBUTION_FILE}").stdout
            if _tracked(top, ATTRIBUTION_FILE)
            else ""
        )
        if have != rendered:
            lines.append(
                f"{ATTRIBUTION_FILE} is out of date: hyper_data.py attribution > {ATTRIBUTION_FILE}"
            )
    return lines


def _lfs_pre_push(top: Path) -> bool:
    """Whether the installed pre-push is a Git LFS hook rather than the kit's; unreadable: no."""
    common = _git(top, "rev-parse", "--git-common-dir").stdout.strip()
    try:
        hook = (top / common / "hooks" / "pre-push").read_bytes()
    except OSError:
        return False
    try:
        kit = (top / ".agents" / "scripts" / "pre-push").read_bytes()
    except OSError:
        kit = None
    return hook != kit and (b"git lfs" in hook or b"git-lfs" in hook)


def check_staged(top: Path) -> int:
    """The pre-commit check: print every refusal; exit 1 in mode on, 0 in warn and off.

    A repo adopted in neither the index nor HEAD prints nothing.
    """
    index, head = _adoption(top, [f":{SOURCES}", f"HEAD:{SOURCES}"])
    if index is False and head is False:
        return OK
    if _lfs_pre_push(top):
        print(LFS_COMMIT_LINE)
    commit_mode, _push, _where = mode(top, index=True)
    if commit_mode == "off":
        print(OFF_LINE)
        return OK
    lines = _staged_refusals(top, index, head)
    if commit_mode == "warn":
        for line in lines:
            print(f"⚠️  {line}")
        print(WARN_LINE)
        return OK
    for line in lines:
        print(line)
    return REFUSED if lines else OK


def _cmd_check(_args: argparse.Namespace) -> int:
    return check_staged(repo_top())


# ---- the push guard ----

SHORT_OID = 10
PUSH_OFF_LINE = "⚠️  data guard off for this push (git config --local hacf.dataGuard)"
HISTORY_LINE = (
    "The kit never rewrites history: removing it from what you push is the person's decision "
    '(OPS.md, "The data guard").'
)
ZERO_OID = re.compile(r"0+")
# `<remote> <branch>` stay literal: a push URL can hold a credential.
LFS_PUSH_LINE = (
    "⚠️  LFS: this repo uses Git LFS; upload its objects with: git lfs push <remote> <branch>"
)


def _debug(message: str) -> None:
    """A timing or decision line, only with HACF_DATA_DEBUG=1."""
    if os.environ.get("HACF_DATA_DEBUG") == "1":
        print(f"debug: {message}", file=sys.stderr)


class _Copy:
    """One tip's SOURCES.yml, indexed so that a blob is judged without scanning every entry."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.eff = effective_verdicts(data)
        entries = _entries(data)
        self.by_oid: dict[str, str] = {}
        for entry in entries:
            key = _key(entry)
            if key in self.eff and "glob" not in entry:
                for oid in _oid_list(entry):
                    self.by_oid.setdefault(oid, key)
        self.published = {oid: e["verdict"] for oid, e in published_records(data).items()}
        self.paths = {e["path"] for e in entries if isinstance(e.get("path"), str)}
        self.globs = [
            (e["glob"], e.get("allow_overlap") is True)
            for e in entries
            if isinstance(e.get("glob"), str) and e.get("verdict") == "own"
        ]

    def judge(self, path: str, oid: str, data_globs: tuple[str, ...]) -> str:
        """The verdict of a blob by its object id: an entry with that oid, then an own glob."""
        if oid in self.published:
            return self.published[oid]
        key = self.by_oid.get(oid)
        if key is not None:
            return self.eff[key]
        under = any(glob_match(g, path) for g in data_globs)
        for glob, allow in self.globs:
            if glob_match(glob, path) and (allow or not under):
                return "own"
        return "unlisted"


def _parse_push_lines(text: str) -> list[tuple[str, str, str, str]]:
    """`(local_ref, local_sha, remote_ref, remote_sha)` for every non-empty stdin line."""
    rows = []
    for raw in _rows(text):
        if not raw.strip():
            continue
        fields = [f for f in raw.split(" ") if f]
        if len(fields) != 4:
            raise ConfigError("scan-push: a ref line needs four fields")
        rows.append((fields[0], fields[1], fields[2], fields[3]))
    return rows


def _tip_copies(
    top: Path, tips: list[tuple[str, str]], fmt: str
) -> tuple[list[_Copy], dict[str, str], set[str], list[str], dict[str, _Copy]]:
    """The SOURCES.yml copies and data.paths of the tips.

    Returns `(copies, deny, globs, problems, by_tip)`; `by_tip` maps a tip to its own copy.
    """
    query = []
    for sha, _label in tips:
        query.append(f"{sha}:{SOURCES}")
        query.append(f"{sha}:{HACF_YML}")
    answers = (
        _git(
            top, "cat-file", "--batch-check", stdin="".join(f"{q}\n" for q in query)
        ).stdout.splitlines()
        if query
        else []
    )
    if len(answers) != len(query):
        raise GitError("git cat-file --batch-check answered a different number of lines")
    sources: dict[str, str] = {}
    configs: dict[str, str] = {}
    tip_blob: dict[str, str] = {}
    for n, (sha, label) in enumerate(tips):
        for answer, into in ((answers[2 * n], sources), (answers[2 * n + 1], configs)):
            fields = answer.split(" ")
            if len(fields) == 3 and fields[1] == "blob":
                into.setdefault(fields[0], label)
                if into is sources:
                    tip_blob[sha] = fields[0]
    copies: list[_Copy] = []
    by_blob: dict[str, _Copy] = {}
    deny: dict[str, str] = {}
    globs: set[str] = set()
    problems: list[str] = []
    for oid, label in sorted(configs.items(), key=lambda kv: kv[1]):
        try:
            doc = _yaml_load(_git(top, "cat-file", "blob", oid).stdout, HACF_YML)
        except SourcesError as exc:
            problems.append(f"{label}: {exc}")
            continue
        block = doc.get("data") if isinstance(doc, dict) else None
        raw = block.get("paths") if isinstance(block, dict) else None
        if isinstance(raw, list):
            globs.update(g for g in raw if isinstance(g, str))
    for oid, label in sorted(sources.items(), key=lambda kv: kv[1]):
        state = adopted_text(_git(top, "cat-file", "blob", oid, lossy=True).stdout)
        if state is False:
            continue
        if state is None:
            problems.append(f"{label}: {NOT_YAML}")
            continue
        try:
            data = load_sources(_git(top, "cat-file", "blob", oid).stdout, SOURCES)
        except SourcesError as exc:
            problems.append(f"{label}: {exc}")
            continue
        found = validate_sources(data, fmt)
        if found:
            problems.extend(f"{label}: {line}" for line in found)
            continue
        by_blob[oid] = _Copy(data)
        copies.append(by_blob[oid])
        for key, verdict in deny_map(data).items():
            deny.setdefault(key, verdict)
    by_tip = {sha: by_blob[oid] for sha, oid in tip_blob.items() if oid in by_blob}
    return copies, deny, globs, problems, by_tip


# ---- accepted-published records (B42) ----

REASON_SHALLOW = "this is a shallow clone"
REASON_NO_VALUE = (
    "no pushed ref's value on the destination is known here (a new branch, or not fetched)"
)
REASON_NO_ANCHOR = "its anchor is not in this clone"
REASON_NOT_HELD = "the destination does not hold its anchor"
REASON_UNREACHED = "a listed blob is not reached by its anchor"


def _norm_url(url: str) -> str:
    """One trailing `/` off, then one trailing `.git`; nothing else is folded or mapped."""
    return url.removesuffix("/").removesuffix(".git")


def _commits(top: Path, names: list[str]) -> dict[str, str]:
    """Map each name that is (or peels to) a commit present here to its commit id."""
    if not names:
        return {}
    answers = _rows(
        _git(
            top,
            "cat-file",
            "--batch-check",
            stdin="".join(f"{name}^{{commit}}\n" for name in names),
            true_objects=True,
        ).stdout
    )
    if len(answers) != len(names):
        raise GitError("git cat-file --batch-check answered a different number of lines")
    out = {}
    for name, answer in zip(names, answers, strict=True):
        fields = answer.split(" ")
        if len(fields) == 3:  # "<id> <type> <size>"; anything else is missing or ambiguous
            out[name] = fields[0]
    return out


def _reached(top: Path, anchors: list[str], wanted: set[str]) -> set[str]:
    """Which of `wanted` one walk over the anchors lists.

    The walk goes commit by commit and is stopped once every id has been seen, so only a record
    that claims too much pays for the whole history.
    """
    missing = set(wanted)
    try:
        with subprocess.Popen(
            ["git", "rev-list", "--objects", "--no-object-names", "--in-commit-order", *anchors],
            cwd=top,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
        ) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                missing.discard(line.decode("ascii", "replace").strip())
                if not missing:
                    proc.kill()
                    break
            code = proc.wait()
    except OSError as exc:
        raise GitError(f"git rev-list: {_why(exc)}") from exc
    if missing and code != 0:
        raise GitError(f"git rev-list failed (exit {code})")
    return wanted - missing


def _held(top: Path, anchor: str, live: list[str]) -> bool:
    """True if the anchor is an ancestor of, or is, a value the destination holds now."""
    return any(
        _git(
            top, "merge-base", "--is-ancestor", anchor, value, ok=(0, 1), true_objects=True
        ).returncode
        == 0
        for value in live
    )


def _accepted(
    top: Path,
    url: str,
    pushes: list[tuple[str, str, str, str]],
    by_tip: dict[str, _Copy],
) -> tuple[list[str], dict[str, dict[str, dict[str, Any]]], dict[str, str]]:
    """Which records are active for which pushed tip.

    Returns `(live, active, inactive)`: the destination's live commits, `active[tip][oid]` the
    record that accepts the oid on that tip, and `inactive[published_path]` the reason a record
    naming this URL does not apply.
    """
    wanted = _norm_url(url)
    matched: dict[str, list[dict[str, Any]]] = {}
    for _local_ref, sha, _remote_ref, _remote_sha in pushes:
        copy = None if ZERO_OID.fullmatch(sha) else by_tip.get(sha)
        if copy is None:
            continue
        records = [
            e
            for e in _entries(copy.data)
            if "published_path" in e
            and any(_norm_url(u) == wanted for u in e["accepted_published"]["urls"])
        ]
        if records:
            matched[sha] = records
    if not matched:
        return [], {}, {}
    everyone = [e for records in matched.values() for e in records]
    values = sorted({s for _l, _s, _r, s in pushes if not ZERO_OID.fullmatch(s)})
    live = sorted(set(_commits(top, values).values()))
    anchors = sorted({e["accepted_published"]["anchor"] for e in everyone})
    present = {a for a, commit in _commits(top, anchors).items() if a == commit}
    shallow = _git(top, "rev-parse", "--is-shallow-repository").stdout.strip() != "false"
    held = set() if shallow else {a for a in present if _held(top, a, live)}
    claimed = {
        o for e in everyone if e["accepted_published"]["anchor"] in held for o in _oid_list(e)
    }
    reached = _reached(top, sorted(held), claimed) if held else set()
    active: dict[str, dict[str, dict[str, Any]]] = {}
    inactive: dict[str, str] = {}
    for sha, records in matched.items():
        for entry in records:
            anchor = entry["accepted_published"]["anchor"]
            if shallow:
                reason = REASON_SHALLOW
            elif not live:
                reason = REASON_NO_VALUE
            elif anchor not in present:
                reason = REASON_NO_ANCHOR
            elif anchor not in held:
                reason = REASON_NOT_HELD
            elif not reached.issuperset(_oid_list(entry)):
                # One walk over all the anchors: a blob another record's anchor reaches counts.
                reason = REASON_UNREACHED
            else:
                for oid in _oid_list(entry):
                    active.setdefault(sha, {})[oid] = entry
                continue
            inactive.setdefault(entry["published_path"], reason)
    return live, active, inactive


def _introductions(
    top: Path, tip: str, live: list[str], active: dict[str, dict[str, Any]]
) -> list[str]:
    """A refusal line for every accepted blob that `tip --not <live>` introduces.

    An occurrence unchanged from at least one parent is inherited. `-c` lists a merge's path only
    when it differs from every parent; oids are compared, never modes.
    """
    text = _git(
        top,
        "-c",
        "core.quotePath=false",
        "log",
        "-c",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--no-ext-diff",
        "--no-show-signature",
        "--root",
        "-z",
        "--format=%x00%H",
        tip,
        "--not",
        *live,
        "--",
        true_objects=True,
    ).stdout
    parts = text.split("\0")
    lines: list[str] = []
    commit, i = "", 0
    while i < len(parts):
        token = parts[i].lstrip("\n")
        i += 1
        if not token:
            continue
        if not token.startswith(":"):
            if not HEX.fullmatch(token):
                raise GitError("git log gave a record this script cannot read")
            commit = token
            continue
        parents = len(token) - len(token.lstrip(":"))
        fields = token[parents:].split()
        if len(fields) != 2 * parents + 3 or i >= len(parts):
            raise GitError("git log gave a record this script cannot read")
        before, result = fields[parents + 1 : 2 * parents + 1], fields[2 * parents + 1]
        path = parts[i]
        i += 1
        entry = active.get(result)
        if entry is None or result in before:
            continue
        lines.append(
            f"{path}: {entry['verdict']} blob {result[:SHORT_OID]} introduced by {commit[:7]} "
            "(accepted only where the destination already holds it, row "
            f"{entry['accepted_published']['row']})"
        )
    return lines


def _ref_tips(top: Path, remote: str, named: bool) -> list[tuple[str, str]]:
    """`(oid, ref)` of every local branch and, for a configured remote, its tracking refs."""
    patterns = ["refs/heads/"] + ([f"refs/remotes/{remote}/"] if named else [])
    rows = []
    for pattern in patterns:
        listed = _git(top, "for-each-ref", "--format=%(objectname) %(refname)", pattern).stdout
        for line in _rows(listed):
            oid, _, ref = line.partition(" ")
            if oid and ref:
                rows.append((oid, ref))
    return rows


def _removals(top: Path, range_args: list[str]) -> list[str]:
    """A line per way a commit in the range stops an adopted SOURCES.yml being adopted.

    Each commit that deletes it, changes it or changes its type (a symlink or a gitlink in its
    place) is compared with each of its parents.
    """
    log = ("log", "-m", "--diff-filter=DMT", "--format=%H %P")
    listed = _git(top, *log, *range_args, "--", SOURCES).stdout.splitlines()
    commits = list({row.split()[0]: row.split() for row in listed if row}.values())
    states = iter(_adoption(top, [f"{oid}:{SOURCES}" for row in commits for oid in row]))
    gone = _git(
        top, "log", "-m", "--diff-filter=D", "--format=%H", *range_args, "--", SOURCES
    ).stdout.split()
    found: dict[str, str] = {}
    for row in commits:
        short = row[0][:7]
        adopted = next(states)
        parents = [next(states) for _parent in row[1:]]
        if adopted is True:
            continue
        unreadable = adopted is None or (None in parents and True not in parents)
        if row[0] in gone:
            if True in parents or None in parents:
                found.setdefault(
                    "deletes",
                    f"a commit in this push deletes {SOURCES} ({short}); {TO_UNADOPT}",
                )
        elif unreadable:
            found.setdefault("yaml", f"{NOT_YAML} (commit {short})")
        elif True in parents:
            found.setdefault(
                "removes",
                f"a commit in this push removes the hacf.sources schema from {SOURCES} "
                f"({short}); {TO_UNADOPT}",
            )
    return list(found.values())


def _lfs_notice(top: Path, pushes: list[tuple[str, str, str, str]]) -> None:
    """Say once how to upload LFS objects when an adopted pushed tip uses Git LFS."""
    tips = [sha for _ref, sha, _r, _s in pushes if not ZERO_OID.fullmatch(sha)]
    states = _adoption(top, [f"{sha}:{SOURCES}" for sha in tips])
    line = None
    for sha, state in zip(tips, states, strict=True):
        if state is not True:
            continue
        where = ("--", ":(glob)**/.gitattributes")
        try:
            grep = ("grep", "-qF", "-e", "filter=lfs", sha, *where)
            found = _git(top, *grep, ok=(0, 1), true_objects=True).returncode == 0
        except GitError:
            line = LFS_PUSH_LINE.replace("this repo uses", "this repo may use")
            continue
        if found:
            line = LFS_PUSH_LINE
            break
    if line:
        print(line)


def scan_push(top: Path, remote: str, text: str, url: str = "") -> int:
    """Refuse a push that reaches a denied blob, adds an unlisted guarded blob or drops SOURCES.

    A push in which no tip's SOURCES.yml adopts the guard prints nothing.
    """
    started = time.monotonic()
    pushes = _parse_push_lines(text)
    named = remote in _git(top, "remote").stdout.split()
    tips = [(sha, ref) for ref, sha, _r, _s in pushes if not ZERO_OID.fullmatch(sha)]
    tips += _ref_tips(top, remote, named)
    if all(state is False for state in _adoption(top, [f"{s}:{SOURCES}" for s, _ in tips])):
        return OK
    _lfs_notice(top, pushes)
    _commit, push_mode, _where = mode(top)
    if push_mode == "off":
        print(PUSH_OFF_LINE)
        return OK
    copies, deny, copy_globs, problems, by_tip = _tip_copies(top, tips, object_format(top))
    if problems:
        for line in problems:
            print(line)
        return REFUSED
    data_globs = tuple(sorted(copy_globs | set(data_paths(top))))
    known = set().union(*(c.paths for c in copies)) if copies else set()
    excl = [f"--remotes={remote}"] if named else []
    if not excl:
        _debug("full walk: the remote is not a configured remote's name")
    lines: list[str] = []
    history = False
    live, active, inactive = _accepted(top, url, pushes, by_tip)
    skipped: dict[str, str] = {}  # accepted oid the deny walk met -> its record's row
    for _local_ref, sha, remote_ref, _remote_sha in pushes:
        if ZERO_OID.fullmatch(sha):
            continue
        range_args = [sha, "--not", *excl] if excl else [sha]
        lines.extend(line for line in _removals(top, range_args) if line not in lines)
        if deny:
            began = time.monotonic()
            listed = _rows(_git(top, "rev-list", "--objects", sha, keep_cr=True).stdout)
            seen: set[str] = set()
            for row in listed:
                oid, _, path = row.partition(" ")
                if oid in deny and oid not in seen:
                    seen.add(oid)
                    if oid in active.get(sha, {}):
                        skipped[oid] = active[sha][oid]["accepted_published"]["row"]
                        continue
                    history = True
                    lines.append(
                        f"{path or oid}: {deny[oid]} blob {oid[:SHORT_OID]} is reachable from "
                        f"{remote_ref}"
                    )
            _debug(f"deny walk {len(listed)} objects in {time.monotonic() - began:.2f}s")
        else:
            _debug("deny walk skipped (empty deny set)")
        if sha in active:
            began = time.monotonic()
            found = _introductions(top, sha, live, active[sha])
            history = history or bool(found)
            lines.extend(line for line in found if line not in lines)
            _debug(f"introduction check in {time.monotonic() - began:.2f}s")
        began = time.monotonic()
        listed = _rows(_git(top, "rev-list", "--objects", *range_args, keep_cr=True).stdout)
        wanted = []
        for row in listed:
            oid, _, path = row.partition(" ")
            if (
                path
                and oid not in deny
                and (path in known or any(glob_match(g, path) for g in data_globs))
            ):
                wanted.append((oid, path))
        kinds = (
            _git(
                top,
                "cat-file",
                "--batch-check=%(objecttype) %(objectname)",
                stdin="".join(f"{oid}\n" for oid, _p in wanted),
            ).stdout.splitlines()
            if wanted
            else []
        )
        if len(kinds) != len(wanted):
            raise GitError("git cat-file --batch-check answered a different number of lines")
        judged = 0
        for (oid, path), kind in zip(wanted, kinds, strict=True):
            if not kind.startswith("blob "):
                continue
            judged += 1
            verdicts = [c.judge(path, oid, data_globs) for c in copies]
            if any(v in ("covered", "own") for v in verdicts):
                continue
            worst = max(verdicts, key=lambda v: RANK.get(v, -1))
            lines.append(f"{path}: {worst} (blob {oid[:SHORT_OID]}, pushed as {remote_ref})")
        _debug(f"range scan: {judged} guarded blob(s) judged in {time.monotonic() - began:.2f}s")
    if history:
        lines.append(HISTORY_LINE)
    for line in lines:
        print(line)
    for name, reason in inactive.items():
        print(f"notice: accepted-published record for {name} is inactive for this push: {reason}")
    if skipped:
        rows = ", ".join(dict.fromkeys(skipped.values()))
        print(
            f"⚠️  {len(skipped)} accepted-published blob(s) already on the destination were not "
            f"refused (SOURCES.yml; rows {rows})"
        )
    _debug(f"scan-push total {time.monotonic() - started:.2f}s")
    return REFUSED if lines else OK


def _cmd_scan_push(args: argparse.Namespace) -> int:
    return scan_push(repo_top(), args.remote, sys.stdin.read(), args.url)


def _cmd_adopted(_args: argparse.Namespace) -> int:
    """Exit 0 if the index or a local branch tip adopts, 1 if none does, 3 if it cannot tell."""
    try:
        top = repo_top()
        tips = _git(top, "for-each-ref", "--format=%(objectname)", "refs/heads/").stdout.split()
        states = _adoption(top, [f":{SOURCES}", *(f"{oid}:{SOURCES}" for oid in tips)])
    except GitError:
        raise
    except Exception as exc:  # an uncaught error exits 1, which would read as "not adopted"
        print(f"hyper_data: cannot tell: {_why(exc)}", file=sys.stderr)
        return CANNOT
    if True in states:
        return OK
    if None in states:
        print(f"hyper_data: cannot tell: {NOT_YAML}", file=sys.stderr)
        return CANNOT
    return REFUSED


# ---- the private store ----

STORE_DEFAULT = "~/.hacf-data/"


def store_root(top: Path) -> Path:
    """The private store: the local key, else the default named by project_id or the folder."""
    done = _git(top, "config", "--local", "--get", "hacf.dataStore", ok=(0, 1))
    value = done.stdout.strip() if done.returncode == 0 else ""
    if value:
        root = Path(os.path.expanduser(value))
        if not root.is_absolute():
            raise ConfigError("hacf.dataStore must be an absolute or ~-relative path")
    else:
        block = _hacf_data(top)
        name = block.get("project_id") if isinstance(block, dict) else None
        if name is None:
            name = top.name
        if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\\" in name:
            raise ConfigError("data.project_id must be a single path segment")
        root = Path(os.path.expanduser(f"{STORE_DEFAULT}{name}"))
    real, inside = Path(os.path.realpath(root)), Path(os.path.realpath(top))
    if real == inside or inside in real.parents:
        raise ConfigError(f"the data store must be outside the repository: {real} is in {inside}")
    if real in inside.parents:
        raise ConfigError(
            f"the data store must be outside the repository: {real} contains {inside}"
        )
    return root


def file_sha256(path: Path) -> str:
    """The sha256 of a file, streamed: the only byte read of a store file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _store_state(path: Path, want: Any) -> str:
    """`present`, `absent` or `mismatch` for a store file against its recorded sha256."""
    try:
        have = file_sha256(path)
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return "absent"
    return "present" if have == want else "mismatch"


def _store_entries(data: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        (e for e in _entries(data) if isinstance(e.get("store"), str)), key=lambda e: e["store"]
    )


def _store_entry(data: dict[str, Any], ref: str) -> dict[str, Any]:
    """The `store:` entry a ref names, by its path or one of its cases."""
    for entry in _store_entries(data):
        cases = entry.get("cases")
        if entry["store"] == ref or (isinstance(cases, list) and ref in cases):
            return entry
    raise ConfigError(f"unknown store ref: {ref}")


def require(ref: str, root: Path | str | None = None) -> Path:
    """For project tests: the store file's path, or a pytest skip that says why."""
    top = repo_top()
    entry = _store_entry(_read_sources(top, None, False), ref)
    base = Path(root) if root is not None else store_root(top)
    path = base / entry["store"]
    state = _store_state(path, entry.get("sha256"))
    if state != "present":
        import pytest  # lazily: a project's tests have it, the kit's commands need not

        pytest.skip(f"research-use data {'absent' if state == 'absent' else 'mismatched'}: {ref}")
    return path


def _cmd_resolve(args: argparse.Namespace) -> int:
    top = repo_top()
    root = store_root(top)
    entry = _store_entry(_read_sources(top, None, False), args.ref)
    path = root / entry["store"]
    state = _store_state(path, entry.get("sha256"))
    if state != "present":
        print(f"{'absent' if state == 'absent' else 'mismatch'}: {args.ref}")
        return REFUSED
    print(path)
    return OK


def store_report_lines(data: dict[str, Any], root: Path) -> list[str]:
    """One line per store entry, then the summary line."""
    counts = {"present": 0, "absent": 0, "mismatch": 0}
    out = []
    for entry in _store_entries(data):
        state = _store_state(root / entry["store"], entry.get("sha256"))
        counts[state] += 1
        cases = entry.get("cases")
        out.append(
            f"{entry['store']}\t{state}\t{','.join(cases) if isinstance(cases, list) else ''}"
        )
    out.append(
        f"store: {counts['present']} present, {counts['absent']} absent, "
        f"{counts['mismatch']} mismatched ({root})"
    )
    return out


def _cmd_store_report(_args: argparse.Namespace) -> int:
    top = repo_top()
    root = store_root(top)
    for line in store_report_lines(_read_sources(top, None, False), root):
        print(line)
    return OK


# ---- release lines ----

SKIP_SUFFIX = "; data absent, tests skipped"
DATA_HEADING = "### Data licence"


def _licence_display(licence: Any) -> str:
    """The display name safe_licences.yml gives a licence id (the first safe part of an OR)."""
    if not isinstance(licence, str):
        return "covered"
    source = hyper_licences.load()
    for part in licence.split(" OR "):
        for row in (*source["code_and_data"], *source["data_only"]):
            if part in row.get("ids", []):
                return row["display"]
    return licence


def _what(entry: dict[str, Any]) -> str:
    verdict = entry.get("verdict")
    if verdict == "covered":
        return _licence_display(entry.get("licence"))
    if verdict == "own":
        return "own data"
    return verdict if verdict in VERDICTS else "unknown"


def _source(entry: dict[str, Any]) -> str:
    if isinstance(entry.get("doi"), str):
        return f"https://doi.org/{entry['doi']}"
    return entry["url"] if isinstance(entry.get("url"), str) else "none"


def release_rows(data: dict[str, Any], root: Path | None = None) -> list[tuple[str, bool]]:
    """(line, absent) per case per entry, by case then entry order; `absent` needs a store root."""
    rows: list[tuple[str, int, str, bool]] = []
    for order, entry in enumerate(_entries(data)):
        cases = entry.get("cases")
        if not isinstance(cases, list):
            continue
        in_store = isinstance(entry.get("store"), str)
        absent = bool(
            in_store
            and root is not None
            and _store_state(root / entry["store"], entry.get("sha256")) != "present"
        )
        where = "private store, not published" if in_store else "in repo"
        for case in sorted({c for c in cases if isinstance(c, str)}):
            line = f"- {case}: {_what(entry)}; {_source(entry)}; {where}"
            rows.append((case, order, line, absent))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [(line, absent) for _case, _order, line, absent in rows]


def _cmd_release_lines(args: argparse.Namespace) -> int:
    top = repo_top()
    if not (top / SOURCES).is_file():
        print(f"hyper_data: {SOURCES}: not found", file=sys.stderr)
        return REFUSED
    state = adopted_text(_sources_text(top, None, False))
    if state is not True:
        print(NOT_ADOPTED if state is False else NOT_YAML, file=sys.stderr)
        return REFUSED
    data = _read_sources(top, None, False)
    root = store_root(top) if args.mark_absent else None
    for line, absent in release_rows(data, root):
        print(line + (SKIP_SUFFIX if absent else ""))
    return OK


def release_check(top: Path, listed: list[str] | None) -> tuple[list[str], list[str]]:
    """(problems, information) for a release whose `### Data licence` bullets are `listed`.

    `listed` is None when the dated section has no such subsection. The set of lines must equal
    `release-lines`; a store entry that is absent or mismatched now must say so on its line.
    """
    data = _read_sources(top, None, False)
    try:
        fmt = object_format(top)
    except GitError:
        fmt = "sha1"
    invalid = validate_sources(data, fmt)
    if invalid:
        return [f"{SOURCES}: {line}" for line in invalid], []
    root = store_root(top) if _store_entries(data) else None
    rows = release_rows(data, root)
    info = store_report_lines(data, root) if root is not None else []
    problems: list[str] = []
    expected = {line for line, _absent in rows}
    given = {line.removesuffix(SKIP_SUFFIX) for line in listed or []}
    if listed is None:
        problems.append(f"the release section has no `{DATA_HEADING}` subsection")
    for line in sorted(expected - given):
        problems.append(f"`{DATA_HEADING}` lacks the line: {line}")
    for line in sorted(given - expected):
        problems.append(f"`{DATA_HEADING}` has a line `release-lines` does not print: {line}")
    said = {line for line in listed or [] if line.endswith(SKIP_SUFFIX)}
    for line, absent in rows:
        if absent and line + SKIP_SUFFIX not in said and line in given:
            problems.append(
                f"data absent or mismatched here, so the line must end `{SKIP_SUFFIX[2:]}`: {line}"
            )
    return problems, info


def _cmd_hash_store(args: argparse.Namespace) -> int:
    """Record each present store file's sha256 and git object id (hash-object, never -w)."""
    top = repo_top()
    root = store_root(top)
    data = _read_sources(top, None, False)
    printed: list[dict[str, Any]] = []
    changed = refused = False
    for entry in _store_entries(data):
        path = root / entry["store"]
        state = _store_state(path, entry.get("sha256"))
        if state != "present":
            print(f"# {'absent' if state == 'absent' else 'mismatch'}: {entry['store']}")
            refused = refused or state == "mismatch"
            continue
        oid = _git(top, "hash-object", "--no-filters", "--", str(path)).stdout.strip()
        known = _oid_list(entry)
        merged = known if oid in known else [*known, oid]
        printed.append({"store": entry["store"], "sha256": entry["sha256"], "git_oid": merged})
        if oid not in known:
            entry["git_oid"] = merged
            changed = True
    if printed:
        sys.stdout.write(yaml.safe_dump(printed, sort_keys=False))
    if refused:
        return REFUSED
    if args.write and changed:
        header = _yaml_header((top / SOURCES).read_text(encoding="utf-8"))
        raw = data.get("entries")
        _write_sources(top, raw if isinstance(raw, list) else [], header)
    return OK


def _add_source(sub: argparse.ArgumentParser) -> None:
    group = sub.add_mutually_exclusive_group()
    group.add_argument("--rev", help="read SOURCES.yml from this revision")
    group.add_argument("--index", action="store_true", help="read the staged SOURCES.yml")


def main(argv: list[str] | None = None) -> int:
    """Run the command line; return its exit code."""
    parser = argparse.ArgumentParser(prog="hyper_data.py", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    val = sub.add_parser("validate", help="check SOURCES.yml and the data block")
    _add_source(val)
    val.set_defaults(fn=_cmd_validate)
    ver = sub.add_parser("verdict", help="the effective verdict of a repo path")
    ver.add_argument("path")
    ver.add_argument("--oid", help="look the file up by its git object id")
    _add_source(ver)
    ver.set_defaults(fn=_cmd_verdict)
    att = sub.add_parser("attribution", help="render DATA_ATTRIBUTION.md")
    att.add_argument("--check", action="store_true", help="exit 1 if the tracked file differs")
    _add_source(att)
    att.set_defaults(fn=_cmd_attribution)
    inv = sub.add_parser("inventory", help="HEAD files hashed, history listed by object id")
    _add_source(inv)
    inv.set_defaults(fn=_cmd_inventory)
    ado = sub.add_parser("adopt", help="write SOURCES.yml and the data block, or convert a table")
    ado.add_argument("--from-ts", metavar="FILE", help="a Markdown path/sha256 table to convert")
    ado.add_argument(
        "--repo-prefix", default="", help="the repo folder the table's paths sit under"
    )
    ado.set_defaults(fn=_cmd_adopt)
    sub.add_parser("mode", help="the commit and push modes").set_defaults(fn=_cmd_mode)
    sub.add_parser("adopted", help="exit 0 if this repo adopted the guard").set_defaults(
        fn=_cmd_adopted
    )
    res = sub.add_parser("resolve", help="the path of a store file, by its ref or a case")
    res.add_argument("ref")
    res.set_defaults(fn=_cmd_resolve)
    sub.add_parser("store-report", help="the state of every store file").set_defaults(
        fn=_cmd_store_report
    )
    rel = sub.add_parser("release-lines", help="one data-licence line per case, for the CHANGELOG")
    rel.add_argument(
        "--mark-absent", action="store_true", help="mark a store entry whose data is not here"
    )
    rel.set_defaults(fn=_cmd_release_lines)
    hsh = sub.add_parser("hash-store", help="print or record each store file's sha256 and oid")
    hsh.add_argument("--write", action="store_true", help="update SOURCES.yml in place")
    hsh.set_defaults(fn=_cmd_hash_store)
    scan = sub.add_parser("scan-push", help="judge the refs a push sends (the pre-push check)")
    scan.add_argument("remote", help="the remote's name, or its URL")
    scan.add_argument("url", help="the remote's URL")
    scan.set_defaults(fn=_cmd_scan_push)
    chk = sub.add_parser("check", help="judge the staged change set (the pre-commit check)")
    chk.add_argument("--staged", action="store_true", required=True, help="check the index")
    chk.set_defaults(fn=_cmd_check)
    args = parser.parse_args(argv)
    try:
        return args.fn(args)
    except NewerSchema as exc:
        print(f"hyper_data: {exc}", file=sys.stderr)
        return CANNOT
    except SourcesError as exc:
        print(str(exc))
        return REFUSED
    except (ConfigError, hyper_licences.LicenceSourceError) as exc:
        print(f"hyper_data: {exc}", file=sys.stderr)
        return USAGE
    except GitError as exc:
        print(f"hyper_data: cannot tell: {exc}", file=sys.stderr)
        return CANNOT
    except OSError as exc:
        print(f"hyper_data: cannot tell: {_why(exc)}", file=sys.stderr)
        return CANNOT


if __name__ == "__main__":
    sys.exit(main())
