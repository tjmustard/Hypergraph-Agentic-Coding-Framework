#!/usr/bin/env python3
"""Turn a role of roles.yml into the rules `rig seat set-permissions <seat> --rules <file>` takes.

usage: seat-rules.py [--roles <file>] (--role <role> | --all) [--json]
       seat-rules.py [--roles <file>] --role <role> --merge-from <before> [--drop <rule>]...
                     [--assume-no-recorded-rules] [--never-read [<file>]] [--json]
       seat-rules.py [--roles <file>] --role <role> --never-read [<file>] [--json]
       seat-rules.py [--roles <file>] --check
       seat-rules.py [--roles <file>] --check --merge-from <before> --rules-file <out>
                     [--role <role>] [--drop <rule>]... [--assume-no-recorded-rules]
                     [--never-read [<file>]]

  --role <r> --json  prints {"allow": [], "deny": [<tools_deny>, then <bash_deny>]}
  --all --json       prints {<role>: <rules>} for every role
  --check            the allowlist check and the key-free check; prints every problem and exits 1
                     when there is one, else prints `ok` and exits 0

`rig seat set-permissions --rules` replaces a seat's recorded rules, so --merge-from composes
instead. <before> is a `rig seat status <seat> --json` record or a plain {"allow", "ask", "deny"}
file (`allow` and `ask` may be left out; any other key exits 2). `set-permissions --rules` takes
the same three lists and replaces all of them, so the merge output carries the recorded asks too.

  --role <r> --merge-from <before>
                     {"allow": [], "ask": <the recorded asks>, "deny": <the role's denies, then
                     every other deny of <before>, sorted, each rule once>}. Every allow of
                     <before> is dropped and reported on stderr. The ask is recorded `claudeAsk`
                     minus OpenRig's own launch asks (OPENRIG_LAUNCH_ASK, 0.7.26's
                     TEAM_CLAUDE_ASK), each of which is reported once as `left ask <rule> to
                     OpenRig (its own launch ask)`: OpenRig adds them back at every team-default
                     launch. Read from the other record paths or a plain file, `ask` is carried
                     whole. `ask` is always present, [] when there is none; when it is not empty
                     stderr adds that an OpenRig without ask support (0.7.24) refuses to launch the
                     seat, so record the rules without ask before downgrading. The tool never drops
                     an ask, and the recipe never removes one: a person who wants one gone sets
                     the seat's rules by hand with `rig seat set-permissions`, after reading
                     its status.
  --drop <rule>      leave this exact deny of <before> out and report it; repeatable. A floor
                     deny, a universal git ban or one the role renders cannot be dropped (exit 2):
                     change the role definition instead. With --role, a --drop that removes nothing
                     exits 2.
  --check --merge-from <before> --rules-file <out> [--role <role>]
                     exits 1, listing each problem, unless <out> has no allow and holds every deny
                     of <before> except those named by --drop (give them again) and every
                     recorded ask (`missing ask <rule>`); else prints `ok`.
                     A --drop of a floor deny, a universal git ban or a role's rendered deny
                     exits 2: with --role that role's denies, as the merge refuses; without it
                     every role's. --role takes --check only together with --merge-from, and an
                     unknown role exits 2. With neither --role nor --drop the role table is not
                     read.
  --assume-no-recorded-rules
                     for a seat that has never had rules: reads the absent claudeDeny of a planned
                     claude-code status record as empty, and says so. Anything else exits 2.

  --never-read [<file>]
                     with --role: adds the denies of the never-read file, by default
                     ${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt. With --check
                     --merge-from: also fails on a rendered rule missing from <out>. A --drop of a
                     rendered never-read rule exits 2: remove its line from the file instead.

The never-read file holds one absolute path or glob per line; blank lines are ignored, `#` starts
a comment at the start of a line or after whitespace, `~/` is $HOME's, and a relative line or one
with unbalanced parentheses exits 2 naming its number. A glob-free line that names no existing
path is noted on stderr and still used. An absent file renders nothing and says so on stderr; one
that is there but cannot be read exits 2. Each line <p> renders
Read(/<p>) and Edit(/<p>), the `//<absolute>` form, never Write(...) (it never matches; an Edit
deny covers writes), and the Bash denies cat, head, tail, less, grep and sed of <p>.
Measured 2026-11-29 on Claude Code 2.1.332, in default and bypassPermissions mode: Read(//<abs>)
denied a Read and Read(/<abs>) did not. Under bypassPermissions it also denied a directory line, a
`dir/` line and a `*` glob in the last segment. Edit denies were not probed. Any other line (`**`,
`?`, brackets, braces, parentheses, a backslash, a `*` before the last segment, `.`, `..` or
doubled slashes) is still rendered, and reported as "not a control" by its line number.
The Bash rules are defense in depth only; `python3 -c`, `xargs` and other spellings get around
them.

A status record's denies are read at permissions.account.openRigAdds.claudeDeny (OpenRig 0.7.24),
else at permissions.deny, else rules.deny; the allows are read beside them (claudeAllow includes
the allows OpenRig itself adds per launch), and so are the asks (claudeAsk, else `ask`). A record
with no deny list, a bad one, a permissions.error or no permissions.account exits 2: it is never
read as empty.

A role's bash_deny is its git ban list: defense in depth only; not a boundary (TJ accepted). A
seat can always get around it with another spelling or `python3 -c`. Each entry is a Bash rule on
git, `env * git` or /usr/bin/git; no other rule may be parenthesized.

When the roles file's directory holds seat-config.yml, the denies are the resolved ones: the role's
tools_deny and bash_deny with the preset's and overrides.yml's `tools` and `bash_deny` edits, from
bin/seat-config.py, which also enforces the floor and the universal git bans. A directory it
refuses exits 2, each problem on its own line. Without seat-config.yml they are tools_deny then
bash_deny, in table order. --check always compares the unedited lists, and accepts an agent.yaml
skill that a preset or overrides.yml adds to the role.

It reads roles.yml beside its own folder (openrig/hacf/roles.yml) unless --roles names another
file; --check reads agents/hacf/agent.yaml and rig.yaml beside that roles.yml. It never emits an
allow rule: under `builtin:yolo` an allow constrains nothing, and under a prompting mode a bare
allow would pre-approve that tool. It writes no file and calls no `rig` command; OPS.md is the
operator's recipe for applying the output. Exit 2, with one line on stderr, on an unknown role
or a missing or invalid file (one line per unmatched --drop).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

import yaml


def _load_seat_config():
    """The one resolver, bin/seat-config.py, as a module; no bytecode is written beside it."""
    path = Path(__file__).resolve().parent / "seat-config.py"
    spec = importlib.util.spec_from_file_location("seat_config", path)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


seat_config = _load_seat_config()
SCHEMA = "hacf.roles/v1"
# The floor, defined once in seat-config.py.
REQUIRED_DENY = seat_config.REQUIRED_DENY
# roles.yml's bash_deny shapes and the bans no --drop removes, defined there too.
BASH_DENY_RE = seat_config.BASH_DENY_RE
UNIVERSAL_BASH_DENY = seat_config.UNIVERSAL_BASH_DENY
MCP_SERVER_DENY = seat_config.MCP_SERVER_DENY
KEPT_MCP = seat_config.KEPT_MCP
# rig.yaml stays key-free: OpenRig daemons up to 0.7.18 refuse unknown member keys.
FORBIDDEN_RIG_KEYS = (
    "claude_permissions",
    "claude_mcp",
    "claude_settings_fragment",
    "claudeMdExcludes",
)
MCP_NOTE = (
    "mcp: off is recorded, not applied: no rig seat verb sets MCP loading on an existing seat "
    "(OpenRig 0.7.21); unknown"
)
DEFAULT_ROLES = Path(__file__).resolve().parent.parent / "roles.yml"
# Where a `rig seat status --json` record keeps a seat's recorded deny and allow lists, tried in
# order. The first is OpenRig 0.7.24's (ruling P115); it holds no claudeDeny key for a seat with
# no recorded rules.
RECORD_PATHS = (
    (("permissions", "account", "openRigAdds"), "claudeDeny", "claudeAllow", "claudeAsk"),
    (("permissions",), "deny", "allow", "ask"),
    (("rules",), "deny", "allow", "ask"),
)
PATHS_TRIED = ", ".join(".".join((*where, key)) for where, key, _, _ in RECORD_PATHS)
# OpenRig's own launch asks: `TEAM_CLAUDE_ASK` of @openrig/cli 0.7.26,
# daemon/assets/claude-permission-policies.cjs, copied verbatim. OpenRig adds them to claudeAsk at
# every team-default launch (floor posture, no mode), so a seat's own ask is the rest. If a later
# OpenRig changes the list, a new team ask is carried as the seat's own (the safe side) and a
# removed one stays left out.
OPENRIG_LAUNCH_ASK = tuple(
    f"Bash(rig {command}:*)"
    for command in (
        "up", "down", "start", "launch", "restore", "fork", "bootstrap", "create", "add",
        "remove", "grow", "shrink", "expand", "destroy", "handover", "env down",
        "daemon start", "daemon stop", "bundle install", "seat launch", "seat stop",
        "seat handover", "seat restart", "import", "seat set-permissions",
        "seat decide-permission", "policy apply", "policy permissions apply", "setup", "compact",
    )
)  # fmt: skip
LEFT_ASK = "left ask {} to OpenRig (its own launch ask)"
ASK_DOWNGRADE = (
    "ask rules recorded: an OpenRig without ask support (0.7.24) refuses to launch this seat; "
    "record the rules without ask before downgrading"
)
ASSUME_FLAG = "--assume-no-recorded-rules"
ASSUMED = "assuming no recorded rules (claudeDeny absent; planned claude-code account)"
# The Bash spellings of one never-read path. Defense in depth only, never a boundary.
NEVER_BASH = (
    "cat {}*",
    "head {}*",
    "head * {}*",
    "tail {}*",
    "tail * {}*",
    "less {}*",
    "grep * {}*",
    "sed * {}*",
)
# Rule syntax the 2026-11-29 probe never tried: a line holding any of it is not called a control.
UNPROBED_SYNTAX = re.compile(r"[?\[\]{}()\\]|\*\*")
INLINE_COMMENT = re.compile(r"\s#.*$")
NOT_A_CONTROL = "never-read line {} ({}): not a control, the probe did not deny it"
NEVER_HELP = (
    "add the Read and Edit denies of a never-read file (default: "
    "${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt); the Bash denies it adds are "
    "defense in depth only; `python3 -c`, `xargs` and other spellings get around them"
)


class Refusal(Exception):
    """A missing or invalid input: exit 2 with one line."""


class ConfigRefused(Exception):
    """seat-config.py refused the directory: exit 2 with its problem lines."""


def load_yaml(path: Path, what: str):
    """Return the parsed YAML at path, or raise Refusal naming what is wrong with it."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise Refusal(f"cannot read {what} {path}: {exc.strerror or exc}") from exc
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise Refusal(f"{what} {path} is not valid YAML: {str(exc).splitlines()[0]}") from exc


def mcp_value(value) -> str | None:
    """Return 'on' or 'off' for a role's mcp field. YAML 1.1 reads a bare on/off as a boolean."""
    if value is True or value == "on":
        return "on"
    if value is False or value == "off":
        return "off"
    return None


def load_roles(path: Path) -> dict[str, dict]:
    """Return {role: entry} from roles.yml, in table order, or raise Refusal."""
    data = load_yaml(path, "roles.yml")
    if not isinstance(data, dict):
        raise Refusal(f"roles.yml {path} is not a mapping")
    if data.get("schema") != SCHEMA:
        raise Refusal(f"roles.yml {path}: schema is {data.get('schema')!r}, expected {SCHEMA!r}")
    roles = data.get("roles")
    if not isinstance(roles, dict) or not roles:
        raise Refusal(f"roles.yml {path}: `roles` is not a non-empty mapping")
    for name, entry in roles.items():
        if not isinstance(entry, dict):
            raise Refusal(f"roles.yml {path}: role {name!r} is not a mapping")
        for key in ("tools_allow", "tools_deny", "skills"):
            items = entry.get(key)
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                raise Refusal(f"roles.yml {path}: role {name!r}: `{key}` is not a list of strings")
        bash = entry.get("bash_deny", [])
        if not isinstance(bash, list) or not all(isinstance(i, str) for i in bash):
            raise Refusal(f"roles.yml {path}: role {name!r}: `bash_deny` is not a list of strings")
        if mcp_value(entry.get("mcp")) is None:
            raise Refusal(f"roles.yml {path}: role {name!r}: `mcp` is not on or off")
    return {str(name): entry for name, entry in roles.items()}


def rules_for(entry: dict) -> dict[str, list[str]]:
    """The --rules JSON for one role: no allows, tools_deny then bash_deny, in table order."""
    return {"allow": [], "deny": [*entry["tools_deny"], *entry.get("bash_deny", [])]}


def applied_rules(roles_path: Path, roles: dict[str, dict]) -> dict[str, dict[str, list[str]]]:
    """{role: --rules JSON}: the resolved denies, or the table's without seat-config.yml."""
    loaded = load_config(roles_path)
    if loaded is None:
        return {name: rules_for(entry) for name, entry in roles.items()}
    cells = seat_config.resolve(loaded, section="seats")
    return {
        name: {
            "allow": [],
            "deny": [
                *cells[name]["tools"]["value"]["deny"],
                *cells[name].get("bash_deny", {}).get("value", {}).get("deny", []),
            ],
        }
        for name in roles
    }


def load_json(path: Path, what: str) -> dict:
    """Return the JSON object at path, or raise Refusal naming what is wrong with it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise Refusal(f"cannot read {what} {path}: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise Refusal(f"{what} {path} is not valid JSON: {str(exc).splitlines()[0]}") from exc
    if not isinstance(data, dict):
        raise Refusal(f"{what} {path} is not a JSON object")
    return data


def rule_list(value, where: str) -> list[str]:
    """Return value when it is a list of strings, else raise Refusal naming where it was."""
    if not isinstance(value, list) or not all(isinstance(rule, str) for rule in value):
        raise Refusal(f"{where} is not a list of strings")
    return value


def plain_rules(data: dict, what: str) -> tuple[list[str], list[str], list[str]]:
    """(allow, deny, ask) of a plain {"allow", "deny"} object; `allow` and `ask` may be left out.

    A rollback file of seat-config-upgrade.py has this shape, so it is both a valid before record
    and a valid --rules-file. Any other key is refused.
    """
    extra = sorted(set(data) - {"allow", "ask", "deny"})
    if extra:
        raise Refusal(f"{what}: unknown key {extra[0]!r} beside allow, ask and deny")
    return (
        rule_list(data.get("allow", []), f"{what}: allow"),
        rule_list(data.get("deny"), f"{what}: deny"),
        rule_list(data.get("ask", []), f"{what}: ask"),
    )


def dig(data: dict, where: tuple[str, ...]) -> dict | None:
    """The mapping at the key path where, or None when there is none."""
    for key in where:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else None


class Before(NamedTuple):
    """What a before record holds: its rules, whether denies were assumed, the asks left out."""

    allow: list[str]
    deny: list[str]
    ask: list[str]
    assumed: bool
    left: list[str]  # OpenRig's own launch asks, found in claudeAsk and not carried
    source: str = "plain"  # the dotted record path the denies came from, or "plain"


def own_ask(asked: list[str]) -> tuple[list[str], list[str]]:
    """(the seat's own asks, the launch asks among them): `claudeAsk` minus OpenRig's own."""
    launch = set(OPENRIG_LAUNCH_ASK)
    own = [rule for rule in dict.fromkeys(asked) if rule not in launch]
    return own, [rule for rule in dict.fromkeys(asked) if rule in launch]


def before_rules(path: Path, assume_none: bool) -> Before:
    """The rules recorded in a before file.

    `rig seat set-permissions` replaces a seat's rules, so a record whose denies cannot be read is
    refused: reading it as empty would strip them all. assume_none is the operator's explicit word
    that the seat never had rules, accepted only for the one shape such a record has. The recorded
    ask is `claudeAsk` minus OpenRig's own launch asks at openRigAdds, and `ask` whole elsewhere.
    """
    return before_from(load_json(path, "before record"), f"before record {path}", assume_none)


def before_from(data: dict, what: str, assume_none: bool) -> Before:
    """before_rules for a record already read: seat-config-upgrade.py's rollback reads it too."""
    if "deny" in data:
        if assume_none:
            raise Refusal(f"{what} holds a deny list: {ASSUME_FLAG} does not apply")
        allow, deny, ask = plain_rules(data, what)
        return Before(allow, deny, list(dict.fromkeys(ask)), False, [])
    permissions = dig(data, ("permissions",)) or {}
    if "error" in permissions:
        raise Refusal(f"{what}: OpenRig could not read the rules (permissions.error is set)")
    account = dig(data, ("permissions", "account"))
    if account is None:
        raise Refusal(
            f"{what}: neither a plain allow/deny file nor a status record with "
            "permissions.account; the recorded rules are unknown"
        )
    for where, deny_key, allow_key, ask_key in RECORD_PATHS:
        node = dig(data, where)
        if node is None or deny_key not in node:
            continue
        if assume_none:
            raise Refusal(f"{what} holds a deny list: {ASSUME_FLAG} does not apply")
        name = ".".join(where)
        deny = rule_list(node[deny_key], f"{what}: {name}.{deny_key}")
        allow = rule_list(node.get(allow_key, []), f"{what}: {name}.{allow_key}")
        ask = rule_list(node.get(ask_key, []), f"{what}: {name}.{ask_key}")
        left: list[str] = []
        if where == RECORD_PATHS[0][0]:
            ask, left = own_ask(ask)
        return Before(allow, deny, list(dict.fromkeys(ask)), False, left, name)
    if not assume_none:
        raise Refusal(
            "no recorded denies found; if this seat has never had rules, re-run with "
            f"{ASSUME_FLAG} ({what}; tried {PATHS_TRIED})"
        )
    adds = dig(data, RECORD_PATHS[0][0])
    planned = account.get("basis") == "planned" and account.get("runtime") == "claude-code"
    if adds is None or not planned:
        raise Refusal(
            f"{what}: {ASSUME_FLAG} needs a planned claude-code account whose openRigAdds "
            "is a mapping"
        )
    allow = rule_list(adds.get("claudeAllow", []), f"{what}: claudeAllow")
    ask, left = own_ask(rule_list(adds.get("claudeAsk", []), f"{what}: claudeAsk"))
    return Before(allow, [], ask, True, left, ".".join(RECORD_PATHS[0][0]))


def default_never_read() -> Path:
    """${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt, or raise Refusal."""
    config = os.environ.get("XDG_CONFIG_HOME")
    if not config:
        home = os.environ.get("HOME", "")
        if not os.path.isabs(home):
            raise Refusal("never-read: set HOME or XDG_CONFIG_HOME, or name the file")
        config = os.path.join(home, ".config")
    return Path(config) / "hacf" / "never-read.txt"


def unprobed_kind(path: str) -> str | None:
    """None when the probe saw this kind of line deny a Read, else what kind it is."""
    segments = path[1:].removesuffix("/").split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        return "unprobed path spelling"
    if UNPROBED_SYNTAX.search(path):
        return "unprobed pattern syntax"
    if any("*" in segment for segment in segments[:-1]):
        return "glob before the last segment"
    if "*" in segments[-1] and path.endswith("/"):
        return "directory glob"
    return None


def never_read_rules(path: Path) -> tuple[dict[str, int], list[str]]:
    """({rendered deny: its line number}, notes for stderr) of a never-read file.

    Only a file that is not there renders nothing; any other failure to read it is a Refusal. No
    note or refusal repeats a line's text.
    """
    what = f"never-read file {path}"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        if path.is_symlink():
            raise Refusal(f"cannot read {what}: {exc.strerror}") from exc
        return {}, [f"{what} is absent: no rules"]
    except OSError as exc:
        raise Refusal(f"cannot read {what}: {exc.strerror or exc}") from exc
    except UnicodeError as exc:
        raise Refusal(f"cannot read {what}: not UTF-8") from exc
    rules: dict[str, int] = {}
    notes = []
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = INLINE_COMMENT.sub("", line)  # a `#` after whitespace starts a comment
        if line.startswith("~/"):
            home = os.environ.get("HOME", "")
            if not os.path.isabs(home):
                raise Refusal(f"{what} line {number}: ~/ needs an absolute HOME")
            line = f"{home.rstrip('/')}/{line[2:]}"
        elif not line.startswith("/"):
            raise Refusal(f"{what} line {number}: not an absolute path")
        line = "/" + line.lstrip("/")  # one leading slash, so the rule form is exactly //<abs>
        if line.count("(") != line.count(")"):
            raise Refusal(f"{what} line {number}: unbalanced parentheses")
        if not set(line) & set("*?[") and not os.path.lexists(line):
            notes.append(f"{what} line {number}: names no existing path")
        kind = unprobed_kind(line)
        if kind:
            notes.append(NOT_A_CONTROL.format(number, kind))
        bash = (f"Bash({spelling.format(line)})" for spelling in NEVER_BASH)
        for rule in (f"Read(/{line})", f"Edit(/{line})", *bash):
            rules.setdefault(rule, number)
    return rules, notes


def refuse_never_read_drops(drops: list[str], never: dict[str, int]) -> None:
    """Raise Refusal for a --drop of a rendered never-read rule, naming its line, not the rule."""
    for rule in drops:
        if rule in never:
            raise Refusal(
                f"--drop names a rule of never-read line {never[rule]}, which cannot be dropped; "
                "remove its line from the never-read file instead"
            )


def refuse_protected_drops(drops: list[str], protected: list[str]) -> None:
    """Raise Refusal for a --drop of a protected deny: only a before-only deny may be dropped."""
    for rule in drops:
        if rule in protected:
            raise Refusal(
                f"{rule} is a floor/role deny and cannot be dropped; "
                "change the role definition instead"
            )


def require_role(role: str, roles: dict) -> None:
    """Raise Refusal when roles.yml has no such role."""
    if role not in roles:
        raise Refusal(f"unknown role {role!r}; roles.yml has {', '.join(roles)}")


def merge_rules(
    role_deny: list[str], before_deny: list[str], drops: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """(deny, dropped, unmatched): role order, then the other denies sorted, minus drops."""
    refuse_protected_drops(drops, [REQUIRED_DENY, *UNIVERSAL_BASH_DENY, *role_deny])
    union = list(dict.fromkeys([*role_deny, *sorted(before_deny)]))
    asked = list(dict.fromkeys(drops))
    deny = [rule for rule in union if rule not in asked]
    return deny, [r for r in asked if r in union], [r for r in asked if r not in union]


def check_merge(
    before_deny: list[str],
    out: Path,
    drops: list[str],
    never: dict[str, int],
    before_ask: list[str] | None = None,
) -> list[str]:
    """Return why out is not a superset of before_deny minus drops, plus never and before_ask.

    The output has no allow. Every recorded ask must be in its ask list; an ask the output adds
    is not a problem.
    """
    allow, deny, ask = plain_rules(load_json(out, "rules file"), f"rules file {out}")
    problems = [f"allow {rule}: the output's allow list must be empty" for rule in allow]
    missing = sorted(((set(before_deny) - set(drops)) | set(never)) - set(deny))
    problems += [f"missing deny {rule}" for rule in missing]
    wanted = dict.fromkeys(before_ask or [])
    return problems + [f"missing ask {rule}" for rule in wanted if rule not in ask]


def load_config(roles_path: Path) -> dict | None:
    """seat-config.py's reading of the roles file's directory; None without seat-config.yml."""
    base = roles_path.parent
    if not (base / seat_config.SEAT_CONFIG).exists():
        return None
    problems = seat_config.Problems()
    loaded = seat_config.load_all(
        str(base), str(base / seat_config.CAPS), problems, roles_path=str(roles_path)
    )
    if problems.lines:
        raise ConfigRefused(problems.lines)
    return loaded


def forbidden_keys(node, where: str = "rig.yaml") -> list[str]:
    """Return the path of every forbidden key, at any depth of node."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{where}.{key}"
            if key in FORBIDDEN_RIG_KEYS:
                found.append(here)
            found.extend(forbidden_keys(value, here))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(forbidden_keys(value, f"{where}[{index}]"))
    return found


def rig_members(rig: dict) -> list[dict]:
    """Return every member mapping of rig.yaml's pods."""
    members = []
    for pod in rig.get("pods") or []:
        if isinstance(pod, dict):
            members.extend(m for m in pod.get("members") or [] if isinstance(m, dict))
    return members


def check(roles_path: Path) -> list[str]:
    """Return every problem of the allowlist check and the key-free check."""
    roles = load_roles(roles_path)
    base = roles_path.parent
    agent = load_yaml(base / "agents" / "hacf" / "agent.yaml", "agent.yaml")
    rig = load_yaml(base / "rig.yaml", "rig.yaml")
    if not isinstance(agent, dict) or not isinstance(agent.get("profiles"), dict):
        raise Refusal(f"agent.yaml {base / 'agents/hacf/agent.yaml'} has no `profiles` mapping")
    if not isinstance(rig, dict):
        raise Refusal(f"rig.yaml {base / 'rig.yaml'} is not a mapping")
    profiles = agent["profiles"]
    used = {m.get("profile") for m in rig_members(rig)}
    problems = []
    config, consulted = None, False

    # The allowlist check: the table, agent.yaml and rig.yaml name the same roles and skills.
    for name, profile in profiles.items():
        if name not in roles:
            problems.append(f"agent.yaml profile {name!r} has no role in roles.yml")
            continue
        uses = (profile or {}).get("uses") or {}
        for skill in uses.get("skills") or []:
            if skill in roles[name]["skills"]:
                continue
            if not consulted:  # only a grant the table lacks needs the resolver
                config, consulted = load_config(roles_path), True
            if config is None or skill not in seat_config.added_skills(config, name):
                problems.append(
                    f"agent.yaml profile {name!r} grants skill {skill!r},"
                    f" not in roles.yml {name}.skills"
                )
    for name, entry in roles.items():
        if name not in profiles:
            problems.append(f"roles.yml role {name!r} is not a profile in agent.yaml")
        if name not in used:
            problems.append(f"roles.yml role {name!r} is used by no rig.yaml member")
        allow, deny = entry["tools_allow"], entry["tools_deny"]
        rules = rules_for(entry)
        for tool in rules["allow"]:
            if tool not in allow:
                problems.append(f"role {name!r}: generated allow {tool!r} is not in tools_allow")
        bash = entry.get("bash_deny", [])
        if rules["deny"] != [*deny, *bash]:
            problems.append(f"role {name!r}: generated deny differs from tools_deny + bash_deny")
        for rule in bash:
            if not BASH_DENY_RE.fullmatch(rule):
                problems.append(f"role {name!r}: bash_deny {rule!r} is not a git Bash deny")
            if rule in deny:
                problems.append(f"role {name!r}: {rule!r} is in both tools_deny and bash_deny")
        for tool in allow:
            if tool in deny:
                problems.append(f"role {name!r}: {tool!r} is in both tools_allow and tools_deny")
        if REQUIRED_DENY not in deny:
            problems.append(f"role {name!r}: tools_deny lacks {REQUIRED_DENY}")
        # Only a bash_deny entry may be parenthesized, and its shape is checked above.
        emitted = [rule for rule in rules["deny"] if rule not in bash or rule in deny]
        for tool in [*allow, *deny, *rules["allow"], *emitted]:
            bare_server = tool in deny and MCP_SERVER_DENY.fullmatch(tool) is not None
            if "(" in tool or (tool.startswith("mcp__") and not bare_server):
                problems.append(f"role {name!r}: rule {tool!r} is an MCP or parenthesized rule")
        for tool in deny:
            if KEPT_MCP in tool.lower().replace("_", "-"):
                problems.append(f"role {name!r}: {tool!r} denies {KEPT_MCP}, which stays allowed")

    # The key-free check: rig.yaml carries no per-member Claude keys.
    for path in forbidden_keys(rig):
        problems.append(f"{path}: forbidden key (rig.yaml stays key-free)")
    return list(dict.fromkeys(problems))


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments, run one mode and return its exit code."""
    parser = argparse.ArgumentParser(prog="seat-rules.py", description=__doc__.splitlines()[0])
    parser.add_argument("--roles", type=Path, default=DEFAULT_ROLES, help="the roles.yml to read")
    parser.add_argument("--role", help="print one role's --rules JSON, or check against it")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true", help="print every role's --rules JSON")
    mode.add_argument("--check", action="store_true", help="the allowlist and key-free checks")
    parser.add_argument("--json", action="store_true", help="JSON output (the only format)")
    parser.add_argument("--merge-from", type=Path, help="keep every deny of this before record")
    parser.add_argument("--drop", action="append", default=[], help="leave this deny out")
    parser.add_argument("--rules-file", type=Path, help="the output --check --merge-from proves")
    parser.add_argument(
        ASSUME_FLAG, action="store_true", help="the seat never had rules: absent claudeDeny is none"
    )
    parser.add_argument("--never-read", nargs="?", const="", metavar="FILE", help=NEVER_HELP)
    args = parser.parse_args(argv)
    if args.role is None:
        if not (args.all or args.check):
            parser.error("one of the arguments --role --all --check is required")
    elif args.all:
        parser.error("--role is not allowed with --all")
    elif args.check and args.merge_from is None:
        parser.error("--role goes with --check only together with --merge-from")
    # A flag that would be ignored is refused, so no one believes it took effect.
    if args.merge_from is None:
        if args.drop or args.rules_file or args.assume_no_recorded_rules:
            parser.error(f"--drop, --rules-file and {ASSUME_FLAG} need --merge-from")
    elif args.all:
        parser.error("--merge-from takes --role or --check, not --all")
    elif args.check != (args.rules_file is not None):
        parser.error("--rules-file goes with --check --merge-from, and that mode needs it")
    if args.never_read is not None and (args.all or (args.check and args.merge_from is None)):
        parser.error("--never-read takes --role, or --check with --merge-from")

    try:
        never, never_notes = {}, []
        if args.never_read is not None:
            listed = Path(args.never_read) if args.never_read else default_never_read()
            never, never_notes = never_read_rules(listed)
            refuse_never_read_drops(args.drop, never)
        if args.check and args.merge_from is not None:
            protected = [REQUIRED_DENY, *UNIVERSAL_BASH_DENY]
            if args.role is not None or args.drop:
                roles = load_roles(args.roles)
                if args.role is not None:
                    require_role(args.role, roles)
                applied = applied_rules(args.roles, roles)
                for name in roles if args.role is None else [args.role]:
                    protected += applied[name]["deny"]
            refuse_protected_drops(args.drop, protected)
            before = before_rules(args.merge_from, args.assume_no_recorded_rules)
            problems = check_merge(before.deny, args.rules_file, args.drop, never, before.ask)
            for note in [*([ASSUMED] if before.assumed else []), *never_notes]:
                print(note)
                print(note, file=sys.stderr)
            for problem in problems:
                print(problem)
            if problems:
                return 1
            print("ok")
            return 0
        if args.check:
            problems = check(args.roles)
            for problem in problems:
                print(problem)
            if problems:
                return 1
            print("ok")
            return 0
        roles = load_roles(args.roles)
        if args.all:
            print(json.dumps(applied_rules(args.roles, roles), indent=2))
            return 0
        require_role(args.role, roles)
        rules = applied_rules(args.roles, roles)[args.role]
        report = []
        if args.merge_from is not None:
            before = before_rules(args.merge_from, args.assume_no_recorded_rules)
            allow = before.allow
            deny, dropped, unmatched = merge_rules(rules["deny"], [*before.deny, *never], args.drop)
            if unmatched:
                for rule in unmatched:
                    print(f"seat-rules.py: --drop {rule} matched nothing", file=sys.stderr)
                return 2
            rules = {"allow": [], "ask": before.ask, "deny": deny}
            report = [ASSUMED] if before.assumed else []
            report += [LEFT_ASK.format(rule) for rule in before.left]
            report += [
                f"dropped allow {rule} (seat-rules never emits an allow)"
                for rule in dict.fromkeys(allow)
            ]
            report += [f"dropped deny {rule} (--drop)" for rule in dropped]
            report += [ASK_DOWNGRADE] if before.ask else []
        elif never:
            rules = {"allow": [], "deny": merge_rules(rules["deny"], list(never), [])[0]}
        if mcp_value(roles[args.role]["mcp"]) == "off":
            print(MCP_NOTE, file=sys.stderr)
        for line in [*never_notes, *report]:
            print(line, file=sys.stderr)
        print(json.dumps(rules, indent=2))
        return 0
    except ConfigRefused as exc:
        for line in exc.args[0]:
            print(f"seat-rules.py: seat-config: {line}", file=sys.stderr)
        return 2
    except Refusal as exc:
        print(f"seat-rules.py: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
