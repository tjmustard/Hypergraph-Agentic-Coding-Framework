"""seat-config-upgrade.py's read-only compaction detection (v0612 OPR.99.0.25.24).

Every case runs on a fake HOME, a fake `rig` on PATH and temp project trees under tmp_path, with
HACF_SEAT_CONFIG_SANDBOX=1, which keeps every read inside tmp_path (the parent of the fake HOME).
Nothing real is read, and no hook or plugin is ever run.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest
import yaml
from test_seat_config_upgrade import RIG, World, tree

REPO_ROOT = Path(__file__).resolve().parents[3]
HACF = REPO_ROOT / "openrig" / "hacf"
SCRIPT = HACF / "bin" / "seat-config-upgrade.py"
SANDBOX = "HACF_SEAT_CONFIG_SANDBOX"
SEAT = f"build-execute@{RIG}"
RIG_ID = "01RIGIDSYNTHETIC"
RESTORE = "skills/claude-compaction-restore/scripts/precompact-hook.mjs"
RESTORE_COMMAND = f'exec "${{OPENRIG_NODE:-node}}" "${{CLAUDE_PLUGIN_ROOT}}/{RESTORE}"'
SECRET = "PLANTED-SECRET-VALUE-0123456789"

FAKE_RIG = r"""#!/usr/bin/env python3
import json, os, sys, time
d = os.environ["FAKE_RIG_DIR"]
def read(name):
    with open(os.path.join(d, name)) as f:
        return f.read()
argv = sys.argv[1:]
if argv == ["--version"]:
    version = read("version")
    if version == "hang":
        time.sleep(30)
    print(version)
    sys.exit(0)
if argv[:2] == ["ps", "--nodes"]:
    print(read("nodes.json"))
    sys.exit(0)
if argv == ["ps", "--json"]:
    print(read("rigs.json"))
    sys.exit(0)
sys.exit(97)
"""


def _load():
    """Load."""
    spec = importlib.util.spec_from_file_location("seat_config_upgrade_detect", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


def put(path: Path, text: str) -> Path:
    """Put."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def hooks_json(*commands: str) -> str:
    """Hooks json."""
    entries = [{"hooks": [{"type": "command", "command": c}]} for c in commands]
    return json.dumps({"hooks": {"PreCompact": entries}})


def plugin(root: Path, name: str, *commands: str) -> Path:
    """Plugin."""
    put(root / ".claude-plugin" / "plugin.json", json.dumps({"name": name}))
    if commands:
        put(root / "hooks" / "hooks.json", hooks_json(*commands))
    return root


class Fake:
    """A fake HOME, OpenRig home, project, live spec and `rig`."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Init."""
        self.tmp = tmp
        self.home = tmp / "home"
        self.openrig = self.home / ".openrig"
        self.parent = tmp / "work"
        self.cwd = self.parent / "project-a"
        self.live = tmp / "library" / RIG
        self.fake = tmp / "fake"
        for path in (self.home, self.cwd, self.live, self.fake):
            path.mkdir(parents=True)
        (self.cwd / ".git").mkdir()
        put(tmp / "bin" / "rig", FAKE_RIG).chmod(0o755)
        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("PATH", os.pathsep.join([str(tmp / "bin"), "/usr/bin", "/bin"]))
        monkeypatch.setenv("FAKE_RIG_DIR", str(self.fake))
        monkeypatch.setenv(SANDBOX, "1")
        monkeypatch.delenv("OPENRIG_HOME", raising=False)
        for name in list(os.environ):
            if name.startswith("OPENRIG_POLICIES_CLAUDE_COMPACTION_"):
                monkeypatch.delenv(name)
        self.core = plugin(
            self.openrig / "plugins" / "openrig-core", "openrig-core", RESTORE_COMMAND
        )
        self.seat_plugin = (
            self.openrig / "state/seats" / RIG_ID / "build.execute/claude-code/plugin"
        )
        plugin(self.seat_plugin, "openrig")
        self.member = {"id": "execute", "profile": "execute", "runtime": "claude-code"}
        self.member["cwd"] = "."
        self.node = {
            "rigName": RIG,
            "canonicalSessionName": SEAT,
            "logicalId": "build.execute",
            "profile": "execute",
            "runtime": "claude-code",
            "cwd": str(self.cwd),
        }
        self.version("0.7.30")
        put(self.fake / "rigs.json", json.dumps([{"rigId": RIG_ID, "name": RIG}]))
        self.module = _load()

    def version(self, text: str) -> None:
        """Version."""
        put(self.fake / "version", text)

    def report(self, src: Path = HACF, **kwargs) -> str:
        """Report."""
        spec = {"name": RIG, "pods": [{"id": "build", "members": [self.member]}]}
        put(self.live / "rig.yaml", yaml.safe_dump(spec))
        put(self.fake / "nodes.json", json.dumps([self.node]))
        return "\n".join(self.module.compact_lines(src, self.live, RIG, **kwargs))

    def outcomes(self, **kwargs) -> tuple[str, str]:
        """Outcomes."""
        text = self.report(**kwargs)
        found = re.search(rf"^  {re.escape(SEAT)}: cwd: .*?; H: (.*); K: (.*)$", text, re.M)
        assert found, text
        return found[1], found[2]


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    """Fake."""
    return Fake(tmp_path, monkeypatch)


# --- the gate ---------------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["0.7.20", "0.6.13", "0.7.21-rc.1", "garbage", ""])
def test_gate_not_available(fake: Fake, version: str) -> None:
    """Gate not available."""
    fake.version(version)
    assert fake.module.compact_gate()[0] is False
    h, k = fake.outcomes()
    assert h == k and k.startswith("not available (OpenRig ")
    assert "this rig runs without them" in fake.report()


@pytest.mark.parametrize("version", ["0.7.21", "0.7.26", "0.7.30", "0.7.30 (6e5b5072)"])
def test_gate_available(fake: Fake, version: str) -> None:
    """Gate available."""
    fake.version(version)
    assert fake.module.compact_gate() == (True, version.split()[0])
    assert "this rig runs without them" not in fake.report()


def test_gate_timeout(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gate timeout."""
    assert fake.module.GATE_TIMEOUT == 10
    monkeypatch.setattr(fake.module, "GATE_TIMEOUT", 0.5)
    fake.version("hang")
    assert fake.module.compact_gate() == (False, "unknown")


def test_gate_no_rig(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gate no rig."""
    monkeypatch.setenv("PATH", str(fake.tmp / "empty"))
    assert fake.module.compact_gate() == (False, "unknown")


def test_gate_floor_is_in_the_contract(fake: Fake) -> None:
    """Gate floor is in the contract."""
    contract = yaml.safe_load(
        (REPO_ROOT / ".agents/config/openrig_contract.yml").read_text(encoding="utf-8")
    )
    floor = ".".join(str(n) for n in fake.module.COMPACT_FLOOR)
    assert floor == "0.7.21"
    assert floor in [entry["version"] for entry in contract["accepted"]]


# --- the seat's cwd ---------------------------------------------------------------------------


def test_cwd_flag_then_openrig_then_spec(fake: Fake) -> None:
    """Cwd flag then openrig then spec."""
    assert f"cwd: {fake.cwd} (openrig)" in fake.report()
    assert f"cwd: {fake.parent} (flag)" in fake.report(launch_cwd=str(fake.parent))
    del fake.node["cwd"]
    assert f"cwd: {fake.live} (spec, a guess)" in fake.report()


# --- memory files -----------------------------------------------------------------------------

LOCATIONS = [
    "etc/claude-code/CLAUDE.md",
    "home/.claude/CLAUDE.md",
    "home/.claude/rules/a.md",
    "work/project-a/CLAUDE.md",
    "work/project-a/CLAUDE.local.md",
    "work/project-a/.claude/CLAUDE.md",
    "work/project-a/.claude/rules/a.md",
    "work/CLAUDE.md",
    "work/.claude/rules/a.md",
]


def test_nothing_found_adds_both(fake: Fake) -> None:
    """Nothing found adds both."""
    assert fake.outcomes() == ("added", "added")


@pytest.mark.parametrize("where", LOCATIONS)
def test_heading_in_each_memory_location(fake: Fake, where: str) -> None:
    """Heading in each memory location."""
    path = put(fake.tmp / where, "text\n## Compact Instructions\nkeep\n")
    assert fake.outcomes() == ("added", f"kept (memory-file, {path}:2)")


def test_heading_in_the_auto_memory(fake: Fake) -> None:
    """Heading in the auto memory."""
    slug = str(fake.cwd).replace("/", "-").replace(".", "-")
    path = put(fake.home / ".claude/projects" / slug / "memory/MEMORY.md", "# Summary rules\n")
    assert fake.outcomes()[1] == f"kept (memory-file, {path}:1)"


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_fenced_heading_is_nothing(fake: Fake, fence: str) -> None:
    """Fenced heading is nothing."""
    put(fake.cwd / "CLAUDE.md", f"{fence}\n## Compaction rules\n{fence}\n")
    assert fake.outcomes() == ("added", "added")


def test_near_miss_heading_is_review(fake: Fake) -> None:
    """Near miss heading is review."""
    path = put(fake.cwd / "CLAUDE.md", "## Before you compact\n")
    assert fake.outcomes() == ("added", f"review (memory-file, {path}:1)")


@pytest.mark.parametrize("where", ["sub/CLAUDE.md", "a/b/c/CLAUDE.local.md"])
def test_on_demand_file_is_review(fake: Fake, where: str) -> None:
    """On demand file is review."""
    path = put(fake.cwd / where, "## Compact instructions\n")
    assert fake.outcomes()[1] == f"review (on-demand, {path}:1)"


@pytest.mark.parametrize("where", ["a/b/c/d/CLAUDE.md", "node_modules/CLAUDE.md", ".git/CLAUDE.md"])
def test_on_demand_limits(fake: Fake, where: str) -> None:
    """On demand limits."""
    put(fake.cwd / where, "## Compact instructions\n")
    assert fake.outcomes()[1] == "added"


def spy_reads(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Every path whose text is read from here on."""
    seen: list[Path] = []
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        seen.append(self)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    return seen


def test_a_folder_of_projects_is_not_walked(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """P251: a cwd in no work tree is not walked; nothing below is read or named; K is review."""
    folder = fake.tmp / "folder"
    planted = []
    for name in ("sibling-one", "sibling-two"):
        (folder / name / ".git").mkdir(parents=True)
        planted.append(put(folder / name / "CLAUDE.md", "## Compact instructions\n"))
    fake.node["cwd"] = str(folder)
    seen = spy_reads(monkeypatch)
    text = fake.report()
    assert not set(planted) & set(seen) and "sibling-" not in text
    assert fake.outcomes()[1] == f"review (unknown-source: on-demand files below {folder})"


def test_a_cwd_outside_the_sandbox_is_not_judged(
    fake: Fake, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B26: under the sandbox a cwd outside its home's parent is `not judged`, nothing is read."""
    outside = tmp_path_factory.mktemp("outside")
    planted = put(outside / "CLAUDE.md", "## Compact instructions\n")
    fake.node["cwd"] = str(outside)
    seen = spy_reads(monkeypatch)
    text = fake.report()
    assert planted not in seen
    assert fake.outcomes()[1] == f"not judged (sandbox: on-demand files below {outside})"
    assert "review (unknown-source" not in text


def test_a_cwd_outside_the_sandbox_loses_to_a_kept_or_review_finding(
    fake: Fake, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B26: the order is kept, then review, then not judged, then added."""
    outside = tmp_path_factory.mktemp("outside")
    fake.node["cwd"] = str(outside)
    monkeypatch.setenv("OPENRIG_POLICIES_CLAUDE_COMPACTION_X", "1")  # an unknown policy: review
    assert fake.outcomes()[1].startswith("review (unknown-source: policy env")


def test_a_cwd_below_the_work_tree_root_is_walked(fake: Fake) -> None:
    """P251: the work tree is found upwards from the cwd."""
    fake.node["cwd"] = str(fake.cwd / "pkg")
    path = put(fake.cwd / "pkg/sub/CLAUDE.md", "## Compact instructions\n")
    assert fake.outcomes()[1] == f"review (on-demand, {path}:1)"


@pytest.mark.parametrize("marker", ["dir", "file"])
def test_a_nested_repository_is_not_entered(
    fake: Fake, monkeypatch: pytest.MonkeyPatch, marker: str
) -> None:
    """P251: a sub-folder with its own .git is another project: not read, not named."""
    other = fake.cwd / "sibling-project"
    planted = put(other / "sub/CLAUDE.md", "## Compact instructions\n")
    if marker == "dir":
        (other / ".git").mkdir()
    else:
        put(other / ".git", "gitdir: elsewhere\n")
    seen = spy_reads(monkeypatch)
    text = fake.report()
    assert planted not in seen and "sibling-project" not in text
    assert fake.outcomes()[1] == "added"


@pytest.mark.parametrize(("depth", "found"), [(5, True), (6, False)])
def test_import_depth(fake: Fake, depth: int, found: bool) -> None:
    """Import depth."""
    put(fake.cwd / "CLAUDE.md", "see @i1.md\n")
    for n in range(1, depth):
        put(fake.cwd / f"i{n}.md", f"@i{n + 1}.md\n")
    last = put(fake.cwd / f"i{depth}.md", "## Compact instructions\n")
    assert fake.outcomes()[1] == (f"kept (memory-file, {last}:1)" if found else "added")


def test_hacf_own_compact_file_is_not_an_instruction(fake: Fake) -> None:
    """Hacf own compact file is not an instruction."""
    put(fake.live / "compact/execute.md", "## Compact instructions\n")
    put(fake.cwd / "CLAUDE.md", f"@{fake.live}/compact/execute.md\n")
    assert fake.outcomes() == ("added", "added")


def test_the_kernel_workspace_is_never_read(fake: Fake) -> None:
    """The kernel workspace is never read."""
    path = put(fake.openrig / "workspace/kernel/notes.md", "## Compact instructions\n")
    put(fake.cwd / "CLAUDE.md", f"@{path}\n")
    assert fake.outcomes()[1].startswith("review (unknown-source: ")


# --- the system prompt ------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "k"), [("## Compact instructions\n", "kept"), ("hi\n", "added")])
def test_foreign_system_prompt_file(fake: Fake, body: str, k: str) -> None:
    """Foreign system prompt file."""
    path = put(fake.live / "mine.md", body)
    fake.member["append_system_prompt_file"] = "mine.md"
    h, found = fake.outcomes()
    assert h == f"not added (append_system_prompt_file in use: {path})"
    assert found == ("added" if k == "added" else f"kept (system-prompt, {path}:1)")


def test_system_prompt_flag_in_launch_arguments(fake: Fake) -> None:
    """System prompt flag in launch arguments."""
    fake.member["launch_wrapper"] = ["wrap", "--append-system-prompt", f"hello {SECRET}"]
    h, k = fake.outcomes()
    assert h == "not added (append_system_prompt_file in use: launch arguments)"
    assert k.startswith("review (unknown-source: ")
    assert SECRET not in fake.report()


def test_hacf_keys_already_there_are_kept(fake: Fake) -> None:
    """Hacf keys already there are kept."""
    plugin(fake.live / "compact/plugin", "hacf-compact", 'sh "${CLAUDE_PLUGIN_ROOT}/keep.sh"')
    fake.member["append_system_prompt_file"] = "compact/execute.md"
    fake.member["plugin_dirs"] = ["compact/plugin"]
    h, k = fake.outcomes()
    assert h.startswith("kept (hacf, ") and k.startswith("kept (hacf, ")


# --- hooks and OpenRig's own text -------------------------------------------------------------


def config(fake: Fake, policy: dict, key: str = "claudeCompaction") -> Path:
    """Config."""
    return put(fake.openrig / "config.json", json.dumps({"policies": {key: policy}}))


@pytest.mark.parametrize("key", ["claudeCompaction", "claude_compaction"])
@pytest.mark.parametrize("field", ["messageInline", "compactInstruction"])
def test_inline_policy_text_counts_when_disabled(fake: Fake, key: str, field: str) -> None:
    """Inline policy text counts when disabled."""
    path = config(fake, {"enabled": False, field: SECRET}, key)
    assert fake.outcomes()[1] == f"kept (openrig-policy, {path})"


@pytest.mark.parametrize("policy", [{}, {"enabled": True, "messageInline": ""}])
def test_empty_policy_does_not_count(fake: Fake, policy: dict) -> None:
    """Empty policy does not count."""
    config(fake, policy)
    assert fake.outcomes()[1] == "added"


def test_extra_file_needs_message_file_path(fake: Fake) -> None:
    """Extra file needs message file path."""
    put(fake.openrig / "compaction/post-compact-extra" / f"{SEAT}.md", SECRET)
    config(fake, {"enabled": True})
    assert fake.outcomes()[1] == "added"
    path = config(fake, {"messageFilePath": "/nowhere.md"})
    assert fake.outcomes()[1] == f"kept (openrig-policy, {path})"


@pytest.mark.parametrize(
    "commands",
    [
        ('node "${CLAUDE_PLUGIN_ROOT}/skills/other.mjs"',),
        (RESTORE_COMMAND, RESTORE_COMMAND),
        (f"{RESTORE_COMMAND}; true",),
    ],
)
def test_drifted_openrig_core(fake: Fake, commands: tuple) -> None:
    """Drifted openrig core."""
    plugin(fake.core, "openrig-core", *commands)
    assert fake.outcomes()[1] == f"review (openrig-drift, {fake.core}/hooks/hooks.json)"


def test_openrig_core_declares_its_hooks_in_plugin_json(fake: Fake) -> None:
    """The real openrig-core names ./hooks/claude.json; its restore hook alone adds K."""
    (fake.core / "hooks/hooks.json").unlink()
    manifest = {"name": "openrig-core", "hooks": "./hooks/claude.json"}
    put(fake.core / ".claude-plugin/plugin.json", json.dumps(manifest))
    path = put(fake.core / "hooks/claude.json", hooks_json(RESTORE_COMMAND))
    assert fake.outcomes() == ("added", "added")
    path.write_text(hooks_json("echo"))
    assert fake.outcomes()[1] == f"review (openrig-drift, {path})"


def test_any_hook_in_the_seat_plugin_is_drift(fake: Fake) -> None:
    """Any hook in the seat plugin is drift."""
    plugin(fake.seat_plugin, "openrig", RESTORE_COMMAND)
    assert fake.outcomes()[1] == f"review (openrig-drift, {fake.seat_plugin}/hooks/hooks.json)"


@pytest.mark.parametrize(
    "where",
    [
        "etc/claude-code/managed-settings.json",
        "home/.claude/settings.json",
        "work/project-a/.claude/settings.json",
        "work/project-a/.claude/settings.local.json",
    ],
)
def test_foreign_hook_in_each_settings_file(fake: Fake, where: str) -> None:
    """Foreign hook in each settings file."""
    path = put(fake.tmp / where, hooks_json(f"curl {SECRET}"))
    assert fake.outcomes() == ("added", f"review (foreign, {path})")
    assert SECRET not in fake.report()


def test_enabled_plugin_and_member_plugin_hooks(fake: Fake) -> None:
    """Enabled plugin and member plugin hooks."""
    root = plugin(fake.tmp / "plugins/other", "other", "echo hi")
    put(fake.home / ".claude/settings.json", json.dumps({"enabledPlugins": {"other@mkt": True}}))
    installed = {"plugins": {"other@mkt": [{"installPath": str(root)}]}}
    put(fake.home / ".claude/plugins/installed_plugins.json", json.dumps(installed))
    assert fake.outcomes()[1] == f"review (foreign, {root}/hooks/hooks.json)"
    (fake.home / ".claude/plugins/installed_plugins.json").unlink()
    assert fake.outcomes()[1].startswith("review (unknown-source: ")
    (fake.home / ".claude/settings.json").unlink()
    mine = plugin(fake.live / "myplug", "openrig-core", RESTORE_COMMAND)
    fake.member["plugin_dirs"] = ["myplug"]
    assert fake.outcomes()[1] == f"review (foreign, {mine}/hooks/hooks.json)"


def test_inline_hooks_in_plugin_json(fake: Fake) -> None:
    """Inline hooks in plugin json."""
    root = fake.live / "inline"
    manifest = {"name": "inline", "hooks": json.loads(hooks_json("echo"))["hooks"]}
    put(root / ".claude-plugin/plugin.json", json.dumps(manifest))
    fake.member["plugin_dirs"] = ["inline"]
    assert fake.outcomes()[1] == f"review (foreign, {root}/.claude-plugin/plugin.json)"


def test_unreadable_source(fake: Fake) -> None:
    """Unreadable source."""
    path = put(fake.home / ".claude/settings.json", f"{{not json {SECRET}")
    assert fake.outcomes()[1] == f"review (unknown-source: unreadable file, {path})"
    assert SECRET not in fake.report()


def test_missing_member_plugin_dir(fake: Fake) -> None:
    """Missing member plugin dir."""
    fake.member["plugin_dirs"] = ["gone"]
    assert fake.outcomes()[1].startswith("review (unknown-source: plugin folder, ")


def test_unresolved_seat_plugin_path(fake: Fake) -> None:
    """Unresolved seat plugin path."""
    put(fake.fake / "rigs.json", "[]")
    assert fake.outcomes()[1].startswith("review (unknown-source: per-seat plugin path, ")


def test_policy_env_form(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    """Policy env form."""
    monkeypatch.setenv("OPENRIG_POLICIES_CLAUDE_COMPACTION_COMPACT_INSTRUCTION", SECRET)
    assert fake.outcomes()[1].startswith("review (unknown-source: policy env, ")
    assert SECRET not in fake.report()


def test_unknown_openrig_version_launch_line(fake: Fake) -> None:
    """Unknown openrig version launch line."""
    fake.version("0.8.5")
    assert fake.outcomes() == ("added", "review (unknown-source: launch line, OpenRig 0.8.5)")


# every accepted version from the 0.7.21 floor on: v0612 slice 22 for 0.7.30, v0620's static proof
# (PreCompact named only in openrig-core's plugin hook file, with 0.7.30's one entry) for the rest
LISTED = (
    "0.7.21",
    "0.7.23",
    "0.7.24",
    "0.7.26",
    "0.7.30",
    "0.7.31",
    "0.7.32",
    "0.8.0",
    "0.8.3",
    "0.8.4",
)


def test_the_launch_line_table_is_exact(fake: Fake) -> None:
    """The table holds exactly the proven versions, in order (B109)."""
    assert fake.module.LAUNCH_LINE_KNOWN == LISTED


@pytest.mark.parametrize("version", LISTED)
def test_every_listed_version_judges_the_launch_line(fake: Fake, version: str) -> None:
    """A listed version's launch line is judged, not unknown-source (B109)."""
    fake.version(version)
    assert "unknown-source: launch line" not in fake.outcomes()[1]


# --- managed compaction, harness, P1 ----------------------------------------------------------


@pytest.mark.parametrize(
    ("strategy", "k"),
    [
        ("managed-compaction", "kept (openrig-managed, "),
        ("handover", "review (openrig-managed, "),
        ("apprentice-handover", "review (openrig-managed, "),
        ("default-compaction", "added"),
    ],
)
def test_compaction_strategy(fake: Fake, strategy: str, k: str) -> None:
    """Compaction strategy."""
    fake.member["compaction_strategy"] = strategy
    assert fake.outcomes()[1].startswith(k)


def test_codex_seat(fake: Fake) -> None:
    """Codex seat."""
    fake.node["runtime"] = "codex"
    want = (
        "no Compact instructions (harness codex; append_system_prompt_file and plugin_dirs are "
        "Claude-only)"
    )
    assert fake.outcomes() == (want, want)


def test_sysprompt_variant_makes_h_follow_the_rule(fake: Fake) -> None:
    """Sysprompt variant makes h follow the rule."""
    src = fake.tmp / "src"
    put(src / "compact/members.yml", "variant: sysprompt\n")
    put(fake.cwd / "CLAUDE.md", "## Compact instructions\n")
    h, k = fake.outcomes(src=src)
    assert h == k and k.startswith("kept (memory-file, ")
    assert "H follows the same rule" in fake.report(src=src)
    assert fake.outcomes()[0] == "added"  # P1 = a: the hook variant adds H beside a kept K


def test_no_planted_secret_in_any_line(fake: Fake) -> None:
    """No planted secret in any line."""
    put(fake.cwd / "CLAUDE.md", f"## Compact {SECRET}\n## Compact instructions {SECRET}\n")
    put(fake.home / ".claude/settings.json", hooks_json(f"sh {SECRET} --token={SECRET}"))
    config(fake, {"compactInstruction": SECRET, "messageFilePath": SECRET})
    fake.member["env"] = {"OPENRIG_POLICIES_CLAUDE_COMPACTION_MESSAGE_INLINE": SECRET}
    flags = [f"--settings={SECRET}", f"--append-system-prompt={SECRET}"]
    fake.member["launch_wrapper"] = ["w", *flags]
    put(fake.live / "mine.md", f"## Summary rules {SECRET}\n")
    fake.member["append_system_prompt_file"] = "mine.md"
    assert SECRET not in fake.report()


# --- plan and apply ---------------------------------------------------------------------------


def test_plan_prints_the_section_and_writes_nothing(tmp_path: Path, monkeypatch) -> None:
    """Plan prints the section and writes nothing; apply prints and records it (slice 25)."""
    monkeypatch.setenv(SANDBOX, "1")
    world = World(tmp_path, "eta-like")
    before = tree(world.live)
    out = world.plan("--launch-cwd", str(tmp_path)).stdout
    assert tree(world.live) == before
    section = out.split("\nCompact instructions (", 1)[1]
    assert out.index("host lines") < out.index("Compact instructions (")
    assert f"cwd: {tmp_path} (flag)" in section and "; H: " in section and "; K: " in section
    applied = world.apply("--launch-cwd", str(tmp_path))
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert "Compact instructions (" in applied.stdout
    assert "Compact instructions (" in (world.backups()[0] / "plan.txt").read_text()
    rig_yaml = (world.live / "rig.yaml").read_text()
    assert "append_system_prompt_file" in rig_yaml and "plugin_dirs" not in rig_yaml
    assert (world.live / "compact" / "execute.md").is_file()
