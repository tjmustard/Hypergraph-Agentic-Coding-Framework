#!/usr/bin/env python3
"""hacf-payload-scan.py: scan a remote job's payload before it leaves this host.

    hacf-payload-scan.py --tar <payload.tar> [--tar <history-blobs.tar>]
                         [--profile <path>] [--digests <path>] --json

The rules are the failing rules of the release export's scan (dev/release_export.py `run_scan`),
and every member of every tar is scanned. The digest file's strict literals and private addresses
fail anywhere. The generic rules (the built-in home-root literals, email addresses off the
profile's allowlist and the profile's raw-only JSON keys) fail:

- with no profile, on every member;
- with a profile, only on the paths it would publish: not the ones an `exclude` row of its latest
  release covers. There its `allowlist` rows apply, each with its exact count or blob digest.

Advisory patterns never fail and are not reported. Members are read from the tar, never extracted;
the payload's history bundle is skipped, its blobs arriving in the second tar.

Output is one JSON object: result (clean, hit or unknown), profile (hacf or base), files and
labels. It holds labels only: never a matched literal, a digest-file line or a path.

The digest file is --digests, else $HACF_EXPORT_DIGESTS, else
${XDG_CONFIG_HOME:-$HOME/.config}/hacf/export-digests: the first that is a readable file. Whatever
cannot be judged (no digest file, a malformed one, one lacking a label the profile requires, an
unreadable profile or tar) is unknown, never clean.

Exit codes: 0 clean, 1 hit, 3 unknown, 2 usage. Standard library only; Python 3.9 or later.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tarfile

EXIT_CODES = {"clean": 0, "hit": 1, "unknown": 3}
BUNDLE_MEMBER = ".hacf-runner/history.bundle"
# The release export's built-in strict literals, built from fragments so this file holds neither.
TOOL_LITERALS = {"home-dir": "/" + "home/", "users-dir": "/" + "Users/"}
RAW_KEY = "raw-key"
DIGEST_PATTERN = "private address"
DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
LABEL_RE = re.compile(r"[a-z][a-z0-9-]{0,40}\Z")
EMAIL_RE = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PROFILE_MAX_BYTES = 256 * 1024
PROFILE_REL = "dev/release_export.yml"  # the only path a raw-key allowlist row may name
VERSION_RE = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\Z")
EMAIL_PATTERN = "email:"
BINARY_SNIFF = 8000  # git's own heuristic: a NUL byte in the first 8000 bytes means binary
WINDOW_BATCH = 1 << 16


class Unknown(Exception):
    """Something needed to judge the payload is missing or cannot be read."""


# ------------------------------------------------------------------------------- the digest file


def digest_path(arg: str | None) -> str | None:
    """The first of --digests, $HACF_EXPORT_DIGESTS and the per-user file that is readable."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.environ.get("HOME", "/nonexistent"), ".config"
    )
    for source in (arg, os.environ.get("HACF_EXPORT_DIGESTS"), f"{config}/hacf/export-digests"):
        if source and os.path.isfile(source) and os.access(source, os.R_OK):
            return source
    return None


class Digests:
    """The private digest file: private literals and addresses, known only as digests."""

    def __init__(self, path: str) -> None:
        """Read the file; any line of no known shape makes the whole file unusable."""
        self.addresses: dict[str, str] = {}  # sha256 -> label
        self.windows: list[tuple[str, int, str, str]] = []  # sha, length, label, level
        self.labels: set[str] = set()
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except (OSError, UnicodeDecodeError):
            raise Unknown from None
        for line in map(str.strip, lines):
            if not line or line.startswith("#"):
                continue
            if re.search(r"[\x00-\x1f]", line) or not self._line(line):
                raise Unknown
        if not self.labels:
            raise Unknown

    def _line(self, line: str) -> bool:
        words = line.split()
        if words[0] == "window" and len(words) == 5:
            _, digest, length, label, level = words
            if not (DIGEST_RE.match(digest) and length.isdigit() and LABEL_RE.match(label)):
                return False
            if not 1 <= int(length) <= 256 or level not in ("strict", "advisory"):
                return False
            self.windows.append((digest, int(length), label, level))
        elif words[0] == "regex" and len(words) >= 4:
            # Advisory only: checked for shape, never matched.
            label, level = words[1], words[2]
            if not LABEL_RE.match(label) or level != "advisory":
                return False
            try:
                re.compile(line.split(None, 3)[3].encode("utf-8"))
            except re.error:
                return False
        elif DIGEST_RE.match(words[0]) and len(words) <= 2:
            label = words[1] if len(words) == 2 else f"#{len(self.addresses) + 1}"
            if "@" in label:
                return False
            self.addresses[words[0]] = label
        else:
            return False
        self.labels.add(label)
        return True


# ------------------------------------------------------------------------------------ the profile

# The standard library has no YAML reader. This one reads the block mappings, block and flow lists
# and plain or quoted scalars that the profile's two sections use, and refuses anything else.
_YAML_KEY = re.compile(r"([A-Za-z0-9_-]+):(?:[ \t]+(.*))?\Z")
_YAML_ESCAPE = re.compile(r"\\(x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|.)")
_YAML_QUOTED = r""""(?:[^"\\]|\\.)*"|'(?:[^']|'')*'"""
_YAML_FLOW_ITEM = re.compile(rf"""\s*({_YAML_QUOTED}|[^,\[\]{{}}"'#&*!|>%@`][^,\[\]{{}}]*)\s*""")


def _uncommented(line: str) -> str:
    """`line` without its comment: a `#` outside quotes at the start or after a space."""
    quote = ""
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == "\\" and quote == '"':
                index += 1
            elif char == quote:
                quote = ""
        elif char in "\"'" and (index == 0 or line[index - 1] in " \t[,"):
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] in " \t"):
            return line[:index].rstrip()
        index += 1
    return line.rstrip()


def _escape(match: re.Match) -> str:
    code = match[1]
    if code[0] in "xu" and len(code) > 1:
        return chr(int(code[1:], 16))
    simple = {"\\": "\\", '"': '"', "/": "/", "n": "\n", "t": "\t"}
    if code not in simple:
        raise Unknown
    return simple[code]


def _scalar(text: str) -> object:
    if text.startswith('"'):
        if not re.fullmatch(r'"(?:[^"\\]|\\.)*"', text):
            raise Unknown
        return _YAML_ESCAPE.sub(_escape, text[1:-1])
    if text.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", text):
            raise Unknown
        return text[1:-1].replace("''", "'")
    if text == "{}":
        return {}
    if text.startswith("["):
        if not text.endswith("]"):
            raise Unknown
        items, inner, pos = [], text[1:-1], 0
        while inner[pos:].strip():
            match = _YAML_FLOW_ITEM.match(inner, pos)
            if not match:
                raise Unknown
            items.append(_scalar(match[1].strip()))
            pos = match.end()
            if pos < len(inner):
                if inner[pos] != ",":
                    raise Unknown
                pos += 1
        return items
    if text[:1] in tuple("&*!|>%@`{]},"):
        raise Unknown
    return text


def _block(lines: list[tuple[int, str]], pos: int) -> tuple[object, int]:
    """The list or mapping that starts at `lines[pos]`, and the position after it."""
    indent, text = lines[pos]
    if text == "-" or text.startswith("- "):
        items = []
        while pos < len(lines) and lines[pos][0] == indent and lines[pos][1].startswith("- "):
            rest = lines[pos][1][2:].lstrip()
            if _YAML_KEY.match(rest):
                # A mapping that starts on its item's line continues two columns further in.
                lines[pos] = (indent + len(lines[pos][1]) - len(rest), rest)
                item, pos = _block(lines, pos)
            else:
                item, pos = _scalar(rest), pos + 1
            items.append(item)
        return items, pos
    mapping: dict = {}
    while pos < len(lines) and lines[pos][0] == indent:
        match = _YAML_KEY.match(lines[pos][1])
        if not match or match[1] in mapping:
            raise Unknown
        key, value = match[1], match[2]
        pos += 1
        if value:
            mapping[key] = _scalar(value)
            continue
        nested = pos < len(lines) and (
            lines[pos][0] > indent or (lines[pos][0] == indent and lines[pos][1].startswith("- "))
        )
        if not nested:
            raise Unknown
        mapping[key], pos = _block(lines, pos)
    return mapping, pos


def _section(source: list[str], name: str) -> object:
    """The value of the top-level key `name`, or None when the file has no such key."""
    starts = [i for i, line in enumerate(source) if re.match(rf"{name}:(\s|\Z)", line)]
    if not starts:
        return None
    if len(starts) > 1:
        raise Unknown
    lines = [(0, _uncommented(source[starts[0]]))]
    for line in source[starts[0] + 1 :]:
        text = _uncommented(line)
        if not text.strip():
            continue
        indent = len(text) - len(text.lstrip(" "))
        if indent == 0 and not text.startswith("- "):
            break
        lines.append((indent, text.lstrip(" ")))
    value, end = _block(lines, 0)
    if end != len(lines):
        raise Unknown
    return value[name]


def _strings(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise Unknown
    return value


def _version(value: object) -> tuple[int, int, int]:
    match = VERSION_RE.match(value) if isinstance(value, str) else None
    if not match:
        raise Unknown
    return int(match[1]), int(match[2]), int(match[3])


def _applies(selector: object, latest: tuple[int, int, int]) -> bool:
    """Whether a `versions:` selector (`all`, `<v>`, `<=<v>`, `>=<v>`) covers `latest`."""
    if selector == "all":
        return True
    if not isinstance(selector, str):
        raise Unknown
    operator = selector[:2] if selector[:2] in ("<=", ">=") else ""
    bound = _version(selector[len(operator) :])
    return {"<=": latest <= bound, ">=": latest >= bound}.get(operator, latest == bound)


def _rows(value: object) -> list[dict]:
    """A list of mappings whose values are all non-empty strings."""
    if not isinstance(value, list) or not all(
        isinstance(row, dict) and all(isinstance(item, str) and item for item in row.values())
        for row in value
    ):
        raise Unknown
    return value


class Rules:
    """What the profile adds to the base rules; without one, nothing."""

    def __init__(self, path: str | None) -> None:
        """Read the profile's sections the scan uses, with the release export's checks."""
        self.keys: list[str] = []
        self.emails: list[str] = []
        self.required: list[str] = []
        self.excluded: list[str] = []  # the paths and `dir/` prefixes not published
        self.allow: list[dict] = []  # the allowlist rows of the latest release
        if path is None:
            return
        try:
            with open(path, "rb") as handle:
                data = handle.read(PROFILE_MAX_BYTES + 1)
            if len(data) > PROFILE_MAX_BYTES:
                raise Unknown
            source = data.decode("utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            raise Unknown from None
        self._scan(_section(source, "scan"))
        required = _section(source, "required_digest_labels")
        self.required = _strings([] if required is None else required)
        releases = _section(source, "releases")
        if not isinstance(releases, list) or not releases:
            raise Unknown
        latest = max(_version(r.get("version") if isinstance(r, dict) else r) for r in releases)
        for row in _rows(_section(source, "exclude")):
            if set(row) != {"path", "reason", "versions"}:
                raise Unknown
            if _applies(row["versions"], latest):
                self.excluded.append(row["path"])
        for row in _rows(_section(source, "allowlist")):
            self._check_allow(row)
            if _applies(row["versions"], latest):
                self.allow.append(row)

    def _scan(self, scan: object) -> None:
        expected = {"strict", "strict_keys", "email_allowlist", "advisory"}
        if not isinstance(scan, dict) or set(scan) != expected:
            raise Unknown
        held = set()
        for row in scan["strict"] if isinstance(scan["strict"], list) else [None]:
            if not isinstance(row, dict) or set(row) != {"label", "literal"}:
                raise Unknown
            label, literal = row["label"], row["literal"]
            if not isinstance(label, str) or TOOL_LITERALS.get(label) != literal:
                raise Unknown
            held.add(label)
        if held != set(TOOL_LITERALS):
            raise Unknown
        self.keys = _strings(scan["strict_keys"])
        if not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", k) for k in self.keys):
            raise Unknown
        self.emails = _strings(scan["email_allowlist"])

    def _check_allow(self, row: dict) -> None:
        """A text row {path, pattern, count} or a binary row {path, blob_sha256}."""
        shared = {"path", "reason", "versions"}
        if set(row) == shared | {"blob_sha256"}:
            if not DIGEST_RE.match(row["blob_sha256"]):
                raise Unknown
            return
        if set(row) != shared | {"pattern", "count"}:
            raise Unknown
        pattern = row["pattern"]
        if not re.fullmatch(r"[1-9][0-9]*", row["count"]):
            raise Unknown
        if pattern == RAW_KEY:
            if row["path"] != PROFILE_REL:
                raise Unknown
        elif pattern not in TOOL_LITERALS and not pattern.startswith(EMAIL_PATTERN):
            raise Unknown  # never a digest-file label

    def published(self, path: str) -> bool:
        """Whether the export would publish `path` (a directory's ends in `/`)."""
        return not any(
            path.startswith(row) if row.endswith("/") else path == row for row in self.excluded
        )

    def allows(self, path: str, pattern: str, count: int, data: bytes, used: set[int]) -> bool:
        """Whether an allowlist row covers a file's hit; a row for it is noted in `used`."""
        binary = b"\0" in data[:BINARY_SNIFF]
        if binary and pattern.startswith(EMAIL_PATTERN):
            return False  # an email is allowlisted only by the email allowlist
        for index, row in enumerate(self.allow):
            if row["path"] != path:
                continue
            if binary and "blob_sha256" in row:
                used.add(index)
                return row["blob_sha256"] == hashlib.sha256(data).hexdigest()
            if not binary and row.get("pattern") == pattern:
                used.add(index)
                return int(row["count"]) == count
        return False


# --------------------------------------------------------------------------------------- the scan


def members(path: str) -> list[tuple[str, bytes | None]]:
    """Every member's name and content: a file's bytes, a link's target, else None."""
    found = []
    try:
        with tarfile.open(path, "r:") as tar:
            for member in tar:
                if member.name == BUNDLE_MEMBER:
                    continue
                if member.isreg():
                    handle = tar.extractfile(member)
                    data = handle.read()
                    if len(data) != member.size:
                        raise Unknown
                elif member.issym() or member.islnk():
                    data = member.linkname.encode("utf-8", "surrogateescape")
                else:
                    data = None
                found.append((member.name, data))
    except (OSError, tarfile.TarError, EOFError, ValueError):
        raise Unknown from None
    return found


def learn_literals(items: list[bytes], digests: Digests) -> dict[str, bytes]:
    """The bytes of each strict digest literal that occurs, by hashing every window."""
    wanted: dict[int, set[str]] = {}
    for digest, length, _, level in digests.windows:
        if level == "strict":
            wanted.setdefault(length, set()).add(digest)
    found: dict[str, bytes] = {}
    for length, missing in wanted.items():
        for data in items:
            end = len(data) - length + 1
            for start in range(0, max(end, 0), WINDOW_BATCH):
                # Distinct windows of one batch at a time, so memory stays bounded.
                batch = range(start, min(start + WINDOW_BATCH, end))
                for window in {data[i : i + length] for i in batch}:
                    digest = hashlib.sha256(window).hexdigest()
                    if digest in missing:
                        found[digest] = window
                        missing.discard(digest)
                if not missing:
                    break
            if not missing:
                break
    return found


def email_allowed(token: str, allow: list[str]) -> bool:
    """Whether a lower-cased email token is on the email allowlist."""
    domain = token.rpartition("@")[2]
    for entry in allow:
        if "@" in entry:
            if token == entry:
                return True
        elif entry.startswith("*."):
            if domain.endswith(entry[1:]):
                return True
        elif domain == entry:
            return True
    return False


def private_label(token: str, addresses: dict[str, str]) -> str | None:
    """The digest label when `token`, or any address-shaped part of it, is a private address."""
    at = token.index("@")
    for start in range(at + 1):
        for end in range(len(token), at + 1, -1):
            digest = hashlib.sha256(token[start:end].encode("utf-8")).hexdigest()
            if digest in addresses:
                return addresses[digest]
    return None


def failing_labels(
    tars: list[list[tuple[str, bytes | None]]], rules: Rules, digests: Digests
) -> list[str]:
    """The labels of every failing rule that matched a member's content or name.

    `tars` holds each tar's members, the payload first.
    """
    items = [
        item
        for found in tars
        for name, data in found
        for item in (data, name.encode("utf-8", "surrogateescape"))
        if item is not None
    ]
    learned = learn_literals(items, digests)
    private = [
        (label, learned[digest])
        for digest, _, label, level in digests.windows
        if level == "strict" and digest in learned
    ]
    keys = [re.compile(rb'\\*"' + re.escape(k.encode()) + rb'\\*"\s*:') for k in rules.keys]
    addresses: dict[str, str | None] = {}
    labels: set[str] = set()
    used: set[int] = set()
    present: set[str] = set()  # the payload's published files, which every allowlist row expects
    for number, found in enumerate(tars):
        for name, data in found:
            published = rules.published(name if data is not None else f"{name}/")
            if number == 0 and published and data is not None:
                present.add(name)
            for is_name, item in ((False, data), (True, name.encode("utf-8", "surrogateescape"))):
                if item is None:
                    continue
                labels.update(label for label, literal in private if literal in item)
                counts: dict[str, int] = {}
                for match in EMAIL_RE.finditer(item):
                    token = match.group().decode("ascii").lower()
                    if token not in addresses:
                        addresses[token] = private_label(token, digests.addresses)
                    if addresses[token] is not None:
                        labels.add(f"{DIGEST_PATTERN} (digest {addresses[token]})")
                    elif published and not email_allowed(token, rules.emails):
                        pattern = EMAIL_PATTERN + token
                        counts[pattern] = counts.get(pattern, 0) + 1
                if published:
                    for label, literal in TOOL_LITERALS.items():
                        counts[label] = item.count(literal.encode("utf-8"))
                    # A raw-only key as a JSON key, plain or inside escaped JSON strings.
                    if not is_name:
                        counts[RAW_KEY] = sum(len(key.findall(item)) for key in keys)
                for pattern, count in counts.items():
                    if not count or (
                        not is_name and rules.allows(name, pattern, count, item, used)
                    ):
                        continue
                    labels.add("email" if pattern.startswith(EMAIL_PATTERN) else pattern)
    # A row that matched nothing in a file the payload holds is stale, as for the export.
    for index, row in enumerate(rules.allow):
        if index not in used and row["path"] in present:
            labels.add(row.get("pattern", "binary").split(":")[0])
    return sorted(labels)


def scan(tars: list[str], profile: str | None, digests_arg: str | None) -> dict:
    """The report of the payload in `tars`."""
    report = {
        "result": "unknown",
        "profile": "base" if profile is None else "hacf",
        "files": 0,
        "labels": [],
    }
    try:
        source = digest_path(digests_arg)
        if source is None:
            raise Unknown
        digests = Digests(source)
        rules = Rules(profile)
        if not set(rules.required) <= digests.labels:
            raise Unknown
        found = [members(tar) for tar in tars]
        labels = failing_labels(found, rules, digests)
    except (Unknown, RecursionError, MemoryError):
        return report
    report["files"] = sum(1 for tar in found for _, data in tar if data is not None)
    report["labels"] = labels
    report["result"] = "hit" if labels else "clean"
    return report


def main(argv: list[str] | None = None) -> int:
    """Print the report and return its exit code."""
    parser = argparse.ArgumentParser(prog="hacf-payload-scan.py", allow_abbrev=False)
    parser.add_argument("--tar", action="append", required=True, help="a tar to scan; repeatable")
    parser.add_argument("--profile", help="the release export profile whose scan rules apply")
    parser.add_argument("--digests", help="the private digest file")
    parser.add_argument("--json", action="store_true", help="the output is JSON either way")
    args = parser.parse_args(argv)
    report = scan(args.tar, args.profile, args.digests)
    print(json.dumps(report))
    return EXIT_CODES[report["result"]]


if __name__ == "__main__":
    sys.exit(main())
