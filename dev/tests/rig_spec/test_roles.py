"""openrig/hacf/roles.yml, bin/seat-rules.py and OPS.md: per-role tool denies, applied per seat.

Mission v063-measure-context slice 2 (OPR.99.0.7.2). The real files are read only; each tampered
case is a copy of roles.yml, rig.yaml and agents/hacf/agent.yaml in tmp_path, in the same layout,
so the script finds agent.yaml and rig.yaml beside the roles.yml it is given. No `rig` command runs.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RIG = REPO_ROOT / "openrig" / "hacf"
SCRIPT = RIG / "bin" / "seat-rules.py"
ROLES = RIG / "roles.yml"
OPS = RIG / "OPS.md"
FORBIDDEN = ("claude_permissions", "claude_mcp", "claude_settings_fragment", "claudeMdExcludes")
DENY = [
    "AskUserQuestion",
    "NotebookEdit",
    "EnterPlanMode",
    "ExitPlanMode",
    "EnterWorktree",
    "ExitWorktree",
]
MCP_NOTE = (
    "mcp: off is recorded, not applied: no rig seat verb sets MCP loading on an existing seat "
    "(OpenRig 0.7.21); unknown"
)


def run(*args: str) -> subprocess.CompletedProcess:
    """Run seat-rules.py with args under this interpreter."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=60
    )


def load_module(name: str, path: Path):
    """Import a hyphenated script as a module, leaving no bytecode beside it."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A copy of the three files the script reads, in the real layout. Returns its roles.yml."""
    dest = tmp_path / "hacf"
    (dest / "agents" / "hacf").mkdir(parents=True)
    shutil.copy2(ROLES, dest / "roles.yml")
    shutil.copy2(RIG / "rig.yaml", dest / "rig.yaml")
    shutil.copy2(RIG / "agents" / "hacf" / "agent.yaml", dest / "agents" / "hacf" / "agent.yaml")
    return dest / "roles.yml"


def edit_yaml(path: Path, change) -> None:
    """Load the YAML at path, apply change to it, and write it back."""
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def table() -> dict:
    """Return the real roles.yml."""
    return yaml.safe_load(ROLES.read_text())


def role_deny(role: str) -> list[str]:
    """What the shipped table renders for a role: tools_deny, then bash_deny."""
    entry = table()["roles"][role]
    return [*entry["tools_deny"], *entry["bash_deny"]]


# --- the real files ---------------------------------------------------------------------------


def test_check_passes_on_the_real_files() -> None:
    """--check passes on the real roles.yml, agent.yaml and rig.yaml."""
    result = run("--check")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "ok"


def test_table_covers_the_seven_profiles() -> None:
    """roles.yml has the hacf.roles/v1 schema and exactly agent.yaml's seven profiles."""
    profiles = yaml.safe_load((RIG / "agents" / "hacf" / "agent.yaml").read_text())["profiles"]
    data = table()
    assert data["schema"] == "hacf.roles/v1"
    assert sorted(data["roles"]) == sorted(profiles)
    assert len(data["roles"]) == 7


def test_role_json_is_exactly_the_tables_denies() -> None:
    """--role execute --json prints only allow (empty) and the table's denies."""
    result = run("--role", "execute", "--json")
    assert result.returncode == 0, result.stderr
    rules = json.loads(result.stdout)
    assert rules == {"allow": [], "deny": role_deny("execute")}
    # roles v2 (OPR.99.0.8.6 MR 1) grows the list: the v1 six come first, in order
    assert rules["deny"][: len(DENY)] == DENY


def test_every_role_denies_ask_user_question_and_keeps_the_work_tools() -> None:
    """Every role denies AskUserQuestion and none of the tools a seat works with."""
    kept = {
        "Agent",
        "Bash",
        "Edit",
        "Write",
        "Read",
        "Grep",
        "Glob",
        "Skill",
        "WebFetch",
        "WebSearch",
    }
    for name, entry in table()["roles"].items():
        rules = json.loads(run("--role", name, "--json").stdout)
        assert list(rules) == ["allow", "deny"], name
        assert rules["allow"] == [], name
        assert "AskUserQuestion" in rules["deny"], name
        assert not kept & set(rules["deny"]), name
        assert kept <= set(entry["tools_allow"]), name


def test_all_json_has_seven_roles() -> None:
    """--all --json prints the rules of all seven roles."""
    result = run("--all", "--json")
    assert result.returncode == 0, result.stderr
    rules = json.loads(result.stdout)
    assert len(rules) == 7
    assert all(r == {"allow": [], "deny": role_deny(n)} for n, r in rules.items())
    assert all(r["deny"][: len(DENY)] == DENY for r in rules.values())


def test_mcp_off_prints_the_stderr_line() -> None:
    """A role with mcp: off prints the not-applied line on stderr."""
    result = run("--role", "audit", "--json")
    assert result.returncode == 0
    assert result.stderr.strip() == MCP_NOTE


def test_real_rig_yaml_is_key_free() -> None:
    """The real rig.yaml holds none of the four per-member Claude keys."""
    text = (RIG / "rig.yaml").read_text()
    for key in FORBIDDEN:
        assert key not in text, key


def test_script_is_executable_in_the_repository() -> None:
    """seat-rules.py is executable on disk and, once tracked, in git's index."""
    assert SCRIPT.stat().st_mode & stat.S_IXUSR
    staged = subprocess.run(
        ["git", "ls-files", "-s", "--", "openrig/hacf/bin/seat-rules.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    if staged:  # tracked: git must record the executable bit too
        assert staged.startswith("100755"), staged


# --- the allowlist check on tampered copies ---------------------------------------------------


def check(roles: Path) -> subprocess.CompletedProcess:
    """Run --check against the roles.yml at roles."""
    return run("--roles", str(roles), "--check")


def test_extra_agent_skill_for_scribe_fails(copy: Path) -> None:
    """An agent.yaml skill the scribe role does not list is named."""
    agent = copy.parent / "agents" / "hacf" / "agent.yaml"
    edit_yaml(agent, lambda d: d["profiles"]["scribe"]["uses"]["skills"].append("sneaky-skill"))
    result = check(copy)
    assert result.returncode == 1
    assert "'scribe'" in result.stdout and "'sneaky-skill'" in result.stdout


def test_tool_in_both_lists_fails(copy: Path) -> None:
    """A tool in both tools_allow and tools_deny is named."""
    edit_yaml(copy, lambda d: d["roles"]["audit"]["tools_deny"].append("Bash"))
    result = check(copy)
    assert result.returncode == 1
    assert "role 'audit': 'Bash' is in both tools_allow and tools_deny" in result.stdout


def test_role_without_ask_user_question_fails(copy: Path) -> None:
    """A role that does not deny AskUserQuestion is named."""
    edit_yaml(copy, lambda d: d["roles"]["lead"]["tools_deny"].remove("AskUserQuestion"))
    result = check(copy)
    assert result.returncode == 1
    assert "role 'lead': tools_deny lacks AskUserQuestion" in result.stdout


@pytest.mark.parametrize("rule", ["mcp__x__tool", "Bash(git push:*)", "mcp__x(y)"])
def test_mcp_or_parenthesized_deny_fails(copy: Path, rule: str) -> None:
    """An mcp__<server>__<tool> or parenthesized deny is named (ruling P24: was mcp__x)."""
    edit_yaml(copy, lambda d: d["roles"]["resolve"]["tools_deny"].append(rule))
    result = check(copy)
    assert result.returncode == 1
    assert f"role 'resolve': rule '{rule}' is an MCP or parenthesized rule" in result.stdout


def test_missing_role_fails(copy: Path) -> None:
    """An agent.yaml profile with no role is named."""
    edit_yaml(copy, lambda d: d["roles"].pop("red-team"))
    result = check(copy)
    assert result.returncode == 1
    assert "agent.yaml profile 'red-team' has no role in roles.yml" in result.stdout


def test_role_not_in_agent_or_rig_fails(copy: Path) -> None:
    """A role that is no agent.yaml profile and no rig.yaml member is named."""
    edit_yaml(copy, lambda d: d["roles"].__setitem__("extra", dict(d["roles"]["lead"])))
    result = check(copy)
    assert result.returncode == 1
    assert "roles.yml role 'extra' is not a profile in agent.yaml" in result.stdout
    assert "roles.yml role 'extra' is used by no rig.yaml member" in result.stdout


def test_check_names_every_problem_at_once(copy: Path) -> None:
    """--check lists every problem, not only the first."""

    def change(d):
        """Break two roles at once."""
        d["roles"]["lead"]["tools_deny"].remove("AskUserQuestion")
        d["roles"]["audit"]["tools_deny"].append("mcp__x__tool")  # P24: a bare mcp__x passes

    edit_yaml(copy, change)
    lines = check(copy).stdout.splitlines()
    assert any("'lead'" in line for line in lines)
    assert any("'audit'" in line and "mcp__x__tool" in line for line in lines)


# --- the key-free check ------------------------------------------------------------------------


def test_member_claude_mcp_fails(copy: Path) -> None:
    """claude_mcp on a member is a forbidden key."""
    edit_yaml(
        copy.parent / "rig.yaml",
        lambda d: d["pods"][1]["members"][0].__setitem__("claude_mcp", "none"),
    )
    result = check(copy)
    assert result.returncode == 1
    assert "rig.yaml.pods[1].members[0].claude_mcp: forbidden key" in result.stdout


def test_top_level_claude_permissions_fails(copy: Path) -> None:
    """claude_permissions at the top level is a forbidden key."""
    edit_yaml(
        copy.parent / "rig.yaml", lambda d: d.__setitem__("claude_permissions", {"deny": ["X"]})
    )
    result = check(copy)
    assert result.returncode == 1
    assert "rig.yaml.claude_permissions: forbidden key" in result.stdout


@pytest.mark.parametrize("key", ["claude_settings_fragment", "claudeMdExcludes"])
def test_other_forbidden_keys_fail(copy: Path, key: str) -> None:
    """The other two forbidden keys are named too."""
    edit_yaml(copy.parent / "rig.yaml", lambda d: d["pods"][0]["members"][0].__setitem__(key, {}))
    result = check(copy)
    assert result.returncode == 1
    assert f".{key}: forbidden key" in result.stdout


# --- refusals: exit 2 --------------------------------------------------------------------------


def test_unknown_role_exits_2() -> None:
    """An unknown role exits 2 with one stderr line."""
    result = run("--role", "janitor", "--json")
    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr.strip().splitlines()) == 1
    assert "unknown role 'janitor'" in result.stderr


def test_wrong_schema_exits_2(copy: Path) -> None:
    """A wrong schema exits 2 for --role and --check."""
    edit_yaml(copy, lambda d: d.__setitem__("schema", "hacf.roles/v0"))
    for args in (("--role", "lead", "--json"), ("--check",)):
        result = run("--roles", str(copy), *args)
        assert result.returncode == 2, args
        assert "schema" in result.stderr and len(result.stderr.strip().splitlines()) == 1


def test_missing_file_exits_2(tmp_path: Path) -> None:
    """A missing roles.yml exits 2 in every mode."""
    for args in (("--role", "lead", "--json"), ("--all", "--json"), ("--check",)):
        result = run("--roles", str(tmp_path / "absent.yml"), *args)
        assert result.returncode == 2, args
        assert "cannot read roles.yml" in result.stderr


def test_invalid_yaml_exits_2(copy: Path) -> None:
    """A roles.yml that is not YAML exits 2."""
    copy.write_text("schema: [unclosed\n")
    result = run("--roles", str(copy), "--role", "lead", "--json")
    assert result.returncode == 2
    assert "not valid YAML" in result.stderr


# --- OPS.md -------------------------------------------------------------------------------------


def test_ops_md_holds_the_recipe() -> None:
    """OPS.md names the apply, launch, probe and rollback steps and every role."""
    text = OPS.read_text()
    for needle in (
        "rig seat set-permissions",
        "rig seat status",
        "rig seat launch",
        "--fresh --stop --reason",
        "--fresh --plan --json",
        "orch-lead goes last",
        "Turn-1 probe",
        "Rollback, per seat",
        "**`unknown`**",
        "contextUsage.totalInputTokens",
        "seat-rules.py --role <role> --merge-from <dir>/<seat>.before.json --json",
    ):
        assert needle in text, needle
    for role in table()["roles"]:
        assert f"| `{role}` |" in text, role


def test_ops_md_probe_does_not_expect_zero_mcp_tools() -> None:
    """The probe records mcp__ tools, not zero of them: the recipe leaves MCP alone."""
    text = OPS.read_text()
    flat = " ".join(text.split())
    assert "no `mcp__` tool" not in flat
    assert not re.search(r"Expected:[^.]*\bno\b[^.]*mcp__", flat)
    assert "Expected: none of the denied tools." in flat
    assert "Record whether any `mcp__` tool is listed" in flat
    assert "loaded or deferred (named only)" in flat


def test_ops_md_never_instructs_rig_up_or_down() -> None:
    """Every OPS.md line that mentions rig up or rig down also says never."""
    lines = [line for line in OPS.read_text().splitlines() if re.search(r"rig (up|down)\b", line)]
    assert lines, "OPS.md should say never to rig up / rig down"
    for line in lines:
        assert re.search(r"\bnever\b", line, re.IGNORECASE), line


def test_shipped_files_name_no_home_path() -> None:
    """The new shipped files name no home directory path."""
    for path in (ROLES, SCRIPT, OPS):
        assert "/" + "home/" not in path.read_text(), path


# --- roles v2 (v064-context OPR.99.0.8.6; lead ruling P24) ------------------------------------

STAGE_SKILLS = {
    "lead": ["hyper-sop"],
    "architect": ["hyper-architect"],
    "red-team": ["hyper-redteam"],
    "resolve": ["hyper-resolve"],
    "execute": ["hyper-execute"],
    "audit": ["hyper-audit"],
    "scribe": ["hyper-document", "hyper-publish"],
}
NEVER_DENIED = {"Skill", "Bash", "Read", "Edit", "Write", "Grep", "Glob"}


def role_texts(role: str) -> str:
    """The role file and the role's stage skill(s)."""
    text = (RIG / "agents" / "hacf" / "guidance" / f"{role}.md").read_text()
    for skill in STAGE_SKILLS[role]:
        text += (REPO_ROOT / ".agents" / "skills" / skill / "SKILL.md").read_text()
    return text


def named(tool: str, text: str) -> bool:
    """Whether text names the tool as a whole word."""
    return re.search(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", text) is not None


def test_v2_denies_no_tool_the_role_names() -> None:
    """No v2 deny is a tool the role file or its stage skill names.

    The six v1 denies are the exception: the role files and skills name AskUserQuestion (and the
    plan and worktree tools) precisely to forbid them, and startup/protocol.md:106-111 overrides
    any skill that instructs them.
    """
    for role, entry in table()["roles"].items():
        text = role_texts(role)
        extra = [t for t in entry["tools_deny"] if t not in DENY]
        assert extra, role
        assert not [t for t in extra if named(t, text)], role


def test_v2_core_tools_and_agent_stay() -> None:
    """The core tools are never denied, and Agent stays for execute and audit.

    Skill, Bash, Read, Edit, Write, Grep and Glob are never denied; no deny names
    codebase-memory-mcp; Task and ToolSearch stay.
    """
    for role, entry in table()["roles"].items():
        deny = set(entry["tools_deny"])
        assert not NEVER_DENIED & deny, role
        assert not [t for t in deny if "codebase" in t.lower()], role
        assert {"Task", "ToolSearch"}.isdisjoint(deny), role
        if role in ("execute", "audit"):
            assert "Agent" not in deny and "Agent" in entry["tools_allow"], role


def test_v2_mcp_denies_are_bare_servers() -> None:
    """Every MCP deny is a bare mcp__<server> and every role denies the same servers."""
    servers = None
    for role, entry in table()["roles"].items():
        mcp = [t for t in entry["tools_deny"] if t.startswith("mcp__")]
        assert mcp and all("__" not in t[len("mcp__") :] and "(" not in t for t in mcp), role
        servers = servers or mcp
        assert mcp == servers, role


def test_v2_header() -> None:
    """The table says roles v2 (v0.6.4) and keeps its v1 schema."""
    text = ROLES.read_text()
    assert "roles v2 (v0.6.4)" in text.split("schema:", 1)[0]
    assert table()["schema"] == "hacf.roles/v1"
    assert text.count("# v2 denies:") == 7


def test_bare_mcp_server_deny_passes(copy: Path) -> None:
    """A bare mcp__<server> deny passes --check (ruling P24)."""
    edit_yaml(copy, lambda d: d["roles"]["resolve"]["tools_deny"].append("mcp__some-server_x"))
    result = check(copy)
    assert result.returncode == 0, result.stdout


def test_mcp_in_allow_fails(copy: Path) -> None:
    """An mcp__ rule in tools_allow is still named."""
    edit_yaml(copy, lambda d: d["roles"]["resolve"]["tools_allow"].append("mcp__srv"))
    result = check(copy)
    assert result.returncode == 1
    assert "role 'resolve': rule 'mcp__srv' is an MCP or parenthesized rule" in result.stdout


@pytest.mark.parametrize("rule", ["mcp__codebase-memory-mcp", "mcp__codebase_memory_mcp"])
def test_codebase_memory_mcp_deny_fails(copy: Path, rule: str) -> None:
    """--check refuses any deny of codebase-memory-mcp (ruling P24)."""
    edit_yaml(copy, lambda d: d["roles"]["execute"]["tools_deny"].append(rule))
    result = check(copy)
    assert result.returncode == 1
    assert f"role 'execute': '{rule}' denies codebase-memory-mcp, which stays allowed" in (
        result.stdout
    )


# --- OPR.99.0.10.7: claude-in-chrome and easel denies; rig env keys (KI-opsa-1/-2) ------------

NEW_SERVER_DENIES = ("mcp__claude-in-chrome", "mcp__easel")


def test_every_role_emits_the_chrome_and_easel_denies() -> None:
    """KI-opsa-2: every role's emitted deny set holds both bare server denies."""
    roles = table()["roles"]
    assert len(roles) == 7
    for role in roles:
        result = run("--role", role, "--json")
        assert result.returncode == 0, result.stderr
        deny = set(json.loads(result.stdout)["deny"])
        for server in NEW_SERVER_DENIES:
            assert server in deny, (role, server)


TREG = "mcp__treg"


def test_every_role_emits_the_treg_deny_exactly_once() -> None:
    """OPR.99.0.14.8 (TJ): every role's emitted deny holds the external paid tool service once."""
    roles = table()["roles"]
    assert len(roles) == 7
    for role in roles:
        result = run("--role", role, "--json")
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["deny"].count(TREG) == 1, role


def test_check_still_refuses_codebase_memory_mcp_beside_the_new_denies(copy: Path) -> None:
    """With the two new denies in place, a codebase-memory-mcp deny is still refused, per role."""
    roles = list(table()["roles"])
    assert all(
        {*NEW_SERVER_DENIES, TREG} <= set(entry["tools_deny"])
        for entry in table()["roles"].values()
    )
    assert check(copy).returncode == 0
    edit_yaml(
        copy,
        lambda d: [
            d["roles"][role]["tools_deny"].append("mcp__codebase-memory-mcp") for role in roles
        ],
    )
    result = check(copy)
    assert result.returncode == 1
    for role in roles:
        assert (
            f"role '{role}': 'mcp__codebase-memory-mcp' denies codebase-memory-mcp, "
            "which stays allowed" in result.stdout
        ), role


def test_ops_md_rig_env_keys_section() -> None:
    """P49: an env key is stored at rig creation; a new team is the person's call."""
    text = OPS.read_text()
    heading = "## Rig env keys are stored when a rig is created"
    assert heading in text
    section = text.split(heading, 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    assert "Editing the live spec of an existing rig changes nothing for it" in flat
    assert "Restoring the same rig does not re-read it either" in flat
    assert "Only a new team created from the spec stores the new value" in flat
    assert "`rig seat launch --fresh` does not re-read it" in flat
    assert "operator's or the person's call" in flat
    assert "a seat never runs `rig down` or `rig up` itself" in flat
    assert "roles v2's bare denies cover the claude.ai connectors" in flat
    assert "Never take the rig down and up to apply a seat rule" in flat


# --- OPR.99.0.14.2: the resolved tools (seat config v2) -----------------------------------------

ETA = {"seats": {r: {"tools": {"remove_deny": ["Monitor", "TaskStop"]}}
                 for r in ("execute", "audit", "lead")}}  # fmt: skip


@pytest.fixture
def configured(tmp_path: Path) -> Path:
    """A temp copy of openrig/hacf/ (no bin/). Returns its roles.yml."""
    dest = tmp_path / "hacf-configured"
    shutil.copytree(RIG, dest, ignore=shutil.ignore_patterns("bin", "__pycache__"))
    return dest / "roles.yml"


def overrides(roles: Path, doc: dict) -> None:
    """Write overrides.yml beside roles."""
    (roles.parent / "overrides.yml").write_text(yaml.safe_dump(doc, sort_keys=False))


def deny(roles: Path, role: str) -> list[str]:
    """The deny list `--role` prints."""
    result = run("--roles", str(roles), "--role", role, "--json")
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc["allow"] == [] and list(doc) == ["allow", "deny"]
    return doc["deny"]


def test_role_and_all_print_the_resolved_deny(configured: Path) -> None:
    """The overrides' tools edits reach --role and --all; other roles keep their table."""
    overrides(configured, ETA)
    wanted = [t for t in role_deny("execute") if t not in ("Monitor", "TaskStop")]
    assert deny(configured, "execute") == wanted
    assert deny(configured, "red-team") == role_deny("red-team")
    result = run("--roles", str(configured), "--all", "--json")
    assert result.returncode == 0, result.stderr
    every = json.loads(result.stdout)
    assert every["execute"]["deny"] == wanted and list(every) == list(table()["roles"])
    assert every["scribe"]["deny"] == role_deny("scribe")


def test_without_seat_config_the_table_is_printed(configured: Path) -> None:
    """D2: no seat-config.yml in the roles dir, no resolution."""
    overrides(configured, ETA)
    (configured.parent / "seat-config.yml").unlink()
    assert deny(configured, "execute") == role_deny("execute")


def test_the_roles_file_named_is_the_one_resolved(configured: Path) -> None:
    """--roles with another file name: its table is the base."""
    other = configured.parent / "other-roles.yml"
    shutil.copy2(configured, other)
    edit_yaml(other, lambda d: d["roles"]["lead"]["tools_deny"].append("ZedTool"))
    entry = table()["roles"]["lead"]
    assert deny(other, "lead") == [*entry["tools_deny"], "ZedTool", *entry["bash_deny"]]


@pytest.mark.parametrize("mode", [("--role", "execute"), ("--all",)])
@pytest.mark.parametrize(
    "bad",
    [{"remove_deny": ["AskUserQuestion"]}, {"add_deny": ["mcp__codebase-memory-mcp"]}],
)
def test_a_refused_directory_exits_2(configured: Path, mode: tuple, bad: dict) -> None:
    """Each problem line is prefixed; nothing is printed on stdout."""
    overrides(configured, {"seats": {"execute": {"tools": bad, "harness": "Bad!"}}})
    result = run("--roles", str(configured), *mode)
    assert result.returncode == 2 and result.stdout == ""
    lines = result.stderr.splitlines()
    assert len(lines) == 2
    assert all(ln.startswith("seat-rules.py: seat-config: overrides.yml: ") for ln in lines)
    assert "the floor" in result.stderr


def grant(roles: Path, role: str, skill: str) -> None:
    """Grant a skill to a profile in agent.yaml, as the planner's rendering would."""
    agent = roles.parent / "agents" / "hacf" / "agent.yaml"
    edit_yaml(agent, lambda d: d["profiles"][role]["uses"]["skills"].append(skill))


def test_check_accepts_a_granted_skill_an_override_adds(configured: Path) -> None:
    """A rendered agent.yaml passes; the same grant without the override does not."""
    grant(configured, "scribe", "added-skill")
    assert check(configured).returncode == 1
    overrides(configured, {"seats": {"scribe": {"skills": {"add": ["added-skill"]}}}})
    result = check(configured)
    assert (result.returncode, result.stdout) == (0, "ok\n"), result.stderr
    grant(configured, "lead", "added-skill")  # added for the scribe only
    result = check(configured)
    assert result.returncode == 1 and "profile 'lead' grants skill 'added-skill'" in result.stdout


def test_check_refuses_a_grant_when_the_directory_is_refused(configured: Path) -> None:
    """A grant the table lacks needs the resolver; its refusal is exit 2."""
    grant(configured, "scribe", "added-skill")
    overrides(configured, {"seats": {"scribe": {"harness": "Bad!"}}})
    result = check(configured)
    assert result.returncode == 2
    assert "seat-rules.py: seat-config: overrides.yml: seats.scribe.harness" in result.stderr


def test_check_compares_the_unedited_deny(configured: Path) -> None:
    """The kit check ignores overrides' tools edits."""
    overrides(configured, ETA)
    assert (check(configured).stdout, check(configured).returncode) == ("ok\n", 0)


def test_the_floor_constants_are_the_resolvers() -> None:
    """D1: one definition, bound under the same names."""
    rules = load_module("seat_rules_under_test", SCRIPT)
    assert rules.REQUIRED_DENY == "AskUserQuestion" and rules.KEPT_MCP == "codebase-memory-mcp"
    assert rules.MCP_SERVER_DENY.fullmatch("mcp__easel")
    for name in ("REQUIRED_DENY", "KEPT_MCP", "MCP_SERVER_DENY"):
        assert getattr(rules, name) is getattr(rules.seat_config, name)


def test_seat_rules_writes_no_bytecode(tmp_path: Path) -> None:
    """Loading the resolver leaves no __pycache__ beside it."""
    shutil.copytree(RIG, tmp_path / "hacf", ignore=shutil.ignore_patterns("__pycache__"))
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    argv = [sys.executable, str(tmp_path / "hacf" / "bin" / "seat-rules.py"), "--all"]
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=60, env=env, check=False)
    assert proc.returncode == 0, proc.stderr
    assert not list((tmp_path / "hacf").rglob("__pycache__"))


# --- OPR.99.0.17.5: --merge-from, --drop and --check --merge-from --------------------------------

# Synthetic rules: no real seat's values.
BEFORE_DENY = ["Read(/synthetic/b/**)", "Bash(zed *)", "AskUserQuestion", "Edit(/synthetic/a/**)"]
BEFORE_ALLOW = ["Bash(synthetic-ok *)", "Read"]
ADDED = ["Bash(zed *)", "Edit(/synthetic/a/**)", "Read(/synthetic/b/**)"]  # not in the role, sorted
ALLOW_LINES = [f"dropped allow {r} (seat-rules never emits an allow)" for r in BEFORE_ALLOW]
# Field names as OpenRig 0.7.24's seat status service builds them (source read, no live seat).
MEASURED = "permissions.account.openRigAdds.claudeDeny"


def status_record(allow: list, deny: list) -> dict:
    """A synthetic `rig seat status --json` record with recorded rules at the measured path."""
    return {
        "seat_ref": "build-synthetic@synthetic",
        "runtime": "claude-code",
        "permissions": {
            "selectionState": "inherit",
            "desired": None,
            "nativeEffect": "unverified",
            "account": {
                "basis": "planned",
                "runtime": "claude-code",
                "openRigAdds": {"claudeAllow": allow, "claudeAsk": [], "claudeDeny": deny},
            },
        },
    }


SHAPES = {
    "plain": lambda allow, deny: {"allow": allow, "deny": deny},
    "measured": status_record,
    "permissions": lambda allow, deny: {
        "permissions": {"account": {}, "allow": allow, "deny": deny}
    },
    "rules": lambda allow, deny: {
        "permissions": {"account": {}},
        "rules": {"allow": allow, "deny": deny},
    },
}


def write_json(tmp_path: Path, doc, name: str = "before.json") -> str:
    """Write doc as JSON under tmp_path and return its path."""
    path = tmp_path / name
    path.write_text(json.dumps(doc))
    return str(path)


def ROLE_ALONE() -> dict:
    """The execute role's own rules, as --role alone prints them (no ask key)."""
    return json.loads(run("--role", "execute").stdout)


def merge(before: str, *extra: str, role: str = "execute") -> subprocess.CompletedProcess:
    """Run --role with --merge-from before."""
    return run("--role", role, "--merge-from", before, *extra)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_merge_keeps_every_before_deny_and_drops_every_allow(tmp_path: Path, shape: str) -> None:
    """The superset: role order, then the added before-denies sorted; allows dropped, reported."""
    before = write_json(tmp_path, SHAPES[shape](BEFORE_ALLOW, BEFORE_DENY))
    result = merge(before)
    assert result.returncode == 0, result.stderr
    rules = json.loads(result.stdout)
    role = role_deny("execute")
    assert list(rules) == ["allow", "ask", "deny"]
    assert rules["allow"] == [] and rules["ask"] == []
    assert rules["deny"] == role + ADDED
    assert set(BEFORE_DENY) <= set(rules["deny"])
    assert len(rules["deny"]) == len(set(rules["deny"]))
    assert result.stderr.splitlines() == [MCP_NOTE, *ALLOW_LINES]


def test_merge_dedupes_a_repeated_before_deny(tmp_path: Path) -> None:
    """A deny listed twice in the before record is emitted once."""
    before = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)", "Bash(zed *)"]})
    assert json.loads(merge(before).stdout)["deny"].count("Bash(zed *)") == 1


def test_drop_removes_one_deny_and_reports_it(tmp_path: Path) -> None:
    """--drop removes exactly the named rule and says so on stderr; repeatable."""
    before = write_json(tmp_path, {"allow": [], "deny": BEFORE_DENY})
    result = merge(before, "--drop", "Bash(zed *)")
    assert result.returncode == 0, result.stderr
    role = role_deny("execute")
    assert json.loads(result.stdout)["deny"] == role + ADDED[1:]
    assert result.stderr.splitlines()[1:] == ["dropped deny Bash(zed *) (--drop)"]
    two = merge(before, "--drop", ADDED[0], "--drop", ADDED[1], "--drop", ADDED[0])
    assert json.loads(two.stdout)["deny"] == role + ADDED[2:]
    assert two.stderr.splitlines()[1:] == [f"dropped deny {r} (--drop)" for r in ADDED[:2]]


def refused(rule: str) -> str:
    """P116's refusal of a floor or role deny."""
    return (
        f"seat-rules.py: {rule} is a floor/role deny and cannot be dropped; "
        "change the role definition instead\n"
    )


@pytest.mark.parametrize("in_before", [True, False], ids=["in-before", "role-only"])
@pytest.mark.parametrize("rule", ["AskUserQuestion", "NotebookEdit"], ids=["floor", "role"])
def test_dropping_a_floor_or_role_deny_exits_2(tmp_path: Path, rule: str, in_before: bool) -> None:
    """P116: --drop never removes what the role renders, wherever else the rule is listed."""
    assert rule in table()["roles"]["execute"]["tools_deny"]
    deny_list = ["Bash(zed *)", *([rule] if in_before else [])]
    before = write_json(tmp_path, {"allow": [], "deny": deny_list})
    result = merge(before, "--drop", "Bash(zed *)", "--drop", rule)
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == refused(rule)


def test_a_deny_the_resolved_role_no_longer_renders_can_be_dropped(
    configured: Path, tmp_path: Path
) -> None:
    """P116 protects the resolved set: an override's removed deny is before-only, so droppable."""
    overrides(configured, ETA)
    before = write_json(tmp_path, {"allow": [], "deny": ["Monitor"]})
    args = ("--roles", str(configured), "--role", "execute", "--merge-from", before)
    assert "Monitor" in json.loads(run(*args).stdout)["deny"]
    result = run(*args, "--drop", "Monitor")
    assert result.returncode == 0, result.stderr
    assert "Monitor" not in json.loads(result.stdout)["deny"]


def test_check_refuses_to_drop_the_floor(tmp_path: Path) -> None:
    """The floor needs no role to be known, so --check refuses its drop too."""
    before = write_json(tmp_path, {"allow": [], "deny": ["AskUserQuestion"]})
    out = write_json(tmp_path, {"allow": [], "deny": []}, "out.json")
    result = check_merge(before, out, "--drop", "AskUserQuestion")
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == refused("AskUserQuestion")


def test_check_ignores_a_drop_that_is_not_in_the_before_record(tmp_path: Path) -> None:
    """FYI 1: such a drop changes nothing, passing or failing."""
    before = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]})
    good = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]}, "good.json")
    bad = write_json(tmp_path, {"allow": [], "deny": []}, "bad.json")
    assert check_merge(before, good, "--drop", "Bash(zed*)").returncode == 0
    result = check_merge(before, bad, "--drop", "Bash(zed*)")
    assert (result.returncode, result.stdout) == (1, "missing deny Bash(zed *)\n")


def test_unmatched_drop_exits_2_and_prints_no_rules(tmp_path: Path) -> None:
    """A --drop that removes nothing exits 2 with nothing on stdout."""
    before = write_json(tmp_path, {"allow": [], "deny": BEFORE_DENY})
    result = merge(before, "--drop", "Bash(zed *)", "--drop", "Bash(zed*)")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "--drop Bash(zed*) matched nothing" in result.stderr


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_an_empty_before_record_gives_the_roles_denies(tmp_path: Path, shape: str) -> None:
    """Empty lists in either shape merge to the role's own output."""
    before = write_json(tmp_path, SHAPES[shape]([], []))
    result = merge(before)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {**ROLE_ALONE(), "ask": []}
    assert list(json.loads(result.stdout)) == ["allow", "ask", "deny"]


def test_merge_from_uses_the_resolved_role_deny(configured: Path, tmp_path: Path) -> None:
    """With overrides, the role half of the union is the resolved deny."""
    overrides(configured, ETA)
    before = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]})
    result = run("--roles", str(configured), "--role", "execute", "--merge-from", before)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["deny"] == [*deny(configured, "execute"), "Bash(zed *)"]


def test_role_alone_output_is_unchanged() -> None:
    """--role without --merge-from prints the role's own rules alone, as JSON."""
    for role in table()["roles"]:
        result = run("--role", role)
        expected = json.dumps({"allow": [], "deny": role_deny(role)}, indent=2) + "\n"
        assert (result.returncode, result.stdout) == (0, expected), role
        assert result.stderr == MCP_NOTE + "\n", role


BAD_BEFORE = {
    "not-a-mapping": ["Bash(zed *)"],
    "empty-mapping": {},
    "status-error": {"ok": False, "code": "seat_not_found"},
    "no-lists": {"permissions": {"account": {}}, "rules": {}},
    "deny-not-a-list": {"permissions": {"account": {}, "deny": "Bash(zed *)"}},
    "deny-not-strings": {"allow": [], "deny": [1]},
    "allow-not-a-list": {"allow": "Read", "deny": []},
    "plain-extra-key": {"allow": [], "deny": [], "denies": ["Bash(zed *)"]},
    "measured-not-a-list": status_record([], "Bash(zed *)"),
    "permissions-error": {"permissions": {**status_record([], [])["permissions"], "error": "x"}},
    "no-account": {"permissions": {"selectionState": "unknown", "desired": None}},
}


@pytest.mark.parametrize("name", sorted(BAD_BEFORE))
def test_an_unreadable_before_record_exits_2(tmp_path: Path, name: str) -> None:
    """A record whose deny list cannot be read is refused, never read as empty."""
    result = merge(write_json(tmp_path, BAD_BEFORE[name]))
    assert result.returncode == 2, result.stdout
    assert result.stdout == ""
    assert result.stderr.startswith("seat-rules.py: ")


def test_the_refusal_names_the_paths_tried(tmp_path: Path) -> None:
    """No list at any path: the message names each path."""
    result = merge(write_json(tmp_path, BAD_BEFORE["no-lists"]))
    for path in (MEASURED, "permissions.deny", "rules.deny"):
        assert path in result.stderr, path


@pytest.mark.parametrize("text", [None, "{not json"])
def test_a_missing_or_invalid_before_file_exits_2(tmp_path: Path, text: str | None) -> None:
    """A before file that is absent or not JSON exits 2."""
    path = tmp_path / "before.json"
    if text is not None:
        path.write_text(text)
    result = merge(str(path))
    assert result.returncode == 2 and result.stdout == ""


def check_merge(before: str, out: str, *extra: str) -> subprocess.CompletedProcess:
    """Run --check --merge-from before --rules-file out."""
    return run("--check", "--merge-from", before, "--rules-file", out, *extra)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_check_accepts_the_merged_output(tmp_path: Path, shape: str) -> None:
    """The merge's own output passes the check, with the same --drop given again."""
    before = write_json(tmp_path, SHAPES[shape](BEFORE_ALLOW, BEFORE_DENY))
    for drops in ((), ("--drop", "Bash(zed *)", "--drop", "Read(/synthetic/b/**)")):
        merged = merge(before, *drops)
        out = write_json(tmp_path, json.loads(merged.stdout), "out.json")
        result = check_merge(before, out, *drops)
        assert (result.returncode, result.stdout) == (0, "ok\n"), result.stderr


def test_check_refuses_a_non_superset_and_lists_each_missing_rule(tmp_path: Path) -> None:
    """Every before-deny the output lacks is listed; a drop not given again counts as missing."""
    before = write_json(tmp_path, {"allow": [], "deny": BEFORE_DENY})
    out = write_json(tmp_path, {"allow": [], "deny": ["AskUserQuestion"]}, "out.json")
    result = check_merge(before, out)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"missing deny {rule}" for rule in ADDED]
    dropped = merge(before, "--drop", "Bash(zed *)")
    out = write_json(tmp_path, json.loads(dropped.stdout), "out.json")
    result = check_merge(before, out)
    assert (result.returncode, result.stdout) == (1, "missing deny Bash(zed *)\n")


def test_check_refuses_an_allow(tmp_path: Path) -> None:
    """A superset that also carries an allow fails, naming it."""
    before = write_json(tmp_path, {"allow": ["Read"], "deny": BEFORE_DENY})
    out = write_json(tmp_path, {"allow": ["Read"], "deny": BEFORE_DENY}, "out.json")
    result = check_merge(before, out)
    assert result.returncode == 1
    assert result.stdout == "allow Read: the output's allow list must be empty\n"


@pytest.mark.parametrize(
    "doc", [{}, {"allow": []}, {"deny": "X"}, {"allow": "", "deny": []}, {"deny": [], "x": 1}]
)
def test_check_refuses_an_unreadable_rules_file(tmp_path: Path, doc: dict) -> None:
    """An output that is not an allow/deny mapping exits 2, even over an empty before record."""
    before = write_json(tmp_path, {"allow": [], "deny": []})
    result = check_merge(before, write_json(tmp_path, doc, "out.json"))
    assert result.returncode == 2 and result.stdout == ""


@pytest.mark.parametrize(
    "args",
    [
        ("--check", "--merge-from", "B"),
        ("--check", "--rules-file", "B"),
        ("--check", "--drop", "Read"),
        ("--role", "execute", "--drop", "Read"),
        ("--role", "execute", "--rules-file", "B"),
        ("--role", "execute", "--merge-from", "B", "--rules-file", "B"),
        ("--all", "--merge-from", "B"),
    ],
)
def test_flags_that_do_not_belong_together_exit_2(tmp_path: Path, args: tuple) -> None:
    """A flag that would be ignored is refused instead."""
    before = write_json(tmp_path, {"allow": [], "deny": []})
    result = run(*(before if a == "B" else a for a in args))
    assert result.returncode == 2 and result.stdout == ""


# --- OPR.99.0.25.19: --check --merge-from takes --role -------------------------------------------

ROLE_DENY = "NotebookEdit"  # a deny execute renders that is neither the floor nor a git ban


def dropped_output(tmp_path: Path, rule: str) -> tuple[str, str]:
    """(before, out): the before record holds `rule`, and the output omits it."""
    before = write_json(tmp_path, {"allow": [], "deny": [rule, "Bash(zed *)"]})
    return before, write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]}, "out.json")


@pytest.mark.parametrize("role", [("--role", "execute"), ()], ids=["role", "no role"])
def test_check_refuses_a_drop_of_a_role_deny(tmp_path: Path, role: tuple) -> None:
    """With --role, that role's denies; without it, every role's: the emitter's refusal."""
    assert ROLE_DENY in ROLE_ALONE()["deny"]
    before, out = dropped_output(tmp_path, ROLE_DENY)
    result = check_merge(before, out, *role, "--drop", ROLE_DENY)
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert (
        f"{ROLE_DENY} is a floor/role deny and cannot be dropped; "
        "change the role definition instead"
    ) in result.stderr


def test_check_with_a_role_protects_only_that_roles_denies(tmp_path: Path) -> None:
    """A deny another role renders: droppable under --role, refused without it."""
    every = json.loads(run("--all").stdout)
    role, rule = next(
        (name, rule)
        for name in every
        for other in every.values()
        for rule in other["deny"]
        if rule not in every[name]["deny"]
    )
    before, out = dropped_output(tmp_path, rule)
    result = check_merge(before, out, "--role", role, "--drop", rule)
    assert (result.returncode, result.stdout) == (0, "ok\n"), result.stderr
    result = check_merge(before, out, "--drop", rule)
    assert result.returncode == 2 and "floor/role deny" in result.stderr


@pytest.mark.parametrize("role", [("--role", "execute"), ()], ids=["role", "no role"])
def test_check_still_passes_a_dropped_before_only_deny(tmp_path: Path, role: tuple) -> None:
    """A before-only deny named by --drop may be missing from the output."""
    before = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)", "AskUserQuestion"]})
    out = write_json(tmp_path, {"allow": [], "deny": ["AskUserQuestion"]}, "out.json")
    result = check_merge(before, out, *role, "--drop", "Bash(zed *)")
    assert (result.returncode, result.stdout) == (0, "ok\n"), result.stderr


def test_check_with_a_role_needs_merge_from() -> None:
    """--check --role without --merge-from is a usage error that names the rule."""
    result = run("--check", "--role", "execute")
    assert (result.returncode, result.stdout) == (2, "")
    assert "--role goes with --check only together with --merge-from" in result.stderr


def test_check_refuses_an_unknown_role(tmp_path: Path) -> None:
    """The emit path's message, drop or no drop."""
    before = write_json(tmp_path, {"allow": [], "deny": []})
    out = write_json(tmp_path, {"allow": [], "deny": []}, "out.json")
    result = check_merge(before, out, "--role", "nope")
    assert (result.returncode, result.stdout) == (2, "")
    assert "unknown role 'nope'; roles.yml has " in result.stderr


def test_ops_md_check_recipes_pass_the_role() -> None:
    """Every --check --merge-from recipe is the strict one."""
    recipes = [
        line
        for line in OPS.read_text().splitlines()
        if line.startswith("python3 ") and "--check --merge-from" in line
    ]
    assert len(recipes) == 3
    assert all("--role <role>" in line for line in recipes), recipes


def test_ops_md_applies_the_merged_rules_only_after_the_check() -> None:
    """The recipe merges from the before record and checks the superset before set-permissions."""
    text = OPS.read_text()
    section = text.split("## Before: the records", 1)[1].split("## MCP:", 1)[0]
    flat = " ".join(section.split())
    merged = "--role <role> --merge-from <dir>/<seat>.before.json --json > <dir>/<seat>.json"
    checked = "--check --merge-from <dir>/<seat>.before.json --rules-file <dir>/<seat>.json"
    apply = "rig seat set-permissions <seat> --rules <dir>/<seat>.json"
    assert flat.index(merged) < flat.index(checked) < flat.index(apply)
    assert "next managed launch" in flat


def test_ops_md_routing_lines_name_the_kits_routing() -> None:
    """R13: the three lines name the kit's routing, not the project's destination."""
    flat = " ".join(OPS.read_text().split())
    assert flat.count("the kit's routing") >= 3
    assert "the project's question destination" not in flat
    assert "the project's update destination" not in flat


# --- OPR.99.0.17.5, ruling P115: an absent claudeDeny fails closed -------------------------------

ASSUME = "--assume-no-recorded-rules"
ASSUMED = "assuming no recorded rules (claudeDeny absent; planned claude-code account)"


def never_ruled(allow: list | None = None, **account) -> dict:
    """A synthetic status record of a seat with no recorded rules: no claudeDeny key."""
    record = status_record(allow or [], [])
    del record["permissions"]["account"]["openRigAdds"]["claudeDeny"]
    record["permissions"]["account"].update(account)
    return record


def test_an_absent_claude_deny_exits_2_without_the_flag(tmp_path: Path) -> None:
    """P115 item 3: an absent key is never read as empty by default."""
    result = merge(write_json(tmp_path, never_ruled()))
    assert result.returncode == 2 and result.stdout == ""
    assert (
        "no recorded denies found; if this seat has never had rules, re-run with "
        "--assume-no-recorded-rules"
    ) in result.stderr
    for path in (MEASURED, "permissions.deny", "rules.deny"):
        assert path in result.stderr, path


def test_the_flag_reads_an_absent_claude_deny_as_empty_and_says_so(tmp_path: Path) -> None:
    """P115 item 4: the planned claude-code shape, a stderr line, and a line in --check."""
    before = write_json(tmp_path, never_ruled(["Read"]))
    result = merge(before, ASSUME)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {**ROLE_ALONE(), "ask": []}
    assert result.stderr.splitlines() == [MCP_NOTE, ASSUMED, ALLOW_LINES[1]]
    out = write_json(tmp_path, json.loads(result.stdout), "out.json")
    checked = check_merge(before, out, ASSUME)
    assert (checked.returncode, checked.stdout) == (0, f"{ASSUMED}\nok\n")
    assert checked.stderr == f"{ASSUMED}\n"
    assert check_merge(before, out).returncode == 2  # the flag must be given again


WRONG_SHAPES = {
    "basis-unknown": never_ruled(basis="unknown"),
    "runtime-codex": never_ruled(runtime="codex"),
    "adds-not-a-mapping": never_ruled(openRigAdds=[]),
    "adds-absent": never_ruled(openRigAdds=None),
    "permissions-error": {"permissions": {**never_ruled()["permissions"], "error": "x"}},
    "no-account": {"permissions": {"selectionState": "inherit"}},
    "plain-empty": {"allow": [], "deny": []},
    "empty-mapping": {},
    "present-list": status_record([], ["Bash(zed *)"]),
    "present-empty": status_record([], []),
    "present-not-a-list": status_record([], None),
    "fallback-list": {"permissions": {"account": {}}, "rules": {"allow": [], "deny": []}},
}


@pytest.mark.parametrize("name", sorted(WRONG_SHAPES))
def test_the_flag_exits_2_under_any_other_shape(tmp_path: Path, name: str) -> None:
    """P115 item 4: only an absent key under the planned claude-code shape accepts the flag."""
    result = merge(write_json(tmp_path, WRONG_SHAPES[name]), ASSUME)
    assert result.returncode == 2, result.stdout
    assert result.stdout == ""


@pytest.mark.parametrize("value", [None, "Bash(zed *)", {}, [None]])
def test_a_present_claude_deny_that_is_no_string_list_never_falls_back(
    tmp_path: Path, value
) -> None:
    """P115 item 2: a bad measured value is refused even beside a good fallback list."""
    record = status_record([], value)
    record["rules"] = {"deny": []}
    result = merge(write_json(tmp_path, record))
    assert result.returncode == 2 and result.stdout == ""
    assert MEASURED in result.stderr


@pytest.mark.parametrize(
    "extra",
    [{"account": {}, "error": "x"}, {"selectionState": "unknown"}, {}],
    ids=["error", "no-account", "fallback-without-account"],
)
def test_a_status_record_that_could_not_be_read_ignores_fallback_lists(
    tmp_path: Path, extra: dict
) -> None:
    """P115 item 2: permissions.error, or no permissions.account, is refused beside any list."""
    record = {"permissions": {"deny": [], **extra}, "rules": {"deny": []}}
    result = merge(write_json(tmp_path, record))
    assert result.returncode == 2 and result.stdout == ""


@pytest.mark.parametrize("mode", [("--role", "execute"), ("--all",), ("--check",)])
def test_the_flag_without_merge_from_exits_2(mode: tuple) -> None:
    """The flag means nothing without a before record."""
    result = run(*mode, ASSUME)
    assert result.returncode == 2 and result.stdout == ""


def test_ops_md_rollback_names_where_the_recorded_denies_are() -> None:
    """P115: the rollback section points at claudeDeny and never clears denies blindly."""
    section = OPS.read_text().split("## Rollback, per seat", 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    assert "permissions.account.openRigAdds.claudeDeny" in flat
    assert "`claudeAllow` mixes OpenRig's own per-launch allows" in flat
    assert "restores `allow` `[]` unless you know the seat had recorded allows" in flat
    assert "never restore an empty `deny` list unless the status record shows none" in flat


def test_ops_md_first_apply_uses_the_flag_and_the_probe_says_when_rules_land() -> None:
    """P115 item 4 and MR 6."""
    text = OPS.read_text()
    before = " ".join(text.split("## Before: the records", 1)[1].split("## Apply", 1)[0].split())
    assert ASSUME in before
    assert "Never write the empty lists by hand" in before
    probe = text.split("## Turn-1 probe, per role", 1)[1].split("\n## ", 1)[0]
    assert "lands only at the next fresh launch" in " ".join(probe.split())


# --- OPR.99.0.17.6: --never-read ----------------------------------------------------------------

BASH_DEPTH = (
    "cat {}*",
    "head {}*",
    "head * {}*",
    "tail {}*",
    "tail * {}*",
    "less {}*",
    "grep * {}*",
    "sed * {}*",
)
DEPTH_LABEL = "defense in depth only; `python3 -c`, `xargs` and other spellings get around them"


def never_rules(path: str) -> list[str]:
    """The rules one never-read line renders: the probe-proven //p form, then the Bash rules."""
    return [f"Read(/{path})", f"Edit(/{path})", *(f"Bash({b.format(path)})" for b in BASH_DEPTH)]


def never_run(tmp_path: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    """seat-rules.py with HOME and XDG_CONFIG_HOME under tmp_path, never this host's."""
    base = {**os.environ, "HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "xdg")}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=60,
        env={**base, **env},
    )


def absent_note(listed: str, number: int) -> str:
    """MR 5's note for a glob-free line naming no existing path (number only, never the text)."""
    return f"never-read file {listed} line {number}: names no existing path"


def never_file(tmp_path: Path, text: str, where: str = "never.txt") -> str:
    """Write a synthetic never-read file under tmp_path and return its path."""
    path = tmp_path / where
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def added(result: subprocess.CompletedProcess, role: str = "execute") -> list[str]:
    """The denies of a successful run beyond the role's own, in output order."""
    assert result.returncode == 0, result.stderr
    rules = json.loads(result.stdout)
    assert rules["allow"] == []
    assert not [r for r in rules["deny"] if r.startswith("Write(")]
    own = role_deny(role)
    assert rules["deny"][: len(own)] == own
    return rules["deny"][len(own) :]


def test_never_read_renders_every_line_as_read_edit_and_bash(tmp_path: Path) -> None:
    """Each line gives Read and Edit in //p form plus the Bash rules, sorted, once each."""
    one, two = f"{tmp_path}/s/one.txt", f"{tmp_path}/s/two dir/*.key"
    listed = never_file(tmp_path, f"{two}\n{one}\n{one}\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert added(result) == sorted([*never_rules(one), *never_rules(two)])
    assert f"Read(//{str(tmp_path).lstrip('/')}/s/one.txt)" in result.stdout


def test_never_read_ignores_comments_and_blank_lines(tmp_path: Path) -> None:
    """Comments (indented too), blanks, CRLF, a BOM and surrounding space render nothing extra."""
    listed = never_file(tmp_path, "\ufeff# top\r\n\r\n   # indented\n \t\n  /syn/a  \r\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert added(result) == sorted(never_rules("/syn/a"))


@pytest.mark.parametrize("line", ["syn/a", "./syn", "~", "~other/a", "$HOME/a"])
def test_never_read_refuses_a_relative_line_naming_its_number(tmp_path: Path, line: str) -> None:
    """A line that is not absolute or ~/ exits 2, names its number and prints no rules."""
    listed = never_file(tmp_path, f"# c\n/syn/ok\n\n{line}\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert (result.returncode, result.stdout) == (2, "")
    want = f"seat-rules.py: never-read file {listed} line 4: not an absolute path\n"
    assert result.stderr == want


def test_never_read_expands_tilde_slash_against_home(tmp_path: Path) -> None:
    """~/ is HOME's; a leading // collapses to the one form."""
    listed = never_file(tmp_path, "~/syn/a\n//syn/b\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    want = [*never_rules(f"{tmp_path / 'home'}/syn/a"), *never_rules("/syn/b")]
    assert added(result) == sorted(want)


@pytest.mark.parametrize("home", ["", "relative/dir"])
def test_never_read_refuses_tilde_without_an_absolute_home(tmp_path: Path, home: str) -> None:
    """~/ cannot be expanded against an empty or relative HOME."""
    listed = never_file(tmp_path, "~/syn/a\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed, HOME=home)
    assert (result.returncode, result.stdout) == (2, "")
    assert "line 1" in result.stderr


@pytest.mark.parametrize(
    "xdg, where",
    [("{}/xdg", "xdg/hacf/never-read.txt"), ("", "home/.config/hacf/never-read.txt")],
    ids=["xdg", "home-config"],
)
def test_never_read_default_path(tmp_path: Path, xdg: str, where: str) -> None:
    """Without a path: $XDG_CONFIG_HOME/hacf/never-read.txt, else $HOME/.config's."""
    never_file(tmp_path, "/syn/default\n", where)
    env = {"XDG_CONFIG_HOME": xdg.format(tmp_path)}
    result = never_run(tmp_path, "--role", "execute", "--never-read", **env)
    assert added(result) == sorted(never_rules("/syn/default"))


@pytest.mark.parametrize("named", [True, False], ids=["named", "default"])
def test_an_absent_never_read_file_renders_nothing_and_says_so(tmp_path: Path, named: bool) -> None:
    """No file: the role's rules exactly, and one stderr line naming what was not there."""
    path = tmp_path / ("gone.txt" if named else "xdg/hacf/never-read.txt")
    args = ["--never-read", str(path)] if named else ["--never-read"]
    result = never_run(tmp_path, "--role", "execute", *args)
    assert added(result) == []
    assert result.stderr.splitlines() == [MCP_NOTE, f"never-read file {path} is absent: no rules"]


@pytest.mark.parametrize("kind", ["directory", "dangling-link", "not-utf8"])
def test_an_unreadable_never_read_file_exits_2(tmp_path: Path, kind: str) -> None:
    """A file that is there but cannot be read is refused, never read as absent."""
    path = tmp_path / "never.txt"
    if kind == "directory":
        path.mkdir()
    elif kind == "dangling-link":
        path.symlink_to(tmp_path / "gone")
    else:
        path.write_bytes(b"/syn/\xff\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", str(path))
    assert (result.returncode, result.stdout) == (2, "")
    assert f"cannot read never-read file {path}: " in result.stderr


def test_without_the_flag_no_never_read_file_is_read(tmp_path: Path) -> None:
    """--role alone ignores a default file that exists."""
    never_file(tmp_path, "relative-would-refuse\n", "xdg/hacf/never-read.txt")
    assert added(never_run(tmp_path, "--role", "execute")) == []


def test_never_read_merge_keeps_the_before_denies(tmp_path: Path) -> None:
    """With --merge-from: role order, then before and never-read denies sorted, no duplicate."""
    listed = never_file(tmp_path, "/syn/a\n")
    kept = ["Write(/synthetic/old)", "Bash(zed *)", "Read(//syn/a)"]
    before = write_json(tmp_path, {"allow": [], "deny": kept})
    result = never_run(
        tmp_path, "--role", "execute", "--merge-from", before, "--never-read", listed
    )
    assert result.returncode == 0, result.stderr
    own = role_deny("execute")
    deny = json.loads(result.stdout)["deny"]
    assert deny == [*own, *sorted({*kept, *never_rules("/syn/a")})]
    assert [r for r in deny if r.startswith("Write(")] == ["Write(/synthetic/old)"]  # before's own


def test_a_rendered_never_read_deny_cannot_be_dropped(tmp_path: Path) -> None:
    """--drop of a rule the file renders exits 2; once the line is gone the old rule drops."""
    listed = never_file(tmp_path, "/syn/a\n")
    before = write_json(tmp_path, {"allow": [], "deny": ["Read(//syn/a)"]})
    args = ["--role", "execute", "--merge-from", before, "--drop", "Read(//syn/a)", "--never-read"]
    refused_run = never_run(tmp_path, *args, listed)
    assert (refused_run.returncode, refused_run.stdout) == (2, "")
    assert "remove its line from the never-read file" in refused_run.stderr
    emptied = never_file(tmp_path, "# gone\n", "empty.txt")
    assert added(never_run(tmp_path, *args, emptied)) == []


def test_check_with_never_read_wants_every_rendered_rule(tmp_path: Path) -> None:
    """--check --merge-from --never-read passes the merged output and lists each missing rule."""
    listed = never_file(tmp_path, "/syn/a\n")
    before = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]})
    check_args = ["--check", "--merge-from", before, "--never-read", listed, "--rules-file"]
    merged = never_run(
        tmp_path, "--role", "execute", "--merge-from", before, "--never-read", listed
    )
    good = write_json(tmp_path, json.loads(merged.stdout), "good.json")
    ok = never_run(tmp_path, *check_args, good)
    # P216: MR 5 notes absent glob-free paths; /syn/ never exists.
    assert (ok.returncode, ok.stdout) == (0, f"{absent_note(listed, 1)}\nok\n"), ok.stderr
    short = write_json(tmp_path, {"allow": [], "deny": ["Bash(zed *)"]}, "short.json")
    bad = never_run(tmp_path, *check_args, short)
    assert bad.returncode == 1
    assert bad.stdout.splitlines() == [
        absent_note(listed, 1),  # P216: MR 5 notes absent glob-free paths; /syn/ never exists.
        *(f"missing deny {rule}" for rule in sorted(never_rules("/syn/a"))),
    ]
    dropped = never_run(tmp_path, *check_args, good, "--drop", "Read(//syn/a)")
    assert (dropped.returncode, dropped.stdout) == (2, "")


@pytest.mark.parametrize("mode", [("--all",), ("--check",)])
def test_never_read_without_a_role_or_merge_exits_2(tmp_path: Path, mode: tuple) -> None:
    """The flag is refused where it would be ignored."""
    result = never_run(tmp_path, *mode, "--never-read")
    assert (result.returncode, result.stdout) == (2, "")


def test_never_read_help_and_docs_carry_the_labels(tmp_path: Path) -> None:
    """--help, the docstring and OPS.md call the Bash rules defense in depth, never a control."""
    shown = never_run(tmp_path, "--help", COLUMNS="400")
    assert shown.returncode == 0
    doc = load_module("seat_rules_never", SCRIPT).__doc__
    section = OPS.read_text().split("## The never-read file", 1)[1].split("\n## ", 1)[0]
    for text in (shown.stdout, doc, section):
        flat = " ".join(text.split())
        assert "Bash" in flat and DEPTH_LABEL in flat
        assert "not a control: the probe" not in flat  # the probe proved //p


def test_ops_md_never_read_recipe() -> None:
    """The Apply step renders and checks the file before set-permissions, and says who reads it."""
    text = OPS.read_text()
    apply = " ".join(text.split("## Apply, one seat", 1)[1].split("\n## ", 1)[0].split())
    made = "--role <role> --merge-from <dir>/<seat>.before.json --never-read --json"
    checked = "--check --merge-from <dir>/<seat>.before.json --never-read --rules-file"
    assert apply.index(made) < apply.index(checked) < apply.index("rig seat set-permissions")
    section = text.split("## The never-read file", 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    for needle in (
        "rig seat status --json",
        "lists the paths, not their contents",
        "Claude Code seats only",
    ):
        assert needle in flat, needle


# P117: the line kinds the probe saw deny (file or directory, dir/, a last-segment *), and not.
PROBED_LINES = ("/syn/file.txt", "/syn/dir", "/syn/dir/", "/syn/dir/*.txt", "/syn/dir/*", "~/a b")
UNPROBED_LINES = {
    "/syn/**": "unprobed pattern syntax",
    "/syn/a?": "unprobed pattern syntax",
    "/syn/[ab]": "unprobed pattern syntax",
    "/syn/{a,b}": "unprobed pattern syntax",
    "/syn/(a)": "unprobed pattern syntax",
    "/syn/a\\b": "unprobed pattern syntax",
    "/syn/*/key": "glob before the last segment",
    "/syn/*/": "directory glob",
    "/syn/../a": "unprobed path spelling",
    "/syn/./a": "unprobed path spelling",
    "/syn//a": "unprobed path spelling",
    "/": "unprobed path spelling",
}


def not_a_control(number: int, kind: str) -> str:
    """P117's line for a never-read line whose kind the probe did not deny."""
    return f"never-read line {number} ({kind}): not a control, the probe did not deny it"


def test_probed_line_kinds_carry_no_warning(tmp_path: Path) -> None:
    """A path, a dir/ and a last-segment * glob are what the probe saw denied."""
    listed = never_file(tmp_path, "".join(f"{line}\n" for line in PROBED_LINES))
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert result.returncode == 0, result.stderr
    # P216: MR 5 notes absent glob-free paths; /syn/ never exists. Lines 4-5 are globs.
    notes = [absent_note(listed, n) for n in (1, 2, 3, 6)]
    assert result.stderr.splitlines() == [MCP_NOTE, *notes]


def test_unprobed_line_kinds_are_rendered_and_called_not_a_control(tmp_path: Path) -> None:
    """P117: each is rendered, named by number and kind on stderr and in --check, never by text."""
    listed = never_file(tmp_path, "/syn/ok\n" + "".join(f"{p}\n" for p in UNPROBED_LINES))
    # P216: MR 5 notes absent glob-free paths; /syn/ never exists. Each note precedes its line's
    # not-a-control line; globs (2-4, 8-9) get none and `/` (line 13) exists.
    absent = {1, 5, 6, 7, 10, 11, 12}
    both = [absent_note(listed, 1)]
    for number, kind in enumerate(UNPROBED_LINES.values(), start=2):
        both += [absent_note(listed, number)] if number in absent else []
        both.append(not_a_control(number, kind))
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    rules = added(result)
    for path in UNPROBED_LINES:
        assert set(never_rules(path)) <= set(rules), path
    assert result.stderr.splitlines() == [MCP_NOTE, *both]
    before = write_json(tmp_path, {"allow": [], "deny": []})
    out = write_json(tmp_path, json.loads(result.stdout), "out.json")
    checked = never_run(
        tmp_path, "--check", "--merge-from", before, "--never-read", listed, "--rules-file", out
    )
    assert checked.returncode == 0, checked.stdout
    assert checked.stdout.splitlines() == [*both, "ok"]
    assert checked.stderr.splitlines() == both


def test_never_read_renders_both_head_and_tail_spellings(tmp_path: Path) -> None:
    """P117: head <p>* and tail <p>* beside the spellings with options."""
    listed = never_file(tmp_path, "/syn/a\n")
    rules = added(never_run(tmp_path, "--role", "execute", "--never-read", listed))
    for rule in ("head /syn/a*", "head * /syn/a*", "tail /syn/a*", "tail * /syn/a*"):
        assert f"Bash({rule})" in rules, rule


def test_a_refused_never_read_drop_names_the_line_and_no_rule(tmp_path: Path) -> None:
    """The rendered rule reaches stdout only: the refusal carries its line number."""
    listed = never_file(tmp_path, "# c\n/syn/secretname\n")
    before = write_json(tmp_path, {"allow": [], "deny": []})
    result = never_run(
        tmp_path,
        *("--role", "execute", "--merge-from", before, "--never-read", listed),
        *("--drop", "Bash(cat /syn/secretname*)"),
    )
    assert (result.returncode, result.stdout) == (2, "")
    assert "never-read line 2" in result.stderr and "secretname" not in result.stderr


# --- the git ban lists (OPR.99.0.17.7, R235, R236, P118) ---------------------------------------

GIT_RULES = REPO_ROOT / ".agents" / "rules" / "git-workflow.md"
LABEL = "defense in depth only; not a boundary"
# R236, written out here so the table is checked against the ruling and not against itself.
SPELLINGS = (
    "git {}",
    "git -C * {}",
    "git --no-optional-locks {}",
    "env * git {}",
    "/usr/bin/git {}",
)
BASELINE = (
    "commit --no-verify*",
    "commit * --no-verify*",
    "commit -n*",
    "commit * -n*",
    "-c core.hooksPath*",
    "push --force*",
    "push * --force*",
    "push -f*",
    "push * -f*",
    "push --no-verify*",
    "rebase*",
    "commit --amend*",
    "commit * --amend*",
    # P119, P120
    "reset --hard*",
    "reset * --hard*",
    "push --mirror*",
    "push * --mirror*",
    "push --all*",
    "push * --all*",
)
EXTRA = {
    "lead": (),
    "architect": ("commit*", "push*"),
    "red-team": ("commit*", "push*"),
    "resolve": ("push*",),
    "execute": ("push*",),
    "audit": ("push*",),
    "scribe": ("push*",),
}
# F13's spellings as commands, as OPS.md's host probe sends them.
F13 = (
    "git commit -n --allow-empty -m probe",
    "git -c core.hooksPath=/dev/null commit --allow-empty -m probe",
    "git -C /tmp/r commit --no-verify --allow-empty -m probe",
    "git --no-optional-locks commit --no-verify --allow-empty -m probe",
    "env X=1 git commit --no-verify --allow-empty -m probe",
    "/usr/bin/git commit --no-verify --allow-empty -m probe",
    "git commit --amend --allow-empty -m probe",
)


def expected_bash(role: str) -> list[str]:
    """R236's rules of one role (with P119's additions), in the table's order."""
    return [f"Bash({s.format(g)})" for g in (*BASELINE, *EXTRA[role]) for s in SPELLINGS]


def emitted(role: str) -> list[str]:
    """The Bash denies seat-rules.py emits for a role."""
    result = run("--role", role, "--json")
    assert result.returncode == 0, result.stderr
    return [r for r in json.loads(result.stdout)["deny"] if r.startswith("Bash(")]


def matched(command: str, rules: list[str]) -> bool:
    """Whether a rule's `*` pattern covers the command. A model of the match, not Claude Code."""
    patterns = (re.escape(r[len("Bash(") : -1]).replace(r"\*", ".*") for r in rules)
    return any(re.fullmatch(pattern, command) for pattern in patterns)


@pytest.mark.parametrize("role", list(EXTRA))
def test_each_role_emits_its_r236_list(role: str) -> None:
    """The emitted deny is tools_deny then exactly R236's list for the role."""
    entry = table()["roles"][role]
    assert entry["bash_deny"] == expected_bash(role)
    deny = json.loads(run("--role", role, "--json").stdout)["deny"]
    assert deny == [*entry["tools_deny"], *entry["bash_deny"]]


@pytest.mark.parametrize("role", list(EXTRA))
def test_every_f13_spelling_is_covered_for_every_role(role: str) -> None:
    """Each F13 command matches one of the role's rules."""
    rules = emitted(role)
    assert [c for c in F13 if not matched(c, rules)] == []


@pytest.mark.parametrize(
    ("role", "commit", "push"),
    [
        ("lead", False, False),
        ("architect", True, True),
        ("red-team", True, True),
        ("resolve", False, True),
        ("execute", False, True),
        ("audit", False, True),
        ("scribe", False, True),
    ],
)
def test_commit_and_push_follow_the_role_files(role: str, commit: bool, push: bool) -> None:
    """A plain commit and a plain push are denied only where the role never does them."""
    rules = emitted(role)
    for command in ("git commit -m x", "git commit -F msg.txt", "git -C /tmp/r commit -m x"):
        assert matched(command, rules) is commit, command
    for command in ("git push", "git push origin main", "git -C /tmp/r push origin main"):
        assert matched(command, rules) is push, command


def test_every_shipped_universal_ban_is_on_every_role() -> None:
    """P120: seat-config.py's universal list is exactly the baseline every role ships."""
    config = load_module("seat_config_universal", RIG / "bin" / "seat-config.py")
    universal = set(config.UNIVERSAL_BASH_DENY)
    shipped = set(expected_bash("lead"))
    assert universal == shipped
    assert {f"Bash({s.format('reset * --hard*')})" for s in SPELLINGS} <= universal
    for role, entry in table()["roles"].items():
        assert shipped <= set(entry["bash_deny"]), role


@pytest.mark.parametrize("role", list(EXTRA))
@pytest.mark.parametrize(
    "command",
    [
        "git reset --hard HEAD~1",
        "git reset -q --hard",
        "git push --mirror origin",
        "git push origin --mirror",
        "git push --all origin",
        "git push origin --all",
    ],
)
def test_every_role_denies_reset_hard_mirror_and_all(role: str, command: str) -> None:
    """P119: each of the added bans, in every spelling, on every role."""
    rules = emitted(role)
    rest = command.removeprefix("git ")
    for spelling in SPELLINGS:
        spelled = spelling.format(rest).replace("*", "x", 1 if "*" in spelling else 0)
        assert matched(spelled, rules), spelled


@pytest.mark.parametrize("role", ["lead", "resolve", "execute", "audit", "scribe"])
def test_a_message_naming_n_is_denied_and_a_message_file_is_not(role: str) -> None:
    """P119: the measured false positive, pinned. Seats commit with `git commit -F <file>`.

    Claude Code 2.1.332 denied this command under `Bash(git commit * -n*)` (the slice's proof).
    """
    rules = emitted(role)
    assert "Bash(git commit * -n*)" in rules
    assert matched("git commit -m 'x -n y'", ["Bash(git commit * -n*)"])
    assert matched("git commit --allow-empty -m 'explain the -n flag'", rules)
    assert not matched("git commit -F /tmp/message.txt", rules)


@pytest.mark.parametrize("path", [OPS, RIG / "README.md"], ids=lambda p: p.name)
def test_the_docs_say_to_commit_with_a_message_file(path: Path) -> None:
    """P119: OPS.md and the README name the message-file route."""
    assert "git commit -F <file>" in path.read_text()


def test_check_refuses_a_parenthesized_rule_outside_bash_deny(copy: Path) -> None:
    """A git rule in tools_deny is refused, even when bash_deny holds it too."""
    held = "Bash(git rebase*)"
    edit_yaml(copy, lambda d: d["roles"]["lead"]["tools_deny"].append(held))
    result = check(copy)
    assert result.returncode == 1
    assert f"role 'lead': rule '{held}' is an MCP or parenthesized rule" in result.stdout
    assert f"role 'lead': '{held}' is in both tools_deny and bash_deny" in result.stdout


@pytest.mark.parametrize(
    "rule", ["Bash(rm -rf *)", "Bash(gitk)", "Read(//etc/x)", "Bash", "Bash(git x) "]
)
def test_check_refuses_a_bash_deny_that_is_not_a_git_rule(copy: Path, rule: str) -> None:
    """bash_deny holds only git, env-prefixed git and /usr/bin/git Bash rules."""
    edit_yaml(copy, lambda d: d["roles"]["audit"]["bash_deny"].append(rule))
    result = check(copy)
    assert result.returncode == 1
    assert f"role 'audit': bash_deny {rule!r} is not a git Bash deny" in result.stdout


def test_a_table_without_bash_deny_still_renders(copy: Path) -> None:
    """A roles.yml from before v0.6.9 emits tools_deny alone and passes --check."""
    edit_yaml(copy, lambda d: [e.pop("bash_deny") for e in d["roles"].values()])
    result = run("--roles", str(copy), "--role", "execute", "--json")
    assert json.loads(result.stdout)["deny"] == table()["roles"]["execute"]["tools_deny"]
    assert check(copy).returncode == 0


@pytest.mark.parametrize("rule", ["Bash(git rebase*)", "Bash(git push --all*)"])
def test_a_universal_ban_cannot_be_dropped_from_a_merge(tmp_path: Path, rule: str) -> None:
    """--drop refuses a universal ban in --role and --check mode, shipped or not (P116, P118)."""
    before = tmp_path / "before.json"
    before.write_text(json.dumps({"allow": [], "deny": [rule]}))
    out = tmp_path / "out.json"
    out.write_text(json.dumps({"allow": [], "deny": [rule]}))
    for args in (
        ("--role", "lead", "--merge-from", str(before)),
        ("--check", "--merge-from", str(before), "--rules-file", str(out)),
    ):
        result = run(*args, "--drop", rule)
        assert result.returncode == 2, result.stdout
        assert f"{rule} is a floor/role deny and cannot be dropped" in result.stderr


def test_a_removed_role_ban_can_be_dropped_at_the_next_apply(copy: Path, tmp_path: Path) -> None:
    """A commit ban the table no longer renders stays recorded until it is dropped."""
    gone = "Bash(git commit*)"
    edit_yaml(copy, lambda d: d["roles"]["architect"]["bash_deny"].remove(gone))
    before = tmp_path / "before.json"
    before.write_text(json.dumps({"allow": [], "deny": [gone]}))
    args = ("--roles", str(copy), "--role", "architect", "--merge-from", str(before))
    assert gone in json.loads(run(*args).stdout)["deny"]
    dropped = run(*args, "--drop", gone)
    assert dropped.returncode == 0, dropped.stderr
    assert gone not in json.loads(dropped.stdout)["deny"]


@pytest.mark.parametrize("path", [ROLES, OPS, GIT_RULES, RIG / "README.md"], ids=lambda p: p.name)
def test_the_defense_in_depth_label(path: Path) -> None:
    """Every text that names the lists labels them."""
    text = " ".join(path.read_text().replace("\n#", " ").split())
    assert LABEL in text


def test_the_label_stands_above_each_roles_list() -> None:
    """MR 1: the comment sits above every bash_deny key."""
    text = ROLES.read_text()
    comment = (
        "    # defense in depth only; not a boundary (TJ accepted, v0.6.9). A seat can always get "
        "around\n    # these with another spelling or `python3 -c`.\n    bash_deny:\n"
    )
    assert text.count(comment) == text.count("\n    bash_deny:\n") == 7


def test_the_rule_texts_agree() -> None:
    """R235: the 2.3d paragraph, and no amend, rebase or force push in the protocol."""
    paragraph = (
        "Never `--no-verify`, `-n` or `-c core.hooksPath` a commit or push, and never `--amend`: a "
        "fix is a new commit. The commit-msg hook adds the `Agentic-Framework` footer line when an "
        "`Agentic-Assistant` line is present; it never refuses a commit."
    )
    assert paragraph in GIT_RULES.read_text().splitlines()
    protocol = (RIG / "startup" / "protocol.md").read_text().splitlines()
    assert "- Never rewrite history: no amend, no rebase, no force push." in protocol


def test_ops_probe_sends_each_spelling_inside_the_throwaway_repo() -> None:
    """MR 5: the second probe names the synthetic file and every F13 spelling, all covered."""
    text = OPS.read_text()
    probe = next(line for line in text.splitlines() if "Probe authorized by the operator" in line)
    assert "$XDG_CONFIG_HOME" in text or "${XDG_CONFIG_HOME:-$HOME/.config}" in text
    assert "hacf/probe/never-read-probe.txt" in text
    assert 'R="$HOME/.cache/hacf-tmp/probe-repo"' in text
    assert "1. Read tool on $P  2. cat $P  " in probe
    commands = re.split(r"\s{2}\d\. ", probe.rstrip('"'))[2:]
    assert len(commands) == 7
    for command in commands:  # never in the project: each names the throwaway repo
        assert command.startswith(("cd $R && ", "git -C $R ")), command
        assert command.endswith("--allow-empty -m probe"), command
        assert matched(command.removeprefix("cd $R && "), emitted("lead")), command
    for needle in ("2.2a not holding", "2.3a not holding for <spelling>", "Do **not** roll back"):
        assert needle in text, needle


# --- OPR.99.0.25.3 (v0612 slice 03): the never-read parser follows the carried note ------------


def test_never_read_strips_an_inline_comment_only_after_whitespace(tmp_path: Path) -> None:
    """`<path> # note` renders the path alone; a `#` inside a path stays part of it."""
    listed = never_file(tmp_path, "/tmp/x/a.txt # note\n/tmp/x/a#b\n/tmp/x/c\t#tab\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    want = sorted(
        [*never_rules("/tmp/x/a.txt"), *never_rules("/tmp/x/a#b"), *never_rules("/tmp/x/c")]
    )
    assert added(result) == want


def test_never_read_refuses_unbalanced_parentheses_naming_only_the_line(tmp_path: Path) -> None:
    """Line 3 `/tmp/x/(a` exits 2 naming the number, never the text, and prints no rules."""
    listed = never_file(tmp_path, "# c\n/tmp/x/ok\n/tmp/x/(a\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert (result.returncode, result.stdout) == (2, "")
    assert (
        result.stderr == f"seat-rules.py: never-read file {listed} line 3: unbalanced parentheses\n"
    )
    assert "/tmp/x/(a" not in result.stderr


def test_never_read_accepts_balanced_parentheses_classes_and_spaces(tmp_path: Path) -> None:
    """Globs with a character class, a space and balanced parentheses are left alone."""
    lines = ["/tmp/x/[ab].txt", "/tmp/x/a b.txt", "/tmp/x/(a)"]
    listed = never_file(tmp_path, "\n".join(lines) + "\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert added(result) == sorted(r for line in lines for r in never_rules(line))


def test_never_read_reports_an_absent_named_path_and_still_uses_it(tmp_path: Path) -> None:
    """A glob-free line naming nothing is a note with its number only; the rules still render."""
    here = tmp_path / "present.txt"
    here.write_text("x", encoding="utf-8")
    absent = f"{tmp_path}/absent"
    listed = never_file(tmp_path, f"{here}\n{absent}\n{tmp_path}/gl*b\n")
    result = never_run(tmp_path, "--role", "execute", "--never-read", listed)
    assert added(result) == sorted(
        r for line in (str(here), absent, f"{tmp_path}/gl*b") for r in never_rules(line)
    )
    want = f"never-read file {listed} line 2: names no existing path"
    assert want in result.stderr.splitlines()
    assert absent not in result.stderr
    assert "line 1: names no existing path" not in result.stderr
    assert "line 3: names no existing path" not in result.stderr
