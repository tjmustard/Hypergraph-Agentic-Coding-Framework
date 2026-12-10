#!/usr/bin/env python3
"""Read the one safe-licence source and render the rule from it (HACF v0.6.14).

`.agents/config/safe_licences.yml` lists the licences that are safe for code and data, the one that
is safe for data only, and examples that are not safe. This script matches an SPDX expression
against it exactly (case-sensitive, no prefixes), renders the kit's prose, and `diff`s a deployed
copy of CULTURE.md or a compact core against the render. Read-only; no network.

    hyper_licences.py list
    hyper_licences.py check <expr> [--data]    exit 0 safe, 1 not safe
    hyper_licences.py diff <file>              exit 0 same, 1 differs, 2 unreadable or no such line
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - exercised by a shim in the tests
    print("hyper_licences: PyYAML is missing", file=sys.stderr)
    sys.exit(3)

SCHEMA = "hacf.licences/v1"
DEFAULT_SOURCE = Path(__file__).resolve().parent.parent / "config" / "safe_licences.yml"

CULTURE_NOT_SAFE = (
    "- **Not safe:** GPL, LGPL, AGPL, MPL, EUPL, a non-commercial or no-derivatives licence, a "
    "source-available licence (Commons Clause, {busl}, SSPL), no licence, or one you cannot "
    "identify. Work from the documentation, the specification or papers only."
)
CULTURE_DATA = (
    "- **For data, also safe:** {data}, with attribution. CC BY covers data files only; code "
    "inside a dataset follows the code list. A share-alike, non-commercial or unlicensed dataset, "
    "and publisher supplementary information, are research-use: keep them out of git, and build "
    "only your own clean-room data from them (for a structure, its 2D graph and the DOI)."
)


class LicenceSourceError(Exception):
    """The source file is missing, unparsable or not the expected schema."""


def load(path: str | Path | None = None) -> dict:
    """Return the parsed source; raise LicenceSourceError if it cannot be used."""
    target = Path(path) if path is not None else DEFAULT_SOURCE
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise LicenceSourceError(f"cannot read {target}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise LicenceSourceError(f"{target}: not a {SCHEMA} file")
    for key in ("code_and_data", "data_only", "not_safe"):
        if not isinstance(data.get(key), list):
            raise LicenceSourceError(f"{target}: {key} is not a list")
    return data


def _ids(rows: list[dict]) -> set[str]:
    return {i for row in rows for i in row.get("ids", [])}


def is_safe(expr: str, scope: str, source: dict | None = None) -> bool:
    """True if `expr` is safe for `scope` ("code" or "data").

    An exact id, or ids joined by single-spaced ` OR ` (no parentheses), where any part is safe.
    Anything else (AND, WITH, parentheses, a name with spaces, a different case) is not safe.
    """
    if scope not in ("code", "data"):
        raise ValueError(f"scope must be 'code' or 'data', not {scope!r}")
    data = source if source is not None else load()
    allowed = _ids(data["code_and_data"])
    if scope == "data":
        allowed |= _ids(data["data_only"])
    parts = expr.split(" OR ")
    if any(not part or part != part.strip() or any(c in part for c in " ()") for part in parts):
        return False
    return any(part in allowed for part in parts)


def needs_attribution(licence_id: str, source: dict | None = None) -> bool:
    """True for a data-only id marked `attribution: required`."""
    data = source if source is not None else load()
    return any(
        licence_id in row.get("ids", []) and row.get("attribution") == "required"
        for row in data["data_only"]
    )


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _displays(data: dict) -> list[str]:
    return [row["display"] for row in data["code_and_data"]]


def culture_safe_line(source: dict | None = None) -> str:
    """The CULTURE.md Safe bullet."""
    data = source if source is not None else load()
    names = _join(_displays(data))
    return f"- **Safe:** {names}, or a dual licence that lets you pick one of them."


def culture_data_line(source: dict | None = None) -> str:
    """The CULTURE.md data bullet."""
    data = source if source is not None else load()
    return CULTURE_DATA.format(data=data["data_only"][0]["display"])


def culture_not_safe_line(source: dict | None = None) -> str:
    """The CULTURE.md Not-safe bullet; BUSL is named by its display."""
    data = source if source is not None else load()
    busl = next(r["display"] for r in data["not_safe"] if "BUSL-1.1" in r.get("ids", []))
    return CULTURE_NOT_SAFE.format(busl=busl)


def compact_safe_sentence(source: dict | None = None) -> str:
    """The Safe sentence that ends line 22 of every compact core."""
    data = source if source is not None else load()
    return (
        f"Safe: {_join(_displays(data))} (or a dual licence offering one); for data also "
        f"{data['data_only'][0]['display']} with attribution; any other licence, or none, is not "
        "safe until the person says so."
    )


def _first(lines: list[str], prefix: str) -> int | None:
    return next((n for n, line in enumerate(lines) if line.startswith(prefix)), None)


def diff_file(path: str | Path, source: dict | None = None) -> tuple[int, str]:
    """Compare a CULTURE.md or compact core with the render; return (exit code, diff text)."""
    data = source if source is not None else load()
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        return 2, f"cannot read {path}: {exc}\n"
    want: list[tuple[int | None, str, str]] = []
    if any(line.startswith("- **Safe:**") for line in lines):
        for prefix, text in (
            ("- **Safe:**", culture_safe_line(data)),
            ("- **For data, also safe:**", culture_data_line(data)),
            ("- **Not safe:**", culture_not_safe_line(data)),
        ):
            want.append((_first(lines, prefix), prefix, text))
    else:
        n = next((i for i, line in enumerate(lines) if "Safe:" in line), None)
        if n is not None:
            sentence = compact_safe_sentence(data)
            head = lines[n][: lines[n].index("Safe:")]
            want.append((n, "Safe:", head + sentence))
    if not want:
        return 2, f"{path}: no Safe line found\n"
    old: list[str] = []
    new: list[str] = []
    for n, prefix, text in want:
        old.append(lines[n] if n is not None else f"(no line starting {prefix})")
        new.append(text)
    if old == new:
        return 0, ""
    out = difflib.unified_diff(old, new, fromfile=str(path), tofile="render", lineterm="")
    return 1, "\n".join(out) + "\n"


def _cmd_list(_args: argparse.Namespace) -> int:
    data = load()
    for scope, key in (("code+data", "code_and_data"), ("data", "data_only")):
        for row in data[key]:
            print(f"{scope}\t{row['display']}\t{', '.join(row['ids'])}")
    for row in data["not_safe"]:
        print(f"not-safe\t{row['display']}\t{', '.join(row['ids'])}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    scope = "data" if args.data else "code"
    if is_safe(args.expr, scope):
        print("safe")
        return 0
    print(f"not safe: {args.expr!r} is not an exact id in the {scope} list")
    return 1


def _cmd_diff(args: argparse.Namespace) -> int:
    code, text = diff_file(args.file)
    sys.stdout.write(text)
    return code


def main(argv: list[str] | None = None) -> int:
    """Run the command line; return its exit code."""
    parser = argparse.ArgumentParser(prog="hyper_licences.py", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="print every row").set_defaults(fn=_cmd_list)
    chk = sub.add_parser("check", help="is this SPDX expression safe?")
    chk.add_argument("expr")
    chk.add_argument("--data", action="store_true", help="judge it for data, not code")
    chk.set_defaults(fn=_cmd_check)
    dif = sub.add_parser("diff", help="compare a deployed CULTURE.md or compact core")
    dif.add_argument("file")
    dif.set_defaults(fn=_cmd_diff)
    args = parser.parse_args(argv)
    try:
        return args.fn(args)
    except LicenceSourceError as exc:
        print(f"hyper_licences: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
