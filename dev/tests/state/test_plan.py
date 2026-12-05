"""`hacf-state.py plan` (OPR.99.0.20.1): the rules hash, the output, the listing and T-K2."""

from __future__ import annotations

import hashlib
import json

import pytest

from .conftest import RIG, canonical, tree

RECIPIENT = "age1" + "q" * 58
UNKNOWN = "added/removed unknown: the approved rule set is not recorded on this machine"
NOT_APPROVED = "NOT APPROVED (sync and push would exit 4)"


def recorded(fix, name: str = "rules-json") -> dict:
    """A rule set recorded in the listing."""
    (line,) = fix.listed(f"{name}:")
    return json.loads(line)


def test_rules_hash_is_the_sha256_of_the_canonical_rules(fix) -> None:
    """The listing records the bytes that are hashed (MR 5, P161)."""
    fix.set(age_recipients=[RECIPIENT])
    digest = fix.rules_hash()
    (line,) = fix.listed("rules-json:")
    assert hashlib.sha256(line.encode()).hexdigest() == digest
    rules = json.loads(line)
    assert line == canonical(rules)
    assert rules["state_deny"] == ["**/*record*"]
    assert rules["age_recipients"] == [RECIPIENT]
    assert rules["metadata_only_rigs"] == ["kernel"]
    assert rules["limits"]["max_file_kb"] == 256


def test_rules_hash_is_stable_and_order_independent(fix) -> None:
    """The same rules in another order hash the same (R261)."""
    other = "age1" + "p" * 58
    fix.set(deny=["a", "b"], age_recipients=[RECIPIENT, other])
    fix.rig_entry(allow=[{"hacf": "x/*"}, {"hacf": "y/*"}])
    first = fix.rules_hash()
    fix.set(deny=["b", "a"], age_recipients=[other, RECIPIENT])
    fix.rig_entry(allow=[{"hacf": "y/*"}, {"hacf": "x/*"}])
    assert fix.rules_hash() == first
    fix.rig_entry(approved_rules_sha256="0" * 64, remote="file:///x", deploy_key="/k")
    fix.set(host_label="here", key_paths=["/nowhere/key"])
    assert fix.rules_hash() == first


@pytest.mark.parametrize(
    "change",
    [
        {"deny": ["**/*record*", "new"]},
        {"age_recipients": [RECIPIENT]},
        {"metadata_only_rigs": []},
    ],
)
def test_a_change_of_the_person_rules_changes_the_hash(fix, change: dict) -> None:
    """An added deny or recipient changes the hash (R261)."""
    first = fix.rules_hash()
    fix.set(**change)
    assert fix.rules_hash() != first


def test_a_raised_cap_changes_the_hash(fix, tool) -> None:
    """The limits are part of the rule set (R261)."""
    shipped = tool.load_shipped()
    state = {"deny": []}
    first = tool.rules_hash(tool.effective_rules(shipped, state, RIG))
    shipped["limits"]["max_file_kb"] = 512
    assert tool.rules_hash(tool.effective_rules(shipped, state, RIG)) != first


def test_approval_state(fix) -> None:
    """`approved`, `NOT APPROVED` and a missing state.deny (MR 5)."""
    digest = fix.rules_hash()
    assert fix.plan("--rules-hash").stdout.splitlines()[-1] == NOT_APPROVED
    fix.rig_entry(approved_rules_sha256=digest)
    done = fix.plan("--rules-hash")
    assert done.stdout.splitlines() == [f"rules hash: {digest}", "approved"]
    assert "approved" in fix.plan().stdout.splitlines()
    del fix.state["deny"]
    fix.save()
    done = fix.plan("--rules-hash")
    assert done.returncode == 0
    assert done.stdout.splitlines()[-1] == "state.deny missing (sync and push would exit 4)"


def test_added_and_removed_against_a_recorded_approved_set(fix) -> None:
    """The set recorded by an earlier plan gives the exact difference, and is carried (P161)."""
    fix.set(deny=["a", "b"])
    approved = fix.rules_hash()
    fix.rig_entry(approved_rules_sha256=approved)
    fix.set(deny=["b", "c"])
    fix.rig_entry(allow=[{"hacf": "x/*"}])
    expected = [
        "removed state_deny: a",
        "added state_deny: c",
        "added rig_allow: hacf: x/*",
        NOT_APPROVED,
    ]
    for _ in range(3):  # the approved set survives later runs
        assert fix.plan("--rules-hash").stdout.splitlines()[1:] == expected
    assert fix.plan().returncode == 0
    assert hashlib.sha256(canonical(recorded(fix, "approved-rules-json")).encode()).hexdigest() == (
        approved
    )


@pytest.mark.parametrize("damage", ["edited", "stale", "absent"])
def test_no_matching_recorded_set_gives_the_unknown_line(fix, damage: str) -> None:
    """A record that does not hash to the approved value is never used (P161)."""
    digest = fix.rules_hash()
    approved = digest
    if damage == "edited":
        text = fix.listing.read_text().replace("**/*record*", "**/*other*")
        fix.listing.write_text(text)
        fix.set(deny=["z"])
    elif damage == "stale":
        approved = "1" * 64
    else:
        fix.listing.unlink()
        fix.set(deny=["z"])
    fix.rig_entry(approved_rules_sha256=approved)
    done = fix.plan("--rules-hash")
    assert done.stdout.splitlines()[1:] == [UNKNOWN, NOT_APPROVED]
    assert fix.listed("approved-rules-json:") == []


def test_plan_output_order_and_listing(fix) -> None:
    """Counts, NEW, denied and over-cap, env keys, rules status, last sync (MR 6)."""
    fix.put("hacf", "briefs/a.md")
    fix.put("hacf", "briefs/b.md")
    fix.put("hacf", "briefs/my-secret.md")
    fix.put("hacf", "loops/big.md", "x" * (256 * 1024 + 1))
    value = "value-" + "zz9" * 3
    fix.put("rigspec", "rig.yaml", f"name: x\npods:\n- env:\n    TOKEN_B: {value}\n    A: 1\n")
    fix.put("rigspec", "empty.yml", "env: {}\n")
    fix.put("hacf", "state-last-files.txt", "hacf/briefs/a.md\n")
    done = fix.plan()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    digest = fix.rules_hash()

    def at(prefix: str) -> int:
        return next(i for i, line in enumerate(lines) if line.startswith(prefix))

    assert "hacf: briefs/*.md  2" in lines
    assert "rigspec: **/*.{md,yml,yaml}  2" in lines
    order = [
        at("hacf: briefs/*.md"),
        at("NEW hacf/briefs/b.md"),
        at("DENIED-BY-NAME hacf/briefs/my-secret.md"),
        at("OVER-CAP hacf/loops/big.md"),
        at("ENV rigspec/rig.yaml: A, TOKEN_B"),
        at(f"rules hash: {digest}"),
        at("last sync: never"),
    ]
    assert order == sorted(order)
    assert lines[-1] == "last sync: never"
    assert "NEW hacf/briefs/a.md" not in lines
    assert "ENV rigspec/empty.yml" not in done.stdout
    assert value not in done.stdout + done.stderr + fix.listing.read_text()
    assert "included hacf/briefs/a.md  [hacf: briefs/*.md]" in fix.listing.read_text()
    assert "excluded denied hacf/briefs/my-secret.md  [**/*{secret,credential,password}*]" in (
        fix.listing.read_text()
    )


def test_every_set_file_is_new_without_a_last_files_list(fix) -> None:
    """All paths are NEW when state-last-files.txt is absent (MR 6)."""
    fix.put("hacf", "briefs/a.md")
    assert "NEW hacf/briefs/a.md" in fix.plan().stdout.splitlines()


def test_plan_writes_only_the_listing(fix) -> None:
    """No other file changes under the fixture (MR 6)."""
    fix.put("hacf", "briefs/a.md")
    fix.put("project", "spec/active/a.md")
    before = tree(fix.base)
    assert fix.plan().returncode == 0
    after = tree(fix.base)
    changed = {p for p in set(before) | set(after) if before.get(p) != after.get(p)}
    assert changed - {"fake-rig/calls.jsonl"} == {f"home/.hacf/{RIG}/state-plan.txt"}


def test_a_linked_listing_is_replaced_not_written_through(fix) -> None:
    """A symlink at the listing path never sends the listing elsewhere."""
    victim = fix.base / "victim"
    victim.write_text("keep\n")
    fix.listing.symlink_to(victim)
    assert fix.plan().returncode == 0
    assert victim.read_text() == "keep\n"
    assert not fix.listing.is_symlink()


def test_a_name_with_a_newline_stays_on_one_line(fix) -> None:
    """A hostile name cannot forge a listing or output line."""
    fix.put("hacf", "briefs/a\nlast sync: now.md")
    done = fix.plan()
    assert done.returncode == 0
    assert "last sync: now.md" not in done.stdout.splitlines()
    assert len(fix.listed("included")) == 1


@pytest.mark.parametrize("how", ["direct", "linked-file", "linked-into-root", "missing"])
def test_t_k2_key_path_inside_a_root_exits_7(fix, how: str) -> None:
    """A key path, or its resolved target, inside any root is refused (T-K2)."""
    real = fix.put("hacf", "drafts/identity.txt", "not a key\n")
    if how == "direct":
        key = real
    elif how == "linked-file":  # outside by name, inside by target
        key = fix.base / "identity-link"
        key.symlink_to(real)
    elif how == "linked-into-root":  # inside by name, outside by target
        outside = fix.base / "elsewhere"
        outside.write_text("not a key\n")
        key = fix.hacf / "key-link"
        key.symlink_to(outside)
    else:
        key = fix.hacf / "not-there-yet"
    fix.set(key_paths=[str(fix.base / "safe-key"), str(key)])
    for args in ([], ["--rules-hash"]):
        done = fix.plan(*args)
        assert done.returncode == 7
        assert done.stdout.splitlines() == ["KEY PATH INSIDE ROOT: hacf"]
        assert str(key) not in done.stdout + done.stderr
        assert not fix.listing.exists()


def test_key_paths_outside_every_root_pass(fix) -> None:
    """A key outside the roots is fine, `~` included."""
    fix.set(key_paths=["~/.config/age/identity", str(fix.base / "project-key")])
    assert fix.plan().returncode == 0
