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
- v0.6.12: lore approval from a phone (single node and batch), drafted warrants, lore consolidation, the per-seat dirty-tree guard, per-seat Compact instructions, and the carried fixes
- v0.6.13: a second CPU heavy lane (off by default), co-holders admitted on measured RAM, the kit check and the operator's job report, and fixes to two-lane admission and nested jobs
- v0.6.14: a data-licence guard a project adopts (SOURCES.yml, commit and push checks by git object id, a private store, data-licence lines in the release notes), one safe-licence list with BSL-1.0 (Boost), and three carried fixes
- v0.6.15: OpenRig 0.7.31 accepted, and the remote lore review page finds the kit's scanner, names no project and takes `--exclude`

## Planned

- v0.6.16: the lore approval back-link and the items carried from v0.6.15
  - Carried: a data-guard record for restricted data published before adoption that is kept and not rewritten.
  - Carried: the heavy-job status naming the rule that holds a job, not only the resource.
  - Carried: approving a record that an approved record already supersedes sets its back-link, and a retired record can be marked superseded by an approved one (with a decision record).
  - Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
  - Carried: the bootstrap gate script reading the lore validate notice as a difference.
  - Carried: adoption decided by the schema line of `SOURCES.yml`, not by its name.
  - Carried: the upgrade keeping a Git LFS `pre-push` hook's uploads, or reporting that it replaced one.
  - Carried: the stale-hooks message naming the command that refreshes a clone's hooks.
  - Carried: the review of the code-graph resolution component's ledger description.
  - Carried: the auditor filling a slice proof's residue section at each pass.
  - Carried: many component ledger descriptions are near the size limit, some nodes list no inputs or outputs, and one component is not resolved cleanly in the code graph.
  - Carried: a consolidated node nested in another hiding its own members on the review page.
  - Carried: the remote review page proposing rounds for a batch over 500 characters.
  - Carried: the review pages at a phone's width, and the raw project path as the terminal page's heading.
  - Carried: the tag on a question for the person being fixed text in the shipped guidance.
  - Carried: an idle point that drains the queue and does not quiesce it.
  - Carried: `slice create --order` appending out of order, which the lint does not report.
  - Carried: proof of the restore order after a compaction.
  - Carried: the on-demand walk under a home folder that is a repository.
  - Carried: heavy processes started outside the scheduler, which it cannot see.
  - Carried: the context guard's daily repeat of "cannot attribute" for an attributed idle seat.
  - Carried: the compact record shared by two rig spec copies with one rig name, and the record a failed rename leaves.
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
