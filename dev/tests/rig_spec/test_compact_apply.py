"""seat-config-upgrade.py apply attaching Compact instructions (v0612 OPR.99.0.25.25).

Scratch live specs, a fake HOME and a fake `rig` that reports a version, all under tmp_path with
HACF_SEAT_CONFIG_SANDBOX=1. Nothing real is read, and no hook or plugin is run.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from test_compact_detect import SEAT, Fake, config, put
from test_seat_config_upgrade import EXEC, FAKE_RIG, LEAD, RIG, World, _git, tree
from test_startup_rules import REQUIRED

SANDBOX = "HACF_SEAT_CONFIG_SANDBOX"
SECRET = "PLANTED-SECRET-VALUE-0123456789"
RIG_ID = "01RIGIDSYNTHETIC"
H_LINE = "        append_system_prompt_file: compact/execute.md\n"
K_LINES = "        plugin_dirs:\n          - compact/plugin\n"

VERSIONED = FAKE_RIG.replace(
    'if argv[:1] == ["ps"]:',
    'if argv == ["ps", "--json"]:\n'
    '    print(json.dumps([{"rigId": "' + RIG_ID + '", "name": "' + RIG + '"}]))\n'
    "    sys.exit(0)\n"
    'if argv[:1] == ["ps"]:',
).replace('print("0.7.21 (fake)")', 'print(open(os.path.join(d, "version")).read())')


@pytest.fixture(autouse=True)
def _sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every run refuses paths under the real OpenRig home."""
    monkeypatch.setenv(SANDBOX, "1")
    for name in list(os.environ):
        if name.startswith("OPENRIG_POLICIES_CLAUDE_COMPACTION_"):
            monkeypatch.delenv(name)


class Compact(World):
    """The eta-like world on OpenRig 0.7.30, each seat in its own git project."""

    def __init__(self, tmp: Path, version: str = "0.7.30") -> None:
        """Init."""
        super().__init__(tmp, "eta-like")
        (tmp / "bin" / "rig").write_text(VERSIONED)
        self.version(version)
        self.project = tmp / "work" / "project-a"
        (self.project / ".git").mkdir(parents=True)
        nodes = json.loads((self.fake / "ps.json").read_text())
        for node in nodes:
            node["cwd"] = str(self.project)
        (self.fake / "ps.json").write_text(json.dumps(nodes))
        self.record = self.home / ".hacf" / RIG / "compact" / "applied.yml"

    def version(self, text: str) -> None:
        """Version."""
        (self.fake / "version").write_text(text)

    def ok(self, *extra: str) -> str:
        """Apply, which must succeed."""
        r = self.apply(*extra)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    def rig_text(self) -> str:
        """Rig text."""
        return (self.live / "rig.yaml").read_text()

    def edit_rig(self, old: str, new: str, count: int = -1) -> None:
        """Edit rig."""
        text = self.rig_text()
        assert old in text
        (self.live / "rig.yaml").write_text(text.replace(old, new, count))

    def append(self, lines: str) -> None:
        """Add lines to the execute member, the file's last."""
        (self.live / "rig.yaml").write_text(self.rig_text() + lines)

    def member(self, pod: str = "build") -> dict:
        """Member."""
        data = yaml.safe_load(self.rig_text())
        return next(p for p in data["pods"] if p["id"] == pod)["members"][0]

    def seats(self) -> dict:
        """The record's seats."""
        data = yaml.safe_load(self.record.read_text())
        assert data["schema"] == "hacf.compact-applied/v1"
        return data["seats"]


@pytest.fixture
def world(tmp_path: Path) -> Compact:
    """World."""
    return Compact(tmp_path)


def line(out: str, carrier: str, seat: str = EXEC) -> str:
    """The one action line of a seat's carrier."""
    found = [x for x in out.splitlines() if x.startswith(f"    {seat} {carrier}: ")]
    assert len(found) == 1, out
    return found[0].split(f"{carrier}: ", 1)[1]


def test_apply_adds_both_carriers_and_records_them(world: Compact) -> None:
    """Apply adds both carriers, records them, and writes the files with the source's modes."""
    plan = world.plan()
    assert plan.returncode == 1 and line(plan.stdout, "H") == "added"
    assert not world.record.exists()
    out = world.ok()
    assert (line(out, "H"), line(out, "K")) == ("added", "added")
    assert world.member()["append_system_prompt_file"] == "compact/execute.md"
    assert world.member()["plugin_dirs"] == ["compact/plugin"]
    assert world.member("orch")["append_system_prompt_file"] == "compact/lead.md"
    seat = world.seats()[EXEC]
    assert seat["H"]["value"] == "compact/execute.md" and seat["K"]["value"] == "compact/plugin"
    assert seat["H"]["live_spec"] == str(world.live) and seat["H"]["at"] and seat["H"]["version"]
    for path in (world.src / "compact").rglob("*"):
        if path.is_file():
            there = world.live / "compact" / path.relative_to(world.src / "compact")
            assert there.read_bytes() == path.read_bytes()
            assert stat.S_IMODE(there.stat().st_mode) == stat.S_IMODE(path.stat().st_mode)
    assert os.access(world.live / "compact/plugin/keep.sh", os.X_OK)


def test_a_wrong_live_mode_under_the_plugin_takes_the_sources(world: Compact) -> None:
    """A replaced plugin script gets the source's mode, not the live file's."""
    world.ok()
    script = world.live / "compact/plugin/keep.sh"
    script.write_text("old\n")
    script.chmod(0o600)
    again(world, "--take-hacf", "compact/plugin/keep.sh")
    assert os.access(script, os.X_OK)


def test_every_byte_outside_the_inserted_lines_is_unchanged(world: Compact) -> None:
    """Byte preservation: removing exactly the inserted lines gives the old text back."""
    world.edit_rig("name: demo-hacf\n", "name: demo-hacf   # keep me\n")
    before = world.rig_text()
    world.ok()
    after = world.rig_text()
    env = 'env:\n  ENABLE_CLAUDEAI_MCP_SERVERS: "false"\n'
    lead = H_LINE.replace("execute", "lead")
    for inserted in (env, lead, H_LINE, K_LINES, K_LINES):
        assert inserted in after
        after = after.replace(inserted, "", 1)
    assert after == before


def test_second_apply_is_a_no_op(world: Compact) -> None:
    """Spec and record are byte-identical after a second apply, and plan exits 0."""
    world.ok()
    spec, record = tree(world.live), world.record.read_bytes()
    plan = world.plan()
    assert plan.returncode == 0, plan.stdout
    assert line(plan.stdout, "H") == "unchanged"
    # a backup name has one-second resolution
    backup = world.backups()[0]
    backup.rename(backup.parent / "seat-config-first")
    world.ok()
    assert tree(world.live) == spec and world.record.read_bytes() == record


def test_a_block_list_gets_one_appended_line(world: Compact) -> None:
    """A block list of plain scalars gets one line; a listed entry is left alone."""
    own = "        plugin_dirs:\n          - my-plugin\n"
    (world.live / "my-plugin").mkdir()
    world.append(own)
    world.ok()
    assert world.member()["plugin_dirs"] == ["my-plugin", "compact/plugin"]
    assert own + "          - compact/plugin\n" in world.rig_text()


@pytest.mark.parametrize(
    ("shape", "reason"),
    [
        ("        plugin_dirs: [my-plugin]\n", "flow list"),
        ("        plugin_dirs:\n          # mine\n          - my-plugin\n", "comment"),
        ("        plugin_dirs:\n          - &p my-plugin\n", "anchor or alias"),
        ('        plugin_dirs:\n          - "my-plugin"\n', "not a plain scalar"),
    ],
)
def test_other_shapes_are_manual_and_the_rest_applies(
    world: Compact, shape: str, reason: str
) -> None:
    """An unrecognised shape prints the lines to add and touches nothing of it."""
    (world.live / "my-plugin").mkdir()
    world.append(shape)
    plan = world.plan()
    assert f"rig.yaml: manual ({EXEC}: plugin_dirs shape " in plan.stdout, plan.stdout
    assert reason in plan.stdout and "- compact/plugin" in plan.stdout
    out = world.ok()
    # an anchor or alias anywhere in a member leaves both of its keys to the person
    assert line(out, "H").startswith("manual" if "anchor" in reason else "added")
    assert line(out, "K").startswith("manual")
    assert shape in world.rig_text()
    assert world.member()["plugin_dirs"] == ["my-plugin"]
    assert "K" not in world.seats().get(EXEC, {})


def test_a_flow_mapping_member_is_manual(world: Compact) -> None:
    """A member written as a flow mapping is left alone."""
    text = world.rig_text()
    start = text.index("      - id: execute")
    flow = (
        '      - {id: execute, agent_ref: "local:agents/hacf", profile: execute, '
        "runtime: claude-code, cwd: /abs/stand-in/path}\n"
    )
    (world.live / "rig.yaml").write_text(text[:start] + flow)
    out = world.ok()
    assert f"rig.yaml: manual ({EXEC}: " in out and "flow mapping" in out
    assert flow in world.rig_text()


def test_a_foreign_system_prompt_is_never_touched(world: Compact) -> None:
    """Another append_system_prompt_file stays; K follows its own detection."""
    (world.live / "mine.md").write_text("no heading\n")
    world.append("        append_system_prompt_file: mine.md\n")
    out = world.ok()
    assert line(out, "H").startswith("not added (append_system_prompt_file in use: ")
    assert line(out, "K") == "added"
    assert world.member()["append_system_prompt_file"] == "mine.md"


@pytest.mark.parametrize(
    "where",
    ["CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md", ".claude/rules/a.md"],
)
def test_existing_instructions_keep_k_off(world: Compact, where: str) -> None:
    """A section in a memory file: K kept and nothing added for it; H per P1."""
    path = world.project / where
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"## Compact Instructions\n{SECRET}\n")
    out = world.ok()
    assert line(out, "K").startswith("kept (memory-file, ") and line(out, "H") == "added"
    assert "plugin_dirs" not in world.member()


def test_managed_compaction_and_policy_keep_k_off(world: Compact) -> None:
    """An operator's compaction policy or managed compaction: nothing added for K."""
    (world.home / ".openrig").mkdir()
    (world.home / ".openrig" / "config.json").write_text(
        json.dumps({"policies": {"claudeCompaction": {"messageInline": SECRET}}})
    )
    out = world.ok()
    assert line(out, "K").startswith("kept (openrig-policy, ")
    assert "plugin_dirs" not in world.member()


def test_a_review_seat_changes_nothing_until_add(world: Compact) -> None:
    """A near-miss heading: review, nothing for K; --add records the person's decision."""
    near = world.project / "CLAUDE.md"
    near.write_text(f"## Before you compact {SECRET}\n")
    out = world.ok()
    assert line(out, "K").startswith("review (memory-file, ")
    assert "plugin_dirs" not in world.member()
    plan = world.plan("--add", EXEC)
    assert line(plan.stdout, "K") == "added" and "plugin_dirs" not in world.member()
    world.backups()[0].rename(world.backups()[0].parent / "seat-config-first")
    out = world.ok("--add", EXEC)
    assert world.member()["plugin_dirs"] == ["compact/plugin"]
    assert world.seats()[EXEC]["K"]["added_by_person"]["where"] == [f"memory-file, {near}:1"]
    assert "plugin_dirs" not in world.member("orch")


def test_a_not_judged_seat_never_gets_a_key(
    world: Compact, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """B26: a cwd outside the sandbox is `not judged`; neither apply nor --add adds a key."""
    outside = tmp_path_factory.mktemp("outside")
    nodes = json.loads((world.fake / "ps.json").read_text())
    for node in nodes:
        node["cwd"] = str(outside)
    (world.fake / "ps.json").write_text(json.dumps(nodes))
    before = world.rig_text()
    for extra in ((), ("--add", EXEC)):
        out = world.ok(*extra)
        said = line(out, "K")
        assert said.startswith("not judged (sandbox: on-demand files below "), said
        assert said.endswith("; unchanged"), said
        assert "plugin_dirs" not in world.member()
        world.backups()[0].rename(world.backups()[0].parent / f"seat-config-run{len(extra)}")
    assert world.member()["append_system_prompt_file"] == "compact/execute.md"
    assert before != world.rig_text()  # H is still added; only K is withheld


def test_add_naming_no_seat_is_a_usage_error(world: Compact) -> None:
    """--add of an unknown seat exits 2 and writes nothing."""
    before = tree(world.live)
    r = world.apply("--add", "nobody@demo-hacf")
    assert r.returncode == 2 and "--add" in r.stderr
    assert tree(world.live) == before


def again(world: Compact, *extra: str) -> str:
    """A further apply (backup names have one-second resolution)."""
    for number, backup in enumerate(world.backups()):
        if "earlier" not in backup.name:
            backup.rename(backup.parent / f"seat-config-earlier-{number}-{len(world.backups())}")
    return world.ok(*extra)


def test_a_hand_removal_is_a_tombstone_until_add(world: Compact) -> None:
    """Deleted by hand: tombstone, never re-added; --add re-adds and clears it."""
    world.ok()
    world.edit_rig(H_LINE, "")
    out = again(world)
    assert line(out, "H") == "removed by the person; not re-added"
    assert "removed_by_person" in world.seats()[EXEC]["H"]
    assert "value" not in world.seats()[EXEC]["H"]
    out = again(world)
    assert line(out, "H") == "removed by the person; not re-added"
    assert "append_system_prompt_file" not in world.member()
    out = again(world, "--add", EXEC)
    assert line(out, "H") == "added"
    assert world.member()["append_system_prompt_file"] == "compact/execute.md"
    assert "removed_by_person" not in world.seats()[EXEC]["H"]


def test_a_changed_entry_is_left_and_its_record_dropped(world: Compact) -> None:
    """The person's changed value stays; HACF stops tracking it."""
    world.ok()
    (world.live / "mine.md").write_text("x\n")
    world.edit_rig("compact/execute.md", "mine.md")
    out = again(world)
    assert line(out, "H").startswith("changed by the person; left as is")
    assert world.member()["append_system_prompt_file"] == "mine.md"
    assert "value" not in world.seats()[EXEC].get("H", {})


def test_a_seat_that_now_has_its_own_loses_hacfs_entry(world: Compact) -> None:
    """Re-detect: K removed (with its key line); H stays (P1)."""
    world.ok()
    path = world.project / "CLAUDE.md"
    path.write_text("## Compaction rules\n")
    plan = world.plan()
    assert plan.returncode == 1 and "removed HACF's" in line(plan.stdout, "K")
    out = again(world)
    assert line(out, "K") == f"kept (now has its own: memory-file, {path}:1); removed HACF's"
    assert "plugin_dirs" not in world.member() and "compact/plugin" not in world.rig_text()
    assert world.member()["append_system_prompt_file"] == "compact/execute.md"
    assert "value" not in world.seats()[EXEC]["K"]
    assert "removed_by_person" not in world.seats()[EXEC]["K"]


def test_a_recorded_seat_now_in_review_is_left(world: Compact) -> None:
    """Re-detect: review changes nothing."""
    world.ok()
    (world.project / "CLAUDE.md").write_text("## Before you compact\n")
    spec, record = world.rig_text(), world.record.read_bytes()
    out = again(world)
    assert line(out, "K").startswith("review (memory-file, ")
    assert world.rig_text() == spec and world.record.read_bytes() == record


def test_an_edited_role_file_is_kept_with_missing_phrases(world: Compact) -> None:
    """An edited compact/<role>.md survives, with its diff and a missing-phrase line each."""
    world.ok()
    target = world.live / "compact/execute.md"
    text = target.read_text().replace("Never use `AskUserQuestion`.", f"Mine {SECRET}.")
    target.write_text(text)
    plan = world.plan()
    assert "  keep (locally edited; --take-hacf compact/execute.md replaces it)" in plan.stdout
    assert "compact/execute.md: edited; missing REQUIRED phrase no-ask-user-question" in plan.stdout
    assert plan.stdout.count("missing REQUIRED phrase") == 1
    assert line(plan.stdout, "H") == "unchanged"
    again(world)
    assert target.read_text() == text


def test_the_scripts_phrase_list_is_the_tests(world: Compact) -> None:
    """The script's own copy of the phrases equals test_startup_rules.REQUIRED."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("scu_phrases", world.script)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    assert list(module.REQUIRED_PHRASES) == [(name, phrase) for name, phrase, _ in REQUIRED]


def test_members_yml_is_always_hacfs_and_planned_once(world: Compact) -> None:
    """compact/members.yml is in ALWAYS: replaced even when edited, and listed once."""
    world.ok()
    path = world.live / "compact/members.yml"
    path.write_text(path.read_text() + "# mine\n")
    plan = world.plan()
    assert [x for x in plan.stdout.splitlines() if x.endswith(": compact/members.yml")] == [
        "  replace: compact/members.yml"
    ]


def test_the_record_is_merged_backed_up_and_restored(world: Compact) -> None:
    """Unknown keys survive; restore puts the record back byte for byte, or removes it."""
    world.ok()
    first = world.backups()[0]
    data = yaml.safe_load(world.record.read_text())
    data["mine"] = {"kept": 1}
    data["seats"][EXEC]["note"] = "x"
    data["seats"]["gone@demo-hacf"] = {"H": {"value": "compact/x.md"}}
    world.record.write_text(yaml.safe_dump(data))
    world.edit_rig(H_LINE, "")
    before, spec = world.record.read_bytes(), tree(world.live)
    first.rename(first.parent / "seat-config-first")
    world.ok()
    after = yaml.safe_load(world.record.read_text())
    assert after["mine"] == {"kept": 1} and after["seats"][EXEC]["note"] == "x"
    assert after["seats"]["gone@demo-hacf"] == {"H": {"value": "compact/x.md"}}
    second = next(b for b in world.backups() if b.name != "seat-config-first")
    r = world.run("restore", str(second))
    assert r.returncode == 0, r.stdout + r.stderr
    assert world.record.read_bytes() == before and tree(world.live) == spec
    r = world.run("restore", str(first.parent / "seat-config-first"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert not world.record.exists() and not (world.live / "compact").exists()


def test_an_unreadable_record_writes_no_key(world: Compact) -> None:
    """A record that cannot be read could hide a tombstone: nothing is added or overwritten."""
    world.record.parent.mkdir(parents=True)
    world.record.write_text("[not, a, mapping]\n")
    out = world.ok()
    assert "record unreadable" in out
    assert "append_system_prompt_file" not in world.rig_text()
    assert world.record.read_text() == "[not, a, mapping]\n"


def test_no_key_is_written_before_its_file_exists(world: Compact) -> None:
    """A source without a role file: apply fails and restores; no key points at nothing."""
    (world.src / "compact" / "execute.md").unlink()
    _git(world.src.parents[1], "commit", "-qam", "lose a role file")
    before = tree(world.live)
    r = world.apply()
    assert r.returncode == 1 and "auto-restored" in r.stdout, r.stdout + r.stderr
    assert "compact/execute.md is missing" in r.stdout
    assert tree(world.live) == before and not world.record.exists()


def test_a_failed_validate_restores_the_record(world: Compact) -> None:
    """Validate fails: spec restored and no record left."""
    (world.fake / "validate.exit").write_text("1")
    before = tree(world.live)
    r = world.apply()
    assert r.returncode == 1 and "auto-restored" in r.stdout
    assert tree(world.live) == before and not world.record.exists()


@pytest.mark.parametrize("version", ["0.7.20", "0.7.21-rc.1", "garbage"])
def test_no_member_key_below_the_floor(tmp_path: Path, version: str) -> None:
    """No member key and no record below 0.7.21 or on an unknown version."""
    w = Compact(tmp_path, version)
    out = w.ok()
    assert line(out, "H").startswith("not available (OpenRig ")
    assert "append_system_prompt_file" not in w.rig_text() and "plugin_dirs" not in w.rig_text()
    assert not w.record.exists()


def test_at_the_floor_h_is_added_and_k_is_review(tmp_path: Path) -> None:
    """0.7.22's launch line is not proven: K stays review."""
    w = Compact(tmp_path, "0.7.22")
    out = w.ok()
    assert line(out, "H") == "added"
    assert line(out, "K").startswith("review (unknown-source: launch line, ")
    assert "plugin_dirs" not in w.rig_text()


def test_on_an_accepted_version_k_is_judged(tmp_path: Path) -> None:
    """0.8.4's launch line is proven (B109): K is not review for that reason."""
    w = Compact(tmp_path, "0.8.4")
    out = w.ok()
    assert line(out, "H") == "added"
    assert not line(out, "K").startswith("review (unknown-source: launch line")


def test_nothing_planted_is_printed_or_recorded(world: Compact) -> None:
    """No command line, env value or heading text reaches a report or the record."""
    claude = world.project / ".claude"
    claude.mkdir()
    (claude / "settings.json").write_text(
        json.dumps({"hooks": {"PreCompact": [{"hooks": [{"command": f"x {SECRET}"}]}]}})
    )
    (world.project / "CLAUDE.md").write_text(f"## Before you compact {SECRET}\n")
    world.append(f"        env: {{TOKEN: {SECRET}}}\n")
    printed = world.plan("--add", LEAD).stdout + world.ok("--add", LEAD)
    compact = printed[printed.index("Compact instructions") :]
    assert SECRET not in compact
    assert SECRET not in world.record.read_text()


# --- MR 10: what keeps K off, through apply ------------------------------------------------------


def settings(world: Compact, command: str) -> None:
    """A project PreCompact hook."""
    hooks = {"PreCompact": [{"hooks": [{"type": "command", "command": command}]}]}
    put(world.project / ".claude" / "settings.json", json.dumps({"hooks": hooks}))


def core(world: Compact, command: str) -> None:
    """An openrig-core plugin with one PreCompact hook."""
    root = world.home / ".openrig" / "plugins" / "openrig-core"
    put(root / ".claude-plugin" / "plugin.json", json.dumps({"name": "openrig-core"}))
    hooks = {"PreCompact": [{"hooks": [{"type": "command", "command": command}]}]}
    put(root / "hooks" / "hooks.json", json.dumps({"hooks": hooks}))


def policy(world: Compact, **keys: str) -> None:
    """OpenRig's compaction policy."""
    data = {"policies": {"claudeCompaction": keys}}
    put(world.home / ".openrig" / "config.json", json.dumps(data))


HEADING = "## Compact Instructions\n"
EXTRA = ".openrig/compaction/post-compact-extra"
CASES = {
    "user-memory": ("kept", lambda w: put(w.home / ".claude/CLAUDE.md", HEADING)),
    "user-rules": ("kept", lambda w: put(w.home / ".claude/rules/a.md", HEADING)),
    "parent-memory": ("kept", lambda w: put(w.project.parent / "CLAUDE.md", HEADING)),
    "policy-file": (
        "kept",
        lambda w: (
            policy(w, messageFilePath="~/extra.md"),
            put(w.home / "extra.md", "x"),
        ),
    ),
    "per-seat-extra": (
        "kept",
        lambda w: (
            policy(w, messageFilePath="/nowhere.md"),
            put(w.home / EXTRA / f"{EXEC}.md", "x"),
        ),
    ),
    "managed": (
        "kept",
        lambda w: w.append("        compaction_strategy: managed-compaction\n"),
    ),
    "restore-hook-alone": (
        "added",
        lambda w: core(
            w,
            'node "${CLAUDE_PLUGIN_ROOT}/skills/claude-compaction-restore/scripts/'
            'precompact-hook.mjs"',
        ),
    ),
    "drifted-core-hook": ("review", lambda w: core(w, "node other.mjs")),
    "foreign-hook": ("review", lambda w: settings(w, "true")),
    "fenced-only": ("added", lambda w: put(w.project / "CLAUDE.md", f"```\n{HEADING}```\n")),
    "unreadable": ("review", lambda w: put(w.project / ".claude/settings.json", "{not json")),
}


@pytest.mark.parametrize("case", CASES)
def test_apply_follows_detection(world: Compact, case: str) -> None:
    """K is written exactly where detection says added; H goes on the free slot (P1)."""
    want, arrange = CASES[case]
    arrange(world)
    out = world.ok()
    assert line(out, "H") == "added"
    assert line(out, "K").startswith(want), line(out, "K")
    assert ("plugin_dirs" in world.member()) == (want == "added")


def test_a_foreign_system_prompt_with_a_heading(world: Compact) -> None:
    """H is not added and K is kept."""
    put(world.live / "mine.md", HEADING)
    world.append("        append_system_prompt_file: mine.md\n")
    out = world.ok()
    assert line(out, "H").startswith("not added (")
    assert line(out, "K").startswith("kept (system-prompt, ")
    assert "plugin_dirs" not in world.member()


# --- P250: the global messageFilePath file -------------------------------------------------------


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fake:
    """Slice 24's detection fake."""
    return Fake(tmp_path, monkeypatch)


@pytest.mark.parametrize(
    "given",
    ["{abs}", "~/extra.md", "$OPENRIG_HOME/extra.md", "${{OPENRIG_HOME}}/extra.md", "extra.md"],
)
def test_global_message_file_counts_when_non_empty(fake: Fake, given: str) -> None:
    """P250: the file messageFilePath points at counts when present and non-empty."""
    base = {"~": fake.home, "$": fake.openrig, "e": fake.cwd}.get(given[0], fake.tmp / "x")
    path = put(base / "extra.md", SECRET)
    config_path = config(fake, {"messageFilePath": given.format(abs=path)})
    assert fake.outcomes()[1] == f"kept (openrig-policy, {config_path})"
    assert SECRET not in fake.report()


@pytest.mark.parametrize("text", ["", None])
def test_global_message_file_empty_or_missing(fake: Fake, text: str | None) -> None:
    """P250: an empty or missing global file does not count."""
    path = fake.tmp / "x" / "extra.md"
    if text is not None:
        put(path, text)
    config(fake, {"messageFilePath": str(path)})
    assert fake.outcomes()[1] == "added"
    assert SEAT in fake.report()


# --- v0612 slice 26: remove, the downgrade and plan --json ---------------------------------------


def remove(world: Compact) -> subprocess.CompletedProcess:
    """Run the remove verb on the world's live spec."""
    for number, backup in enumerate(world.backups()):
        if "earlier" not in backup.name:
            backup.rename(backup.parent / f"seat-config-earlier-{number}-{len(world.backups())}")
    return world.run("remove", "--live-spec", str(world.live), "--rig", RIG)


def test_remove_takes_only_what_hacf_added(world: Compact) -> None:
    """Keys and compact/ files go, every other byte stays, and the record is marked."""
    world.ok()
    applied = world.rig_text()
    others = {k: v for k, v in tree(world.live).items() if not str(k).startswith("compact")}
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    expected = applied
    for inserted in (H_LINE.replace("execute", "lead"), H_LINE, K_LINES, K_LINES):
        expected = expected.replace(inserted, "", 1)
    assert world.rig_text() == expected
    assert not (world.live / "compact").exists()
    others.pop(next(k for k in others if str(k) == "rig.yaml"))
    assert all(tree(world.live)[k] == v for k, v in others.items())
    seat = world.seats()[EXEC]
    for carrier in ("H", "K"):
        assert seat[carrier]["removed_by_hacf"] and "value" not in seat[carrier]


def test_a_second_remove_is_a_no_op(world: Compact) -> None:
    """Nothing changes and no backup is made."""
    world.ok()
    assert remove(world).returncode == 0
    spec, record = tree(world.live), world.record.read_bytes()
    count = len(world.backups())
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nothing to remove" in r.stdout
    assert tree(world.live) == spec and world.record.read_bytes() == record
    assert len(world.backups()) == count


def test_remove_keeps_edited_entries_and_files(world: Compact) -> None:
    """A changed key and an edited file stay and are listed; no key is left pointing nowhere."""
    world.ok()
    (world.live / "mine.md").write_text("x\n")
    world.edit_rig("compact/execute.md", "mine.md")
    edited = world.live / "compact/audit.md"
    edited.write_text("mine\n")
    own = world.live / "compact/resolve.md"
    world.append("")
    world.edit_rig("compact/lead.md", "compact/resolve.md")
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "kept (edited): compact/audit.md" in r.stdout
    assert f"kept (edited): rig.yaml {EXEC} append_system_prompt_file" in r.stdout
    assert "kept (still referenced): compact/resolve.md" in r.stdout
    assert edited.read_text() == "mine\n" and own.is_file()
    assert world.member()["append_system_prompt_file"] == "mine.md"
    assert "plugin_dirs" not in world.member()


def test_remove_leaves_a_list_key_hacf_did_not_insert(world: Compact) -> None:
    """HACF's line goes; the person's plugin_dirs list keeps their entry."""
    own = "        plugin_dirs:\n          - my-plugin\n"
    (world.live / "my-plugin").mkdir()
    world.append(own)
    world.ok()
    assert world.seats()[EXEC]["K"]["key_inserted"] is False
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert own in world.rig_text() and world.member()["plugin_dirs"] == ["my-plugin"]


def test_remove_restores_when_validate_fails(world: Compact) -> None:
    """The backup and auto-restore cover remove too."""
    world.ok()
    (world.fake / "validate.exit").write_text("1")
    spec, record = tree(world.live), world.record.read_bytes()
    r = remove(world)
    assert r.returncode == 1 and "auto-restored" in r.stdout, r.stdout + r.stderr
    assert tree(world.live) == spec and world.record.read_bytes() == record


@pytest.mark.parametrize("version", ["0.7.20", "garbage"])
def test_a_downgrade_removes_the_keys_and_keeps_the_files(world: Compact, version: str) -> None:
    """Below the floor, or unknown: plan says so and apply removes the recorded keys."""
    world.ok()
    world.version(version)
    shown = "0.7.20" if version == "0.7.20" else "unknown"
    wanted = f"remove member keys (OpenRig {shown} < 0.7.21)"
    plan = world.plan()
    assert plan.returncode == 1 and wanted in plan.stdout, plan.stdout
    assert "append_system_prompt_file" in world.rig_text()
    out = again(world)
    assert wanted in out
    assert "append_system_prompt_file" not in world.rig_text()
    assert "plugin_dirs" not in world.rig_text()
    assert (world.live / "compact/execute.md").is_file()
    assert world.seats()[EXEC]["H"]["removed_by_hacf"]
    world.version("0.7.30")
    again(world)
    assert "removed_by_hacf" not in world.seats()[EXEC]["H"]
    assert world.member()["plugin_dirs"] == ["compact/plugin"]


def plan_json(world: Compact) -> tuple[subprocess.CompletedProcess, dict]:
    """The parsed plan --json."""
    r = world.plan("--json")
    return r, json.loads(r.stdout)


def test_plan_json_reports_each_seat_and_carrier(world: Compact) -> None:
    """The schema of MR 3; plan still writes nothing."""
    before = tree(world.live)
    r, data = plan_json(world)
    assert r.returncode == 1 and tree(world.live) == before
    assert data["schema"] == "hacf.seat-config-plan/v1" and data["rig"] == RIG
    compact = data["compact"]
    assert compact["available"] is True and compact["openrig"] == "0.7.30"
    seat = next(s for s in compact["seats"] if s["seat"] == EXEC)
    assert seat["harness"] == "claude-code"
    assert seat["cwd"] == {"dir": str(world.project), "source": "openrig"}
    assert seat["carriers"]["H"]["outcome"] == "added"
    assert {"rel", "set", "action"} <= set(data["files"][0])
    assert data["seats"]


def test_plan_json_below_the_floor_and_non_claude(world: Compact) -> None:
    """Unavailable is reported, and a non-Claude seat is named with the reason."""
    nodes = json.loads((world.fake / "ps.json").read_text())
    next(n for n in nodes if n["canonicalSessionName"] == EXEC)["runtime"] = "codex"
    (world.fake / "ps.json").write_text(json.dumps(nodes))
    named = (
        f"{EXEC}: no Compact instructions (harness codex; append_system_prompt_file and "
        "plugin_dirs are Claude-only)"
    )
    assert named in world.plan().stdout
    _, data = plan_json(world)
    seat = next(s for s in data["compact"]["seats"] if s["seat"] == EXEC)
    assert seat["harness"] == "codex"
    assert seat["carriers"]["K"]["outcome"] == "no Compact instructions"
    world.version("0.7.20")
    _, data = plan_json(world)
    assert data["compact"]["available"] is False and "0.7.21" in data["compact"]["reason"]


def test_plan_json_prints_nothing_planted(world: Compact) -> None:
    """No hook command, argv, env value, file contents or heading text."""
    claude = world.project / ".claude"
    claude.mkdir()
    (claude / "settings.json").write_text(
        json.dumps({"hooks": {"PreCompact": [{"hooks": [{"command": f"x {SECRET}"}]}]}})
    )
    (world.project / "CLAUDE.md").write_text(f"## Before you compact {SECRET}\n")
    world.append(f"        env: {{TOKEN: {SECRET}}}\n        launch_wrapper: [run, {SECRET}]\n")
    (world.live / "CULTURE.md").write_text(f"{SECRET}\n")
    r, _ = plan_json(world)
    assert SECRET not in r.stdout and SECRET not in r.stderr


def test_remove_refuses_the_copys_own_script(world: Compact) -> None:
    """P254: the script inside the live spec never removes from it."""
    world.ok()
    own = world.live / "bin" / "seat-config-upgrade.py"
    before = tree(world.live)
    r = subprocess.run(
        [sys.executable, str(own), "remove", "--live-spec", str(world.live), "--rig", RIG],
        env=dict(world.env, **{SANDBOX: "1"}),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1 and "own copy" in r.stderr, r.stdout + r.stderr
    assert tree(world.live) == before


@pytest.mark.parametrize("verb", ["remove", "attach"])
def test_a_source_without_history_is_refused(world: Compact, verb: str) -> None:
    """P254: no git history, so nothing can be called HACF's text: refused, nothing written."""
    root = world.src.parents[1]
    (root / ".git").rename(root.parent / "history-away")
    extra = ["--final-spec", str(world.live)] if verb == "attach" else []
    before = tree(world.live)
    r = world.run(verb, "--live-spec", str(world.live), "--rig", RIG, *extra)
    assert r.returncode == 1 and "not a git checkout" in r.stderr, r.stdout + r.stderr
    assert tree(world.live) == before and not world.record.exists()


def test_attach_on_an_unknown_version_writes_nothing_under_home(world: Compact) -> None:
    """P255: no key, no lock, no record: nothing at all appears under HOME."""
    world.version("garbage")
    before, home = tree(world.live), sorted(world.home.rglob("*"))
    args = ["--live-spec", str(world.live), "--final-spec", str(world.live), "--rig", RIG]
    r = world.run("attach", *args)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "not available on OpenRig unknown" in r.stdout
    assert tree(world.live) == before and sorted(world.home.rglob("*")) == home


def test_the_last_line_of_the_persons_list_is_left_to_them(world: Compact) -> None:
    """An empty plugin_dirs is invalid and the key is not HACF's: manual, the file stays."""
    (world.live / "my-plugin").mkdir()
    world.append("        plugin_dirs:\n          - my-plugin\n")
    world.ok()
    world.edit_rig("          - my-plugin\n", "")
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "did not create" in r.stdout and "remove:   - compact/plugin" in r.stdout
    assert world.member()["plugin_dirs"] == ["compact/plugin"]
    assert "kept (still referenced): compact/plugin/keep.sh" in r.stdout
    assert (world.live / "compact/plugin/keep.sh").is_file()


def test_remove_deletes_unmodified_files_with_no_record(world: Compact) -> None:
    """P256: no key was ever written; the blob rule and the references alone decide."""
    world.version("0.7.20")
    world.ok()
    assert not world.record.exists()
    edited = world.live / "compact/audit.md"
    edited.write_text("mine\n")
    r = remove(world)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "kept (edited): compact/audit.md" in r.stdout
    assert edited.read_text() == "mine\n"
    assert not (world.live / "compact/execute.md").exists()
    assert not (world.live / "compact/plugin").exists()
    assert not world.record.exists()
