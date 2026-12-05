"""The kit docs of state continuity (OPR.99.0.20.6 MR 4): OPS.md and lead.md.

The person and the seats learn `hacf-state.py` from these two sections, so each is held to the tool:
its verbs, flags, exit codes and boundary kinds. Both files travel in the `rigspec` root, so they
must also pass the tool's own scan.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
from conftest import REPO_ROOT

from .conftest import RIG, TOOL, Fixture, load_tool
from .test_push import Hosts
from .test_restore import Restores
from .test_sync import git, need

KIT = REPO_ROOT / "openrig" / "hacf"
OPS = KIT / "OPS.md"
LEAD = KIT / "agents" / "hacf" / "guidance" / "lead.md"
OPS_HEADING = "## State continuity (hacf-state.py)"
LEAD_HEADING = "## Saving the rig's state"
VERBS = ("plan", "scan", "init", "sync", "push", "restore", "verify")


def section(path: Path, heading: str) -> str:
    """The lines under `heading`, which must be there once, up to the next `## ` heading."""
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines.count(heading) == 1, f"{path.name}: expected one {heading!r}"
    body = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body)


def flat(text: str) -> str:
    """The text with every run of white space as one space."""
    return " ".join(text.split())


def ops() -> str:
    """The OPS.md section, flattened."""
    return flat(section(OPS, OPS_HEADING))


def between(path: Path, heading: str) -> tuple[str, str]:
    """The `## ` headings before and after `heading`."""
    heads = [x for x in path.read_text(encoding="utf-8").splitlines() if x.startswith("## ")]
    assert heads.count(heading) == 1
    at = heads.index(heading)
    return heads[at - 1], heads[at + 1]


def positions(text: str, wanted: list[str]) -> None:
    """Each of `wanted` is in `text`, in this order."""
    at = 0
    for words in wanted:
        found = text.find(words, at)
        assert found >= 0, f"missing or out of order: {words!r}"
        at = found + len(words)


def test_each_section_is_there_once_and_in_its_place() -> None:
    """MR 4: each section exists once, between its two neighbours."""
    assert between(OPS, OPS_HEADING) == (
        "## The Herdr team view (herdr-view.py)",
        "## OPS-A: rig hacf's live spec only",
    )
    assert between(LEAD, LEAD_HEADING) == (
        "## Closing a mission",
        "## Checkpoint and handover prompts",
    )


def test_ops_names_each_verb_and_who_runs_it() -> None:
    """MR 4: every verb, and who runs which."""
    text = ops()
    for verb in VERBS:
        assert f"`{verb}" in text, verb
    assert "**The lead runs** `plan`, `scan`, `init` and `sync`." in text
    assert "**The operator runs** `push`, under the person's deploy-key grant." in text
    assert "**The person runs** `restore`, `verify --identity` and `push --check`." in text
    assert "`hacf-host.py restore` brings back a parked rig. It is a different command." in text


def test_ops_names_only_flags_the_tool_has_and_every_flag_it_has() -> None:
    """No flag of the tool is left out, and none is made up."""
    source = TOOL.read_text(encoding="utf-8")
    has = set(re.findall(r'add_argument\(\s*"(--[a-z-]+)"', source))
    named = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", section(OPS, OPS_HEADING)))
    assert has - named == set()
    # argparse adds `--help` itself.
    assert named - has == {"--help"}


def test_ops_exit_table_holds_the_tools_codes() -> None:
    """MR 4: the table has the tool's exit codes, in order."""
    tool = load_tool()
    codes = sorted(v for k, v in vars(tool).items() if k.startswith("EXIT_"))
    rows = re.findall(r"^\| (\d+) \|", section(OPS, OPS_HEADING), re.MULTILINE)
    assert [int(r) for r in rows] == codes
    assert "**75 means busy and is never a verdict.**" in ops()


def test_the_tools_exit_4_names_only_sync_for_recipients() -> None:
    """OPR.99.0.21.4: `push` has no recipients check, so the exit table must not claim one."""
    doc = load_tool().__doc__
    entry = flat(doc.split("\n  4  ", 1)[1].split("\n  5  ", 1)[0])
    assert "`sync`: or `state.age_recipients` is missing" in entry
    assert "`push`: or `state.age_recipients`" not in entry
    (row,) = re.findall(r"^\| 4 \|.*$", section(OPS, OPS_HEADING), re.MULTILINE)
    assert "`sync`: no recipients" in row


def test_ops_lists_the_setup_steps_in_order() -> None:
    """MR 4: the person's setup, in order."""
    positions(
        ops(),
        [
            "### The person's setup, in order",
            "1. Generate a primary and a backup age identity",
            "2. Keep the primary at a 0600 path outside every repo and every state root",
            "3. Put both public recipients in `state.age_recipients`",
            "4. Write `state.deny` and `state.host_label`",
            "5. Approve the hash that `plan --rules-hash` prints",
            "6. Create the private repo, empty",
            "7. Record `state.rigs.<rig>.remote` and `state.rigs.<rig>.deploy_key`",
            "8. Run `init`",
            "do the first push yourself",
        ],
    )
    assert "HACF never generates, copies or reads a key" in ops()


def test_ops_says_what_the_identity_never_travels_through() -> None:
    """MR 4: the never-through list."""
    positions(
        ops(),
        [
            "by hand",
            "a USB device you control, or a password manager",
            "never through a repo, chat, queue row, `rig send` or a hosting service",
        ],
    )


def test_ops_lists_the_restore_order() -> None:
    """MR 1.5: the restore steps, in order."""
    positions(
        ops(),
        [
            "### The restore order",
            "1. Install `age`, `git`",
            "2. Clone the project",
            "3. Place the identity",
            "4. Run `restore --show-state",
            "5. Run `restore --rig <rig>",
            "6. Re-create or import the open rows",
        ],
    )


@pytest.mark.parametrize(
    "words",
    [
        # what is kept
        "state-allow.yml",
        "The shipped rules have no records pattern",
        # slice 02
        "`high-entropy` can fire alongside another rule on the same text",
        # slice 03
        "A SIGTERM or an `age` failure in the middle of a run is untested",
        "A global `core.hooksPath` setting bypasses",
        # slice 05
        "your own ssh config",
        "leaves local `main` diverged",
        "Real ssh and branch protection are untested",
        # slice 08
        "takes the rig lock and may clone the state repo",
        "refuse an unknown companion name",
        # slice 09
        "A re-run of `init` does not rewrite the hooks",
        "`token = password = <value>`",
        "followed by lower-case letters only",
        # take-over, leaks, growth, residual
        "cannot be removed without rewriting history",
        "Losing both identities loses every snapshot, by design.",
        "500 MB",
        "branch protection bounds `main`",
    ],
)
def test_ops_carries_the_limits(words: str) -> None:
    """The residue of the earlier slices, and the leak, growth and residual items."""
    assert words in ops()


def test_lead_says_when_to_sync_and_who_pushes() -> None:
    """MR 4: the command, the boundary kinds, the stops and the push duty."""
    text = flat(section(LEAD, LEAD_HEADING))
    assert 'python3 "<Rig spec>/bin/hacf-state.py" sync --rig <rig> --boundary <kind>' in text
    for kind in load_tool().BOUNDARIES:
        assert f"`{kind}`" in text, kind
    for words in (
        "Exit 3, 4 or 7 is a stop",
        "never widen a rule yourself",
        "hand the operator a row to run `push`",
        "Never run `push`, `restore` or `verify` yourself",
        "no `state:` setup skips this section",
    ):
        assert words in text, words


@pytest.mark.parametrize(("path", "heading"), [(OPS, OPS_HEADING), (LEAD, LEAD_HEADING)])
def test_the_sections_name_no_home_path(path: Path, heading: str) -> None:
    """MR 4: no home path."""
    # Built at run time: the privacy scan counts the literal.
    assert "".join(("/", "home", "/")) not in section(path, heading)


def test_both_docs_pass_the_tools_own_scan() -> None:
    """Both files are in the `rigspec` root, so a finding here would stop `sync`."""
    tool = load_tool()
    members = [(p.name, p.read_bytes()) for p in (OPS, LEAD)]
    assert tool.scan_paths(members) == []
    assert not any(marker in data for _name, data in members for marker in tool.KEY_MARKERS)


@pytest.fixture
def box(fix: Fixture, monkeypatch: pytest.MonkeyPatch) -> Restores:
    """A fixture rig ready to sync and restore."""
    return Restores(fix, monkeypatch)


def test_the_documented_command_prints_the_snapshots_project_head(box: Restores) -> None:
    """No verb prints `project_head`, so OPS.md gives a command; run it as written."""
    box.publish_synced()
    box.wipe()
    assert box.restore("--show-state").returncode == 0
    (command,) = re.findall(r"`(git -C [^`]*MANIFEST\.json)`", section(OPS, OPS_HEADING))
    command = command.replace("<rig>", RIG).replace("<identity file>", str(box.identity))
    need("age")
    done = subprocess.run(["sh", "-c", command], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["project_head"] == git(box.fix.project, "rev-parse", "HEAD")


def test_a_plain_restores_checkout_cannot_sync(box: Restores) -> None:
    """OPS.md says only `--take-lease` leaves the checkout ready for `sync` and `push`."""
    box.publish_synced()
    box.wipe()
    done = box.restore()
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.sync().returncode == 2
    assert box.init().returncode == 2
    assert "cannot `sync` or `push`" in ops()


def test_the_documented_recovery_of_a_diverged_main(fix: Fixture, monkeypatch) -> None:
    """OPS.md's recovery: move the checkout aside, take the lease again, then sync and push."""
    hosts = Hosts(fix, monkeypatch)
    hosts.start_a()
    hook = hosts.script(hosts.bare / "hooks" / "pre-receive", "exit 1")
    hosts.change("never accepted")
    assert hosts.push_state().returncode == 5
    hook.unlink()
    other = hosts.scratch()
    hosts.plant({"state.tar.age": hosts.age_file()}, repo=other)
    git(other, "push", "-q", "origin", "main")
    assert hosts.push_state().returncode == 5

    hosts.checkout.rename(fix.base / "state-repo.aside")
    newer = fix.hacf / "loops" / "one.md"
    newer.write_text("newer than the remote\n", encoding="utf-8")
    # The remote's tree is the planted one, so take the last snapshot that decrypts.
    good = git(other, "rev-parse", "origin/main~1")
    refused = hosts.take_lease("--commit", good)
    assert (refused.returncode, "differ" in refused.stderr) == (2, True)
    done = hosts.take_lease("--commit", good, "--overwrite")
    assert done.returncode == 0, done.stdout + done.stderr
    assert newer.read_text(encoding="utf-8") != "newer than the remote\n"
    hosts.change("after the recovery")
    hosts.pushed()
    assert "keep a copy of newer files first" in ops()
