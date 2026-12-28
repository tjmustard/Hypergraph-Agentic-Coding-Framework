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
- v0.6.16: data-guard records for restricted files that are already published, adoption decided by schema, a Git LFS rule, the lore supersede verb, job status that names the runs-alone rule, kept refs for proof commits, and OpenRig 0.7.32 accepted
- v0.6.17: landing work by pull request for one team (ledger and lore writes on a branch travel as change files; `hyper_pr.py` opens, lands, carries lore and checks; HACF never pushes main), and new README images
- v0.6.18: checks before landing, each off in a project until it is turned on (a credential scan, a home-path check on commits, dependency licences, a migration lint, and exit codes in proofs checked against the job log), a check that every user story of a mission has a slice, four pull-request fixes, and, in HACF's own gates, a security lint, a tree scan for credentials and a software bill of materials
  The check that every user story has a slice: idea and approach by Zbigniew Sobiecki (https://github.com/zbigniewsobiecki).
- v0.6.19: a lore librarian (a skill that sorts the lore after each release into a report and a curated review page, one tap per record, and writes no lore), OpenRig 0.8.0 accepted, the lead's context warning at 300,000 tokens that fires again after a compaction, and fixes to the data guard, story coverage and HACF's own tests
- v0.6.20: OpenRig 0.8.3 and 0.8.4 accepted, a seat's launch line judged on every accepted OpenRig version from 0.7.21, a quickstart for the team kit, and fixes to the release check's librarian step, the audit seat's compaction rules and the upgrade copy test

## Planned

- v0.6.21: fairer host scheduling (a hold after a memory overrun that is scaled to the overrun, ends early after clean jobs, holds a free lane only after a wait, and can be lifted by the operator) and more tests at once (CPU use measured per job, and an opt-in CPU share per job, off by default)
- v0.6.22: several teams on one machine, support for commits made without HACF, signed land commits, teams on different machines, and the first part of organization mode (named approvers sign, not one person)
- v0.6.23: the rest of organization mode: server-side checks, and setup docs for each git host; and review lenses on each pull request (a security lens and a licence lens, run by the team's own audit seat on this machine, not in CI; the person posts any comment)
- v0.6.24: containment: the commands a seat runs for tests and builds run in a box (no network, other folders hidden), a switch that cuts one seat off pushing, the network or writing while it runs and gives it back, and a throwaway preview of a pull request that uses test data only
- v0.7.0: planning and testing driven by the code graph, with one risk tier
  - This starts later than planned, because the four versions above now come first. They were about 30 to 40 slices of work when they were counted (a slice is one small change, built and audited on its own); the review lenses and containment add about 12 more, and the host scheduling and test throughput version about 6. That is an estimate, not a date.
  - Legacy flat MiniPRDs are no longer read (no earlier than 2027-01-31).
- v0.7.1: the rest of the earlier v0.7.0 list (planned, not scheduled)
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
  - Running a failed project again from an export another project marked used.
  - An `apply-review` mapping for retire or review.
  - `review-check` refusing a `warrant_source` of `none` with a warrant present.
  - Running `hyper_firewall.py check` from `dev/scripts/check.sh`.
  - Repeating the `--lang` notice while a detected project language `none` is sticky.
  - `--files=python-rules` on an older install without a full upgrade first.
  - Node rule targets in the README's `--files` table.
  - Holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
  - Refusing a job beside a running job that must run alone.
  - Team seats on the `agy` harness.
  - Cost telemetry: a price source for each model, and the run times of engine sessions. Both are recorded when a second model provider is added.
  - Subscription-aware role routing: a planner reads each model subscription's weekly allowance and when it resets, and proposes which provider fills which seat role, so one subscription is not used up while another sits idle. Code is always reviewed by a model from a different provider than the one that wrote it, and no seat changes provider in the middle of a job. It needs seats on a second harness first (Pi or Codex). Idea and approach: Zbigniew Sobiecki (https://github.com/zbigniewsobiecki).
  - A new diagram banner for the README: in the current one the text is cut off at the right edge.
  - Carried from v0.6.16. Each goes into a version when it fits without delaying that version:
    - The push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
    - The installer writing a kit hook through a symlinked hook file.
    - A test of the Git LFS push notice with several pushed branches.
    - The spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
    - A check that fails when the rendered agent permission rules are out of date.
    - The README kit's image steps: a transparent icon, and a pick, change and approve loop.
    - A push by URL after `SOURCES.yml` was deleted and re-added.
    - The auditor filling a slice proof's residue section at each pass.
    - Many component ledger descriptions are near the size limit, some nodes list no inputs or outputs, and one component is not resolved cleanly in the code graph.
    - A consolidated node nested in another hiding its own members on the review page.
    - The remote review page proposing rounds for a batch over 500 characters.
    - The review pages at a phone's width, and the raw project path as the terminal page's heading.
    - The tag on a question for the person being fixed text in the shipped guidance.
    - An idle point that drains the queue and does not quiesce it.
    - `slice create --order` appending out of order, which the lint does not report.
    - Proof of the restore order after a compaction.
    - The on-demand walk under a home folder that is a repository.
    - Heavy processes started outside the scheduler, which it cannot see.
    - The context guard's daily repeat of "cannot attribute" for an attributed idle seat.
    - The compact record shared by two rig spec copies with one rig name, and the record a failed rename leaves.
  - Carried from v0.6.17. Each goes into a version when it fits without delaying that version:
    - A branch name that is not valid UTF-8 ending a ledger write in a traceback when change files are on.
    - The ledger accepting a node id that ends in a line break.
    - With change files on, a lore proposal whose `--supersedes` names a record that does not exist being accepted.
    - Ledger writes counting only valid change files, or naming the stray file, when a file that is not a change file is in `.agents/ledger/changes/`.
  - Carried from v0.6.18. Each goes into a version when it fits without delaying that version:
    - The remote runner's pre-ship scan reading the home-folder roots from `hyper_scans.py`.
  - Carried from v0.6.19. Each goes into a version when it fits without delaying that version:
    - Test repositories in the pull-request tests whose commits get a different id on each run.
    - The gate hook not asking when a command only mentions the lore script in text, such as a `rig queue` body.
    - The data guard's commit check keeping a carriage return in a file name.
  - Carried from v0.6.20. Each goes into a version when it fits without delaying that version:
    - The data guard's `adopt` hint for `guard: on` without quotes.
    - The lore librarian skill's `rewrite:` line for an inaccurate record.
