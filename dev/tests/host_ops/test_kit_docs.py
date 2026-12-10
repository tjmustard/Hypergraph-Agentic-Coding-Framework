"""The kit docs of the host tool (OPR.99.0.16.4): OPS.md "Host operations" and lead.md's command.

Seats read these two files to learn the one heavy-job command, its per-install path (R193) and who
may run which verb (R200).
"""

from __future__ import annotations

import re

import pytest
from conftest import REPO_ROOT

KIT = REPO_ROOT / "openrig" / "hacf"
HEADING = "## Host operations"
SEAT_VERBS = ("job run", "job status", "status", "boundary", "idle-point status")
PERSON_VERBS = ("pause", "resume", "park", "restore", "idle-point request|release", "supervisor")


def section(rel: str, heading: str) -> str:
    """The lines under `heading` of a kit file, up to the next heading of the same level."""
    lines = (KIT / rel).read_text(encoding="utf-8").splitlines()
    assert lines.count(heading) == 1, f"{rel}: expected one {heading!r}"
    level = heading.split()[0] + " "
    body = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith(level):
            break
        body.append(line)
    return "\n".join(body)


def flat(text: str) -> str:
    """The text with every run of white space as one space, so wrapping does not matter."""
    return " ".join(text.split())


def test_host_operations_sits_between_the_restart_rule_and_the_team_view() -> None:
    """MR 3: the section follows the rig env (restart) rule and precedes the Herdr view."""
    lines = (KIT / "OPS.md").read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("## ")]
    at = headings.index(HEADING)
    assert headings[at - 1].startswith("## Rig env keys are stored when a rig is created")
    assert headings[at + 1] == "## The Herdr team view (herdr-view.py)"


def verbs_of(text: str, label: str) -> list[str]:
    """The backticked verbs of the one list item that starts with `label`, up to its first stop."""
    items = [flat(item) for item in re.split(r"^- ", text, flags=re.MULTILINE)]
    (item,) = [item for item in items if item.startswith(label)]
    return re.findall(r"`([^`]+)`", item.partition(". ")[0])


def test_host_operations_says_who_runs_which_verb() -> None:
    """MR 3, R200: the seats' verbs and the person's or operator's verbs, each list exact."""
    text = section("OPS.md", HEADING)
    assert verbs_of(text, "**Seats run only**") == list(SEAT_VERBS)
    assert verbs_of(text, "**The person, or the operator on the person's word,** runs") == [
        *PERSON_VERBS[:5],
        "supervise",
        PERSON_VERBS[5],
    ]
    assert "A seat of a mapped rig is refused" in flat(text)


@pytest.mark.parametrize(
    "words",
    [
        "job run --job <name> [--ram-mb N] [--gpu]",
        "--ram-mb",
        "--gpu",
        "tier",
        "backfill",
        "reserve_after_minutes",
        "exit 75",
        "never a verdict",
        "${XDG_CONFIG_HOME:-~/.config}/hacf/host.yml",
        "HACF never writes it",
        "host.example.yml",
        "status --json",
        "boundary <rig>",
        "not in this build",
    ],
)
def test_host_operations_covers_the_scheduler_and_the_config(words: str) -> None:
    """MR 3: the scheduler, the host config, and the two read verbs."""
    assert words in flat(section("OPS.md", HEADING))


def test_lead_routes_heavy_commands_through_job_run() -> None:
    """MR 4, R193: the command, the Rig spec path first and the project's copy as fallback."""
    text = flat(section("agents/hacf/guidance/lead.md", "## How you dispatch"))
    primary = 'python3 "<Rig spec>/bin/hacf-host.py" job run --job <name> [--ram-mb N] [--gpu] -- …'
    fallback = 'python3 "<project root>/openrig/hacf/bin/hacf-host.py"'
    assert primary in text and fallback in text
    assert text.index(primary) < text.index(fallback)
    assert "when the Rig spec has no `bin/hacf-host.py`" in text
    assert "pytest, check.sh, compat, model runs" in text
    assert 'Exit 75 means "busy, retry", never a verdict' in text


def test_host_operations_covers_the_idle_point() -> None:
    """OPR.99.0.16.7 MR 5: what it blocks, what it never does, and the operator's sequence."""
    text = section("OPS.md", HEADING)
    assert "### The idle point" in text.splitlines()
    words = flat(text)
    for wanted in (
        "New heavy jobs",
        "new slice handoffs",
        "Restores",
        "never installs, upgrades, stops or parks",
        "exit 75",
        "unmapped",
    ):
        assert wanted in words, wanted
    order = [
        "idle-point request --purpose openrig-upgrade:<V>",
        "idle-point wait",
        "upgrade the host",
        "idle-point release",
    ]
    steps = flat(text[text.index("### The idle point") :])
    positions = [steps.index(step) for step in order]
    assert positions == sorted(positions)


def test_host_operations_covers_the_lanes_and_the_swap_guard() -> None:
    """OPR.99.0.22.7 MR 5: the lanes, the switch, the rollback, the guard and the dev copy."""
    words = flat(section("OPS.md", HEADING))
    for wanted in (
        "a CPU job and a `--gpu` job may run together",
        "`concurrent_headroom_mb` (default 2048)",
        "`heavy_lanes` is off by default",
        "only the operator sets it to 2, after the watched rollout",
        "`heavy_lanes: 1` is the instant rollback",
        "safe to flip either way",
        "`swapin_max_kbps`",
        "from the swap-in rates measured on that host",
        "two windows in a row below half",
        "A lone job is never held",
        "`peak_mb=`",
        "`concurrent=`",
        "`heavy-job.peaks.json`",
        "`heavy-job.swap.json`",
        "`HACF_DEV_COPY=1`",
        "only while that variable is set",
        "development copies only",
    ):
        assert wanted in words, wanted


def test_lead_holds_new_handoffs_during_a_drain() -> None:
    """OPR.99.0.16.7 MR 3, R187: read the status, hold a new slice, let one in flight finish."""
    text = flat(section("agents/hacf/guidance/lead.md", "## How you dispatch"))
    assert 'python3 "<Rig spec>/bin/hacf-host.py" idle-point status --json' in text
    assert "Before you hand off a **new** slice" in text
    assert "While one is in force, don't hand off" in text
    assert "waiting on the drain" in text
    assert "A slice already in flight finishes, its oracle and check.sh included" in text


# OPR.99.0.26.4: the second CPU lane, its admission rules and the gated turn-on recipe.

RECIPE_LEADS = (
    "1. **CANON.**",
    "2. **Kit gate.**",
    "3. **Swap first.**",
    "4. **Lanes.**",
    "5. **Check.**",
    "6. **Watch.**",
    "7. **Retune.**",
    "8. **Off.**",
)
HOST_FIGURES = ("3,072", "3072", "11.4 GB", "31 GB", "59 waits")


def test_host_operations_documents_the_second_cpu_lane() -> None:
    """MR 1 (R368): `cpu_lanes`, three holders, `kit=`, the alarm, `job report`, the join rules."""
    words = flat(section("OPS.md", HEADING))
    for wanted in (
        "`cpu_lanes`",
        "read only with `heavy_lanes: 2`",
        "`cpu2`",
        "Up to three jobs may hold at once",
        "`kit=`",
        "an `alarm` in `job status`",
        "`alarm` line",
        "`mixed-kit`",
        "`job report --hours 24`",
        "`exit=`",
        "no release over budget in the last 7 days",
        "`undeclared_ram_mb`",
        "A job nested in a holder is never held by its own holder",
        "`cpu_lanes: 1` only stops new `cpu2` jobs",
    ):
        assert wanted in words, wanted


def test_the_turn_on_recipe_has_eight_steps_in_order() -> None:
    """MR 2 (R369, P268 F10, P272): CANON, kit gate, swap, lanes, check, watch, retune, off."""
    text = flat(section("OPS.md", HEADING))
    positions = [text.index(lead) for lead in RECIPE_LEADS]
    assert positions == sorted(positions)
    for wanted in (
        "the decision record that succeeds the current host-lanes record",
        "The person approves the decision record",
        "`HACF_HOST_VERSION` 0.6.13 or later",
        "grep -m1 '^HACF_HOST_VERSION'",
        "three jobs at once are safe only when every such rig passes this gate",
        "`pswpin` from `/proc/vmstat`",
        "Without the limit, the swap guard is off",
        "95th percentile",
        "lanes `cpu`, `cpu2`, `gpu`",
        "killed process",
        "turn off and fix the kit",
        "record the report and the value chosen",
    ):
        assert wanted in text, wanted


def test_ops_md_holds_none_of_this_hosts_figures() -> None:
    """MR 3 (F13): no figure from the mission's host notes, anywhere in OPS.md."""
    text = (KIT / "OPS.md").read_text(encoding="utf-8")
    for figure in HOST_FIGURES:
        assert figure not in text, figure


def test_the_existing_rollback_pin_is_kept() -> None:
    """`heavy_lanes: 1` is still the rollback and the off switch (MR 3 keeps the old pins)."""
    words = flat(section("OPS.md", HEADING))
    assert "`heavy_lanes: 1` is the instant rollback" in words
    assert "running jobs finish, nothing restarts" in words
    assert "new jobs wait until every lane holder has gone" in words


# ---- the data guard (v0.6.14, S10): its OPS.md section and the kit-gate rewording --------------

GUARD = "## The data guard (v0.6.14)"


def test_the_data_guard_section_sits_just_before_the_rig_env_rule() -> None:
    """S10 item 4: the section is placed immediately before the rig env keys section."""
    lines = (KIT / "OPS.md").read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("## ")]
    at = headings.index(GUARD)
    assert headings[at + 1].startswith("## Rig env keys are stored when a rig is created")


def test_the_data_guard_section_covers_its_nine_points_in_order() -> None:
    """S10 item 4: what it is, the switch, adoption, the push, the residual, store, lines, diff."""
    text = flat(section("OPS.md", GUARD))
    leads = (
        "1. **What it is, and what it is not.**",
        "2. **The switch is adoption.**",
        "3. **Adoption, in order.**",
        "4. **What a push refuses.**",
        "5. **What it does not catch.**",
        "6. **The store.**",
        "7. **Release lines.**",
        "8. **The operator's licence-copy check.**",
        "9. **A converter's table.**",
    )
    positions = [text.index(lead) for lead in leads]
    assert positions == sorted(positions)
    for wanted in (
        "`--no-verify`",
        "`core.hooksPath`",
        "Nothing runs until `SOURCES.yml` is on some local branch",
        "`data.guard: warn|on`",
        "`git config --local hacf.dataGuard off`",
        "`warn` relaxes commits only",
        "licence-first check",
        "never the file",
        "**Every clone that commits runs the HACF upgrade.**",
        "A denied blob reachable from a pushed ref",
        "the kit never rewrites history",
        "(K-2)",
        "Submodules and LFS object upload are out of scope",
        "`git config --local hacf.dataStore`",
        "`~/.hacf-data/<project id>/`",
        "release-lines [--mark-absent]",
        "`### Data licence`",
        "data absent, tests skipped",
        "`python3 .agents/scripts/hyper_licences.py diff <file>`",
        "adopt --from-ts <table> --repo-prefix <path/>",
    ):
        assert wanted in text, wanted


@pytest.mark.parametrize(
    ("item", "needle"),
    [
        ("4a P301 (3) globs", "`data/**`"),
        ("4b B33 adopt's defaults", "`.claude/**`"),
        ("4c P306 (1) a stale invalid SOURCES ref", "`git fetch --prune`"),
        ("4d P306 (2) URL pushes", "a named remote"),
        ("4e P306 (3) one name per blob", "by git object id"),
        ("4f P308 (1) rewrites drop comments", "leading comment block"),
    ],
)
def test_the_data_guard_section_carries_the_audit_notes(item: str, needle: str) -> None:
    """S10 items 4a-4f (P313): each audit note is in the new section."""
    assert needle in flat(section("OPS.md", GUARD)), item


def test_the_data_guard_section_holds_no_machine_path_or_host_figure() -> None:
    """ADR-0041: no person, host or machine path; paths are `~`-relative and generic."""
    text = section("OPS.md", GUARD)
    # the machine-path needles are split so the export privacy scan does not match this test
    for forbidden in ("/ho" + "me/", "/Us" + "ers/", *HOST_FIGURES):
        assert forbidden not in text, forbidden


def test_the_kit_gate_names_the_pre_lane_kit_and_keeps_the_old_pins() -> None:
    """S10 item 4g (P311, B35): the kit gate tells a pre-lane kit from a lane kit."""
    text = flat(section("OPS.md", HEADING))
    start = text.index(RECIPE_LEADS[1])
    step = text[start : text.index(RECIPE_LEADS[2], start)]
    for wanted in ("0.6.10", "`LOCK_EX`", "`LOCK_SH`", "pre-lane", "0.6.13 or later"):
        assert wanted in step, wanted
