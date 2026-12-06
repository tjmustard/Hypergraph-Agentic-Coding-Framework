# Roadmap

What HACF has released and what is planned. [CHANGELOG.md](../CHANGELOG.md) has the full record of
each release.

## Built

- v0.0.1–v0.5.8: the first releases: the five-stage pipeline and its deterministic scripts, support for more IDEs, the first parallel workflow engine and the installer
  Agent compatibility: Claude Code, Gemini CLI / Antigravity, Windsurf, Cursor, Cline, Roo Code,
  GitHub Copilot (via AGENTS.md), Zed (via AGENTS.md).
- v0.5.9: date-only file names for process and handoff documents
- v0.6.0: missions and slices, lore and the CANON gate, ledger v2, the optional code graph, the sandboxed workflow engine, managed-block installer
- v0.6.1: the OpenRig team spec (`--rig`); OpenRig 0.6.13 and 0.7.16 accepted
- v0.6.2: the OpenRig contract file and range probe; OpenRig 0.7.21 accepted
- v0.6.3: the left-out tests and normalised recorded fixtures return to the public repository
- v0.6.4: the OpenRig team's per-role context caps, guard and checkpoints, startup trim, context telemetry, the two-line commit footer, the team view layout, and the confidence and lore-capture lint gates
- v0.6.5: the upgrade path for an existing team (seat-config plan/apply/restore, the saved installer copy and the kept pin, the `.mcp.json` entry following the recorded install method), a per-project code-graph runtime for HACF's own runs with `index --if-stale`, the working-tree privacy scan, and the upgrade copy test
- v0.6.6: the per-seat config format (`seat-config.yml` defaults, your own `overrides.yml`), seat-config-upgrade printing each seat's model commands with an Opus revert, tiered models for the seats that held, the H5 cost and token telemetry, and the KI-3, K10, D2, KI-6 and K9 fixes
- v0.6.7: per-seat config v2 (`tools`, `skills`, `instructions`, `harness`, `routing`) with six presets and upgrade apply lines, the `progress-report.py` and `herdr-view.py` tools, OpenRig 0.7.23 accepted, the export gate's OpenRig contract step, a daily watcher with a self-test, upgrade requests and an outbox, the compat harness step, and fixes to the progress report, seat config, the watcher and compat runs
- v0.6.8: host operations (`hacf-host.py`: the heavy-job scheduler, slice boundaries, pause, resume, park and restore, opt-in auto-park that is off by default, the idle point and the cross-rig status view), OpenRig 0.7.24 accepted, the dev-only test rig, host sweep and advisor experiment kit, and fixes to job-run signals, compat runs, the watcher, kit lookup, restore checks and auto-park's grace
  After this release HACF was paused while later versions were planned.
- v0.6.9: the README standard (`hyper_readme.py check`, `/hyper-readme-kit`), safety guards (the lore origin gate, stricter git hooks, a grant lint, seat-rule merging, never-read denies, per-role git ban lists), procedural bulk lore approval, language-aware rules, OpenRig 0.7.26 accepted, and fixes to the park re-check and the host log
- v0.6.10: rig state continuity (`hacf-state.py`), two-lane heavy-job scheduling with memory and GPU measurement (off by default), the opt-in README kit and other kit fixes, and fixes to the watcher and context guard
- v0.6.11: remote CPU test runners (`job run --runner`, the pre-ship scan, the runner entry, `runner check`, local fallback, and `check.sh` on macOS)

## Planned

- v0.6.12: context compaction, a dirty-tree guard and lore consolidation
  - The component ledger: descriptions close to the size limit, nodes with no inputs or outputs, and one unmapped gate-text test file.
  - The README template's citation placeholder as part of `hyper-init`'s interview.
  - A script check that a DOI cited by a Planned item moved with it to Built.
  - The lore gate hook accepting more harmless `git` command forms, and stricter parsing of the never-read file.
  - The context guard's alert wording for a seat last sampled before its launch, and a test of its no-sample check failure path.
  - A test that replays the OpenRig watcher accepting a new version within the same run.
  - The OpenRig watcher saying so when it cannot read the status-line wrapper.
  - A remote job's results directory refused when it lies inside a development copy of the repository.
  - `check.sh` ported to macOS for the GNU-only `find -printf`, `realpath -m` and `stat -f -c`.
  - The README's math citation, a defect reported from a running project.
  - A lore note blocked under bypass permissions, reported from a running project.
  - The scribe's `proof/` folder against the mission-close lint, reported from a running project.
  - `seat-config-upgrade.py` keeping a locally edited `OPS.md` instead of replacing it.
  - The context guard's cause line for samples written to `<folder>.json`.
  - Remote placement and `runner check` noticing that a cached block was lifted early.
  - Refusing remote placement when `remote:` has a problem, not only reporting it in `config check`.
- v0.7.0: the v0.7 series (planned, not scheduled)
  - Legacy flat MiniPRDs are no longer read (no earlier than 2027-01-31).
  - Path-protection hook delivered at the seat layer (needs an OpenRig seat-level hook capability).
  - A commit wrapper that refuses a non-conforming commit.
  - The `commit-msg` hook refusing a commit (today it never refuses one).
  - An operator-gate run generator.
  - A project privacy scan.
  - Generalised mission-close records.
  - The installer installs its hooks into a shared hook directory.
  - Never-read rule rendering for Codex seats.

Not scheduled (no version is promised):

  - Agent compatibility: Aider.
  - Agent compatibility: Continue.dev.
  - Deferred, unplanned: KI-1, KI-2, KI-4, KI-5, K11, `symbol_impact --include-tests`, the
    `.mcp.json` `env` block for the code-graph daemon, and the shared uv caches.
  - Removing a recorded `ask` rule through `seat-rules.py --merge-from`.
  - A compat capture for the pinned copy of OpenRig's own launch asks.
  - A `--role` on `seat-rules.py --check --merge-from`.
  - Running a failed project again from an export another project marked used.
  - The documents that list only the five single-node gated verbs count `apply-review`.
  - An `apply-review` mapping for retire or review.
  - `review-check` refusing a `warrant_source` of `none` with a warrant present.
  - Running `hyper_firewall.py check` from `dev/scripts/check.sh`.
  - Repeating the `--lang` notice while a detected project language `none` is sticky.
  - `--files=python-rules` on an older install without a full upgrade first.
  - Node rule targets in the README's `--files` table.
