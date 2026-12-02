"""seat-rules.py carries a seat's recorded `ask` rules through the merge and the rollback (P137).

MR 9i of OPR.99.0.19.7. `rig seat set-permissions --rules` takes `allow`, `ask` and `deny` and
replaces all three, so a merge that carried only denies dropped a seat's asks. Every record here is
synthetic and no `rig` command runs; no live seat is read.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from test_roles import OPS, SCRIPT, load_module

OWN = "Bash(git push *)"
LAUNCH_A = "Bash(rig up:*)"
LAUNCH_B = "Bash(rig seat set-permissions:*)"
DENY_X = "Bash(rm -rf *)"
LEFT = "left ask {} to OpenRig (its own launch ask)"
DOWNGRADE = (
    "ask rules recorded: an OpenRig without ask support (0.7.24) refuses to launch this seat; "
    "record the rules without ask before downgrading"
)


def rules_module():
    """seat-rules.py as a module, for its constants."""
    return load_module("seat_rules_ask", SCRIPT)


def seat_rules(*args: str) -> subprocess.CompletedProcess:
    """Run seat-rules.py."""
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *args], capture_output=True, text=True, timeout=60
    )


def write(path: Path, data: dict) -> Path:
    """Write a JSON file."""
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def record_0724(tmp_path: Path, ask: list[str], deny: list[str] | None = None) -> Path:
    """A 0.7.24+ status record: the recorded rules sit under permissions.account.openRigAdds."""
    adds = {"claudeDeny": [DENY_X] if deny is None else deny, "claudeAllow": [], "claudeAsk": ask}
    account = {"basis": "recorded", "runtime": "claude-code", "openRigAdds": adds}
    return write(tmp_path / "before.json", {"permissions": {"account": account}})


def merged(before: Path, *extra: str) -> tuple[subprocess.CompletedProcess, dict]:
    """The --merge-from output of the execute role, with its parsed JSON."""
    done = seat_rules("--role", "execute", "--merge-from", str(before), "--json", *extra)
    return done, json.loads(done.stdout) if done.returncode == 0 else {}


def test_the_launch_ask_constant_is_openrigs_list() -> None:
    """OPENRIG_LAUNCH_ASK is 0.7.26's TEAM_CLAUDE_ASK: 30 `Bash(rig <lifecycle>:*)` rules."""
    launch = rules_module().OPENRIG_LAUNCH_ASK
    assert len(launch) == 30 == len(set(launch))
    assert LAUNCH_B in launch and LAUNCH_A in launch
    assert all(r.startswith("Bash(rig ") and r.endswith(":*)") for r in launch)
    source = SCRIPT.read_text(encoding="utf-8")
    assert "claude-permission-policies.cjs" in source and "0.7.26" in source
    assert "/" + "home/" not in source


def test_a_0724_record_carries_only_its_own_ask(tmp_path: Path) -> None:
    """The merge keeps `Bash(git push *)`, leaves OpenRig's two launch asks out and says so."""
    before = record_0724(tmp_path, [LAUNCH_A, OWN, LAUNCH_B])
    done, out = merged(before)
    assert done.returncode == 0, done.stderr
    assert list(out) == ["allow", "ask", "deny"]
    assert out["allow"] == [] and out["ask"] == [OWN]
    assert DENY_X in out["deny"]
    lines = done.stderr.splitlines()
    assert LEFT.format(LAUNCH_A) in lines and LEFT.format(LAUNCH_B) in lines
    assert lines.count(DOWNGRADE) == 1
    print(done.stderr)
    print(json.dumps(out)[:200])


def test_a_record_with_only_launch_asks_has_an_empty_ask(tmp_path: Path) -> None:
    """`ask` is always present, [], and there is no downgrade line."""
    done, out = merged(record_0724(tmp_path, [LAUNCH_A, LAUNCH_B]))
    assert done.returncode == 0, done.stderr
    assert out["ask"] == []
    assert DOWNGRADE not in done.stderr
    assert LEFT.format(LAUNCH_A) in done.stderr


def test_the_ask_is_deduplicated_and_keeps_its_order(tmp_path: Path) -> None:
    """Order kept, each rule once."""
    done, out = merged(record_0724(tmp_path, ["Bash(b)", OWN, "Bash(b)", "Bash(a)", OWN]))
    assert done.returncode == 0, done.stderr
    assert out["ask"] == ["Bash(b)", OWN, "Bash(a)"]


def test_the_ask_is_deduplicated_on_every_record_path_and_a_plain_file(tmp_path: Path) -> None:
    """The audit's finding 2: a repeated ask is carried once, in order, from every shape."""
    account = {"basis": "recorded", "runtime": "claude-code"}
    rep = ["Bash(b)", OWN, "Bash(b)", "Bash(a)", OWN]
    shapes = {
        "permissions": {"permissions": {"account": account, "deny": [DENY_X], "ask": rep}},
        "rules": {"permissions": {"account": account}, "rules": {"deny": [DENY_X], "ask": rep}},
        "plain": {"allow": [], "ask": rep, "deny": [DENY_X]},
    }
    for name, shape in shapes.items():
        done, out = merged(write(tmp_path / f"{name}.json", shape))
        assert done.returncode == 0, (name, done.stderr)
        assert out["ask"] == ["Bash(b)", OWN, "Bash(a)"], name


def test_other_record_paths_and_a_plain_file_carry_ask_whole(tmp_path: Path) -> None:
    """A `permissions` or `rules` record, and a plain file, keep every ask, even a launch ask."""
    account = {"basis": "recorded", "runtime": "claude-code"}
    shapes = {
        "permissions": {
            "permissions": {"account": account, "deny": [DENY_X], "ask": [LAUNCH_A, OWN]}
        },
        "rules": {"permissions": {"account": account}, "rules": {"deny": [DENY_X], "ask": [OWN]}},
        "plain": {"allow": [], "ask": [LAUNCH_A, OWN], "deny": [DENY_X]},
    }
    for name, shape in shapes.items():
        done, out = merged(write(tmp_path / f"{name}.json", shape))
        assert done.returncode == 0, (name, done.stderr)
        want = [LAUNCH_A, OWN] if name != "rules" else [OWN]
        assert out["ask"] == want, name
        assert "left ask" not in done.stderr, name


def test_a_plain_file_with_another_extra_key_is_refused(tmp_path: Path) -> None:
    """Only allow, ask and deny are accepted."""
    done, _ = merged(write(tmp_path / "x.json", {"allow": [], "deny": [DENY_X], "extra": []}))
    assert done.returncode == 2
    assert "unknown key 'extra'" in done.stderr


def test_a_plain_file_ask_must_be_a_list_of_strings(tmp_path: Path) -> None:
    """A bad ask is refused, never read as empty."""
    done, _ = merged(write(tmp_path / "x.json", {"deny": [DENY_X], "ask": "Bash(x)"}))
    assert done.returncode == 2 and "ask is not a list of strings" in done.stderr


def test_check_names_a_missing_ask(tmp_path: Path) -> None:
    """A rules file that lacks the recorded ask fails with `missing ask <rule>`, exit 1."""
    before = record_0724(tmp_path, [LAUNCH_A, OWN])
    _, out = merged(before)
    bare = write(tmp_path / "out.json", {"allow": [], "deny": out["deny"]})
    done = seat_rules("--check", "--merge-from", str(before), "--rules-file", str(bare))
    assert done.returncode == 1
    assert f"missing ask {OWN}" in done.stdout.splitlines()
    assert LAUNCH_A not in done.stdout
    whole = write(tmp_path / "whole.json", out)
    done = seat_rules("--check", "--merge-from", str(before), "--rules-file", str(whole))
    assert (done.returncode, done.stdout.strip()) == (0, "ok")


def test_drop_stays_deny_only(tmp_path: Path) -> None:
    """--drop of an ask matches no deny, so it exits 2: the tool never drops an ask."""
    done, _ = merged(record_0724(tmp_path, [OWN]), "--drop", OWN)
    assert done.returncode == 2
    assert f"--drop {OWN} matched nothing" in done.stderr


def test_a_rollback_file_is_a_valid_before_record_and_rules_file(tmp_path: Path) -> None:
    """The rollback shape {"allow", "ask", "deny"} is read as a before record and as an output."""
    rollback = write(tmp_path / "rb.json", {"allow": [], "ask": [OWN], "deny": [DENY_X]})
    done, out = merged(rollback)
    assert done.returncode == 0, done.stderr
    assert out["ask"] == [OWN]
    check = seat_rules("--check", "--merge-from", str(rollback), "--rules-file", str(rollback))
    assert (check.returncode, check.stdout.strip()) == (0, "ok")


def test_other_modes_print_no_ask(tmp_path: Path) -> None:
    """--role alone is unchanged: allow and deny only."""
    done = seat_rules("--role", "execute", "--json")
    assert done.returncode == 0
    assert list(json.loads(done.stdout)) == ["allow", "deny"]


def test_a_planned_account_with_assume_carries_its_own_ask(tmp_path: Path) -> None:
    """--assume-no-recorded-rules reads claudeAsk through the same subtraction."""
    adds = {"claudeAllow": [], "claudeAsk": [LAUNCH_A, OWN]}
    account = {"basis": "planned", "runtime": "claude-code", "openRigAdds": adds}
    before = write(tmp_path / "planned.json", {"permissions": {"account": account}})
    done, out = merged(before, "--assume-no-recorded-rules")
    assert done.returncode == 0, done.stderr
    assert out["ask"] == [OWN] and LEFT.format(LAUNCH_A) in done.stderr


def test_ops_names_ask_in_the_merge_and_the_rollback() -> None:
    """OPS.md: the rollback paragraph names `ask`, OpenRig's launch asks and the downgrade."""
    text = OPS.read_text(encoding="utf-8")
    section = text.split("## Rollback, per seat", 1)[1].split("\n## ", 1)[0]
    assert "`allow`, `ask` and `deny`" in section
    assert "`claudeAsk` minus OpenRig's own launch" in section
    assert "without `ask` support" in section
    before = text.split("## Before: the records", 1)[1].split("\n## ", 1)[0]
    assert '{"allow": [], "ask": [...], "deny": [...]}' in before
    assert "without `ask` support" in before


def test_the_docstring_documents_ask() -> None:
    """The usage text names ask on the merge and the check."""
    doc = SCRIPT.read_text(encoding="utf-8").split('"""', 2)[1]
    assert '"ask"' in doc and "missing ask" in doc and "OPENRIG_LAUNCH_ASK" in doc
