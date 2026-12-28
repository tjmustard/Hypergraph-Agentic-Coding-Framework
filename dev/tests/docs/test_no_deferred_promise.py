"""No document promises a version for an item v0.6.6 to v0.6.20 deferred (OPR.0.6.6.1 to .20.1).

The README and the CHANGELOG's `[Unreleased]` and `[0.6.20]` to `[0.6.6]` sections may name a
deferred item but never pair one with a `v0.6.` or `v0.7.` version as a target.
A "line" here is one bullet (a bullet and its wrapped continuation lines). Released sections
(`[0.6.5]` and older) are history and are not scanned. `docs/ROADMAP.md` is deliberately not
scanned either: it is the one file where a planned item is listed under a version, which the
README standard requires. Stdlib only; reads files, writes nothing.
"""

from __future__ import annotations

import re

from conftest import REPO_ROOT

README = REPO_ROOT / "README.md"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"

DEFERRED = (
    re.compile(r"\bKI-[1245]\b"),
    re.compile(r"\bK11\b"),
    re.compile(r"symbol_impact --include-tests"),
    re.compile(r"`\.mcp\.json` `env` block"),
    re.compile(r"shared uv caches", re.IGNORECASE),
    re.compile(r"community harness", re.IGNORECASE),
    re.compile(r"harness: agy"),
    re.compile(r"no `PROGRESS\.md`"),  # the progress report's "tracked" rule (OPR.99.0.15.7)
    # v0.6.8's deferrals (OPR.0.6.8.1); each matches the deferral's own words, not the feature's.
    re.compile(r"old-client queue gap", re.IGNORECASE),  # R190 (OPR.99.0.16.3)
    re.compile(r"[Aa]uto-park is off by default|[Ll]ive auto-park"),  # R181, R195 (.16.11)
    re.compile(r"best-effort snapshots"),  # the OpenRig gaps U1-U4 (OPR.99.0.16.11)
    re.compile(r"dry-run trial"),  # the grace fix's second dry run (OPR.99.0.16.18)
    re.compile(r"0\.7\.24 has not been run live"),  # OPR.99.0.16.18
    re.compile(r"closing of its open queue rows|row closing"),  # P109 (OPR.99.0.16.18)
    re.compile(r"`lastActivityAt` again|grace is not re-read"),  # OPR.99.0.16.18
    re.compile(r"stopped rig (that has|with) no HACF record"),  # P94 (OPR.99.0.16.11)
    re.compile(r"[Mm]anual park (or|and) restore"),  # P86 (OPR.99.0.16.8)
    re.compile(r"park conditions"),  # P106 (OPR.99.0.16.11)
    re.compile(r"straight to the `job run` process"),  # P89 (OPR.99.0.16.9)
    re.compile(r"host scripts outside HACF"),  # R192 (OPR.99.0.16.11)
    re.compile(r"advisor experiment's run"),  # R224 (OPR.99.0.16.13)
    # v0.6.9's deferrals (OPR.0.6.9.2); each matches the deferral's own words.
    re.compile(r"[Rr]emoving a recorded `ask` rule"),  # P140
    re.compile(r"pinned copy (in|of)\b"),
    re.compile(r"`(seat-rules\.py )?--check --merge-from`"),
    re.compile(r"(another project )?marked (it )?used"),  # P141
    re.compile(r"five single-node gated verbs"),
    re.compile(r"mapping for retire or review"),  # P141 D
    re.compile(r"`warrant_source` (is|of) `none`"),  # P152
    re.compile(r"`hyper_firewall\.py check`"),  # P149
    re.compile(r"language `none` is sticky"),
    re.compile(r"`--files=python-rules`"),
    re.compile(r"README's `--files` table"),
    # v0.6.10's deferrals and carried items (OPR.0.6.10.1)
    re.compile(r"in `sync` it is untested"),  # V9
    re.compile(r"[Nn]ot yet observed live|not been observed on a real workload"),  # V16, V37, V66
    re.compile(r"until every rig on the host\s+has upgraded"),  # V20
    re.compile(r"`ps` fallback and the macOS path are untested"),  # V27, V36, V65
    re.compile(r"ledger descriptions are close to the size limit"),  # V39, V46
    re.compile(r"citation placeholder is not part of"),  # V45
    re.compile(r"no script checks that a DOI"),  # V47
    re.compile(r"refuses some harmless `git` command forms"),  # V48
    re.compile(r"alert says it does not cap the listed seats"),  # V49, V50
    re.compile(r"no test replays the OpenRig watcher"),  # V51
    re.compile(r"wrapper\s+names no collector path instead of"),  # V52
    # v0.6.11's deferrals and carried items (OPR.0.6.11.1)
    re.compile(r"do not see a job running on a remote runner"),  # U1
    re.compile(r"commit and tag messages of the published history"),  # U2
    re.compile(r"no job has run on a real runner yet"),  # U4
    re.compile(r"tested only against fake block files"),  # U5
    re.compile(r"honours `export-ignore`"),  # U10
    re.compile(r"SIGKILL of the runner entry itself"),  # U11
    re.compile(r"follows the payload's `\.gitignore`"),  # U12
    re.compile(r"by case-folded name only"),  # U13 residual
    re.compile(r"stops reading a remote job's output"),  # U19
    re.compile(r"GNU-only `find -printf`"),  # U23
    re.compile(r"checked against Python 3\.9 by syntax only"),  # U24
    re.compile(r"locally edited `OPS\.md`"),  # U32
    re.compile(r"cause line (says|for samples)"),  # U33
    re.compile(r"applied to no test"),  # U34
    re.compile(r"cached `blocked_until`|cached block was lifted early"),  # U35
    re.compile(r"TOML fallback reads only"),  # U36
    re.compile(r"whose `origin` is not the published repository"),  # U39
    re.compile(r"development copy\s+of the repository"),  # U18
    re.compile(r"README's math citation"),  # U31
    re.compile(r"lore note\s+blocked under bypass"),  # U31
    re.compile(r"`proof/` folder against the mission-close"),  # U31
    re.compile(r"not refused when `remote:` has a problem"),  # U37
    re.compile(r"runs a rig spec that carries the measured GPU check"),  # V20's new wording
    # v0.6.12's deferrals and carried items (OPR.0.6.12.1)
    re.compile(r"near the size limit|descriptions are near"),  # U1
    re.compile(r"covers a range of versions for a DOI"),  # U3
    re.compile(r"BSD-like fakes only"),  # U9
    re.compile(r"gets none of this release's OPS text"),  # U11
    re.compile(r"honour a cached block time"),  # U13
    re.compile(r"hid(es|ing) its own members"),  # U21
    re.compile(r"propos(es no|ing) rounds"),  # U22
    re.compile(r"raw project path"),  # U23
    re.compile(r"fixed text in the shipped guidance"),  # U24
    re.compile(r"does not quiesce"),  # U25
    re.compile(r"`slice create --order` append"),  # U26
    re.compile(r"restore(s itself| order) after a compaction"),  # U27
    re.compile(r"on-demand walk"),  # U28
    re.compile(r"started outside the scheduler"),  # U29
    re.compile(r"repeat(s)? (of )?.{0,12}cannot attribute|alert can repeat daily"),  # U30
    re.compile(r"have not run on a live seat"),  # U31
    re.compile(r"launch line is judged only"),  # U32
    re.compile(r"compact record"),  # U33
    re.compile(r"adds the system-prompt key only"),  # U34
    re.compile(r"refuses leaves its single-use"),  # U35
    # v0.6.13's deferrals and carried items (OPR.0.6.13.1)
    re.compile(r"older kit's CPU job queues behind its ticket"),  # U1
    re.compile(r"older kit's `--gpu` job can join beside"),  # U2
    re.compile(r"first run over its declared memory is not caught"),  # U3
    re.compile(r"lanes are off by default and have not been observed"),  # U4
    re.compile(r"per-seat relaunch does not deliver"),  # U21
    re.compile(r"compat test that pins the baseline count"),  # U18
    re.compile(r"copy test's compaction verdict"),  # U19
    re.compile(r"migration hint and detect"),  # U20
    # v0.6.14's deferrals and carried items (OPR.0.6.14.1)
    re.compile(r"one path per file, so a file committed under both"),  # Known issue
    re.compile(r"submodules and Git LFS object uploads are not guarded"),
    re.compile(r"A clone without HACF's hooks, `--no-verify`"),
    re.compile(r"push by URL is refused"),
    re.compile(r"stale remote-tracking branch blocks pushes"),
    re.compile(r"drop every comment except its leading block"),
    re.compile(r"no project has adopted it yet"),
    re.compile(r"already tracks its own `SOURCES\.yml`"),
    re.compile(r"pushes then upload no LFS objects"),
    re.compile(r"already supersedes leaves it approved without a back-link"),
    re.compile(r"approving a record that an approved record already supersedes sets"),  # Carried
    re.compile(r"a push by URL after `SOURCES\.yml` was deleted"),
    re.compile(r"bootstrap gate script reading"),
    re.compile(r"adoption decided by the schema line"),
    re.compile(r"the upgrade keeping a Git LFS"),
    re.compile(r"stale-hooks message naming the command"),
    re.compile(r"code-graph resolution component's ledger description"),
    re.compile(r"auditor filling a slice proof's residue"),
    # v0.6.15's deferrals and carried items (OPR.0.6.15.1)
    re.compile(r"bare id of a node left off with `--exclude`"),  # Known issue
    re.compile(r"shows node text as written"),
    re.compile(r"on 0\.7\.31, the newest accepted version"),
    re.compile(r"restricted data published before adoption"),  # Carried
    re.compile(r"rule that holds a job, not only the resource"),
    # v0.6.16's deferrals and carried items (OPR.0.6.16.1)
    re.compile(r"remove that file or its schema unseen"),  # Known issue
    re.compile(r"may still join beside it"),
    re.compile(r"a file in `\.git/hooks` is a symlink"),
    re.compile(r"seeing the removal of `SOURCES\.yml` or its schema"),  # Carried
    re.compile(r"kit hook through a symlinked hook file"),
    re.compile(r"LFS push notice with several pushed branches"),
    re.compile(r"impossible date in a proof header"),
    re.compile(r"rendered agent permission rules are out of date"),
    re.compile(r"README kit's image steps"),
    re.compile(r"holding back other jobs as soon as", re.IGNORECASE),
    re.compile(r"refusing a job beside a running job", re.IGNORECASE),
    re.compile(r"team seats on the `agy` harness", re.IGNORECASE),
    # v0.6.17's deferrals and carried items (OPR.0.6.17.1)
    re.compile(r"revert of a landed pull request"),  # Known issue
    re.compile(r"only one clone lands"),
    re.compile(r"each `hacf/pr/` branch is created on the host"),
    re.compile(r"typed password or passphrase"),
    re.compile(r"symbolic link to a missing branch"),
    re.compile(r"`landed \(merged\)` line"),
    re.compile(r"put by hand under `\.agents/ledger/changes/`"),
    re.compile(r"override that a seat committed"),  # Carried
    re.compile(r"pins each row's commands"),
    re.compile(r"each earlier landed branch once"),
    re.compile(r"push as `hacf/pr/lore`"),
    re.compile(r"not valid UTF-8 ending a ledger write"),
    re.compile(r"node id that ends in a line break"),
    re.compile(r"`--supersedes` names a record that does not exist"),
    re.compile(r"naming the stray file"),
    # v0.6.18's deferrals and carried items (OPR.0.6.18.1)
    re.compile(r"looks up known vulnerabilities"),  # Known issue
    re.compile(r"not a general secret scanner"),
    re.compile(r"ships no CI template"),
    re.compile(r"does not see file names, commit messages"),
    re.compile(r"keeps its own copy of the home-folder roots"),
    re.compile(r"PyYAML that the installer installs"),
    re.compile(r"does not prove that a run happened"),
    re.compile(r"can still make one count"),
    re.compile(r"tracked path that holds a line break other than a newline"),
    re.compile(r"`## Covers` line of only a comma"),
    re.compile(r"reading the home-folder roots from"),  # Carried
    re.compile(r"host-lanes test that sometimes fails"),
    re.compile(r"different id on each run"),
    re.compile(r"every way the code can build a path"),
    re.compile(r"names the lore script, even as a plain argument"),  # Known issue
    re.compile(r"matching only a command that runs the lore script"),  # Carried
    # v0.6.19's deferrals and carried items (OPR.0.6.19.1)
    re.compile(r"names the lore script in text it cannot clear"),  # Known issue
    re.compile(r"idle compaction \(from about 200,000 tokens"),
    re.compile(r"waits until the rotation reaches it"),
    re.compile(r"sorting has run on test fixtures only"),
    re.compile(r"leaves that record PROPOSED"),
    re.compile(r"carriage return in a file name as a newline"),
    re.compile(r"only mentions the lore script in text"),  # Carried
    re.compile(r"keeping a carriage return in a file name"),
    re.compile(r"push walk has been timed on a synthetic repository only"),  # Known issue, reworded
    # v0.6.20's deferrals and carried items (OPR.0.6.20.1)
    re.compile(r"however small the overrun"),  # Known issue
    re.compile(r"`guard: on` written without quotes"),
    re.compile(r"a `rewrite:` line; written as its own key"),
    re.compile(r"the over-budget hold: its length whatever the overrun"),  # Carried
    re.compile(r"hint for `guard: on` without quotes"),
    re.compile(r"skill's `rewrite:` line for an inaccurate record"),
)
TARGET = re.compile(r"\bv0\.[67]\.\d+")


def _bullets(text: str) -> list[str]:
    """Split text into bullets: a line starting with `- ` opens one, a blank line closes it."""
    out: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.startswith("- ") or not line.strip():
            if current:
                out.append(" ".join(current))
            current = [line.strip()] if line.strip() else []
        elif current:
            current.append(line.strip())
        else:
            current = [line.strip()]
    if current:
        out.append(" ".join(current))
    return out


def _changelog_sections() -> str:
    """The `[Unreleased]` and `[0.6.20]` to `[0.6.6]` sections of the CHANGELOG."""
    text = CHANGELOG.read_text(encoding="utf-8")
    start = text.index("## [Unreleased]")
    end = text.index("## [0.6.5]")
    section = text[start:end]
    assert all(
        f"## [0.6.{n}]" in section for n in (20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6)
    )
    return section


def _offenders(text: str) -> list[str]:
    """The bullets that pair a deferred item with a version target."""
    return [
        bullet[:120]
        for bullet in _bullets(text)
        if any(p.search(bullet) for p in DEFERRED) and TARGET.search(bullet)
    ]


def test_readme_pairs_no_deferred_item_with_a_version() -> None:
    """README.md promises no version for a deferred item."""
    assert _offenders(README.read_text(encoding="utf-8")) == []


def test_changelog_unreleased_to_0_6_6_pair_no_deferred_item_with_a_version() -> None:
    """The CHANGELOG sections since v0.6.6 promise no version for a deferred item."""
    assert _offenders(_changelog_sections()) == []


def test_the_scan_finds_a_promise_when_one_is_written() -> None:
    """Control: a bullet that promises a deferred item for a version is caught."""
    assert _offenders("- Scheduled for v0.6.7: K11 and the shared uv caches.\n")
    assert _offenders("- KI-1 is planned for v0.7.0.\n")
    assert not _offenders("- KI-1 is deferred, unplanned.\n")
