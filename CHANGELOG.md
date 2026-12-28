# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.20] - 2026-12-28

### Added
- OpenRig 0.8.4 is accepted by the person: its compat baseline (no help, watched or harness change against 0.8.3) and HACF's npx download target 0.8.4; a 0.8.3, 0.8.0 or 0.7.x rig is called as before.
- OpenRig 0.8.3 is accepted by the person: its compat baseline (one watched change against 0.8.0, the mission manifest template's new id line, which HACF neither writes nor reads); a 0.8.0 or 0.7.x rig is called as before.
- The team kit's `QUICKSTART.md`: what the hacf team is, that its seats run with permission prompts off, and how to start, stop and clean up a team; `rig.yaml` names it first among the spec's docs.

### Fixed
- `hyper_readme.py check --release`: the previous release's lore librarian report is asked for only once the project kept a report for that release or an earlier one, so a project's first report asks for none before it.
- The audit seat's compaction rules forbid only `--apply` to `hypergraph_updater.py` and point to the audit guidance's Phase 3, which runs it without `--apply`; they no longer forbid that run.
- The upgrade copy test's seat check names a seat whose role is not in `roles.yml` as not managed by HACF and no longer fails on it; a seat skipped for any other reason still fails it.
- Compaction detection judges a seat's launch line on every accepted OpenRig version from 0.7.21 to 0.8.4, so the K key no longer reads review for that reason alone; any other version still does.
- HACF's own tests: the release check's tests also catch a list of kept librarian reports that counts `.md` files.

### Known issues
- Host operations: a rig whose heavy job went over its memory budget runs its heavy jobs alone for 7 days, however small the overrun, and nothing lifts the hold sooner; with two lanes on, while its job waits at the head of the order both lanes are held, so a job that would fit the free lane waits too.
- Data guard: `adopt` says to switch the guard to on; `guard: on` written without quotes in `.agents/local/hacf.yml` is read as true, and the commit hook then refuses every commit, saying `data.guard` must be warn or on. Write `guard: "on"`.
- Lore librarian: the skill tells a subagent to give an inaccurate record's `wait` a `rewrite:` line; written as its own key, it makes `report` refuse the verdict file. Put the rewrite inside `missing`.
- Hooks: the gate hook asks before a shell command that names the lore script in text it cannot clear, such as the `--body` of a `rig queue` call, or after a part of the command it does not know; write such text to a file and pass `--body-file`. Plain `git add` and `git commit` that name the lore script do not ask.
- hacf rig: an idle compaction (from about 200,000 tokens by default) can still come before the lead's 300,000-token warning; the lead keeps its state block current.
- Lore librarian: by default a pass re-reads a record only when it names a function, class, shell function or heading the release changed, or quotes an identifier on a changed line, plus a rotation of 20 records; a claim made false through a file the record does not anchor waits until the rotation reaches it. `plan --selector files` (or `librarian.selector: files`) and `plan --full` read more.
- Lore: on the librarian's page, approving a record that supersedes a PROPOSED record leaves that record PROPOSED (a consolidated record's members excepted); the page says so, and you reject it on a later page.
- Data guard: the commit check reads a carriage return in a file name as a newline; whether a path or glob in `SOURCES.yml` can then miss that file has not been tested.
- Checks: nothing looks up known vulnerabilities in dependencies; `hyper_scans.py licences` judges licences only.
- Checks: the secret scan knows HACF's own list of credential shapes, each taken from its issuer's published format. It is not a general secret scanner, and a credential in any other format is not found.
- Checks: HACF ships no CI template. Each check runs on your machine: in the commit hook, in `hyper_pr.py check`, or in HACF's own `check.sh` and release gate.
- Checks: the commit check for this machine's home path reads added lines only. It does not see file names, commit messages, or a path written in an encoded form.
- Checks: the remote runner's pre-ship scan keeps its own copy of the home-folder roots; a test keeps the two copies equal.
- Checks: the PyYAML that the installer installs (with `pip install --user`, no pinned version) is not judged by the licence check and is not in the bill of materials; both read `uv.lock` only.
- Proofs: the job check finds a cited run whose exit code differs from the job log; it does not prove that a run happened. A cited run of HACF's release gate always gets a warning, because the gate's lines in the log carry no exit code.
- Pull requests: an override counts only when `open` recorded it in this clone's pull-request state, but anything that can write that state, a seat included, can still make one count. It guards against accidents, not forgery.
- Pull requests: a revert of a landed pull request leaves the ledger as it was; flag its nodes on a branch. When its lore still waits, `lore` and `check` stop and name the entries: `abandon` the lore branch, then run `lore`.
- Pull requests: only one clone lands. Run `open`, `land` and `lore` in that clone; landing from a second clone is not supported.
- Pull requests: in a project with an accepted-published data record, each `hacf/pr/` branch is created on the host first, by hand, before `open` pushes to it.
- Pull requests: HACF runs git without a terminal, so a push that needs a typed password or passphrase fails. Git's own message is shown, and HACF says that it is not known whether the push arrived; use an SSH agent or a stored credential.
- Pull requests: on a server that falls back to git's older protocols, a remote `hacf/pr/` branch that is a symbolic link to a missing branch, or to a branch other than main, is not detected, so a push can create a stray branch or move that other branch.
- Ledger: a `.json` file put by hand under `.agents/ledger/changes/` makes every ledger write refused, even with change files off, and the refusal's advice to copy the ledger from the clone that lands does not help; move that file out of the folder.
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: its push walk has been timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.

### Carried
- Carried: the over-budget hold: its length whatever the overrun, no way to lift it, and both lanes held while a held rig's job waits.
- Carried: the data guard's `adopt` hint for `guard: on` without quotes.
- Carried: the lore librarian skill's `rewrite:` line for an inaccurate record.
- Carried: the gate hook not asking when a command only mentions the lore script in text, such as a `rig queue` body.
- Carried: the data guard's commit check keeping a carriage return in a file name.
- Carried: the remote runner's pre-ship scan reading the home-folder roots from `hyper_scans.py`.
- Carried: test repositories in the pull-request tests whose commits get a different id on each run.
- Carried: a branch name that is not valid UTF-8 ending a ledger write in a traceback when change files are on.
- Carried: the ledger accepting a node id that ends in a line break.
- Carried: with change files on, a lore proposal whose `--supersedes` names a record that does not exist is accepted, where direct mode refuses it.
- Carried: ledger writes counting only valid change files, or naming the stray file, when a file that is not a change file is in `.agents/ledger/changes/`.
- Carried: the push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
- Carried: the installer writing a kit hook through a symlinked hook file.
- Carried: a test of the Git LFS push notice with several pushed branches.
- Carried: the spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
- Carried: a check that fails when the rendered agent permission rules are out of date.
- Carried: the README kit's image steps: a transparent icon, and a pick, change and approve loop.
- Carried, not scheduled: holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
- Carried, not scheduled: refusing a job beside a running job that must run alone.
- Carried, not scheduled: team seats on the `agy` harness.
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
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

### Upgrade note
- OpenRig 0.8.3 and 0.8.4 are accepted. With your download consent, HACF's `npx` fallback now fetches `@openrig/cli@0.8.4`. A rig on any other listed version is called as before.
- Compaction detection: on a rig whose OpenRig is an accepted version from 0.7.21 to 0.8.4, `seat-config-upgrade.py plan` now judges the seat's launch line, so a `K:` line that read `review (unknown-source: launch line, …)` can now read `added` or `kept`. Run `plan` before `apply`, as always.
- The audit seat's Compact instructions (`compact/audit.md`) change one line. The seat-config upgrade replaces that file in a live spec where it is HACF's unmodified text, as it does the other kit texts.
- The team kit gains `QUICKSTART.md`, named first in `rig.yaml`'s docs. The seat-config upgrade adds neither to a rig spec copy you already have; read the guide in HACF's `openrig/hacf/`.

## [0.6.19] - 2026-12-21

### Added
- `hyper_readme.py check --release`: in a project that keeps lore librarian reports, exits 3 when the previous release's report is missing.
- OpenRig 0.8.0 is accepted by the person, the first 0.8 version: its compat baseline (no help, watched or harness change against 0.7.32), a probed 0.8 range, and HACF's npx download target 0.8.0; a 0.7.x rig is called as before.
- `hyper_lore.py review-page --remote --verdicts <file>`: a curated page from the lore librarian's verdicts, with "Approve with this draft" per recommended approval and the reason shown for each recommended rejection; `--only <id>` limits a remote page to named nodes.
- `/hyper-lore-librarian` and `hyper_librarian.py`: after a release, fresh subagents sort each lore record into approve, wait or obsolete (CANON: keep, supersede, replace, retire) from what the release changed; the script writes a per-release report and verdict file under `lore/librarian/` and never writes lore; CANON records are re-checked, with exact supersede commands for the person's lore session and one issue list.

### Fixed
- `hyper_stories.py`: a `## Covers` line with no story ids (only commas) is reported like a missing one; the "made before v0.6.18" line appears only when no slice has the heading.
- Data guard: a tracked path or ref name holding a line break other than `\n` (form feed, U+2028 and the like) is read whole by the push guard and inventory; `verdict --oid` of a restricted old version of an own file prints its deny verdict.
- HACF's own tests: the installer tests can no longer reach the network (a fetch fails at once instead of cloning from GitHub), a host-lanes test and a host status test no longer depend on other test workers or on the machine's free memory, the pull-request state-folder test reads the scripts' syntax tree, and the lore librarian's read-only tests also catch a write whose error is ignored.

### Changed
- hacf rig: the lead's context warning is at 300,000 tokens (was 350,000) and fires again after a compaction; the lead checks for a recent compaction before proposing a handover.
- The lead's release text gains an opt-in lore librarian step after the push.
- Kit texts say a novel output is written to `tests/candidate_outputs/` by the project's generator; seats never write there (the firewall already denied it).
- HACF's own lint check also refuses a security excuse written outside the pinned per-file rows: another per-file-ignores table, or a security rule in the project-wide ignore list.

### Known issues
- Hooks: the gate hook asks before a shell command that names the lore script in text it cannot clear, such as the `--body` of a `rig queue` call, or after a part of the command it does not know; write such text to a file and pass `--body-file`. Plain `git add` and `git commit` that name the lore script do not ask, which corrects the previous release's line.
- hacf rig: an idle compaction (from about 200,000 tokens by default) can still come before the lead's 300,000-token warning; the lead keeps its state block current.
- Lore librarian: by default a pass re-reads a record only when it names a function, class, shell function or heading the release changed, or quotes an identifier on a changed line, plus a rotation of 20 records; a claim made false through a file the record does not anchor waits until the rotation reaches it. `plan --selector files` (or `librarian.selector: files`) and `plan --full` read more.
- Lore librarian: its sorting has run on test fixtures only; its first pass on a real project's lore comes after this release.
- Lore: on the librarian's page, approving a record that supersedes a PROPOSED record leaves that record PROPOSED (a consolidated record's members excepted); the page says so, and you reject it on a later page.
- Data guard: the commit check reads a carriage return in a file name as a newline; whether a path or glob in `SOURCES.yml` can then miss that file has not been tested.
- Checks: nothing looks up known vulnerabilities in dependencies; `hyper_scans.py licences` judges licences only.
- Checks: the secret scan knows HACF's own list of credential shapes, each taken from its issuer's published format. It is not a general secret scanner, and a credential in any other format is not found.
- Checks: HACF ships no CI template. Each check runs on your machine: in the commit hook, in `hyper_pr.py check`, or in HACF's own `check.sh` and release gate.
- Checks: the commit check for this machine's home path reads added lines only. It does not see file names, commit messages, or a path written in an encoded form.
- Checks: the remote runner's pre-ship scan keeps its own copy of the home-folder roots; a test keeps the two copies equal.
- Checks: the PyYAML that the installer installs (with `pip install --user`, no pinned version) is not judged by the licence check and is not in the bill of materials; both read `uv.lock` only.
- Proofs: the job check finds a cited run whose exit code differs from the job log; it does not prove that a run happened. A cited run of HACF's release gate always gets a warning, because the gate's lines in the log carry no exit code.
- Pull requests: an override counts only when `open` recorded it in this clone's pull-request state, but anything that can write that state, a seat included, can still make one count. It guards against accidents, not forgery.
- Pull requests: a revert of a landed pull request leaves the ledger as it was; flag its nodes on a branch. When its lore still waits, `lore` and `check` stop and name the entries: `abandon` the lore branch, then run `lore`.
- Pull requests: only one clone lands. Run `open`, `land` and `lore` in that clone; landing from a second clone is not supported.
- Pull requests: in a project with an accepted-published data record, each `hacf/pr/` branch is created on the host first, by hand, before `open` pushes to it.
- Pull requests: HACF runs git without a terminal, so a push that needs a typed password or passphrase fails. Git's own message is shown, and HACF says that it is not known whether the push arrived; use an SSH agent or a stored credential.
- Pull requests: on a server that falls back to git's older protocols, a remote `hacf/pr/` branch that is a symbolic link to a missing branch, or to a branch other than main, is not detected, so a push can create a stray branch or move that other branch.
- Ledger: a `.json` file put by hand under `.agents/ledger/changes/` makes every ledger write refused, even with change files off, and the refusal's advice to copy the ledger from the clone that lands does not help; move that file out of the folder.
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- A seat's launch line is judged only on OpenRig 0.7.30; on 0.8.0, the newest accepted version, as on any other, it reads `review (unknown-source)` and nothing is added.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: its push walk has been timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.

### Carried
- Carried: the gate hook not asking when a command only mentions the lore script in text, such as a `rig queue` body.
- Carried: the data guard's commit check keeping a carriage return in a file name.
- Carried: the remote runner's pre-ship scan reading the home-folder roots from `hyper_scans.py`.
- Carried: test repositories in the pull-request tests whose commits get a different id on each run.
- Carried: a branch name that is not valid UTF-8 ending a ledger write in a traceback when change files are on.
- Carried: the ledger accepting a node id that ends in a line break.
- Carried: with change files on, a lore proposal whose `--supersedes` names a record that does not exist is accepted, where direct mode refuses it.
- Carried: ledger writes counting only valid change files, or naming the stray file, when a file that is not a change file is in `.agents/ledger/changes/`.
- Carried: the push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
- Carried: the installer writing a kit hook through a symlinked hook file.
- Carried: a test of the Git LFS push notice with several pushed branches.
- Carried: the spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
- Carried: a check that fails when the rendered agent permission rules are out of date.
- Carried: the README kit's image steps: a transparent icon, and a pick, change and approve loop.
- Carried, not scheduled: holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
- Carried, not scheduled: refusing a job beside a running job that must run alone.
- Carried, not scheduled: team seats on the `agy` harness.
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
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

### Upgrade note
- hacf rig: the lead's cap in `caps.yml` is 300,000 tokens (was 350,000), with `rearm_after_compaction: true`. The context guard reads the `caps.yml` its host line names (the HACF checkout's in the documented line), so the new cap applies once that file is upgraded; a locally edited copy is kept. A lead warning that is already registered keeps 350,000 until it fires or you stop it: find it with `rig watchdog list --json`, stop it with `rig watchdog stop <jobId>`, and the guard's next tick registers it at 300,000. After that, once the warning has fired and a compaction has brought the lead below half the cap, the guard registers it again by itself. That a new warning fires for the same lead was checked on OpenRig 0.8.0.
- OpenRig 0.8.0 is accepted, and an unlisted 0.8.x is probed as an unlisted 0.7.x is. With your download consent, HACF's `npx` fallback now fetches `@openrig/cli@0.8.0`. A rig on a listed 0.7.x version is called as before.
- The upgrade adds `hyper_librarian.py` to `.agents/scripts/` and the `/hyper-lore-librarian` skill. Nothing runs them: the lead's release step runs the librarian only in a project that has a `lore/librarian/` folder, and `hyper_readme.py check --release` changes only there.

## [0.6.18] - 2026-12-17

### Added
- `hyper_scans.py secrets`: a credential scan with the engine's shapes and a wider set, each from its issuer's published format. HACF's own `check.sh` and release gate scan the whole tree; a project turns the wider set on for `hyper_pr.py check` with `scans.secrets: wide`.
- `hyper_scans.py licences`: each package in `uv.lock` is judged by its declared licence against the one safe-licence list, from metadata already installed; nothing is installed or fetched. HACF's release gate fails on a licence that is not safe or cannot be told; a project turns it on for `hyper_pr.py check` with `scans.licences: on`.
- The pre-commit hook can refuse a commit whose added lines hold this machine's home path: `git config hacf.homePaths refuse` (or `warn`); `hacf.homePathAllow` excuses fixture paths. Off unless set.
- HACF's release gate writes a CycloneDX bill of materials of its locked dev toolchain (`uv export`, offline) and records its sha256, and a second sha256 without the two fields that change on every run.
- `hyper_scans.py migrations`: destructive SQL (drop, rename, type change, truncate, a new NOT NULL without a default) in the paths a project names, unless the file carries an expand-and-contract marker. A project turns it on for `hyper_pr.py check` with `scans.migrations.paths`.
- `hyper_spec.py proof` can check each cited lease run (`job=<name> rc=<n>`) against the job log and write what it finds into the proof (`HACF_PROOF_JOBS=check` or `proofs.job_log: check`); `hyper_spec.py jobs --name` prints the line to cite. It finds a mismatch; it does not prove a run happened.
- `hyper_stories.py`: lists each user story of a mission and the slices that cover it, and fails on a story no slice covers. Resolve writes a `## Covers` heading in each slice and runs it; the red team can check the slices against the stories on its own. Idea and approach: Zbigniew Sobiecki.

### Fixed
- The engine gate and `hyper_pr.py check` missed a credential shape on an added line that held a form feed or another line break other than a newline before it.

### Changed
- HACF's own lint includes ruff's security rules (`S`). Each finding at the time was fixed or excused with its reason; a test pins the excuses in files the lint may not edit.
- `hyper_pr.py land` and `lore` print an earlier landed branch once, not on every run; `status` still lists them all.
- `hyper_pr.py open` refuses a branch whose slug is the name of a file the pull-request state folder uses (`checks`, `lore`).
- `hyper_pr.py abandon` refuses `hacf/pr/checks` and `hacf/pr/lore` as well, since removing such a branch's state would delete the state file of the same name; a branch of either name opened before this version is removed by hand with git (`docs/PULL_REQUESTS.md`).
- A push that ends unknown says that a passphrase cannot be typed there, and that an SSH agent or a stored credential works.
- `hyper_pr.py check` counts an override only when `open` wrote that file on this machine (by path and content); an override someone committed by hand no longer excuses a `stop`. It guards against accidents, not forgery.
- The execute and audit skills ask a proof to cite each test run it claims as `job=<name> rc=<n>`; the job check itself runs only where it is turned on.

### Known issues
- Checks: nothing looks up known vulnerabilities in dependencies; `hyper_scans.py licences` judges licences only.
- Checks: the secret scan knows HACF's own list of credential shapes, each taken from its issuer's published format. It is not a general secret scanner, and a credential in any other format is not found.
- Checks: HACF ships no CI template. Each check runs on your machine: in the commit hook, in `hyper_pr.py check`, or in HACF's own `check.sh` and release gate.
- Checks: the commit check for this machine's home path reads added lines only. It does not see file names, commit messages, or a path written in an encoded form.
- Checks: the remote runner's pre-ship scan keeps its own copy of the home-folder roots; a test keeps the two copies equal.
- Checks: the PyYAML that the installer installs (with `pip install --user`, no pinned version) is not judged by the licence check and is not in the bill of materials; both read `uv.lock` only.
- Proofs: the job check finds a cited run whose exit code differs from the job log; it does not prove that a run happened. A cited run of HACF's release gate always gets a warning, because the gate's lines in the log carry no exit code.
- Pull requests: an override counts only when `open` recorded it in this clone's pull-request state, but anything that can write that state, a seat included, can still make one count. It guards against accidents, not forgery.
- Data guard: the push check reads a tracked path that holds a line break other than a newline (a form feed or U+2028, for example) as two pieces, so a path or glob in `SOURCES.yml` can miss that file.
- Stories: `hyper_stories.py` treats a `## Covers` line of only a comma as covering nothing and does not report it, even with `--require`. When every slice's `## Covers` line is empty, it reports the mission as one made before `## Covers` lines existed, and `--require`'s help names only a missing heading.
- Hooks: the gate hook asks or refuses any shell command that names the lore script, even as a plain argument (for example `git add` of the kit's lore script in an upgrade commit); `git add --pathspec-from-file <file>` avoids it.
- Pull requests: a revert of a landed pull request leaves the ledger as it was; flag its nodes on a branch. When its lore still waits, `lore` and `check` stop and name the entries: `abandon` the lore branch, then run `lore`.
- Pull requests: only one clone lands. Run `open`, `land` and `lore` in that clone; landing from a second clone is not supported.
- Pull requests: in a project with an accepted-published data record, each `hacf/pr/` branch is created on the host first, by hand, before `open` pushes to it.
- Pull requests: HACF runs git without a terminal, so a push that needs a typed password or passphrase fails. Git's own message is shown, and HACF says that it is not known whether the push arrived; use an SSH agent or a stored credential.
- Pull requests: on a server that falls back to git's older protocols, a remote `hacf/pr/` branch that is a symbolic link to a missing branch, or to a branch other than main, is not detected, so a push can create a stray branch or move that other branch.
- Ledger: a `.json` file put by hand under `.agents/ledger/changes/` makes every ledger write refused, even with change files off, and the refusal's advice to copy the ledger from the clone that lands does not help; move that file out of the folder.
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- A seat's launch line is judged only on OpenRig 0.7.30; on 0.7.32, the newest accepted version, as on any other, it reads `review (unknown-source)` and nothing is added.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: no project has adopted it yet, and its push walk was timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.

### Carried
- Carried: the remote runner's pre-ship scan reading the home-folder roots from `hyper_scans.py`.
- Carried: the data guard's push check reading a tracked path that holds a line break other than a newline as one path.
- Carried: `hyper_stories.py` reporting a `## Covers` line of only a comma, and `--require`'s help naming every invalid `## Covers` line.
- Carried: a host-lanes test that sometimes fails when a process from another test worker is counted beside a job that runs alone.
- Carried: test repositories in the pull-request tests whose commits get a different id on each run.
- Carried: a test of the pull-request state folder's names that follows every way the code can build a path into it.
- Carried: the gate hook matching only a command that runs the lore script, not one that names it as an argument.
- Carried: a branch name that is not valid UTF-8 ending a ledger write in a traceback when change files are on.
- Carried: the ledger accepting a node id that ends in a line break.
- Carried: with change files on, a lore proposal whose `--supersedes` names a record that does not exist is accepted, where direct mode refuses it.
- Carried: ledger writes counting only valid change files, or naming the stray file, when a file that is not a change file is in `.agents/ledger/changes/`.
- Carried: the push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
- Carried: the installer writing a kit hook through a symlinked hook file.
- Carried: a test of the Git LFS push notice with several pushed branches.
- Carried: the spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
- Carried: a check that fails when the rendered agent permission rules are out of date.
- Carried: the README kit's image steps: a transparent icon, and a pick, change and approve loop.
- Carried, not scheduled: holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
- Carried, not scheduled: refusing a job beside a running job that must run alone.
- Carried, not scheduled: team seats on the `agy` harness.
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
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

### Upgrade note
- Each new check is off in your project until you turn it on. For `hyper_pr.py check`, set it under `scans:` in `.agents/local/hacf.yml` on the base branch (`secrets: wide`, `licences: on`, `migrations.paths`): the check reads the setting from there, so a branch cannot turn its own check off. For the commit hook, run `git config hacf.homePaths refuse` (or `warn`) in each clone. For the proof job check, use `HACF_PROOF_JOBS=check` or `proofs.job_log: check`. A project that turns nothing on gets no new check; what it does see is listed under Fixed and Changed.
- The upgrade adds `hyper_scans.py`, `hyper_stories.py` and `hyper_jobs.py` to `.agents/scripts/`, and a block in the `pre-commit` hook that does nothing until `hacf.homePaths` is set. `hyper_scans.py licences` and the `scans:` settings need PyYAML, as the ledger scripts already do.
- Resolve now writes a `## Covers` heading in each slice it compiles. For a mission compiled before this version, `hyper_stories.py` says so and exits 0 unless you pass `--require`.

## [0.6.17] - 2026-12-16

### Added
- Change files (off by default): after `hyper_ledger.py change-files on`, ledger writes on a branch become small tracked files under `.agents/ledger/changes/`, so the ledger is not changed by code that has not landed. Landing them comes with the pull-request commands.
- With change files on, the ledger's readers show the branch's own ledger. An edit that no longer fits is shown as a conflict with the edit that was dropped, and only `apply-review --settles <id>` closes it.
- With change files on, lore proposals and stale marks travel with the branch. A proposal gets its id when the branch lands, and lore decisions are made after that. `list`, `show` and `lore-check` name the records that a waiting mark would make stale.
- Docs: `docs/Token-Findings.md` records the token-study finding that terse output rules on a cheap-model execute seat rarely pay (smaller diffs came mostly from fewer tests, and a terse run had two verification slips), and what HACF already checks for home paths.
- `hyper_pr.py open`, `status` and `abandon`: in a project with change files on, the person puts a branch up for a pull request. HACF pushes only `hacf/pr/*`, and never main.
- `hyper_pr.py land`: after a pull request is merged on the host, it updates the ledger from the remote's main, moves local main forward, and names every conflict, unrecorded change and lore entry that still waits. It pushes nothing.
- `hyper_pr.py lore`: lore proposals and stale marks that have landed get their records in a pull request of their own, which the person opens and merges. `lore --decide` lets the person approve them in it, before the merge.
- `hyper_pr.py check`: advice on a branch before its pull request is merged (`recommend`, `ask` or `stop`, with reasons). `--refresh` merges main in and runs the project's checks. `open` shows it, and an overridden `stop` keeps its reason in a tracked file.

### Changed
- `/hyper-publish` and the rig's guidance leave pushing to `hyper_pr.py` in projects with change files on. New page: docs/PULL_REQUESTS.md.
- The execute and audit skills and the rig's guidance cover projects with change files: commit them with the slice, settle a conflict by name, and leave lore decisions until the branch has landed.
- Every list of the gated lore verbs in the shipped guidance now includes `supersede`.
- README: a new icon with a transparent background, and a diagram banner. `media/` holds both, and a second banner, in several sizes; `media/logo.png` is gone.
- docs/PULL_REQUESTS.md says what the host needs before the first pull request: a push over SSH or with a token that has the `workflow` scope, a branch rule on `main` only, and a merge commit for code pull requests. A lore pull request may be squashed.

### Known issues
- Pull requests: a revert of a landed pull request leaves the ledger as it was; flag its nodes on a branch. When its lore still waits, `lore` and `check` stop and name the entries: `abandon` the lore branch, then run `lore`.
- Pull requests: only one clone lands. Run `open`, `land` and `lore` in that clone; landing from a second clone is not supported.
- Pull requests: in a project with an accepted-published data record, each `hacf/pr/` branch is created on the host first, by hand, before `open` pushes to it.
- Pull requests: HACF runs git without a terminal, so a push that needs a typed password or passphrase fails. Git's own message is shown, and HACF says that it is not known whether the push arrived; use an SSH agent or a stored credential.
- Pull requests: on a server that falls back to git's older protocols, a remote `hacf/pr/` branch that is a symbolic link to a missing branch, or to a branch other than main, is not detected, so a push can create a stray branch or move that other branch.
- Pull requests: `land` and `lore` print a `landed (merged)` line for every earlier landed branch on every run, until you `abandon` that branch.
- Ledger: a `.json` file put by hand under `.agents/ledger/changes/` makes every ledger write refused, even with change files off, and the refusal's advice to copy the ledger from the clone that lands does not help; move that file out of the folder.
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- A seat's launch line is judged only on OpenRig 0.7.30; on 0.7.32, the newest accepted version, as on any other, it reads `review (unknown-source)` and nothing is added.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: no project has adopted it yet, and its push walk was timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.

### Carried
- Carried: an override that a seat committed on a branch counts as one that `open` wrote; `check` shows the writer that the file names.
- Carried: a test that pins each row's commands in the pull-request page's table, not only the table as a whole.
- Carried: `land` and `lore` printing each earlier landed branch once, not on every run.
- Carried: `open` refusing a branch that it would push as `hacf/pr/lore` (such as `feature/lore`), whose state file is the lore pull request's, so `lore --decide` refuses while both exist.
- Carried: a branch name that is not valid UTF-8 ending a ledger write in a traceback when change files are on.
- Carried: the ledger accepting a node id that ends in a line break.
- Carried: with change files on, a lore proposal whose `--supersedes` names a record that does not exist is accepted, where direct mode refuses it.
- Carried: ledger writes counting only valid change files, or naming the stray file, when a file that is not a change file is in `.agents/ledger/changes/`.
- Carried: the push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
- Carried: the installer writing a kit hook through a symlinked hook file.
- Carried: a test of the Git LFS push notice with several pushed branches.
- Carried: the spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
- Carried: a check that fails when the rendered agent permission rules are out of date.
- Carried: the README kit's image steps: a transparent icon, and a pick, change and approve loop.
- Carried, not scheduled: holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
- Carried, not scheduled: refusing a job beside a running job that must run alone.
- Carried, not scheduled: team seats on the `agy` harness.
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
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

### Upgrade note
- Change files stay off until a person turns them on, from the base branch, with `python3 .agents/scripts/hyper_ledger.py change-files on`. A project that never turns them on sees the same output, files and exit codes as before.
- Before the first pull request, read "Before you start" in docs/PULL_REQUESTS.md, in HACF's repository: the installer does not copy `docs/` into your project.
- The upgrade adds `hyper_changes.py`, `hyper_pr.py`, `hyper_pr_check.py` and `hyper_pr_lore.py` to `.agents/scripts/`. Uninstall keeps your change files and `.agents/ledger/lore-applied.txt`.

## [0.6.16] - 2026-12-14

### Added
- The data guard takes an accepted-published record: a restricted blob the person accepted as already on a push destination is not refused when a push to that destination's recorded URL only inherits it. Any new path, copy, re-add, other destination, or history the destination no longer holds is refused as before, and every push that uses a record prints it.
- Lore: `supersede <old> --by <new>` marks an approved or retired record superseded by an approved record that lists it, through the same person gate as approve, in the terminal only. Approving one record that an approved record already supersedes now gives it that back-link; a batch (`apply-review`) does not. A user decision is never superseded this way.
- `hyper_spec.py proof` keeps a ref for the commit it records, `lint` warns about a recorded commit that no ref reaches, and `keep-refs [--apply]` adds the missing refs.
- OpenRig 0.7.32 is accepted by the person, with its compat baseline (no watched change and no help change against 0.7.31).

### Changed
- Adoption of the data guard is decided by the root `SOURCES.yml` declaring the `hacf.sources` schema, not by the file's name; removing the schema is refused like deleting the file. The stale-hooks line names the command that refreshes a clone's hooks. Both take effect in a clone once its hooks are refreshed.
- Git LFS: in a project that has adopted the data guard, the upgrade replaces a Git LFS `pre-push` hook, reports it, and each push says to run `git lfs push <remote> <branch>`. In a project that has not adopted, the upgrade keeps the LFS hook and reports that HACF's push checks do not run there.
- `hacf-host.py status` and `job status` show `blocked: runs alone (R364) until <time>` for a job that the 7-day over-budget rule holds, instead of `blocked: ram`; which jobs are admitted is unchanged.
- The data guard's decision record is replaced by one that covers these three changes: accepted-published records, adoption by schema, and the Git LFS rule.

### Fixed
- The v0.6.0 bootstrap gate script no longer reads the lore validator's notice lines as a change.
- The remote-placement tests wait longer for a queued job, so a busy machine no longer fails them.
- `OPS.md` no longer names a release for a fix to pushes by URL that has not shipped.
- Two carried items are closed with no code change: the kit-gate step in `OPS.md` already tells a lane kit from an older, lock-safe one, and the code-graph resolution component's ledger description is reviewed.

### Known issues
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- A seat's launch line is judged only on OpenRig 0.7.30; on 0.7.32, the newest accepted version, as on any other, it reads `review (unknown-source)` and nothing is added.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: no project has adopted it yet, and its push walk was timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.

### Carried
- Carried: the push check seeing the removal of `SOURCES.yml` or its schema in a push by URL.
- Carried: the installer writing a kit hook through a symlinked hook file.
- Carried: a test of the Git LFS push notice with several pushed branches.
- Carried: the spec lint ending in a traceback on an impossible date in a proof header, and fetching a missing commit in a partial clone.
- Carried: a check that fails when the rendered agent permission rules are out of date.
- Carried: the README kit's image steps: a transparent icon, and a pick, change and approve loop.
- Carried, not scheduled: holding back other jobs as soon as a job that must run alone is next in line, and naming that rule on the blocked-head line.
- Carried, not scheduled: refusing a job beside a running job that must run alone.
- Carried, not scheduled: team seats on the `agy` harness.
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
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

### Upgrade note
- Adoption by schema takes effect in a clone only after its hooks are refreshed, so run the upgrade in every clone that commits or pushes. To refresh the hooks alone, run `bash .agents/state/hacf/installer/HACF-install.sh`; `--mode=repair` keeps existing hooks.
- Upgrade every clone of a project before you write an accepted-published record: a clone on an older kit refuses a `SOURCES.yml` that holds one, at commit and at push.
- An accepted-published record needs at least one updated branch in the push. A push whose every branch or tag is new to the destination gets no exception; push the new branch together with an updated branch the destination holds.
- Git LFS: in a project that has adopted the data guard, this upgrade replaces an LFS `pre-push` hook and each push reminds you to run `git lfs push <remote> <branch>`. In a project that has not adopted, it keeps the LFS hook. If an earlier HACF upgrade replaced yours, the old hook is in `.agents/.backup/<time>/git-hooks/pre-push`; copy it back to `.git/hooks/pre-push`, and this and later upgrades keep it until the project adopts the guard.
- `python3 .agents/scripts/hyper_spec.py keep-refs` lists recorded proof commits that no ref reaches, and `--apply` adds the refs, so a later `git gc` cannot delete them. Do not run `--apply` while a workflow engine run is going.
- The upgrade adds two ask rules for the lore `supersede` verb to `.claude/settings.json`.
- OpenRig 0.7.32 is accepted, so a host on 0.7.32 calls `rig` without the range probe.

## [0.6.15] - 2026-12-11

### Added
- OpenRig 0.7.31 is accepted by the person, with its compat baseline (no watched change against 0.7.26; its help adds `--derived` and `--with-queue` to `scope slice ls`, which HACF does not use).
- A NOTICE beside the OpenRig compat fixtures, with OpenRig's licence text.

### Fixed
- The remote lore review page finds an installed project's payload scanner in its rig's live spec (guarded: owned by you, no symlink, not writable by others), names the project only as "this project" (the local manifest keeps the rig name), and takes `--exclude`; a node that would move an excluded node is left for the terminal.

### Known issues
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- A seat's launch line is judged only on OpenRig 0.7.30; on 0.7.31, the newest accepted version, as on any other, it reads `review (unknown-source)` and nothing is added.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: no project has adopted it yet, and its push walk was timed on a synthetic repository only.
- Data guard: a repository that already tracks its own `SOURCES.yml` at the root counts as adopted once the upgrade installs the hooks, so its commits and pushes are checked against that file and refused; rename the file, or set `git config --local hacf.dataGuard off`.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's. In a Git LFS repository, pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice.

### Carried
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
- Carried: a data-guard record for restricted data published before adoption that is kept and not rewritten.
- Carried: the heavy-job status naming the rule that holds a job, not only the resource.

### Upgrade note
- The remote lore review page finds its scanner with no flag only after both halves of this upgrade: the installer's upgrade of `.agents/` brings the new `hyper_lore.py`, and the rig's kit upgrade brings the scanner to its live spec's `bin/`. Until both are done, pass `--scanner` or set `HACF_PAYLOAD_SCAN`.
- With neither, `review-page --remote` looks in the project's `openrig/hacf/bin/`, then in the rig's live spec, `specs/<rig>/bin/` under the OpenRig home, where `<rig>` is the name `host.yml` `lore_review_remote` maps to the project. It refuses, naming the failed check, if the scanner or a folder on its path is not owned by you, is a symlink or is writable by others.
- The published page reads "this project" and does not name the project; the local manifest does, and an apply of another project's batch is refused. A batch made before the upgrade still applies.
- `--exclude <id>` now works with `--remote`. An excluded node stays as it is; decide it in the terminal.
- OpenRig 0.7.31 is accepted, so a host on 0.7.31 calls `rig` without the range probe.

## [0.6.14] - 2026-12-10

### Added
- The data-licence guard a project adopts: `hyper_data.py`, `SOURCES.yml`, commit and push checks by git object id, a private store outside the repository, and data-licence lines in the release notes.
- `.agents/config/safe_licences.yml` and `hyper_licences.py`: one safe-licence list, and `diff` to check a deployed copy of the rule text.

### Changed
- The licence-first rule covers data and lists BSL-1.0 (Boost) as safe for code and data, and CC BY 4.0 for data with attribution; BUSL (Business Source) stays unsafe.
- `hyper_readme.py check --release` refuses a release without its data-licence lines in a project with `SOURCES.yml`.
- `hyper_lore.py validate` reports a CANON record that a CANON record supersedes without a back-link, as a notice.

### Fixed
- The OpenRig compat test no longer pins the baseline count.
- The copy test reports compaction as not judged for a project outside its sandbox.
- The migration hint and detect no longer fire on a project already on HACF.

### Known issues
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: no project has adopted it yet, and its push walk was timed on a synthetic repository only.
- Data guard: a repository that already tracks its own `SOURCES.yml` at the root counts as adopted once the upgrade installs the hooks, so its commits and pushes are checked against that file and refused; rename the file, or set `git config --local hacf.dataGuard off`.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's. In a Git LFS repository, pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice.

### Carried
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
- Carried: approving a record that an approved record already supersedes sets its back-link, and a retired record can be marked superseded by an approved one (with a decision record).
- Carried: a push by URL after `SOURCES.yml` was deleted and re-added.
- Carried: the bootstrap gate script reading the lore validate notice as a difference.
- Carried: adoption decided by the schema line of `SOURCES.yml`, not by its name.
- Carried: the upgrade keeping a Git LFS `pre-push` hook's uploads, or reporting that it replaced one.
- Carried: the stale-hooks message naming the command that refreshes a clone's hooks.
- Carried: the review of the code-graph resolution component's ledger description.
- Carried: the auditor filling a slice proof's residue section at each pass.

### Upgrade note
- Nothing changes in a project until it adopts the guard, except in a repository that already tracks a root `SOURCES.yml` (see Known issues). Without that file, the commit and push hooks give the same output and exit codes as before and start no `python3`.
- Before upgrading a project, check that `git ls-files -- SOURCES.yml` and `git ls-files ':(attr:filter=lfs)'` both print nothing; if either prints a file, read the two matching Known issues first.
- The upgrade replaces a `pre-push` or `pre-commit` hook that differs from the kit's, an LFS repository's included, and keeps the old one under `.agents/.backup/<time>/git-hooks/`. In a Git LFS repository, upload LFS objects with `git lfs push <remote> <branch>` after each push: a `git lfs pre-push` line added to the new hook uploads nothing, because the hook has already read git's input.
- To refresh the hooks in another clone of the project, run `cp .agents/scripts/pre-commit .agents/scripts/pre-push "$(git rev-parse --git-common-dir)/hooks/"` and `chmod +x` both; `--mode=repair` leaves an existing hook in place. Once the project has adopted, `hyper_data.py validate` reports a clone whose hooks differ.
- A locally edited team `CULTURE.md` keeps its text; `python3 .agents/scripts/hyper_licences.py diff <file>` shows whether its licence lines match this release.
- Adoption is the data guard checklist in `OPS.md`. A project starts in `warn` (commit check only), and the push guard is on from adoption; switch to `on` after a week, once `inventory` shows nothing `unknown` in HEAD.
- A data file committed during the `warn` period, even if later deleted, keeps the push refused until you remove it from history; the kit never rewrites history.

## [0.6.13] - 2026-12-09

### Added
- `cpu_lanes` in host.yml: a second CPU heavy lane, `cpu2`, off by default and read only with `heavy_lanes: 2`; an older kit's `config check` reports it as an unknown key.
- `hacf-host.py job report [--hours N]`, a read-only summary of heavy-job.log (pairs, waits, undeclared peaks, swap-in while paired, SIGKILL exits, alarms) for tuning the lanes. OPS.md ships the gated turn-on recipe.

### Changed
- With `heavy_lanes: 2`, a job beside another is admitted on the summed committed RAM of every other holder, and up to three jobs may hold at once.
- With `heavy_lanes: 2`, no job joins beside a holder that peaked over its budget, or from a rig with a release over budget in the last 7 days; swap is sampled while jobs hold.
- With `heavy_lanes: 2`, lane acquire lines carry `kit=`: a job never joins as a third holder, or in `cpu2`, beside an older or unknown kit, and an older kit's job admitted beside the second CPU lane is reported as an `alarm` in `job status` and heavy-job.log.
- With `heavy_lanes: 2`, heavy-job.log gains `swap` lines while jobs are paired and `exit=` on lane release lines, and lane holder records carry `proto: 3`.

### Fixed
- With two lanes, a second job now meets the lone-job memory floor (6,144 MB) after the first job's committed RAM.
- With two lanes, a job nested in a holder is no longer held by a freeze, a reservation or its holder's memory.

### Known issues
- Host operations: while the second CPU lane holds, an older kit's CPU job queues behind its ticket while that ticket fits the free memory or holds a reservation, and otherwise can join without counting it; a current kit reports that as a `mixed-kit` alarm. This ends when every kit on the host is current.
- Host operations: an older kit's `--gpu` job can join beside the second CPU lane's holder without counting it; a current kit only reports it, as a `mixed-kit` alarm.
- Host operations: a job's first run over its declared memory is not caught at admission; the headroom, the holder's peak margin, the swap guard and the operator's watch stand behind it.
- Host operations: the lanes are off by default and have not been observed on a real workload.
- Compaction keys are written to the rig spec, but a per-seat relaunch does not deliver them (measured on two rigs); rig create is untested here.

### Carried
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
- Carried: the OpenRig compat test that pins the baseline count.
- Carried: the copy test's compaction verdict for a project outside its sandbox.
- Carried: the migration hint and detect on a project already on HACF.

### Upgrade note
- The second CPU lane is off. Turning it on is OPS.md's eight steps, in order, and it waits for the person's approval of the host-lanes decision record.
- Every project kit that runs heavy jobs on the host should be at this release before `cpu_lanes: 2`; a kit with no lanes takes the whole lock and is safe, only slower.
- An older two-lane kit cannot see the second CPU lane. Its CPU job queues behind that lane's ticket while the ticket fits the free memory or holds a reservation, and otherwise can join without counting it; its `--gpu` job can join beside it the same way. A current kit reports either as a `mixed-kit` alarm.
- An older kit's `config check` reports `cpu_lanes` as an unknown key.
- With `heavy_lanes` absent or 1, admission, records, log lines and `job status` are unchanged; `job report` is new and read-only.

## [0.6.12] - 2026-12-08

### Added
- Per-seat Compact instructions work on OpenRig 0.7.21+ only; they were proved on OpenRig 0.7.30, and accepting that version into the contract is the watcher's review, not this release. The operator's recipe is in the rig kit's `OPS.md`. The keys reach a seat only when its rig is created. A locally edited `OPS.md` does not receive the new section: read it in HACF's own `OPS.md` and merge it by hand.
- `seat-config-upgrade.py remove` takes out only the Compact instructions HACF recorded and you have not changed; below OpenRig 0.7.21 the next `apply` removes the keys; `plan --json` reports per rig, seat and carrier. `HACF-install.sh --rig` attaches Compact instructions to a new copy on OpenRig 0.7.21+, and `HACF-uninstall.sh` prints the `remove` command for each rig spec copy and still leaves the copy.
- `seat-config-upgrade.py apply` attaches Compact instructions to a live spec on OpenRig 0.7.21+, only where a seat has none, keeps the person's edits and removals, and records what it added in `~/.hacf/<rig>/compact/applied.yml`; `--add <seat>` adds them to a seat left for review or removed by hand. Detection now also counts a non-empty file named by OpenRig's `messageFilePath`.
- `seat-config-upgrade.py plan` reports, per seat, whether HACF's Compact instructions would be added, kept or left for review, and why (OpenRig 0.7.21+ only); read-only.
- The rig kit ships per-role Compact instructions files (`openrig/hacf/compact/`), not yet attached to any seat.
- `hacf-host.py runner check <name> --refresh` asks a runner even inside a cached block window and stores the answer, so a block lifted early stops reading `blocked`; without it a cached answer says so (`cached` in `--json`).
- `/hyper-init`'s interview asks whether v0.1.0 builds on a published paper or dataset, and writes its citation under the v0.1.0 Built entry or removes the template's placeholder line.
- `hyper_readme.py check --release` reports a DOI that the version's Planned item cited at the highest `v*` tag and that is not under its Built entry; with no such history it only warns.
- A new skill, `/hyper-lore-consolidate`: a seat drafts consolidated lore nodes for the person to approve, within per-sitting limits and with no member cap; it never approves.
- The remote single-node lore path: a read-only `hyper_lore.py preflight`, which `/hyper-lore-approve` runs at step 1, and a gate hook (`LORE_REMOTE_SINGLE`) that refuses it in dontAsk, bypassPermissions, plan and auto before any warrant is asked, and refuses `auto` for every gated lore verb.
- `docs/Lore.md` documents lore consolidation, remote batch approval (its one save path and how to split a batch that will not fit) and the approval record's new keys and remote schemas, each feature by its switch.
- `docs/Lore.md` "Approving from your phone" (a lore session, described as roles), an OPS.md note, and the lead's lore-row template with its two paste blocks.
- An optional `lore_desk: {session: <name>}` key in host.yml, a note nothing in HACF reads; an older kit's `config check` reports `lore_desk` as an unknown key.
- A drafted warrant for the lore gate (`LORE_DRAFT_WARRANT`): `approval-request <ID> --draft-file <f>` freezes an agent's one-sentence draft (at most 200 characters) and its sha256 into the pending request before the person is asked; the person writes their own warrant or replies exactly `use draft`; a warrant file may start with `warrant_source: own` or `warrant_source: accepted_draft`, and the approval and history records then carry `warrant_source` (and `draft_sha256` for an accepted draft). A single-node warrant that begins `Approved: <id>` or equals the page's example, or is the drafted text recorded as the person's own, is refused, the permission prompt names the source, and `show` and `list --json` print it.
- Lore consolidation's engine (`LORE_CONSOLIDATE`): approving a structurally valid consolidated decision also supersedes its listed PROPOSED members with every target's status and body sha bound to the request, a superseded node can be reopened to PROPOSED, `list --superseded-by <ID>` shows the lineage, and a user decision is never superseded.
- The lore review page shows each consolidated node with its members nested and read-only (no control of their own) and states its load, `review-page --exclude <id>` leaves a node off the page, and `apply-review` skips a consolidated node whose members drifted or that shares a member with another chosen node, lists the members that move and still confirms the number of decisions (`LORE_CONSOLIDATE`).
- Two read-only verbs for drafting consolidated lore: `consolidate plan` lists every live node once, in a supersede-chain or shared-component group of one type, ungrouped or apart (no default group size; `--max N` splits), and `consolidate check [ID ...]` reports why a consolidated node would not pass, by default for the PROPOSED ones.
- `review-page --remote` and `--drafts` (`LORE_REMOTE_BATCH`, and `LORE_DRAFT_WARRANT` for the terminal page): for the one project host.yml `lore_review_remote` lists, a self-contained page that names it only by its rig name, offers every PROPOSED node with approve, reject, modify or clarify, lists each node's effects (bound to each target's status and sha), shows the exact phone-prompt lines with a fit warning, shows each node's drafted warrant, refuses on a scan hit, an unknown scan or a never-read path, and builds a decisions JSON to copy, with a local manifest binding the batch. The new host.yml key `lore_review_remote` is optional (default `[]`); an older kit's `config check` reports it as an unknown key.
- `apply-review --channel remote-batch --batch <id> --decisions <file>` (and the same form of `review-check`; `LORE_REMOTE_BATCH`): the gate hook allows it only as one plain command from the project root, in default mode with no `OPENRIG_` variable, after checking the decisions against the batch's manifest, and shows a prompt listing every node, decision, warrant source and effect (refused, never shortened, over 500 characters); a single-use 300 s ticket binds the decisions file; the apply refuses the whole batch on any drift and records the effects shown (`effects_shown`). The terminal `apply-review` is unchanged.
- The approval and history records of the lore graph accept the optional keys `warrant_source`, `draft_sha256`, `channel`, `batch_id` and `batch_nodes`; records without them stay valid and no old record is rewritten.
- The team's culture file adds a licence-first rule for reading third-party code, and every seat's compaction core carries it. The safe licences are MIT, BSD, Apache-2.0, ISC, Zlib, PSF-2.0, Unlicense, 0BSD and CC0.

### Fixed
- `job run --runner` and `--runner-tier` refuse (exit 2, before any ticket) when host.yml's `remote:` section has a problem or the file cannot be read, instead of placing on what is left of it.
- `seat-rules.py --check --merge-from` takes `--role <role>` and refuses a `--drop` of a deny that role renders, as the merge itself does; without `--role` it refuses a drop of any role's deny, which is stricter than before. The check recipes in `OPS.md` pass `--role`.
- `dev/scripts/check.sh` and `check_env.sh` no longer need `find -printf`, `stat -f -c` or `realpath -m`: they use `find -print0`, treat a failing `stat` as an unknown filesystem type and fall back to Python for `realpath`. Tested with BSD-like fakes only; no macOS run was made.
- `apply-review`'s feedback row declares the source `person:apply-review`, no longer a value shaped like a rig address.
- A development copy (`HACF_DEV_COPY=1`) refuses a remote job whose results directory lies inside the job's work tree.
- The OpenRig watcher's self-test refreshes its expectation when the accepted baseline moved instead of reporting the checker broke; the host-change row names the window the change happened in; an unreadable status-line wrapper is reported as unreadable.
- The watcher's other false "checker broke" (`help: expected [] got [...]`) was already fixed in v0.6.10; a test now replays it.
- On both lore review pages the text box now says what it is for: choosing modify or clarify relabels it, hides "Use draft" and states that the node stays PROPOSED and the text goes to the project lead; the exported file is unchanged.
- The lore review pages set the body's background and text colours, so a host that paints the body white under a dark system scheme no longer renders the header and text boxes solid black.
- `hyper_readme.py check` no longer counts `[n]` inside `$…$` or `$$…$$` math as a numbered citation.
- The scribe writes its readme refresh note to the release slice's folder, not to `proof/`, so the mission lint passes.
- The lore gate hook accepts a plain `bash -c`/`sh -c` body that runs only non-gated lore verbs, `git -C <dir>`, `--no-pager`, `--git-dir=`, `--work-tree=` and `git grep` reads, and a variable in a commit message; it says a command could not be resolved instead of calling it gated.
- Command substitution inside any lore command's arguments is no longer resolved as a plain call.
- The never-read file's parsers strip an inline `#` comment, refuse unbalanced parentheses and report a named path that does not exist.
- The context guard's unknown alert names OpenRig's shared-folder attribution (OpenRig issue #4459), not a missing collector, when a seat's samples land in its folder's `<folder>.json` after its launch.
- The unknown alert now says what the guard does: it cannot attribute a current sample to the listed seats, and one listed only for having no sample since launch can still be restarted on an earlier sample.
- The failure path of the guard's no-sample check is now tested.
- The context guard no longer blocks an idle seat's restart because of uncommitted work that belongs to another seat's live slice.

### Changed
- The remote-placement case that was skipped on purpose is now left out of the test's own parameters, and the release gate expects that skip only for 0.6.11.
- The context guard judges a dirty project tree per seat and skips with `uncommitted work not attributed to another seat's slice`, `uncommitted work spans slices`, `last handoff source of` or `ownership unknown (…)`; a clean tree is decided as before.
- `seat-config-upgrade.py` keeps a locally edited `OPS.md`, shows its diff and says that this release's OPS.md text is then not applied; `--take-hacf OPS.md` replaces it. A file equal to any earlier HACF version of it, not only a tagged one, now counts as unedited HACF text.
- Slice work rows carry `mission:` and `slice:` tags on create and handoff, seats record their work before going idle, and OPS.md documents the context guard's per-seat rule for a dirty tree and what it cannot see.
- The two lore review pages the person approved are kept as test fixtures, byte for byte.

### Known issues
- `hyper_readme.py check --release` does not check a Built entry that covers a range of versions for a DOI.
- `dev/scripts/check.sh` and `check_env.sh` are tested with BSD-like fakes only; no macOS run was made.
- `seat-config-upgrade.py` keeps a locally edited `OPS.md`, which then gets none of this release's OPS text.
- Host operations: without `--refresh`, remote placement and `runner check` honour a cached block time, now labelled cached.
- Lore: a consolidated node inside another consolidated node hides its own members on the review page.
- Lore: the remote review page proposes no rounds for a batch whose prompt is over 500 characters; split it by hand as `docs/Lore.md` describes.
- Lore: the review pages are not fitted to a phone's width, and the terminal page's heading is the raw project path.
- Host operations: an idle point drains the queue and does not quiesce it, so new work can start right after it.
- `slice create --order` appends a slice out of order, and the lint does not report it.
- The order in which a seat restores itself after a compaction is unproven.
- Under a home folder that is itself a repository, the on-demand walk is not limited to the project.
- Host operations: a heavy process started outside the scheduler is invisible to it.
- The context guard's "cannot attribute" alert can repeat daily for an idle seat whose sample is attributed.
- Compact instructions have not run on a live seat, the KEEP hook's command has not run inside Claude Code, and that the keys reach a seat only when its rig is created was measured for one key only.
- A seat's launch line is judged only on OpenRig 0.7.30; on any other version it reads `review (unknown-source)` and nothing is added.
- Two rig spec copies with one rig name share one compact record, and a failed installer rename leaves a record for a missing copy.
- `HACF-install.sh --rig` adds the system-prompt key only; the hook stays `review` until `apply` runs on the launched rig.
- Lore: a remote apply prompt the person refuses leaves its single-use 300 s ticket bound to that batch and those bytes.
- Host operations: the idle point and slice boundaries do not see a job running on a remote runner, so a remote job can still be running when the host reads as idle.
- Host operations: the commit and tag messages of the published history that a remote job carries are not scanned; every bundled commit is already on the published branch.
- Host operations: no job has run on a real runner yet; the first run is a host step, and the macOS test failures, wall times and peak memory of a runner are not yet measured.
- Host operations: a runner's block file, its 15-minute lead and the stop it causes are tested only against fake block files.
- Host operations: a remote job's payload follows `git archive`, so it honours `export-ignore` and ships a submodule as an empty directory, and a file marked assume-unchanged or skip-worktree can hide an edit from the clean-tree check.
- Host operations: a SIGKILL of the runner entry itself leaves its job running past the slot lock until the next host action, and a process that leaves the job's process group survives unless the installed sweep runs.
- Host operations: the runner's one-commit repository follows the payload's `.gitignore`, so a file that is tracked but ignored is on disk and not committed.
- Host operations: the runner entry refuses a payload member under `.git` by case-folded name only, not by HFS+ ignorable-character spellings.
- Host operations: a caller that stops reading a remote job's output blocks the relay, and Ctrl-C waits behind it.
- Host operations: the runner entry is checked against Python 3.9 by syntax only, because no 3.9 interpreter was available.
- HACF's own `check` is not a verdict on macOS, and the `linux_only` and `needs_git_history` markers are applied to no test.
- On Python 3.10 the TOML fallback reads only the `[tool.hacf.runners.history]` header form.
- A remote job from a clone whose `origin` is not the published repository is refused (exit 2); run it from the main checkout or a public clone.
- State continuity: a plain `restore` clone has no `boundaries` branch and no hooks, so `sync` and `push` exit 2 there; `restore --take-lease` leaves a ready checkout.
- State continuity: a plain `restore` and `restore --show-state` clone an ssh remote with your own ssh config.
- State continuity: a rejected `push` followed by a move of the remote leaves local `main` diverged; re-clone as `openrig/hacf/OPS.md` describes.
- A SIGTERM or an `age` failure is tested only through `restore`; in `sync` it is untested.
- State continuity: a global `core.hooksPath` bypasses the state checkout's hooks, and a second `init` does not rewrite the hooks of an existing checkout. `push` is the gate on what leaves the host.
- The credential scan misses some shapes, such as the second value of `token = password = <value>`, and does not check the grammar of an age file's header; `openrig/hacf/OPS.md` ("The scan, and what it misses") lists the scan's limits.
- Not yet observed live: state continuity against a running rig, a real remote, ssh or branch protection; two-lane scheduling and the swap-in guard on a real workload; and the GPU-busy measure against a real `nvidia-smi`, a GPU load or several GPUs.
- State continuity: `restore --show-state` takes the rig lock and may clone `state-repo/`.
- A `--gpu` job queued by an older kit that fits in memory, and is held only by that kit's own GPU check, still holds a reservation, so jobs behind it wait. This lasts until every rig on the host runs a rig spec that carries the measured GPU check.
- `job status` runs `nvidia-smi` on every call, and a busy `--gpu` job at the head of the queue costs about 1 s per evaluation.
- Memory measurement has limits: the peaks file is not locked against two samplers; a job held in-process has no peak; a job that ends before the first sample (0.2 s) logs no `peak_mb`; shared pages are counted more than once; a double-forked process is neither measured nor stopped; the stop snapshot misses process groups made later; the memory of an older kit's in-process holder is not counted; and the `ps` fallback and the macOS path are untested.
- With two lanes (off by default), a memory or swap freeze also holds a nested job that carries no lane token, and the cannot-fit rule has no 6,144 MB floor for a second job, so a job that could be admitted can be judged unfit.
- `host_gate.py status --json` prints the legacy holder record, including its token. The record is a local file of the same user.
- `--readme-kit` with `--files=`, `--mode=skills`, `--mode=ide` or `--mode=repair` writes no kit file and does not say so.
- State continuity: `sync` records a rig spec or topology it cannot resolve as `absent` and still commits.
- State continuity: a SIGKILL leaves the staging directory behind (under `$XDG_RUNTIME_DIR` until logout), and a restore that fails partway through writing leaves the files already written.
- State continuity: on a new machine, `restore` needs the rig's spec to be listed by `rig specs ls`; the restore order in `openrig/hacf/OPS.md` says to install the spec but does not say this.
- State continuity: `restore --drill` still clones into `~/.hacf/<rig>/state-repo/`.
- State continuity: `restore --take-lease` can take the lease and then fail while writing, and the history check does not scan file names for key markers.
- State continuity: `scan` runs without an approved rules hash, and shares `plan`'s exit 7.
- Stopping a heavy job signals the process group of every descendant, including a group the descendant joined that is not the job's own.
- Bulk and remote lore approval are on, and the lore gate is procedural: a record of `apply-review` shows a human-run path and cannot prove that a person chose, and a remote apply shows a hook prompt and a single-use ticket, neither of which proves that the person on the phone chose.
- The grant lint (`grant-lint.py`) is a consistency check: it cannot prove that a person answered.
- Seat-rule merging, the never-read file and the git ban lists hold on a seat only after the operator applies the rules and the probe in `openrig/hacf/OPS.md` passes.
- Bash ban lists are defense in depth only, not a boundary.
- The context guard still reports some seats as unknown: its daily alert lists the seats it cannot attribute a current context sample to, a running Claude seat with no sample since its launch among them; fixing that seat's status line is a manual step.
- Removing a recorded `ask` rule is not supported by `seat-rules.py --merge-from`, because it would loosen a seat.
- OpenRig's own launch asks are a pinned copy in `seat-rules.py` (`OPENRIG_LAUNCH_ASK`) with no compat capture, so a change upstream is not detected.
- A bulk apply that fails in one project cannot be run again from the same export once another project marked it used: a new review page is needed.
- `apply-review` has no mapping for retire or review: a decision on a node that is not PROPOSED is skipped.
- Some documents still list only the five single-node gated verbs and not `apply-review`: the rig's `startup/protocol.md` and `guidance/resolve.md`, `GEMINI.md` and its installed template, and `.agents/schemas/autonomy_prompt.md`.
- `review-check` accepts a hand-built export whose `warrant_source` is `none` while a warrant is present, and records it as `none`.
- `dev/scripts/check.sh` does not run `hyper_firewall.py check`, so a drift of the rendered settings is caught only by the compat run.
- A detected project language `none` is sticky, so its `--lang` notice prints once.
- `--files=python-rules` on an install that has no recorded language is refused until the next full upgrade.
- The README's `--files` table names the Python rule targets and not the Node ones.

### Carried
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

### Upgrade note
- The four lore features are on. A single-node warrant that begins `Approved: <id>`, or equals the page's example, is refused, and the terminal bulk page's example is unchanged. `auto` is refused for every gated lore verb. `preflight` is refused in non-prompting modes. A superseded node can be reopened.
- The remote batch does nothing until host.yml's `lore_review_remote` lists the project.
- An older kit's `config check` reports `lore_desk` and `lore_review_remote` as unknown keys.
- An edited OPS.md is kept and gets none of this release's OPS text.
- An edited CULTURE.md is kept too: merge the new licence-first section by hand.
- Compact instructions are added only by `seat-config-upgrade.py apply` on OpenRig 0.7.21+, and reach a seat only when its rig is created.
- A runner installed from the previous release reads "outdated" until its entry is reinstalled from this release's files.

## [0.6.11] - 2026-12-06

### Added
- An optional `remote:` section in host.yml for remote CPU runners, checked by `config check`;
  absent, nothing changes. An older kit's `config check` reports it as one unknown key, which does
  not affect `job run`.
- The payload of a remote job: the job's work tree as an exact tree (a clean HEAD, or the staged
  index, with no object written into the repository). A tree with a release export profile ships
  only what that export publishes, plus `spec/compiled/architecture.yml` and the public `v*`
  history bundle; any other tree ships its tracked tree minus `dev/tests/private_records/` and
  `dev/tests/fixtures/recorded-raw/`. Where `pyproject.toml` declares
  `[tool.hacf.runners.history]`, the bundle is that published history, and each matched ref must
  be on `refs/remotes/origin/main`, the published repository's `main`. Every shipped file and
  bundled blob is scanned. An unstaged change or an untracked file refuses.
- `hacf-payload-scan.py`, a pre-ship scanner with the failing rules of the release export's scan
  over every shipped file and bundled blob: clean, hit or unknown.
- `hacf-runner-exec.py`, the entry a person installs on a runner: one framed request per run, a
  slot lock, a block window with its lead, a memory floor, a wiped workdir holding the payload
  as a one-commit repository, an allow-listed environment, output and results returned in frames,
  and a stop when the caller goes away, a block opens, memory runs low or `max_job_s` passes.
  It refuses a payload holding a `.git` path, never kills another entry in its sweep, and keeps a
  stopped job's sampled peak.
- `hacf-host.py runner check <name> [--json]`, a read-only look at a runner's state over one fixed
  ssh command with no forwarding. Behind it, the client side of the runner protocol: live output,
  verified and member-checked results, exit 75 for every transport failure and a probe cache.
- `job run --runner <name>` and `--runner-tier linux|macos|any` (also on `host_gate.py run`) place
  an allow-listed job on a remote runner slot and exit with its code. A remote holder takes no
  host lock and counts no host memory, and its ticket waits in `queue-remote/`, which older kits
  never read. A tier that includes this host's OS falls back to the local queue when its runners
  are down or blocked (keeping the enqueue time) or have taken nothing for `busy_fallback_min`
  minutes (at the back); a named runner, or a tier without this OS, waits and ends 75. A verdict
  job goes to macOS only when the shipped `pyproject.toml` marks it. A job that was sent never
  also runs here, and a link silent past the runner's `max_job_s` and 120 s ends 75.
- `job status` (text and `--json`) gains, when `host.yml` has a `remote:` section, `runners` (each
  one's state, reason, block time, slots and holders), `remote_queue` and `fallbacks` (local
  fallbacks of the last 24 h by reason: down, blocked, busy, scan-unknown). It reads the probe
  cache, the slot records and `heavy-job.log` and never runs ssh; without `remote:` it is unchanged.
- `check.sh` on a runner: `HACF_MEM_RESERVE_MB` (memory kept free), `HACF_RESULTS_DIR` (junit XML
  and logs returned), and a fifth leg that reports the host's pre-ship scan (`HACF_PRESHIP_SCAN`)
  instead of scanning again. On macOS it counts CPUs with `getconf` or `sysctl` and reads memory
  from `vm_stat`; with `HACF_RUNNER_OS=macos` its final line is labelled `[macos]`, it counts the
  `linux_only` skips, and it exits 75 `not a verdict` unless the shipped `pyproject.toml` marks the
  job or when the skips pass the mark's limit. Unset, it behaves as before.
- The pytest markers `linux_only` and `needs_git_history`, skipped on a runner (`HACF_RUNNER_OS`);
  neither is applied to any test yet.
- OPS.md "Remote runners", a commented `remote:` example in `host.example.yml`, and a dispatch note
  in the lead's guidance.

### Residue
- Remote CPU test runners are built (`hacf-host.py job run --runner`); no job has run on a real
  runner yet, which is a host step.

### Known issues
- Host operations: the idle point and slice boundaries do not see a job running on a remote
  runner, so a remote job can still be running when the host reads as idle.
- Host operations: the commit and tag messages of the published history that a remote job carries
  are not scanned; every bundled commit is already on the published branch.
- Host operations: no job has run on a real runner yet; the first run is a host step, and the
  macOS test failures, wall times and peak memory of a runner are not yet measured.
- Host operations: a runner's block file, its 15-minute lead and the stop it causes are tested only
  against fake block files.
- Host operations: a remote job's payload follows `git archive`, so it honours `export-ignore` and
  ships a submodule as an empty directory, and a file marked assume-unchanged or skip-worktree can
  hide an edit from the clean-tree check.
- Host operations: a SIGKILL of the runner entry itself leaves its job running past the slot lock
  until the next host action, and a process that leaves the job's process group survives unless
  the installed sweep runs.
- Host operations: the runner's one-commit repository follows the payload's `.gitignore`, so a
  file that is tracked but ignored is on disk and not committed.
- Host operations: the runner entry refuses a payload member under `.git` by case-folded name
  only, not by HFS+ ignorable-character spellings.
- Host operations: a caller that stops reading a remote job's output blocks the relay, and Ctrl-C
  waits behind it.
- `dev/scripts/check.sh` uses GNU-only `find -printf`, `realpath -m` and `stat -f -c`, so those
  parts do not run on macOS.
- Host operations: the runner entry is checked against Python 3.9 by syntax only, because no 3.9
  interpreter was available.
- `seat-config-upgrade.py apply` replaces a locally edited `OPS.md` with the release's; back up
  any local section first.
- The context guard's cause line says the collector is missing when the status-line wrapper works
  and its samples land in `<folder>.json`.
- HACF's own `check` is not a verdict on macOS, and the `linux_only` and `needs_git_history`
  markers are applied to no test.
- `runner check` and remote placement honour a cached `blocked_until`, so a block lifted early
  reads `blocked` until the stored time.
- On Python 3.10 the TOML fallback reads only the `[tool.hacf.runners.history]` header form.
- A remote job from a clone whose `origin` is not the published repository is refused (exit 2);
  run it from the main checkout or a public clone.
- State continuity: a plain `restore` clone has no `boundaries` branch and no hooks, so `sync` and
  `push` exit 2 there; `restore --take-lease` leaves a ready checkout.
- State continuity: a plain `restore` and `restore --show-state` clone an ssh remote with your own
  ssh config.
- State continuity: a rejected `push` followed by a move of the remote leaves local `main`
  diverged; re-clone as `openrig/hacf/OPS.md` describes.
- A SIGTERM or an `age` failure is tested only through `restore`; in `sync` it is untested.
- State continuity: a global `core.hooksPath` bypasses the state checkout's hooks, and a second
  `init` does not rewrite the hooks of an existing checkout. `push` is the gate on what leaves the
  host.
- The credential scan misses some shapes, such as the second value of `token = password = <value>`,
  and does not check the grammar of an age file's header; `openrig/hacf/OPS.md` ("The scan, and
  what it misses") lists the scan's limits.
- Not yet observed live: state continuity against a running rig, a real remote, ssh or branch
  protection; two-lane scheduling and the swap-in guard on a real workload; and the GPU-busy
  measure against a real `nvidia-smi`, a GPU load or several GPUs.
- State continuity: `restore --show-state` takes the rig lock and may clone `state-repo/`.
- A `--gpu` job queued by an older kit that fits in memory, and is held only by that kit's own GPU
  check, still holds a reservation, so jobs behind it wait. This lasts until every rig on the host
  runs a rig spec that carries the measured GPU check.
- `job status` runs `nvidia-smi` on every call, and a busy `--gpu` job at the head of the queue
  costs about 1 s per evaluation.
- Memory measurement has limits: the peaks file is not locked against two samplers; a job held
  in-process has no peak; a job that ends before the first sample (0.2 s) logs no `peak_mb`; shared
  pages are counted more than once; a double-forked process is neither measured nor stopped; the
  stop snapshot misses process groups made later; the memory of an older kit's in-process holder is
  not counted; and the `ps` fallback and the macOS path are untested.
- With two lanes (off by default), a memory or swap freeze also holds a nested job that carries no
  lane token, and the cannot-fit rule has no 6,144 MB floor for a second job, so a job that could
  be admitted can be judged unfit.
- `host_gate.py status --json` prints the legacy holder record, including its token. The record is
  a local file of the same user.
- `--readme-kit` with `--files=`, `--mode=skills`, `--mode=ide` or `--mode=repair` writes no kit
  file and does not say so.
- State continuity: `sync` records a rig spec or topology it cannot resolve as `absent` and still
  commits.
- State continuity: a SIGKILL leaves the staging directory behind (under `$XDG_RUNTIME_DIR` until
  logout), and a restore that fails partway through writing leaves the files already written.
- State continuity: on a new machine, `restore` needs the rig's spec to be listed by
  `rig specs ls`; the restore order in `openrig/hacf/OPS.md` says to install the spec but does not
  say this.
- State continuity: `restore --drill` still clones into `~/.hacf/<rig>/state-repo/`.
- State continuity: `restore --take-lease` can take the lease and then fail while writing, and the
  history check does not scan file names for key markers.
- State continuity: `scan` runs without an approved rules hash, and shares `plan`'s exit 7.
- Stopping a heavy job signals the process group of every descendant, including a group the
  descendant joined that is not the job's own.
- Bulk lore approval is on, and the lore gate is procedural: a record of `apply-review` shows a
  human-run path and cannot prove that a person chose.
- The grant lint (`grant-lint.py`) is a consistency check: it cannot prove that a person answered.
- Seat-rule merging, the never-read file and the git ban lists hold on a seat only after the
  operator applies the rules and the probe in `openrig/hacf/OPS.md` passes.
- Bash ban lists are defense in depth only, not a boundary.
- The context guard still reports some seats as unknown. A running Claude seat with no context
  sample since its launch is now listed even while it is busy, and the daily alert names the likely
  cause; fixing that seat's status line is a manual step.
- Removing a recorded `ask` rule is not supported by `seat-rules.py --merge-from`, because it would
  loosen a seat.
- OpenRig's own launch asks are a pinned copy in `seat-rules.py` (`OPENRIG_LAUNCH_ASK`) with no
  compat capture, so a change upstream is not detected.
- `seat-rules.py --check --merge-from` takes no `--role`, so it cannot refuse a `--drop` of a role
  deny; the path that emits the rules does.
- A bulk apply that fails in one project cannot be run again from the same export once another
  project marked it used: a new review page is needed.
- `apply-review` has no mapping for retire or review: a decision on a node that is not PROPOSED is
  skipped.
- Some documents still list only the five single-node gated verbs and not `apply-review`:
  `docs/Whitepaper.md`, the rig's `startup/protocol.md`, `guidance/audit.md` and
  `guidance/resolve.md`, `GEMINI.md` and its installed template, and
  `.agents/schemas/autonomy_prompt.md`.
- `review-check` accepts a hand-built export whose `warrant_source` is `none` while a warrant is
  present, and records it as `none`.
- `dev/scripts/check.sh` does not run `hyper_firewall.py check`, so a drift of the rendered
  settings is caught only by the compat run.
- A detected project language `none` is sticky, so its `--lang` notice prints once.
- `--files=python-rules` on an install that has no recorded language is refused until the next
  full upgrade.
- The README's `--files` table names the Python rule targets and not the Node ones.

### Carried
- Carried: many component ledger descriptions are close to the size limit, some nodes list no
  inputs or outputs, and one gate-text test file is mapped to no node.
- Carried: the README template's citation placeholder is not part of `hyper-init`'s interview.
- Carried: no script checks that a DOI cited by a Planned item moved with it to Built.
- Carried: the lore gate hook refuses some harmless `git` command forms (`git -C <dir> commit`, a
  `$NAME` message argument), and the never-read file's parser accepts an inline `#`, a named file
  that is absent and unbalanced parentheses.
- Carried: the context guard's alert says it does not cap the listed seats, which can be wrong for
  a seat last sampled before its launch, and the guard's failure path for the no-sample check has
  no test.
- Carried: no test replays the OpenRig watcher accepting a new version within the same run.
- Carried: with an unreadable status-line wrapper, the OpenRig watcher reports that the wrapper
  names no collector path instead of saying it cannot read it.
- Carried: a remote job's results directory is not refused when it lies inside a development copy
  of the repository, a refusal the other scheduler paths apply.
- Carried: `dev/scripts/check.sh` still relies on GNU-only `find -printf`, `realpath -m` and
  `stat -f -c`, which are not ported to macOS.
- Carried: three defects reported from a running project: the README's math citation, a lore note
  blocked under bypass permissions, and the scribe's `proof/` folder against the mission-close
  lint.
- Carried: `seat-config-upgrade.py` replacing a locally edited `OPS.md` instead of keeping it.
- Carried: the context guard's cause line for samples written to `<folder>.json`.
- Carried: remote placement and `runner check` ignoring that a cached block was lifted early.
- Carried: remote placement is not refused when `remote:` has a problem; `config check` only
  reports it.

### Upgrade note
- Remote runners stay off until `host.yml` has a `remote:` section.
- A runner needs the person to install `hacf-runner-exec.py` and its config on it, from the
  release's files.
- An older kit's `config check` reports `remote` as one unknown key, and older kits never read
  `queue-remote/`.
- The rig spec carries the new scheduler only after `seat-config-upgrade.py apply`.

## [0.6.10] - 2026-12-05

### Security
- `hacf-state.py push` and the state checkout's pre-commit hook scan `state.tar.age` for key
  markers too, header and payload.

### Changed
- The README standard keeps citations with a roadmap item when it moves from Planned to Built,
  and the doc seat's release refresh lists any that were not carried.
- The startup steps say what to do when there is no startup-proof challenge, and the lead's
  dispatch guidance limits content reads of other rigs' records up front.
- The installer creates the README kit's project files (`docs/ROADMAP.md`, the `readme` key,
  `tests/test_hacf_readme.py`) only with `--readme-kit` or when `.agents/local/hacf.yml` already
  has a `readme:` key; otherwise it prints how to opt in. Existing files are never removed.
- `hacf-state.py scan`: high-entropy treats timestamps, version tags, an inner `=` and one short
  hex part as parts of an identifier; `sync` scans the queue archive one JSON value at a time;
  `token` followed by a lower-case word is not a secret assignment.
- `hacf-state.py scan`: high-entropy judges a file path by its segments and skips joined words;
  url-credentials is bounded and linear.
- `hacf-state.py restore` re-applies the local approved rules to every member, refuses any
  `.git` path and unknown companion names, and gains `--show-state`, which prints the
  snapshot's `state:` block and its local hash without writing.

### Added
- `job status` and `host_gate.py status` show both lanes, the concurrent budget and the swap-in
  rate; with two lanes, a swap-in guard (`swapin_max_kbps`) holds a second job back while the host
  swaps.
- Tests pin the two-lane scheduler against the v0.6.8 and v0.6.9 scheduler files by sha; an older
  client nested under a GPU-lane job stops waiting after 30 s.
- With two lanes, each lane keeps its own order, backfill and reservation; a reserved head short of
  memory or swap headroom holds both lanes, and a job started inside a lane holder never reserves.
- Two heavy-job lanes (one GPU job and one CPU job at once, when both fit with
  `concurrent_headroom_mb` to spare), behind `heavy_lanes` in host.yml. They are off by default;
  with `heavy_lanes` absent or 1 there is one lane, which decides as before except that a job that
  cannot start on this host is no longer reserved for and a busy GPU is measured.
- The host scheduler records each job's process group and peak memory (`peak_mb=` in
  heavy-job.log), measures older kits' jobs from outside, and shows the host swap-in rate in
  `job status`.
- `HACF_DEV_COPY=1` makes a development copy refuse the live heavy-job lock, state and config.
- State continuity docs: an OPS.md section (verbs and who runs them, the person's setup, the
  restore order, exit codes, leaks, take-over and the scan's limits) and the lead's sync and push
  duties in `lead.md`. `HACF-install.sh --rig` carries `bin/hacf-state.py` and `state-allow.yml`.
- `hacf-state.py plan --rig <rig>` (`openrig/hacf/bin/`), the dry run of rig state continuity: it
  resolves the rig's four roots, applies the shipped rules and your `state:` block of host.yml
  (deny always wins and ignores case; text and size caps), prints a counts-first summary and the
  rules hash with whether you have approved it, and writes the full listing to
  `~/.hacf/<rig>/state-plan.txt`. It reads the bytes of no excluded file, follows no symlink, and
  exits 7 when a `state.key_paths` path lies inside a root. `plan --rules-hash` prints the hash and
  what changed against the approved rule set.
- The shipped state rules, `openrig/hacf/state-allow.yml` (`hacf.state/v1`).
- `hacf-state.py scan --rig <rig>`, a standard-library credential scanner over the files `plan`
  selects. It prints `<root>/<path>:<line>:<rule-id>` only, never the matched text, and exits 3 on
  a finding. A line that holds `hacf-state: allow <rule-id>` suppresses that one rule on that line
  and is listed as `(allowed)`. A line may match more than one rule (`high-entropy` often joins
  another), and each needs its own comment. A clean scan does not prove a file holds no secret.
- The `state` host.yml key, empty by default and documented in `host.example.yml`.
  `hacf-host.py config check` accepts any mapping; `hacf-state.py plan` checks its contents.
- `hacf-state.py init --rig <rig>` creates the local state checkout `~/.hacf/<rig>/state-repo/`
  with its fixed files and its `pre-commit` and `pre-push` hooks (ciphertext and three fixed files
  only; `main` only, to the configured remote only).
- `hacf-state.py sync --rig <rig> --boundary <kind>` stages what `plan` selects with the rig's open
  queue rows and their bodies (not those of metadata-only rigs), scans it, and commits one tar.gz
  with a manifest and `RESTORE.md`, encrypted with `age` to `state.age_recipients`, on the local
  `boundaries` branch. It reads no identity and uses no network. It exits 3 on a finding, 4 without
  an approval, `state.deny` or a recipient, 7 on key material and 75 when another run holds the
  lock, and prints `unchanged` when nothing changed. `plan` now prints the age of the last sync.
  Nothing is pushed yet. `age` is required.
- `hacf-state.py restore --rig <rig> --from <url|path> --identity <file>` and `verify`. `restore`
  clones or fetches the state repo and writes the snapshot of `origin/main` (or `--commit`) back to
  the same absolute paths. It writes nothing unless the roots match, the project is at the recorded
  HEAD, no rig of that name is running, every archive member is a regular file the manifest vouches
  for (exit 6) and no existing file differs (`--overwrite`). It then verifies the live files, prints
  `RESTORE.md` and `OPEN-WORK.md` and copies the queue files to `~/.hacf/<rig>/restored-queue/`; it
  creates no queue row. `--drill --drill-root <dir>` restores under another dir and skips only the
  running-rig check. `verify` checks a snapshot, and with `--live` the files, and exits 6 on a
  mismatch.
- `hacf-state.py push --rig <rig>` and the lease. It makes one commit on `main` from the newest
  `boundaries` tree, fetches, and refuses (exit 5, never merging) a `LEASE` that names another
  host, a non-fast-forward or a rejected push. It checks every outgoing commit (exit 3, or 7 for
  key material) and moves local `main` only when all checks pass. It pushes `main` alone, to
  `state.rigs.<rig>.remote`, with `deploy_key` and no ssh agent identity or user ssh config.
  `push --check` runs the same checks over the whole history and pushes nothing; commits already
  published may carry an earlier approval. `restore --take-lease` pushes a new `LEASE` first,
  writes only if that push succeeds, and leaves the checkout ready to `sync` and `push`. `sync`
  warns when the remote lease names another host.

### Fixed
- The context guard reports a Claude seat that has had no context sample since its launch, even
  while it is busy, and its daily alert names the cause (a custom status line without OpenRig's
  collector) and the OpenRig doc to follow.
- The OpenRig watcher re-reads the host's OpenRig version before planning upgrades, so an
  upgrade made during its run no longer sends a duplicate request, and its host-change notice
  names the whole change, the version it self-tested, and whether the status-line wrapper's
  collector path still exists.
- The OpenRig watcher's checker self-test no longer reports a false break when only the older
  person-accepted baseline's help differs, and a break that persists is reported again each time
  the watcher accepts a new OpenRig version.
- A heavy job's memory is measured over its whole process tree, so a job that starts its work in
  a new session (`setsid`) no longer reads about 1 MB in `job status`, the peaks file or
  `peak_mb=`; stopping such a job now stops that work too.
- HACF's own heavy jobs carry their rig from the checkout they run from (after `--rig` and
  `OPENRIG_SESSION_NAME`), a rig-less acquire logs its parent, and `host_gate.py run` takes `--rig`.
- The host scheduler measures GPU use (utilisation in two readings and free VRAM) instead of
  treating any listed GPU process as busy; a queued head that cannot start on a HACF-empty host no
  longer holds a reservation; and a queued or holding job's own processes are never counted as
  foreign or non-cooperating (`job status --json` gains `ticket_pids` and `cooperating_pids`).
- The workflow engine accepts the `hyper_ledger mark` outbox entry that
  `hypergraph_updater.py --apply` writes, so an engine phase that follows `/hyper-execute` no
  longer fails as `scope_violation`.
- `lead.md` lists the private read among the per-run grant kinds, as its count of five already
  said.
- `hacf-state.py`'s exit-code table no longer says `push` exits 4 for missing recipients; only
  `sync` checks them.

### Residue
- `hacf-state.py scan` and `sync` no longer stop on ordinary file paths, identifiers, stamps and
  queue archive text as if they were high-entropy secrets.
- `hacf-state.py push` and the state checkout's pre-commit hook find key markers inside a file that
  starts with an age header.
- `hacf-state.py restore` refuses any `.git` path and re-applies your approved rules to every
  member, so a forged snapshot cannot write the project's git hooks.
- The `url-credentials` rule of `hacf-state.py scan` is bounded, so a long line scans in linear
  time.
- `hacf-state.py`'s own exit-code table no longer says `push` exits 4 for missing recipients.

### Known issues
- State continuity: a plain `restore` clone has no `boundaries` branch and no hooks, so `sync` and
  `push` exit 2 there; `restore --take-lease` leaves a ready checkout.
- State continuity: a plain `restore` and `restore --show-state` clone an ssh remote with your own
  ssh config.
- State continuity: a rejected `push` followed by a move of the remote leaves local `main`
  diverged; re-clone as `openrig/hacf/OPS.md` describes.
- A SIGTERM or an `age` failure is tested only through `restore`; in `sync` it is untested.
- State continuity: a global `core.hooksPath` bypasses the state checkout's hooks, and a second
  `init` does not rewrite the hooks of an existing checkout. `push` is the gate on what leaves the
  host.
- The credential scan misses some shapes, such as the second value of `token = password = <value>`,
  and does not check the grammar of an age file's header; `openrig/hacf/OPS.md` ("The scan, and
  what it misses") lists the scan's limits.
- Not yet observed live: state continuity against a running rig, a real remote, ssh or branch
  protection; two-lane scheduling and the swap-in guard on a real workload; and the GPU-busy
  measure against a real `nvidia-smi`, a GPU load or several GPUs.
- State continuity: `restore --show-state` takes the rig lock and may clone `state-repo/`.
- A `--gpu` job queued by an older kit that fits in memory, and is held only by that kit's own GPU
  check, still holds a reservation, so jobs behind it wait. This lasts until every rig on the host
  has upgraded to this release.
- `job status` runs `nvidia-smi` on every call, and a busy `--gpu` job at the head of the queue
  costs about 1 s per evaluation.
- Memory measurement has limits: the peaks file is not locked against two samplers; a job held
  in-process has no peak; a job that ends before the first sample (0.2 s) logs no `peak_mb`; shared
  pages are counted more than once; a double-forked process is neither measured nor stopped; the
  stop snapshot misses process groups made later; the memory of an older kit's in-process holder is
  not counted; and the `ps` fallback and the macOS path are untested.
- With two lanes (off by default), a memory or swap freeze also holds a nested job that carries no
  lane token, and the cannot-fit rule has no 6,144 MB floor for a second job, so a job that could
  be admitted can be judged unfit.
- `host_gate.py status --json` prints the legacy holder record, including its token. The record is
  a local file of the same user.
- `--readme-kit` with `--files=`, `--mode=skills`, `--mode=ide` or `--mode=repair` writes no kit
  file and does not say so.
- State continuity: `sync` records a rig spec or topology it cannot resolve as `absent` and still
  commits.
- State continuity: a SIGKILL leaves the staging directory behind (under `$XDG_RUNTIME_DIR` until
  logout), and a restore that fails partway through writing leaves the files already written.
- State continuity: on a new machine, `restore` needs the rig's spec to be listed by
  `rig specs ls`; the restore order in `openrig/hacf/OPS.md` says to install the spec but does not
  say this.
- State continuity: `restore --drill` still clones into `~/.hacf/<rig>/state-repo/`.
- State continuity: `restore --take-lease` can take the lease and then fail while writing, and the
  history check does not scan file names for key markers.
- State continuity: `scan` runs without an approved rules hash, and shares `plan`'s exit 7.
- Stopping a heavy job signals the process group of every descendant, including a group the
  descendant joined that is not the job's own.
- Bulk lore approval is on, and the lore gate is procedural: a record of `apply-review` shows a
  human-run path and cannot prove that a person chose.
- The grant lint (`grant-lint.py`) is a consistency check: it cannot prove that a person answered.
- Seat-rule merging, the never-read file and the git ban lists hold on a seat only after the
  operator applies the rules and the probe in `openrig/hacf/OPS.md` passes.
- Bash ban lists are defense in depth only, not a boundary.
- The context guard still reports some seats as unknown. A running Claude seat with no context
  sample since its launch is now listed even while it is busy, and the daily alert names the likely
  cause; fixing that seat's status line is a manual step.
- Removing a recorded `ask` rule is not supported by `seat-rules.py --merge-from`, because it would
  loosen a seat.
- OpenRig's own launch asks are a pinned copy in `seat-rules.py` (`OPENRIG_LAUNCH_ASK`) with no
  compat capture, so a change upstream is not detected.
- `seat-rules.py --check --merge-from` takes no `--role`, so it cannot refuse a `--drop` of a role
  deny; the path that emits the rules does.
- A bulk apply that fails in one project cannot be run again from the same export once another
  project marked it used: a new review page is needed.
- `apply-review` has no mapping for retire or review: a decision on a node that is not PROPOSED is
  skipped.
- Some documents still list only the five single-node gated verbs and not `apply-review`:
  `docs/Whitepaper.md`, the rig's `startup/protocol.md`, `guidance/audit.md` and
  `guidance/resolve.md`, `GEMINI.md` and its installed template, and
  `.agents/schemas/autonomy_prompt.md`.
- `review-check` accepts a hand-built export whose `warrant_source` is `none` while a warrant is
  present, and records it as `none`.
- `dev/scripts/check.sh` does not run `hyper_firewall.py check`, so a drift of the rendered
  settings is caught only by the compat run.
- A detected project language `none` is sticky, so its `--lang` notice prints once.
- `--files=python-rules` on an install that has no recorded language is refused until the next
  full upgrade.
- The README's `--files` table names the Python rule targets and not the Node ones.

### Carried
- Carried: many component ledger descriptions are close to the size limit, some nodes list no
  inputs or outputs, and one gate-text test file is mapped to no node.
- Carried: the README template's citation placeholder is not part of `hyper-init`'s interview.
- Carried: no script checks that a DOI cited by a Planned item moved with it to Built.
- Carried: the lore gate hook refuses some harmless `git` command forms (`git -C <dir> commit`, a
  `$NAME` message argument), and the never-read file's parser accepts an inline `#`, a named file
  that is absent and unbalanced parentheses.
- Carried: the context guard's alert says it does not cap the listed seats, which can be wrong for
  a seat last sampled before its launch, and the guard's failure path for the no-sample check has
  no test.
- Carried: no test replays the OpenRig watcher accepting a new version within the same run.
- Carried: with an unreadable status-line wrapper, the OpenRig watcher reports that the wrapper
  names no collector path instead of saying it cannot read it.
- Carried: running CPU-only heavy jobs on remote test runners.

### Upgrade note
- The scheduler and state changes reach a project's rig only when its rig spec is upgraded with
  `seat-config-upgrade.py apply`, not by the installer alone.
- An installed supervisor learns the new `state` key of `host.yml` only after the operator
  refreshes it.
- Two lanes stay off until `heavy_lanes: 2` is set in `host.yml`.

## [0.6.9] - 2026-12-02

### Added
- OpenRig 0.7.26 is accepted by the person, with its compat baseline (no watched change against
  0.7.24; its help gains `scope slice set`, which HACF does not call).
- `hyper_lore.py review-page [--all-projects] [--out <file>] [--ttl-hours 24]` writes one
  self-contained offline page of every PROPOSED lore node (and stale CANON nodes) with its effects,
  records the batch nonce in each project, and exports only the nodes you choose as the
  `hacf.lore-review/v1` file `apply-review` takes. Nothing is pre-selected and no control sets more
  than one node. It changes no node. A project on the never-read list is refused.
- The `lore_review` host.yml key: the rigs `review-page --all-projects` covers, each mapped in
  `projects`. It is empty unless you list rigs; `hacf-host.py config check` validates it.
- `hyper_lore.py apply-review <export.json>`, the person's own bulk lore apply for a
  `hacf.lore-review/v1` export. It is on in this release (`LORE_GATE_V2 = True`): the person
  approved the gate decision (ADR-0069, CANON). It checks the issued nonce and batch record, expiry,
  each node's body sha, pending single-node requests and supersede pairs, shows every node that will
  apply and its effects, and reads the count and the manifest prefix from `/dev/tty`. It writes each
  project all or nothing; `validate` lists every applied batch and `list --json` shows the batch id.
  Each applied node's history entry reads `applied by apply-review batch <id> (procedural: a
  human-run path; it cannot prove a human chose)`. The gate hook refuses `apply-review` to an
  agent's shell in every permission mode, and the firewall renders two `ask` rules for it (run
  `hyper_firewall.py render` to add them).
- The README kit at install and upgrade (the README standard, ADR-0067). A new install, and an
  upgrade in `full` or `system` mode, create these only when absent: `docs/ROADMAP.md`, seeded
  from the checkboxes of the README's Roadmap section (done items as free text under a
  `vUNKNOWN` line to review, open items under Planned), else from the template; the `readme:` key
  (`roadmap_path: docs/ROADMAP.md`) in `.agents/local/hacf.yml`; and, for a project with a root
  `pyproject.toml` or `setup.py`, `tests/test_hacf_readme.py`, which fails only when
  `hyper_readme.py check` exits 1. They are the project's own: the manifest does not record
  them, and uninstall leaves them. The README is only read, never written or backed up. A
  `--dry-run` writes nothing. The `/hyper-readme-kit` command and its row in `AGENTS.md` ship
  with the kit.
- The readme kit skill, `/hyper-readme-kit`, with a step-by-step walkthrough, and the project
  owner's icon and banner prompter skills, shipped unchanged. It writes the README and roadmap file
  from the templates when absent, makes `assets/brand/` and `prompts/`, has the icon prompter write
  ten square prompts, stops for the person to make and pick the icon, then has the banner prompter
  write ten 16:9 prompts with that icon attached and stops again. `hyper_media.py` makes the sizes
  (banners at 1280x720 and 2560x1440) and `hyper_readme.py check` ends the run. The README template
  now embeds `banner-1280x720.webp`. The kit generates no image and calls no image service.
- `hyper_media.py icon|banner <master>`, which writes `icon-<px>.webp` (16 to 512) or
  `banner-<w>x<h>.webp` (640x160, 1280x320, 2560x640) size sets into `assets/brand/` from one
  master image, center-cropped to each aspect and then resized. `--sizes`, or `readme.media.icon`
  and `readme.media.banner` in `.agents/local/hacf.yml`, replace a default set. It adds no
  dependency: it uses Pillow when installed, else the ImageMagick `magick` command, and with
  neither prints an install hint and exits 3. It keeps existing files unless `--force`, and exits
  1 on a backend error and 2 on usage. It uses no network and makes no images of its own. The
  README template now says which size to embed.
- The References check in `hyper_readme.py check`, in plain mode and under `--release`: when
  `README.md` or `docs/**/*.md` (not the roadmap file) cites a DOI or a numbered reference `[n]`,
  the README needs a `## References` heading, and every DOI cited must be listed under it, else
  exit 1 naming the citing file and line. A DOI also ends before `<` or a backtick, and DOIs
  compare lower-cased without trailing `. : * _ |` (parentheses are not balanced);
  `[n]` in a code fence or code span does not count. Nothing is fetched, and whether a method needs
  a citation is not judged. A README that has not adopted the standard still only warns.
- `hyper_readme.py check [--release vX.Y.Z] [--json] [--root <dir>]`, one README standard check for
  a project in any language (stdlib and PyYAML): the pitch block's bullets, the Features
  subsections, the README's Roadmap Built lines and `docs/ROADMAP.md`'s Built lines (or
  `readme.roadmap_path` in `.agents/local/hacf.yml`) must be the same entries, oldest first,
  covering the CHANGELOG's dated versions as single versions or ranges. It exits 0 pass, 1 fail,
  2 usage and 3 unknown; a README without the `hacf:pitch` marker is not adopted and only warns.
  Plain mode prints a version source (the highest `v*` tag, else the manifest) that decides nothing.
  `--release` requires a dated section and the version as the last entry of every list; a release
  marked `(no user-facing change)` in both Built lists may be left out of the pitch and Features.
  Nothing runs it automatically yet.
- A per-release README refresh and a release step in the rig's role guidance. On a row saying
  `release vX.Y.Z` the doc seat writes a gap list (CHANGELOG items and roadmap changes not in the
  README, and citations to check), adds the release's pitch bullet, Features subsection and Built
  lines, and runs `hyper_readme.py check --release`; it never bumps a version, pushes or tags. On
  the person's word to release, the lead runs the same check: exit 0 goes on to the project's tag
  and push steps (still on the person's push word), exit 1 refuses the release, exit 3 asks the
  person (for a README that has not adopted the standard: adopt now or defer) and exit 2 means fix
  the call. The lead and architect guidance also say that whoever changes the plan updates the
  roadmap file's Planned section in the same step. These are role instructions; no hook or script
  enforces them.
- Per-role git ban lists, `bash_deny` in `roles.yml`, emitted into seat rules, checked, and carried
  by an upgrade through `overrides.yml` (`seats.<role>.bash_deny`, which cannot remove a ban every
  role carries): **defense in depth only; not a boundary**. Every role denies amend, rebase,
  `reset --hard`, force push (with `--mirror` and `--all`) and hook skips; architect and red-team also deny commit and push, and resolve, execute, audit and
  scribe deny push. Measured under `bypassPermissions` on Claude Code 2.1.332: a `Bash(git commit
  -n*)` deny blocked `git commit -n` but not `git -C <repo> commit -n`, which the listed
  `Bash(git -C * commit -n*)` rule blocked. `OPS.md` adds a probe of each spelling and of the
  never-read file for the host step.
- `seat-rules.py --never-read [<file>]` turns each line of a per-machine never-read file into
  `Read(//<path>)` and `Edit(//<path>)` seat denies plus Bash denies that are defense in depth only,
  with `--role`, `--merge-from` and `--check --merge-from`. Probed on Claude Code 2.1.332: a file
  line denied a Read (`Read(/<path>)` denied nothing), and the directory, `dir/` and last-segment
  `*` lines are a control measured under `bypassPermissions` (`Edit` was not probed); every other
  line kind is rendered and reported as not a
  control.
- `seat-rules.py --role <role> --merge-from <before>` keeps every deny a seat's before record holds
  beside the role's, because `rig seat set-permissions --rules` replaces a seat's recorded rules. It
  never emits an allow, reports each one it drops, and `--check --merge-from <before> --rules-file
  <out>` proves the superset. A record whose deny list cannot be read is refused, never read as
  empty; `--assume-no-recorded-rules` says explicitly that a seat has never had rules. `OPS.md`'s
  apply recipe uses both, and its rollback names where OpenRig 0.7.24 records the denies. The
  output is `{"allow", "ask", "deny"}`: a seat's recorded `ask` rules are carried, minus OpenRig's
  own 30 launch asks (each left out is named on stderr), and the check reports `missing ask`.
- `seat-rules.py --drop <rule>` removes one before-record deny from a merge, repeatably, and reports
  it. A floor or role deny cannot be dropped.
- `openrig/hacf/bin/grant-lint.py <run-record>`, a consistency check: each line under
  `## Per-run grants` must name a queue row (`row <qitem-id>`) whose recorded answer, or whose
  closed routing relay's tagged body, holds the line's double-quoted words byte for byte. It
  cannot prove that a person answered and is not a security boundary. `brief.sh` now copies grants
  only when it passes, so a run record whose grants lack the row id or double quotes gets
  `Per-run grants: NOT COPIED`. `protocol.md` documents the line format and a fifth grant kind,
  "private read", and `seat-config-upgrade.py` carries the new script into a live rig spec.
- `hyper_lore.py validate --origin-gate [--against <rev>] [--graph <file>]` errors on every
  `origin: user-decision` node that is new, or whose origin or body sha changed, since `<rev>`
  (default `HEAD`), and exits 3 when git cannot tell. The lore merge driver names such a node
  arriving from the other side and merges as before. Both are accident guards, not a security
  boundary: whoever can commit can skip them.
- `pre-commit` refuses staged paths under each `git config --get-all hacf.forbiddenPath` prefix, as
  well as `spec/process/`. A prefix is literal text, never a glob.
- `pre-commit` runs the origin gate on a staged `lore_hypergraph.yml` when
  `.agents/scripts/hyper_lore.py` exists. A gate error, or a gate that cannot run, blocks the commit;
  when git cannot tell, it warns. An unborn branch counts as having no graph, so a new project's first
  commit cannot carry a `user-decision` node, and a `user-decision` node revived from `REJECTED`,
  `RETIRED` or `SUPERSEDED` is an error.

### Fixed
- `pre-commit` no longer lets a staged `spec/process/` file through when its name holds a space, a
  newline, a quote or a non-ASCII character. It checks added, copied, modified and renamed-to paths;
  deleting a forbidden file, or renaming it out, passes.
- The auto-park supervisor's re-check before `rig down` now reads each running seat's
  `lastActivityAt` again from a fresh `rig ps --nodes --rig <rig> --full --json`, so a seat that
  woke between the decision and the stop is no longer parked mid-turn. A later time, a missing
  one, or a failed read aborts the park and logs `abort-park <rig>: <seat> active since decision`
  (or `unknown`). `supervisor.log` also gets one line per mapped rig per pass,
  `pass <rig> P1=… P5=… -> <park|restore|hold|skip>`, so a park can be explained afterwards.
- The advisor experiment's install runs HEAD's `HACF-install.sh`, so an uncommitted version bump in
  the work tree no longer fails it (R1).
- The upgrade copy test (dev only, not installed) takes the roles it expects from the copied rig
  spec's members, so a rig with fewer than seven seats passes (R2).
- `hacf-host.py pause`, `resume`, `park` and `restore` each write one `manual <verb> <rig> by <who>
  -> <result>` line to `supervisor.log`; the tick and park readers ignore it (R10).
- `hacf-host.py status` shows a stopped rig it has no record of as `stopped (no record)`, not
  `running` (R15).
- A seat's recorded `ask` rules survive a rule merge and a rollback: `seat-config-upgrade.py` now
  renders each seat's rules by merging its status record (it printed the role's rules alone, which
  replaced the seat's extra denies and asks), and its rollback reads a 0.7.24+ record instead of
  writing empty `allow` and `deny` lists (P137).
- Every role denies `git reset * --hard*` as well as `git reset --hard*`, so `git reset -q --hard`
  is refused (P120). A per-clone `hacf.allowTag` is the only one `pre-push` reads, and its closing
  line about `research/` and `swimlane/` prints only for those refusals (P123). The grant template
  in the lead's guidance now writes `(row <qitem-id>)`, which `grant-lint.py` accepts. A DOI ends at
  `?`, at an `&gt;` or `&lt;` entity, and before a zenodo badge's `.svg` (P131).

### Changed
- The README adopts the README standard: a pitch block, Features per version, a Roadmap split
  into Built and Planned from the new `docs/ROADMAP.md`, and References. Support and
  Acknowledgements now sit above the Roadmap.
- The lore review page copies its export to the clipboard ("Copy chosen decisions"), with "Save
  file" only when the copy fails. Each node offers an example approval warrant ("Use example",
  `Approved: <id> <title>`, for approve only), and the export records each warrant as `example`,
  `typed` or `none` (`warrant_source`, which `apply-review` now requires, checks and keeps in the
  node's history; a page made before this needs remaking). The new read-only
  `hyper_lore.py review-check <export.json>` lets an agent check a pasted export and print the
  `apply-review` line, which the person runs in their own terminal. `/hyper-lore-approve` and
  `docs/Lore.md` describe that flow.
- The lore docs for the procedural gate. `/hyper-lore-approve` keeps its single-node flow and gains
  "Many nodes": the seat runs `review-page`, and the person chooses, exports and runs `apply-review`
  in their own terminal. `docs/Lore.md` gains "The lore gate is procedural": what the gate stops and
  what it cannot prove, and every check `apply-review` makes. `AGENTS.md` says `apply-review` is
  denied to agents in every permission mode.
- Installed rules follow the project's language. `security.md` and `git-workflow.md` go to every
  project; a Python project also gets `python.md`, `testing.md` and `package-management.md`, and a
  Node project gets the new `node.md`, `node-testing.md` and `node-package-management.md`. The
  language (`python`, `node` or `none`) is recorded in the manifest and kept: `--lang` sets it, and
  without a record a root `pyproject.toml`, `setup.py` or `package.json` decides. A project without
  a language manifest is told to pass `--lang` once. An edited rule file (one that differs from the
  manifest's record, or has none) is kept and reported, never replaced. A full or system upgrade of
  a Python or Node project backs up and removes the other language's unedited rule files and lists
  each one; `none` removes nothing. `--files=` takes `node-rules`, `node-testing-rules` and
  `node-package-rules`, and refuses a rule target whose language is not the recorded one.
  `/hyper-init` writes `pyproject.toml` only for a Python project.
  The `AGENTS.md` block tells agents to apply every rule file in `.agents/rules/` instead of naming
  them, and an IDE rule bridge is installed only for an installed rule; there are no Node bridges yet. An upgrade backs up and removes an unedited
  bridge whose rule is not installed, never rewrites an edited bridge or `AGENTS.md` block, and
  reports any that names a rule that is not there.
- The new-project README template carries the README standard: a banner, the pitch block, badges
  from `{{REPO_SLUG}}`, the introduction, Features per version, Roadmap Built and Planned,
  References and License, with a new `ROADMAP.md` template. `/hyper-init` asks for the new values,
  writes `docs/ROADMAP.md`, creates `assets/brand/` and `prompts/`, and names `/hyper-readme-kit`.
  A new project's `hyper_readme.py check` reports unknown (exit 3) until `CHANGELOG.md` dates
  0.1.0; until then its README lists v0.1.0 as Built while the roadmap file lists it as Planned.
- `pre-push` now peels every pushed branch or tag to a commit and refuses it unless an ordinary
  local branch (not `research/*` or `swimlane/*`) contains that commit, so a stash commit or a
  commit only a remote-tracking ref holds no longer pushes. A tag whose name does not match `v*`
  is refused unless a `git config --get-all hacf.allowTag` glob matches it
  (`git config --add hacf.allowTag '<glob>'`). It is an accident guard: `--no-verify`,
  `-c core.hooksPath`, or creating a branch at the commit all defeat it.
- `hyper_lore.py import --drafts` refuses a draft with `origin: user-decision` and writes nothing,
  naming every refused draft. This includes an already imported one, so a bare `import --drafts` in a
  project that holds such drafts now exits 1 as a whole. Existing `user-decision` nodes stay binding;
  a person makes a new decision binding by approving it to CANON.
- The context guard attributes a context sample to a seat only by the seat's own `resumeToken`:
  when a sample is not fresh, it is used only if its session id equals the `resumeToken` and its
  transcript has not grown. Seats whose sample cannot be attributed are reported unknown and not
  capped. When a seat's own sample is not known, the guard looks for a sample by that id in
  OpenRig's context-usage directory and uses it only when it is current and its transcript is
  unchanged. A seat that stays unknown for more than `unknown_alert_minutes` (an optional key of
  the caps file, default 60) raises one durable alert per rig per UTC day. The host-wide
  `job status` test no longer fails when another rig's pytest path contains "token" (test-only).
- Bulk lore approval is on: review on the page, apply in your own terminal; the gate is procedural
  (it stops accidents and rule-following agents, not a determined seat). `apply-review` is yours to
  run; an agent may run the read-only `review-check`.

### Upgrade note
- The park re-check before `rig down` takes effect only after the operator refreshes the installed
  supervisor copy (the host install step in `openrig/hacf/OPS.md`).

### Known issues
- Bulk lore approval is on, and the lore gate is procedural: a record of `apply-review` shows a
  human-run path and cannot prove that a person chose.
- The grant lint (`grant-lint.py`) is a consistency check: it cannot prove that a person answered.
- Seat-rule merging, the never-read file and the git ban lists hold on a seat only after the
  operator applies the rules and the probe in `openrig/hacf/OPS.md` passes.
- Bash ban lists are defense in depth only, not a boundary.
- The context guard reports some seats as unknown until OpenRig's upstream fix.
- Removing a recorded `ask` rule is not supported by `seat-rules.py --merge-from`, because it would
  loosen a seat.
- OpenRig's own launch asks are a pinned copy in `seat-rules.py` (`OPENRIG_LAUNCH_ASK`) with no
  compat capture, so a change upstream is not detected.
- `seat-rules.py --check --merge-from` takes no `--role`, so it cannot refuse a `--drop` of a role
  deny; the path that emits the rules does.
- A bulk apply that fails in one project cannot be run again from the same export once another
  project marked it used: a new review page is needed.
- `apply-review` has no mapping for retire or review: a decision on a node that is not PROPOSED is
  skipped.
- Some documents still list only the five single-node gated verbs and not `apply-review`:
  `docs/Whitepaper.md`, the rig's `startup/protocol.md`, `guidance/audit.md` and
  `guidance/resolve.md`, `GEMINI.md` and its installed template, and
  `.agents/schemas/autonomy_prompt.md`.
- `review-check` accepts a hand-built export whose `warrant_source` is `none` while a warrant is
  present, and records it as `none`.
- `dev/scripts/check.sh` does not run `hyper_firewall.py check`, so a drift of the rendered
  settings is caught only by the compat run.
- A detected project language `none` is sticky, so its `--lang` notice prints once.
- `--files=python-rules` on an install recorded before this release is refused until the next full
  upgrade.
- The README's `--files` table names the Python rule targets and not the Node ones.

### Residue
- R1 (dev experiments failed on an uncommitted version bump): fixed
  (`dev/experiments/advisor/run_arm.py`).
- R2 (the upgrade copy test assumed seven roles): fixed (`dev/scripts/upgrade_copy_test.py`).
- R3 (the park re-check and the per-pass log line): fixed (`openrig/hacf/bin/hacf-host.py`).
- R4 (a live park and restore trial): not a build item; TJ's call.
- R5 (a seat rooted above the repository gets no lore ticket): fixed for bulk approval
  (`apply-review` is the person's own command and needs no ticket); deferred (to v0.7.x, loading the
  hooks for such a seat needs a seat-level hook).
- R6 (a duplicate Known-issues bullet): fixed (this file, the 0.6.8 section).
- R7 (a stale comment): fixed (`.agents/scripts/hyper_spec.py`).
- R8 (an unused variable): fixed (`.agents/scripts/hyper_update_merge_engine.py`).
- R9 (a test inherited an environment variable): fixed (`dev/tests/telemetry/test_startup_probe.py`).
- R10 (manual host verbs logged no line): fixed (`openrig/hacf/bin/hacf-host.py`).
- R11 (an unused function): fixed (`openrig/hacf/bin/hacf-host.py`).
- R12 (an incomplete `fyi_tags` comment): fixed (`openrig/hacf/host.example.yml`).
- R13 (OPS.md's wording for the routing destination): fixed (`openrig/hacf/OPS.md`).
- R14 (the dev test rig copied `.venv`): fixed (`dev/test_rig.py`).
- R15 (`status` showed a stopped rig with no record as running): fixed
  (`openrig/hacf/bin/hacf-host.py`).
- R16 (the lore cleanup pass): not a build item; TJ's call.

## [0.6.8] - 2026-11-27

### Added
- OpenRig 0.7.24 is accepted by the person, with its compat baseline; its one watched change
  (`scaffold-placeholder.js` no longer counts a blank numbered item as authored) matches HACF's own
  lint.
- Advisor experiment kit (dev only, not installed): `dev/experiments/advisor/` and advisor and helper columns in `collect_metrics.py`.
- Host sweep (dev only, not installed): `dev/scripts/host_sweep.py [--apply] [--json]` lists, and
  with `--apply` removes, only HACF's own leftovers: compat run dirs whose owner is dead (or that
  have no owner record and are over 24 hours old), their orphaned loopback listeners, and
  `hacf-test-<project>-<stamp>` rigs over 6 hours old. A listener is signalled only after its
  command line, run dir, user and start time are re-checked.
- Dev test rig (dev only, not installed): `dev/test_rig.py run --project <root> [--seats <ids>]
  [--full --approval <qitem>] [--keep-copy] -- <test argv>` copies a project under `$TMPDIR`, cuts
  its `rig.yaml` down to the chosen seats, launches it as `hacf-test-<project>-<stamp>` inside one
  heavy-job scheduler job, runs the command, and always deletes that rig, verified absent, and the
  copy. The delete is refused for any name but this run's own; a full-size rig needs an approval
  row. The command also gets `HACF_TEST_RIG_COPY`; a copy with an absolute or escaping symlink or
  a `.git` file is refused; an unfinished or failed `rig up` is stopped before the delete; and the
  heavy lock is held until the cleanup has finished.
- The cross-rig status view: `hacf-host.py status --json` shows each rig with its project, tier,
  state (`running`, `paused-by-person`, `parked-waiting`, `restore-failed`, `unmapped` or
  `ignored`), what `rig ps` says, parks in the last 24 hours and the last restore's seconds, plus
  the heavy job's holder and queue, the idle point, foreign heavy processes, the supervisor and the
  last park and restore lines. `status --md`, the same as bare `status`, writes it to `status.md`
  and `status.json` in the host state dir. Every form is zero-token and runs no `rig` command but
  `ps`.
- The idle point: `hacf-host.py idle-point request --purpose <text> [--ttl <hours>]`, `wait
  [--timeout <s>]`, `release` and `status [--json]` drain a host before maintenance. While one is
  in force, only rigs with a slice in flight start heavy jobs, leads hand off no new slice and
  auto-park restores nothing. `wait` exits 0 only when every running rig is at a boundary, parked
  or paused and no heavy job holds the lock (an unmapped running rig counts as in flight), and 75
  at its timeout. It never installs, upgrades, stops or parks anything, and it expires after 6
  hours by default. The OpenRig watcher's upgrade request names the commands.
- A supervisor-parked rig whose record cannot start a restore (no snapshot id, or no park entry)
  is marked `restore-failed` with one question row and no longer holds the pass's one restore.
  `status --json` and `supervisor status` list records that cannot be read.
- Auto-park, opt-in and off by default (`autopark.enabled: false`): `hacf-host.py supervise
  --once [--dry-run]` parks a mapped rig that has only waited on the person's question rows for
  `grace_minutes` at a slice boundary, and restores a rig it parked when a row it can act on
  arrives or those rows are over. At most `max_parks_per_day` parks per rig, one park and one
  restore per pass, paused rigs untouched, restores deferred during an idle point, anything
  unknown parks nothing, every decision in `supervisor.log`. `supervisor install|remove|status`
  runs a copy of the script every 2 minutes under a systemd user timer (Linux only), with the
  installing shell's `PATH` and host variables; an older copy never replaces a newer one.
  OPS.md "Auto-park" has the rules.
- Pause, resume, park and restore: `hacf-host.py pause <rig> --reason <text> [--stop]`,
  `resume <rig>`, `park <rig>` and `restore <rig>` for the person, or the operator on the person's
  word (a seat of a mapped rig is refused). They act only on a mapped rig, and `pause` and `park`
  only at a slice boundary. A park verifies its snapshot, reads the boundary again before
  `rig down` and verifies that every seat stopped. A restore waits for memory and accepts only
  `fully_restored` from the expected snapshot; a refusal with no seat running is retried after 2,
  4 and 8 minutes; anything else marks the rig `restore-failed` and sends one question row, with no
  retry. Rigs listed in `paused_files` are left alone, and those files are never edited.
- The kit carries the host tool: `bin/hacf-host.py` and `host.example.yml` come with `--rig`, and
  `seat-config-upgrade.py` adds or replaces both in a live spec. OPS.md has a new "Host
  operations" section (the scheduler, the host config, and who may run which verb), the lead's
  guidance sends heavy commands through `job run`, and the rig README points to both.
- The heavy-job scheduler: `hacf-host.py job run --job <name> [--ram-mb N] [--gpu] [--rig <r>]
  [--wait-s N] -- <argv>` runs one heavy job at a time on a host. Jobs queue by the priority tiers
  of `host.yml`, then by arrival. While the first in line does not fit, a later job that fits may
  run, until the first has waited `reserve_after_minutes` (default 10); the host is then reserved
  for it. A job starts only with `MemAvailable` >= max(6144 MB, its `--ram-mb` + `reserve_mb`);
  a `--gpu` job also waits for `nvidia-smi` and `foreign_heavy_patterns`. During an idle point
  only a mapped rig that is not at a boundary is admitted. A wait that runs out exits 75.
  `hacf-host.py job status [--json]` shows the holder, the queue and the host. HACF's own
  `dev/scripts/host_gate.py` is now a client of this code, with the same command line,
  environment variables, lock path and exit codes.
- `openrig/hacf/bin/hacf-host.py`, the core of the host tool: the shared host state dir
  (`hacf.host/v1`, atomic writes under a lock, unknown keys kept; newer state makes an older
  client write nothing and exit 75), the host config
  `${XDG_CONFIG_HOME:-~/.config}/hacf/host.yml` (`hacf.host-config/v1`: priority tiers, the
  explicit rig → project binding and `ignore_rigs`), `config check [--json]`, which also warns
  about each running rig that is neither bound nor ignored, and a `status --json` skeleton.
  `openrig/hacf/host.example.yml` lists every key at its default. A verb a build does not have
  prints `not in this build`.
- `hacf-host.py boundary <rig> [--json]` says whether a rig mapped in `host.yml` is at a slice
  boundary, from fresh reads: every seat idle and needing nothing, no in-progress queue row
  addressed to it, every slice of its project `compiled`, `audited` or `superseded`, and no heavy
  lock held or job queued. Anything unknown is "not at a boundary", with the reason; exit 0 yes,
  1 no, 2 for an unmapped or ignored rig. It only reads. The same script now has the writer of a
  rig's resume point (`rigs/<rig>.resume.md`), which `pause` and `park` call.

### Fixed
- Host operations: a restore by `rig up --existing` is verified from the top-level `snapshotId`
  that OpenRig 0.7.23 and 0.7.24 return. Before, every such restore was marked `restore-failed`.
- Auto-park: the grace counts from the later of the first eligible pass and the running seats'
  newest `lastActivityAt` in `rig ps`, so output between two passes restarts it. A running seat
  without that time makes the rig not eligible.
- Dev test rig: a test rig's question and update routing is pinned to a stub seat inside it and
  checked before the launch, and its open queue rows are closed before the rig is deleted.
- The host tool finds a project rig's kit in OpenRig's specs dir when `rig specs ls` does not
  list it yet, and names a kit older than v0.6.7 instead of a raw seat-config error.
- `hacf-host.py job run` (and HACF's `host_gate.py run`) now handles SIGTERM, SIGINT and SIGHUP
  from before it waits for the lock: a stop that arrives before the command starts ends the run
  with no command, the lock and ticket released, and exit 128 + signal.
- An OpenRig compat run killed before its cleanup no longer leaves its loopback listener running:
  the listener exits when its parent is gone, and the run dir records its owner.
- The OpenRig watcher installer, run from a seat, now refuses before writing anything: it never
  records the seat's `rig` shim, and `--uninstall` and install both stop without a user session
  bus (`DBUS_SESSION_BUS_ADDRESS=disabled:...` or no `XDG_RUNTIME_DIR`), also with `--dry-run`.
- The host supervisor finds an installed project's HACF kit in the rig's OpenRig live spec, so its
  question check, restore-failed escalation and park FYI no longer fail on a path only the HACF
  repo has.
- The watcher's checker self-test no longer reports `checker broke` for a version that matches its
  own baseline: `help` now lists only baselines whose help text changed. An expectation recorded
  under the old rule is re-recorded once.

### Known issues
- A client from before v0.6.8 takes the heavy-job lock without a ticket, so it can run ahead of
  queued jobs whatever their priority. Only one heavy job still runs at a time.
- The auto-park service's time limit (`restore_timeout_s` + 360 seconds) does not cover the worst
  pass: the 2, 4 and 8 minute retries of a refused restore, or a slow park before a restore, can
  reach it. systemd then stops the pass; the park or restore it cut is marked `restore-failed` and
  one question row is sent.
- Auto-park is off by default, and its supervisor runs only with a systemd user session (Linux).
- OpenRig gaps found while building the host layer (no held rig state, no row-arrival hook,
  best-effort snapshots, no per-rig memory figure) are drafted for an upstream report, not filed.
- The live auto-park trial was a dry run and found three defects (a good restore judged failed, the
  grace sampled only between passes, a test rig's question reaching a real destination). They are
  fixed under Fixed above; the new grace rule is tested with fakes only and has had no dry-run
  trial, and auto-park stays off.
- The park and restore cycle after those fixes ran live on OpenRig 0.7.23 only, with one seat;
  0.7.24 has not been run live.
- The dev test rig's closing of its open queue rows is tested with a fake `rig` only: the live
  cycle made no row.
- The grace is judged in the supervisor's pass; the check just before `rig down` does not read
  `lastActivityAt` again. Whether output a pane repeats while idle keeps a rig from parking is not
  measured.
- A rig whose HACF kit is older than v0.6.7 reads as unknown in the supervisor's question check and
  is never parked.
- `status` shows `running` for a stopped rig that has no HACF record.
- A manual park or restore writes no `park` or `restore` line to `supervisor.log`, so the park log,
  the restore timings and the daily park count cover the supervisor's cycles only.
- `supervisor.log` does not record each pass's five park conditions.
- A signal sent straight to the `job run` process frees the heavy-job lock after its 10 second
  grace, even if the job is still cleaning up.
- Changes to host scripts outside HACF, so that they skip parked and paused rigs, are not made.
- The advisor experiment's run is not part of this release.

## [0.6.7] - 2026-11-27

### Added
- `progress-report.py` fills its cost, human, test and gate cells. `--telemetry <dir>` gives tokens
  and cost, each a list-price equivalent, from the release's own `collect_metrics.py` scorecard
  (each release's `telemetry_hint` holds the arguments that make it). `--queue rig` (read-only) or
  `--queue-export <file>` gives questions, answers and decisions by the `hacf:question` /
  `hacf:answer` tags and their legacy names `question-for-tj` / `tj-answer`.
  `--junit <X.Y.Z>=<file>` gives tests passing and collected, and `--gates-file <file>` the Phase 3
  gates; those two take exactly one `--project`.
- `openrig/hacf/bin/progress-report.py --project <root> [--project <root>]... [--host] --out-dir
  <dir>`: a read-only, zero-token progress report. It writes `progress.json`
  (`hacf.progress-report/v1`), `progress.md` and `progress.html` with four sections (headline, per
  release, quality and safety, human in the loop) and a Total row on each per-release table, per
  project and, with `--host`, as a roll-up. Every cell without a source reads "not recorded";
  nothing is estimated, and no model or network is used. `--collect-cases` is opt-in and counts
  pytest cases per release inside `bwrap`. `--validate` checks a `progress.json`.
  `seat-config-upgrade.py` carries the tool into a live spec.
- `openrig/hacf/bin/herdr-view.py --rig <rig> [--fix-size-only] [--dry-run]`: one command for a
  team's Herdr view. It sets the seats' tmux windows to `window-size latest`, reopens a missing or
  detached view, lays the seats out from the rig spec (the lead on top, then rows of three), closes
  only idle shells, restores the focus and writes to no other space. `seat-config-upgrade.py`
  carries it into a live spec.
- Question and update routing is config: `seat-config.py resolve --section routing --json`, which
  every seat now runs before asking (`startup/protocol.md`). The shipped default is the same
  discovery rule as before; `overrides.yml` may name a fixed session. Question, update and
  relayed-answer rows carry `hacf:question`, `hacf:update` or `hacf:answer`.
- Six seat presets in `openrig/hacf/presets/` (`claude-opus-5-5`, `claude-sonnet-5-5`,
  `claude-haiku-5-5`, `tiered`, `codex`, `agy`), none selected by default. Each states what was
  tested in a `tested:` line, which `seat-config.py validate` now requires of every preset.
  `seat-config-upgrade.py` carries `presets/` into a live spec like the other adapted files.
- `seat-config-upgrade.py` prints an apply line with its effect time for each seat config v2 key
  (`tools`, `skills`, `instructions`, `harness`, `routing`), renders the resolved `skills` and
  `instructions` into the live `agents/hacf/agent.yaml` at apply (recorded in
  `seat-config.rendered.json`), lists default vs override for the new keys, takes
  `--project-root`, and never copies or writes `agents/hacf/local/`. OPS.md has the recipe that
  moves a local `roles.yml` edit into `overrides.yml`.
- Seat config v2 (`hacf.seat-config/v2`, `-overrides/v2`, `-preset/v2`): `tools`, `skills`,
  `instructions` and `harness` per seat and a top-level `routing` are real keys. Unset routing is
  the shipped discovery rule. The floor is checked: `AskUserQuestion` stays denied and
  `codebase-memory-mcp` is never denied. v1 files are still read. A harness other than
  `claude-code`, `codex` or `pi` is accepted but deferred, and not applied.
- `seat-rules.py` prints each role's denies with the `tools` edits of `overrides.yml` applied.
- OpenRig 0.7.23 is in the shipped contract, accepted by the person on a compat REVIEW against 0.7.21
  (only the slice.yaml template differs: it gained an optional `execution.depends_on` block). Its
  committed baseline holds the `agy` harness files.
- The release export gate has an eleventh step, `openrig-contract`: each release row from 0.6.7
  declares `openrig_accepted`, and the gate fails when the exported contract's versions differ from
  it or hold a watcher acceptance.
- The daily OpenRig watcher self-tests HACF's checker on the installed OpenRig against an expectation
  keyed by that version, and for an accepted patch above the installed version raises one verifiable
  upgrade request to a configured operator, which it withdraws, supersedes or expires when the facts
  change. FYI rows tell the row destination before and after. The watcher never upgrades anything.
- The daily OpenRig watcher keeps an outbox: a queue row is written to disk before it is sent and
  re-sent with its request id until it lands. `openrig_watch.sh --row-check` sends one verified row,
  and the installer runs it under the unit's environment when `--row-destination` is given. New
  install options: `--upgrade-destination`, `--harness` (repeatable) and `--failure-notify-cmd`, a
  notifier the unit's `OnFailure=` runs when a watcher run fails (a desktop notification is visible
  only while you are logged in). Each run has a time budget the unit's timeout covers.
- The OpenRig compat run has a `harness` step (default `agy`, `--harness <name>` repeatable): the
  candidate's own preset parser loads each community harness's example presets in isolation, the
  launcher and runner are syntax-checked, the launcher's four cases run against a stub (no real
  `agy`, model or key), and the example files are compared byte for byte with the baselines. A
  changed, unreferenced or absent harness is REVIEW and can never be accepted, a broken one is
  FAIL, and a checker inability is SETUP-ERROR.

### Fixed
- The progress report shows replans, first-pass audit % and rework rounds as 'not recorded' for a
  release built before HACF recorded them (v0.6.4), and a CHANGELOG section without an Added heading
  uses the audited-slice fallback.
- The progress report shows the collected cases a project's pytest configuration deselects,
  lists every partly-unknown cell's reason, explains its human-decision and lore columns, and
  reports a missing Known issues heading as 'not recorded'.
- A seat's cost no longer reads unknown because of Claude Code's zero-token `<synthetic>` records; a
  record with zero tokens costs $0 whatever its model.
- Escape tracking also reads the JSON form of the `escape_tracking: v1` marker.
- The progress report showed `$0.00` for a release whose seats OpenRig had not sampled;
  `collect_metrics.py` now also reads seat sessions from OpenRig's `sessions` table, and a release
  with no telemetry record is 'not recorded'.
- `dev/telemetry/collect_metrics.py` no longer reports OpenRig's rate-limit-window samples as
  "samples without a session id", and counts the real ones in a new `samples` key.
- `seat-config-upgrade.py` replaces a live `roles.yml` that differs from HACF's only in comments
  or layout (no setting differs), and plan prints its diff; it used to refuse it.
- A project skill whose `SKILL.md` lacks a `description` or a body is no longer rendered into a
  seat's skills (OpenRig 0.7.23 would not take it); `seat-config.py` names what is missing.
- A wildcard `add_deny` that could deny `codebase-memory-mcp` is refused, and so is an
  `instructions` entry when `agents/hacf/local` itself is a symlink.
- A skill found only in `<project>/.agents/skills` is no longer rendered for a `claude-code` seat,
  which OpenRig 0.7.23 would not find.
- The daily OpenRig watcher stayed silent for a day on a setup error, and an alert whose queue row
  failed ended in `history.log` only. The first setup error of a stream is now a "checker broke" row
  (the old latch is cleared on migration), a failed row is retried by later runs, and the steps
  after the new-version step run after every outcome.
- Since v0.6.2, an OpenRig compat run on a clean tree (every daily watcher run) ended SETUP-ERROR at
  the tree step, so OpenRig 0.7.22 and 0.7.23 were never judged. The tree step now commits a clean
  tree (`--allow-empty`), and the harness provisions the clone's ledger from its own lore anchors,
  so such a run reaches `delegate-verify` instead of a false FAIL. A watcher picks the fix up only
  when its worktree is advanced.
- A compat run on an unlisted in-range OpenRig failed HACF's own oracle tests, which assumed the
  contract lists exactly the shipped versions (those tests now derive an unlisted version, and the
  exact contract check outside harness runs tolerates only the watcher entries a harness marker
  names). A watched template renamed in OpenRig (0.7.23's `sliceManifest`) or missing from the
  package was a SETUP-ERROR and is now REVIEW; a harness inability is still a SETUP-ERROR, and a
  seed run stays strict.

### Changed
- `progress-report.py` reads lore status from `lore_hypergraph.yml` at each tag; each lore file's
  Status line is used only for a tag without the graph.
- Every role denies `mcp__treg`, an external paid tool service (TJ).
- `seat-config-upgrade.py` now **refuses** a locally edited `roles.yml` (it used to keep it): the
  plan prints the diff and the `overrides.yml` lines that carry the edit, and apply writes nothing.
  `--take-hacf roles.yml` still replaces it.

### Deprecated
- `openrig/hacf/bin/view-layout.sh`: use `herdr-view.py`. Its flags, moves and exit codes are
  unchanged; it now also prints `view-layout.sh is deprecated; use herdr-view.py` on stderr.

### Known issues
- `harness` values other than `claude-code`, `codex` and `pi` are validated and reported but not
  applied in v0.6.7.
- OpenRig 0.7.23 stores a rig's `env:` only when the rig is created (`rigspec-instantiator.js:522`,
  `:1377`); restore, fresh launch and handover read that stored value, so
  `ENABLE_CLAUDEAI_MCP_SERVERS` reaches only the seats of rigs created with it. A draft for an
  upstream report is with TJ, not filed.
- `harness: agy` (or any community harness) in a seat config is validated and reported but not
  applied: OpenRig 0.7.23 has no per-seat path for a community harness, so `seat-config-upgrade.py`
  prints it as deferred.
- The progress report leaves some cells 'not recorded' by design: Lint / format / types and Licence
  check (no per-release record exists), Regressions caught (the template defines no source) and the
  recommended / not split of Decisions (the queue records no chosen option, OpenRig 0.7.23).
- The progress report's "tracked" rule skips an audited slice that has no `PROGRESS.md` at the tag,
  so the other slices alone can make its release tracked; for a release with no such file at all,
  the 'not recorded' reason can name the wrong cause. Both are left for a later release.

## [0.6.6] - 2026-11-25

### Added
- The per-seat config format: `openrig/hacf/seat-config.yml` (HACF's defaults, one entry per role;
  the tiered ones are in the H5 line under Changed), your own `overrides.yml` beside it (never written by HACF, git-ignored here,
  refused by the release export), `bin/seat-config.py` to validate and resolve default < preset <
  override, and the context guard taking its caps through it (CLI unchanged; an invalid overrides file
  means HACF's defaults plus one durable alert).
- seat-config-upgrade's plan and apply print each seat's model change against its live
  `rig ps --full` state, with the `set-model`, `set-effort` and fresh-launch commands and an Opus
  rollback (lead last), list each new default an override hides, keep a locally edited defaults
  file, print `manual (...)` where the host lacks the verbs, and never copy, back up, restore or
  checksum your `overrides.yml`.
- `collect_metrics.py` reports dollars (a dated price table, `dev/telemetry/prices.yml`) and tokens
  per slice by effective model, flags mixed-model slices, and gives per-slice size.

### Changed
- Tiered models per seat, from the v0.6.6 H5 experiment (`dev/telemetry/h5-v066.md`): build-execute
  ships `claude-sonnet-5-5` at medium effort and desk-scribe ships `claude-haiku-5-5`, because each
  held against rules fixed before the switch; orch-lead did not hold (one finding) and every other
  seat stays `claude-opus-5-5`. A seat gets a new model only through the printed commands
  (`seat-config-upgrade.py plan`); OPS.md has the apply and revert-to-Opus recipes.

### Fixed
- seat-config-upgrade's seat half skipped every seat on a live rig (it read `rig ps` without
  `--full`); it now reads `profile` from `--full`, and copy-test check 5 fails unless every HACF
  role is planned.
- Uninstall left `.agents/state/install/source.json` behind (KI-3): `HACF-uninstall.sh` now removes
  it as its last cleanup step, only when no step failed, so a failed uninstall stays re-runnable.
  The rest of `.agents/state/` is kept as before.
- `HACF-install.sh --rig` ended with GNU-only `mv -T` and failed on macOS (K10); the final move is
  now one `rename(2)` through python3, which still refuses to move into a directory that appeared
  during the install.
- `hyper_migrate.py detect` raised `legacy_field_notes` for any bullet under `## Field Notes (legacy)`,
  so an edited `activeContext.md` kept reporting a migration that never happened (D2); it now
  raises it only when Task 13 would move an entry, using the same predicate.
- An install with Claude Code selected backed up `.claude/settings.json` after its own earlier write
  (KI-6); the installer now passes `--written-sha` for bytes it wrote itself, so that needless backup
  is gone, while a user's own file is still backed up exactly once, byte-equal, and no backup is
  ever deleted.
- Uninstall left HACF's legacy `hyper-tutorial` pointers and a finished `*.hacf-v0.6.0.md` sidecar behind
  (K9): it now removes a pointer only when its sha256 is listed for that exact path in its own clone,
  and a sidecar only when it equals the HACF block still in its instruction file. Anything that may
  hold an unfinished merge is always kept and reported.

### Corrections to earlier Known issues

Released entries are not edited; these lines settle what the 0.6.5 entry promised for this release.
- Shipped: KI-3 (`source.json` surviving uninstall; Fixed, above), K10 (`--rig` and GNU `mv -T`),
  D2 (the `hyper_migrate.py detect` false positive), KI-6 (the double write of
  `.claude/settings.json`) and K9 (the legacy `hyper-tutorial` leftovers after uninstall).
- Shipped: the upgrade copy test now checks every HACF seat of a rig and works on an uncommitted tree,
  and 0.6.5's seat half, which skipped every seat on a live rig, is fixed (Fixed, above).
- Deferred, unplanned (no version is promised): KI-1 (lock files left in `.git/hacf/locks`), KI-2
  (`/hyper-update` refusing after a local-source install), KI-4 (narrowing `--ides` leaving files),
  KI-5 (`/hyper-update` without `--source`), K11 (exact ruff parity for a nested config in a
  root-excluded tree), `symbol_impact --include-tests`, the `.mcp.json` `env` block for the code-graph
  daemon, and the shared uv caches.
- Measured (F20): on the 7 eta seats, the `mcp__claude-in-chrome` and `mcp__easel` tools are gone,
  `codebase-memory-mcp` stays (17 tools), and 9 of 9 rules hold. This settles 0.6.5's "effect on live
  seats is unmeasured". No token figure is claimed.

### Known issues
- Record correction: the v0.6.0 export commit message says the S04, S08 and S11 recorded live-test
  fixtures ship unedited. They were left out of v0.6.0-v0.6.2; from v0.6.3 they ship as
  keep-list-cleaned copies (`dev/tests/fixtures/recorded/`). A pushed commit message cannot change.
  (still open in 0.6.6)
- The optional code graph (codebase-memory-mcp) shares one daemon per user unless
  `CBM_RUNTIME_DIR` differs between runs; HACF's own runs are isolated, the daemon Claude Code launches
  from `.mcp.json` is not. (still open in 0.6.6)
- codebase-memory-mcp caps a project name at 128 characters, and the name is derived from the
  checkout path; the workaround is a shorter checkout path. (still open in 0.6.6)
- The repository moved to `https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework`. An
  existing install keeps its pinned old URL and works through GitHub's redirect; to move it, run
  `/hyper-update --upstream-url https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git`.
  (still open in 0.6.6)
- Of the 127 test functions left out of the public v0.6.2 tree, 110 are back in the public suite.
  The 17 that read HACF's private development records stay in `dev/tests/private_records/`, the one
  test directory still left out of every export. (still open in 0.6.6)
- A rig `env:` key reaches a running rig only at a whole-rig `rig down`/`rig up`
  (`openrig/hacf/OPS.md`); OpenRig has no verb that updates a running rig's env. (still open in 0.6.6)
- Live seats' first-turn context (about 48.7k-50.4k tokens) is above the headless probe's
  36.9k-41.9k; not re-measured in 0.6.6. (still open in 0.6.6)
- The hacf OpenRig team's context guard and its checkpoint watchdogs are armed on the rig named
  `hacf` only; arming another team is the operator's step at that team's own upgrade. (still open in
  0.6.6)
- H5 (directional, not a release gate; `dev/telemetry/h5-v066.md`): build-execute (`claude-sonnet-5-5`,
  medium) and desk-scribe (`claude-haiku-5-5`) held and ship as tiered defaults; orch-lead did not hold
  (one finding) and stays on `claude-opus-5-5`, like every other seat. At n = 8 non-mixed slices (9
  measured), median list-price dollars per slice were 3.06 against B2's 6.08 and median tokens
  14,083,273 against 18,891,038; the -35% to -55% target is not met on this window (median tokens
  -16.6%, cost-weighted -22.9%, over the 9 slices). Dollars are API list-price equivalents, not what
  the account is billed; v0.6.6 has no post-release escape window and B2 had one.
- The shipped model ids (`claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-opus-5-5`) age while HACF is
  parked; override a retired id in `overrides.yml`.
- A fresh `rig up` runs each seat on the harness default until the commands seat-config-upgrade
  prints are run.
- Restoring to 0.6.5 leaves `overrides.yml` in place, which 0.6.5 does not read.
- seat-config-upgrade's `set-model`, `set-effort` and `ps --full` verbs were measured on OpenRig 0.7.16
  and 0.6.13 by the builder; the audit did not re-run that measurement, and no other OpenRig version
  was tested (the plan probes each verb at run time and prints `manual (...)` where one is missing).
- Privacy scan of the working tree: 0 of the 10 v0.6.6 audits recorded an `unknown` result (all 10
  ran it, exit 0).

### Known limits
- KI-6: after HACF writes `.claude/settings.json`, the installer hashes the file on disk, not the
  bytes the firewall wrote. If the user saves the file in the milliseconds between that write and the
  hash, during an install, HACF's next write in the same install can skip the backup of that one
  save. The user's original file is always backed up first.
- K9: the uninstaller decides in its plan and removes without hashing again. If a legacy
  `*.hacf-v0.6.0.md` sidecar is edited between the confirmation and the removal, inside one
  uninstall run, that edit is lost.

## [0.6.5] - 2026-11-24

### Added
- `openrig/hacf/bin/seat-config-upgrade.py` (plan/apply/restore): carries HACF's seat configuration
  into a live rig spec. It changes files only (backup outside the spec library, atomic writes under
  a lock, one rig.yaml key, auto-restore on any failure after the backup, a refusal on a dirty
  source checkout) and prints the seat half, orch-lead last.
- A per-project daemon runtime for HACF's own code-graph runs: every codebase-memory-mcp process
  `hyper_codegraph.py` starts gets `CBM_RUNTIME_DIR=$XDG_RUNTIME_DIR/hacf-cbm/<12-hex>` (or
  `${XDG_CACHE_HOME:-~/.cache}/hacf-cbm/run/<12-hex>`), created 0700; a caller's own value is kept,
  and `CBM_CACHE_DIR` is untouched. A dir codebase-memory-mcp cannot use (socket path over 107
  bytes, a parent that is not yours or is group/world-writable) refuses the run before any process
  starts, never falling back to the shared `/tmp/cbm-daemon-<uid>/`; `doctor` reports the dir.
- `dev/scripts/upgrade_copy_test.py` (dev only, not shipped): the upgrade copy test. `fixture`
  mode (offline, the auditor's run) and `live` mode (the lead's run on throwaway copies, inside
  bwrap) both run nine checks: originals hashed and copied, a pinned `--source --ref` install,
  `.mcp.json` byte-identical across two installs, seat-config plan/apply, `rig spec validate`,
  a byte-identical restore, untouched originals and an unchanged `rig specs ls`.
- `hyper_codegraph.py index --if-stale` re-indexes only when the recorded commit is not HEAD;
  hyper-execute runs it before the blast-radius updater when a code-graph backend is selected.
- `--no-mcp-entry` (recorded as `mcp_entry: skipped`, kept by a plain re-run) and `--mcp-entry`:
  the installer writes no codebase-memory-mcp MCP entry and leaves an existing one alone.
- The saved installer copy (C2): each install writes `.agents/state/hacf/installer/HACF-install.sh`
  and records its `installer_sha256`; run from there, the copy refuses on a sha256 mismatch. The
  uninstaller removes it.
- `release_export.py scan --tree worktree|head` and check.sh's privacy-scan leg (exit 3 = unknown
  without the per-user digest file).

### Changed
- The per-role caps in `openrig/hacf/caps.yml` follow TJ's 2026-11-24 approval: architect 190000,
  red-team 190000, resolve 270000, execute 330000, audit 220000; lead and scribe unchanged.
- Every role in `openrig/hacf/roles.yml` also denies `mcp__claude-in-chrome` and `mcp__easel`
  (bare server denies), and OPS.md says a rig `env:` key reaches a running rig only at a whole-rig
  `rig down`/`rig up`, the operator's or the person's call (`rig seat launch --fresh` does not re-read it).
- The context guard's host line is documented per rig: one `--rig <rig>` line per HACF rig on the
  host, with `hacf` as the worked example; `--arm-checkpoints` arms only that rig's seats.

### Fixed
- A plain installer re-run keeps the recorded pin (C3): `source.json` records the resolved
  full sha, never `HEAD`, and a recorded commit missing from the checkout refuses and names `--ref`.
- A remote install records the fetched installer's version, not the running script's (C4).
- An upgrade no longer flips the code-graph MCP entry: the recorded install method decides its form, an
  older HACF uvx entry is upgraded, a user's entry is kept, and the report names what was written.
- The lore gate allows `propose`, `note` and the read verbs (`list`, `show`, `validate`, `graph`)
  in a shell heredoc, and denies hyper_lore behind an unknown wrapper (`flock`, `script`,
  `unbuffer`, …): a command that mentions hyper_lore and is neither a resolved call nor a read of
  data by one of a closed list of programs is unresolved. A Python body's bypass reason names
  `--body-file`.
- The lore gate denies hyper_lore fed its verb through `xargs`/`parallel` (stdin, a replace
  string or `:::`), and a read of hyper_lore that a leading assignment, an earlier command in the
  same call or a path could redirect to another program. It no longer denies HACF's own pytest and
  ledger commands that name hyper_lore files: a closed list (`pytest`, `python3 -m pytest`, and
  `python3 .agents/scripts/` + `hyper_ledger.py`, `hyper_spec.py`, `hyper_scope.py`,
  `hypergraph_updater.py`, `archive_specs.py`, optionally after `uv run --locked`).
- `view-layout.sh` arranges only the Herdr workspace labelled with its `--rig`, so a second HACF
  team on the same Herdr is left alone; no such workspace moves nothing.
- A read-only updater run (`--from-diff` without `--apply`) no longer re-marks lore stale: it
  writes no lore and reports the ids it would mark as `lore_stale_candidates`.
- The lore gate no longer takes `--` or an option as hyper_lore's verb: a call resolves only when its
  first argument is exactly one of hyper_lore's subcommands (`-h`/`--help` alone gets no decision).

### Known issues
- Record correction: the v0.6.0 export commit message says the S04, S08 and S11 recorded live-test
  fixtures ship unedited. They were left out of v0.6.0-v0.6.2; from v0.6.3 they ship as
  keep-list-cleaned copies (`dev/tests/fixtures/recorded/`). A pushed commit message cannot change.
  (still open in 0.6.5)
- The optional code graph (codebase-memory-mcp) shares one daemon per user unless
  `CBM_RUNTIME_DIR` differs between runs. (still open in 0.6.5 for the daemon Claude Code launches
  from `.mcp.json`; HACF's own runs are now isolated, below)
- codebase-memory-mcp caps a project name at 128 characters, and the name is derived from the
  checkout path; the workaround is a shorter checkout path. (still open in 0.6.5)
- The repository moved to `https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework` (the
  old URL is in the 0.6.3 Known issues). An existing install keeps its pinned old URL and works
  through GitHub's redirect; to move it, run
  `/hyper-update --upstream-url https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git`.
  (still open in 0.6.5)
- Of the 127 test functions left out of the public v0.6.2 tree, 110 are back in the public suite.
  The 17 that read HACF's private development records stay in `dev/tests/private_records/`, the one
  test directory still left out of every export; on a public clone that directory skips with one
  stated reason. (still open in 0.6.5)
- The code-graph daemon that Claude Code launches from `.mcp.json` is still shared across
  projects. HACF's own code-graph runs are isolated per project (Added, above), and an upgrade
  leaves `.mcp.json` unchanged. A host-neutral `env` block for that entry is planned for v0.6.6:
  codebase-memory-mcp does not create a missing runtime directory, so the directory must exist
  before Claude Code starts the server.
- Shared uv caches, the other half of 0.6.4's per-project item: not addressed in v0.6.5 and not
  yet scheduled. (still open in 0.6.5)
- The six v0.6.0 known issues (lock files left in `.git/hacf/locks`, `/hyper-update` refusing after
  a local-source install, `source.json` surviving uninstall, narrowing `--ides` leaving files,
  `/hyper-update` without `--source`, the double write of `.claude/settings.json`): scheduled for
  v0.6.6.
- K9 (the `hyper-tutorial` pointers, the empty `.claude/commands/hyper-tutorial.md` and the
  `AGENTS.hacf-v0.6.0.md` sidecar left after uninstall), K10 (`--rig` uses the GNU-only `mv -T`),
  K11 (exact ruff parity for a nested config in a root-excluded tree) and D2 (a
  `hyper_migrate.py detect` false positive on an edited `.agents/memory/activeContext.md`):
  scheduled for v0.6.6.
- `symbol_impact --include-tests` has no defined semantics yet: scheduled for v0.6.6.
- The role table's bare denies of `mcp__claude-in-chrome` and `mcp__easel` ship, but their effect
  on live seats is unmeasured: the headless `claude -p` probe attaches neither server (0 names,
  and a deny leaves server entries listed anyway). It is checked only after the operator applies
  the roles, by a live tool-list probe per seat. No token saving is claimed.
- A rig `env:` key reaches a running rig only at a whole-rig `rig down`/`rig up`
  (`openrig/hacf/OPS.md`); OpenRig has no verb that updates a running rig's env.
- Live seats' first-turn context (about 48.7k-50.4k tokens) is above the headless probe's
  36.9k-41.9k after 0.6.4's start-up trim; the gap is probably host MCP servers, onboarding and a
  live `CULTURE.md`. Not re-measured in 0.6.5.
- The hacf OpenRig team's context guard and its checkpoint watchdogs are armed on the rig named
  `hacf` only. The host line is now documented per rig; arming it on another team is the
  operator's step at that team's own upgrade.
- B2 (directional, not a release gate): not met by the collector's rule, n = 20 slices since the
  roles-v2 rollout against B0's 29. The median tokens per slice fell 41.4% (32.2M to 18.9M;
  cost-weighted -41.2%), past the 30% target, but escapes per slice read 0 for B0 and 0.2 for B2,
  and B0's 0 predates the escape counter that sees audit FAILs and builder halts, so that half is
  not like for like.
- Privacy scan of the working tree: no v0.6.5 audit recorded an `unknown` result (13 of 14 audits
  ran it; the first predates the scan leg).

## [0.6.4] - 2026-11-24

### Changed
- `hyper_spec.py lint` gains `--min-confidence N` (a compiled slice whose Confidence Mandate
  records no score or one below N fails) and `--mission-close` (a finished mission's `NOTES.md`
  needs a `## Lore capture` section with at least as many stories as replans); the NOTES template
  carries the section, resolve, the lead and the scribe run the checks, and default `lint` is
  unchanged.
- The hacf OpenRig team: new `bin/view-layout.sh --rig <rig> [--dry-run]` arranges a team's Herdr
  view into the recommended rows (the lead on top, the build row, the spec row), idempotently and
  from the rig's own seats; `docs/OpenRig-Team.md` gains "Recommended team view" (Herdr-only).
- The `commit-msg` hook adds the `Agentic-Framework: HACF v<version> (<mode>)` line when it is
  missing on a commit that has the `Agentic-Assistant` line (mode `OpenRig` under
  `OPENRIG_SESSION_NAME`, else `manual`; version from the manifest, else `HACF_VERSION`; nothing
  when the version is unknown); a commit without that line is never touched.
- The hacf OpenRig team: `bin/context-guard.sh` now requires `--caps openrig/hacf/caps.yml`, a
  per-role cap table checked against `roles.yml` (`HACF_CTX_MAX` is no longer read), never restarts
  a `planned_handover` role, accepts a stale usage sample only when the seat's transcript has not
  grown since it, and lets untracked `spec/active/` work block only the spec seats (the top-level
  `FAILED_WORKFLOWS.md` blocks nobody); the host line gains `--caps`.
- The hacf OpenRig team: `context-guard.sh --arm-checkpoints` keeps exactly one
  `context-usage-threshold` watchdog per running build-execute (at its cap) and orch-lead (at its
  handover cap), registering a missing one and never stopping one; `guidance/execute.md` and
  `guidance/lead.md` say what to do when it fires (a checkpoint note, never a commit; the lead
  relaunches the builder).
- Dev tooling only: every `dev/telemetry/collect_metrics.py` scorecard gains `context`, per seat and
  occupant the turns and peak resident context of its main transcript (`--context-series` writes
  each turn), and the new read-only `dev/telemetry/recompute_caps.py` proposes per-role caps from
  them for TJ's OK; `openrig/hacf/caps.yml` lists its re-evaluation triggers.
- Dev tooling only: the telemetry escape counter adds builder halts (`blocked` progress events) and
  `HACF-Replan-Of` replan commits to the audit FAILs, reports `escape_parts` per slice, backfills
  FAILs from loop records given with `--loops-dir`, and compares as `met (escapes unknown)` when a
  side's escapes are unknown; the audit, execute and resolve skills and guidance now record
  `audit_failed`, `blocked` (with the `escape_tracking: v1` marker) and the replan trailer.
- The hacf OpenRig team: `CULTURE.md` now carries the secrets ban itself (it reached seats only through
  OpenRig's default culture). Dev tooling only: `dev/telemetry/startup_probe.py`, a pinned `claude -p`
  probe of one role's turn-1 context and tool, MCP and skill inventory under each trim lever, its
  before table `dev/telemetry/startup-baseline-v064.md`, and a test that every role's delivered
  start-up set carries the required rules.
- The hacf OpenRig team: roles v2 (`roles.yml`) denies, per role, the built-in tools and MCP servers
  the start-up probe listed that the role file and its stage skill never name (never
  `codebase-memory-mcp`; `seat-rules.py --check` now accepts a bare `mcp__<server>` deny and refuses
  one of codebase-memory-mcp); duplicated start-up passages are removed; `OPS.md` applies roles v2
  and adds a compaction probe and the live turn-1 reading; `dev/telemetry/startup-after-v064.md`
  measures the result.
- The hacf OpenRig team: `rig.yaml` gains one rig-level key, `env: {ENABLE_CLAUDEAI_MCP_SERVERS:
  "false"}`, which turns off the account's claude.ai MCP connectors for every seat (project MCP
  servers such as `codebase-memory-mcp` stay), proven by `rig spec validate` on OpenRig 0.7.16 and
  0.7.21; `CULTURE.md` again carries the lore rule. Dev tooling only: the OpenRig compat check
  validates the shipped `rig.yaml` (a FAIL `spec-invalid` when it is refused) and runs its oracle
  from the moved `test_contract_pin_upgrade.py`.
- The two-line agent commit footer (`Agentic-Assistant: ...` then `Agentic-Framework: HACF v<version>
  (<mode>)`) is in the hacf team's `CULTURE.md`, the execute, audit and scribe guidance and the
  hyper-publish examples; the `commit-msg` hook now deletes `Claude-Session:` from an agent commit
  instead of adding a third footer line, and no longer uses GNU-only `sed -i`.

### Fixed
- Dev tooling only: the tests that need HACF's private records, the raw recorded captures or the
  private release history moved to `dev/tests/private_records/`, so a public clone's test run has no
  failure and no unexpected skip.

### Known issues
- Record correction: the v0.6.0 export commit message says the S04, S08 and S11 recorded live-test
  fixtures ship unedited. They were left out of v0.6.0-v0.6.2; from v0.6.3 they ship as
  keep-list-cleaned copies (`dev/tests/fixtures/recorded/`). A pushed commit message cannot change.
  (still open in 0.6.4)
- The optional code graph (codebase-memory-mcp) shares one daemon per user unless
  `CBM_RUNTIME_DIR` differs between runs. (still open in 0.6.4)
- codebase-memory-mcp caps a project name at 128 characters, and the name is derived from the
  checkout path; the workaround is a shorter checkout path. (still open in 0.6.4)
- The pinned re-run of a local-checkout install (D1) protects only re-runs of a v0.6.3 or later
  installer. A checkout moved to an older commit runs that commit's older installer; the saved
  installer copy planned for v0.6.4 is the cure. (still open in 0.6.4; the saved copy is now
  scheduled for v0.6.5, below)
- The repository moved to `https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework` (the
  old URL is in the 0.6.3 Known issues). An existing install keeps its pinned old URL and works
  through GitHub's redirect; to move it, run
  `/hyper-update --upstream-url https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git`.
  (still open in 0.6.4)
- Of the 127 test functions left out of the public v0.6.2 tree, 110 are back in the public suite.
  The 17 that read HACF's private development records stay in `dev/tests/private_records/`, the one
  test directory still left out of every export; on a public clone that directory skips with one
  stated reason. (still open in 0.6.4)
- A seat-config upgrade path for an existing team: scheduled for v0.6.5 (mission
  `v064-upgrade-path`). Until then the operator applies seat changes per seat
  (`openrig/hacf/OPS.md`).
- The saved installer copy, the cure for "D1 protects only re-runs of a v0.6.3 or later
  installer": scheduled for v0.6.5 (mission `v064-upgrade-path`).
- F2, a plain installer re-run rewrites `source.json`'s pinned ref: scheduled for v0.6.5 (mission
  `v064-upgrade-path`).
- An install without `--source` records the script's own version, not the version it fetched:
  scheduled for v0.6.5 (mission `v064-upgrade-path`).
- A per-project code-graph runtime and shared uv caches: scheduled for v0.6.5 (mission
  `v064-upgrade-path`).
- The six v0.6.0 known issues (lock files left in `.git/hacf/locks`, `/hyper-update` refusing after
  a local-source install, `source.json` surviving uninstall, narrowing `--ides` leaving files,
  `/hyper-update` without `--source`, the double write of `.claude/settings.json`): scheduled for
  v0.6.5 (mission `v064-upgrade-path`).
- K9 (the `hyper-tutorial` pointers, the empty `.claude/commands/hyper-tutorial.md` and the
  `AGENTS.hacf-v0.6.0.md` sidecar left after uninstall), K10 (`--rig` uses the GNU-only `mv -T`),
  K11 (exact ruff parity for a nested config in a root-excluded tree) and D2 (a
  `hyper_migrate.py detect` false positive on an edited `.agents/memory/activeContext.md`):
  scheduled for v0.6.5 (mission `v064-upgrade-path`).
- The four code-graph items (the install report names uvx while the uv-tool method writes a bare
  command; no stage re-indexes the code graph; no flag skips the `.mcp.json` entry;
  `symbol_impact --include-tests`): scheduled for v0.6.5 (mission `v064-upgrade-path`).
- The hacf OpenRig team's context guard (`bin/context-guard.sh`) and its checkpoint watchdogs are
  enforced on the rig named `hacf` only; per-rig guard and checkpoint lines for other teams are
  scheduled for v0.6.5 (mission `v064-upgrade-path`).
- B2, interim and not a verdict: n = 4 slices since the roles-v2 rollout (OPR.99.0.9.1-.4; .9.1
  only partly in the window), median 7.96M tokens per slice (cost-weighted 1.24M). The B2 verdict
  waits for n >= 8.

## [0.6.3] - 2026-11-24

### Added
- The hacf OpenRig team: `openrig/hacf/roles.yml`, a per-role table of the native tools each seat
  denies (every role denies `AskUserQuestion`), `bin/seat-rules.py`, which turns a role into
  `rig seat set-permissions --rules` JSON and checks the table against `agent.yaml` and a key-free
  `rig.yaml`, and `OPS.md`, the per-seat apply, probe and rollback recipe.
- Dev tooling only, not installed into projects: `dev/release_export.py`, which builds HACF's public,
  product-only release commits, leaving out HACF's private development records and the tests and
  recorded captures that cannot be published, and gates each one before a push: a privacy scan,
  `check.sh` and ruff on a public-only clone, install checks and the code-graph contract. It never
  pushes.
- Dev tooling only: `dev/scripts/host_gate.py`, one per-user heavy-job lock and memory floor taken by
  `check.sh`, every repository pytest, the release gate and the OpenRig compat and probe runs; a
  wait that runs out exits 75 (retry later).
- Dev tooling only: `dev/telemetry/collect_metrics.py`, a read-only collector that writes per-seat,
  per-slice token scorecards from a snapshot copy of the OpenRig database and the seats' JSONL usage
  numbers, and computes the B0/B1 token-reduction metric.
- The hacf OpenRig team: `openrig/hacf/bin/context-guard.sh`, a fail-closed, dry-run-by-default
  guard that restarts at most one idle, non-lead seat over 150k input tokens per run, only at a
  durable point, logging every decision and telling the lead.

### Changed
- The framework is renamed to the Hypergraph Agentic Coding Framework (still HACF) in the docs, agent instructions, install templates, skills and installer banners.
- README.md describes Coding 4.1: the five stages run by hand (Coding 4.0) or as an OpenRig team, with the same human gates, and its diagram now shows the deterministic state scripts. `dev/tests/docs/test_readme_mermaid.py` allows one optional `HACF state` subgraph.
- Dev tooling only: `dev/scripts/check.sh` prints a short summary per leg (status, counts, failing ids
  with the tail of their tracebacks, the log path) instead of the full pytest and ruff output, runs
  every leg after a failure and exits 1 at the end, and keeps the full logs and junit XML in
  `${XDG_STATE_HOME:-~/.local/state}/hacf/check-logs` (newest 10 runs; `HACF_LOG_DIR`,
  `HACF_CHECK_VERBOSE=1`); the release gate's console prints the same per-leg summary.
- `HACF-install.sh` re-runs of a local-checkout install are pinned: a plain re-run (or `--source=` the
  recorded checkout without `--ref`) reinstalls `installed_commit` and refuses, writing nothing, when
  the checkout's HEAD has moved; `--ref` alone now moves within the recorded checkout.
- Dev tooling only, not installed into projects: the OpenRig watcher's notifier
  (`HACF_WATCH_NOTIFY_CMD`), its queue-row destination (`HACF_WATCH_ROW_DESTINATION`) and the
  compat evidence root (`HACF_COMPAT_EVIDENCE_ROOT`) are now settings with neutral defaults: no
  notifier, no row, and `${XDG_STATE_HOME:-~/.local/state}/hacf/evidence`. DEVELOPMENT.md
  describes them.
- The shipped `.agents/` scripts pass ruff (no new ignores), `PRDs/` is excluded from ruff, and
  `dev/scripts/check.sh` and the release gate lint every tracked Python file on a fresh clone.
- Dev tooling only: the tests that read HACF's private development records moved to
  `dev/tests/private_records/`, which skips with one stated reason on a checkout without them; the
  rest of those test files are public again.
- Dev tooling only: the recorded live captures are cleaned by a keep-list normaliser
  (`dev/tests/fixtures/normalize_recorded.py`) and read through a placeholder-substituting loader;
  the raw captures live only in the never-exported `dev/tests/fixtures/recorded-raw/`.
- Dev tooling only: the release-export profile is `hacf.release-export/v2`. It names no private
  value or digest of one: private literals live only in the untracked digest file, which gains
  `window` and `regex` lines (`release_export.py digest-line` prints one from stdin) and must hold
  every `required_digest_labels` label (the lead appends them before a gate).
- Dev tooling only: the export scan fails on a raw-only capture key (`scan.strict_keys`) anywhere,
  the plan's verify-push line carries `--report-root`, and host names and private paths are gone
  from the current OpenRig docs.

### Fixed
- Dev tooling only: the OpenRig watcher installer (`dev/openrig_watch_install.sh`) fast-forwards an
  existing watcher worktree to `--base` on a re-install, and refuses one with uncommitted changes or
  with commits not in `--base`; it used to leave the worktree where it was.
- Dev tests only: the pseudo-terminal helper in `dev/tests/installer/test_uninstall.py` types an
  answer only at a known prompt, so a load stall mid-run no longer types a stray newline that a
  later prompt reads as "No".
- `hyper_ledger.py ensure-node` no longer gives a path a second owner by accident: `--from-spec`
  skips (and names the owner of) a touch another node's `files` already cover, and `--files`
  refuses such a new path (exit 2, nothing written) unless the new `--allow-shared` is given.
- `hyper_codegraph.py`: the adapter no longer runs an unpinned backend found on PATH or recorded in the
  state file; each candidate must report codebase-memory-mcp 0.12.1, and a project name over 128
  characters is refused with the cause and the workaround (a shorter checkout path).

### Known issues
- Record correction: the v0.6.0 export commit message says the S04, S08 and S11 recorded live-test
  fixtures ship unedited. They were left out of v0.6.0-v0.6.2; from v0.6.3 they ship as
  keep-list-cleaned copies (`dev/tests/fixtures/recorded/`). A pushed commit message cannot change.
- The optional code graph (codebase-memory-mcp) shares one daemon per user unless
  `CBM_RUNTIME_DIR` differs between runs.
- codebase-memory-mcp caps a project name at 128 characters, and the name is derived from the
  checkout path; the workaround is a shorter checkout path.
- The pinned re-run of a local-checkout install (D1) protects only re-runs of a v0.6.3 or later
  installer. A checkout moved to an older commit runs that commit's older installer; the saved
  installer copy planned for v0.6.4 is the cure.
- The repository moved from `https://github.com/tjmustard/Hypergraph-Coding-Agent-Framework` to `https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework`. An existing install keeps its pinned old URL and
  works through GitHub's redirect; to move it, run
  `/hyper-update --upstream-url https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git`.
- Of the 127 test functions left out of the public v0.6.2 tree, 110 are back in the public suite.
  The 17 that read HACF's private development records stay in `dev/tests/private_records/`, the one
  test directory still left out of every export; on a public clone that directory skips with one
  stated reason.

## [0.6.2] - 2026-11-23

### Added
- `.agents/config/openrig_contract.yml`, the list of OpenRig versions HACF calls (0.6.13, 0.7.16
  and 0.7.21) and one probed range, 0.7.x with x at least 16. A project's copy changes only with a
  HACF upgrade. A missing, malformed or unknown-keyed file is dropped whole for the compiled-in list,
  with a warning; it never widens what HACF calls.
- The range probe: an unlisted rig inside the range is called only after an isolated probe of
  exactly what HACF delegates (`scope audit`, `slice ls`, `proof add` over HACF-rendered files)
  passed against `.agents/config/openrig_probe_expect.json`. Results are cached machine-wide under
  `${XDG_CACHE_HOME:-~/.cache}/hacf/rig-probe/` (a pass for 7 days, anything else for 24 hours).
  Every doubt means HACF writes the files itself and warns; verify reports a probe still running as
  `skipped: rig probe pending (<version>)`. See docs/OpenRig-Team.md for what the probe cannot cover.
- `hyper_openrig.py contract show [--json]` and `contract probe [--reprobe] [--json]`.
- The opt-out: `openrig.range_probe: false` in `.agents/local/hacf.yml` turns the range off.
- Dev only, not installed into projects: `dev/openrig_compat.sh <version>`, which decides in
  minutes, in isolation, whether an OpenRig version works with HACF against committed baselines
  (PASS, FAIL, REVIEW, SETUP-ERROR, SEED); and a daily watcher, `dev/openrig_watch.sh` with its
  systemd user timer and `dev/openrig_watch_install.sh`, which runs it on each new `latest`
  release, auto-accepts a passing patch of an accepted minor as a local commit on
  `swimlane/openrig-accepted` (never pushed), and files a decision row for every other verdict
  (REVIEW, a final FAIL, a PASS it did not accept). A run without a verdict (SETUP-ERROR, SEED,
  or deferred by the memory gate) files no decision row; the second such run in a row sends one
  update.
  DEVELOPMENT.md describes both, and the watcher's limit: it sees only npm's `latest` dist-tag.

### Changed
- HACF accepts OpenRig 0.7.21: with it on PATH, HACF calls `rig`. It passed HACF's live contract
  test; its compat run against 0.7.16 was REVIEW (two watched files changed), and those changes were
  read and signed off in `dev/tests/fixtures/openrig-compat/0.7.21/REVIEW.md`.
- `RIG_VERSION`, the version an explicit `npx` download fetches, is now 0.7.21: the highest
  person-accepted version in the contract file.
- The mirror key `openrig.accepted_versions` is gone from `orchestration.yml` and the engine's
  defaults; the contract file replaces it. An older `orchestration.yml` that still carries it is
  accepted, the key is ignored, and one message says so.
- Dev tooling only; nothing here is installed into projects. `dev/scripts/check.sh` runs both
  legs under pytest-xdist with a memory-headroom worker budget (`HACF_TEST_WORKERS` overrides it),
  and test temp moved off `/tmp`, to `HACF_TEST_TMPDIR` or an inherited `TMPDIR` that is neither
  `/tmp` nor a tmpfs. `pytest --lf` works, and `run_in_pty` and the timeout test were fixed.
  Measured: check.sh wall about 946 -> 122 s (B/A 0.13), CPU user+sys +19-20%, peak memory about
  3.4 -> 2 GB, with `--dist loadgroup` (about 14% faster per leg than `load`).

## [0.6.1] - 2026-11-22

### Added
- HACF's OpenRig team spec, under `openrig/hacf/`: a seven-seat team (lead, architect, red team,
  resolve, builder, auditor, scribe) that runs the HACF pipeline one stage per seat.
- `HACF-install.sh --rig[=DEST]` copies that spec to `openrig/hacf/` in your project (or to DEST)
  and renames its rig `<slug>-hacf`. It runs only when you ask: an interactive install asks once
  (default No), and `-y` never copies without the flag. It never writes over an existing path.
  The copy is yours: the manifest records it (`rig_spec`), an upgrade never refreshes it and
  uninstall leaves it in place.
- `openrig/hacf/bin/brief.sh`, which writes a stage brief from the team's run record.
- `docs/OpenRig-Team.md`: starting a per-project team, what a recorded launch did, the files a
  launch leaves in the project root, and recovery with `rig up <name> --existing`.

### Changed
- HACF accepts OpenRig 0.6.13 and 0.7.16: with either one on PATH, HACF calls `rig` (for example
  `rig proof add`). Another 0.6.x or 0.7.x is not called; HACF writes its files itself and prints a
  warning. Both versions passed HACF's live contract test on a real rig (0.7.16 installed, 0.6.13
  run through `npx`), after a recorded comparison of the two (mission R18d).
- New missions' `mission.yaml` now records `metadata.name`, as OpenRig 0.7.16 writes. Upgrading
  never rewrites an existing mission.yaml: missions created before 0.6.1 keep their file as it is,
  without `metadata.name`, and HACF never adds it.
- With OpenRig 0.7.16, `rig scope slice ls --state shipped` also lists HACF's audited slices
  (`status: done`); 0.6.13 lists them only under `all`. HACF does not read this listing.

### Fixed
- An install that selects any IDE now also installs `AGENTS.md` (HACF block only; your own text is
  never changed), because every IDE's instructions point at it. A plain upgrade adds it to an
  existing install.
- The installed `CLAUDE.md`, `AGENTS.md` and `GEMINI.md` now point at HACF's published README
  instead of a local `README.md` that was never installed. A plain upgrade refreshes the HACF
  block and leaves your own text alone.
- The resolve and SOP skills now name `archive_specs.py --paths … --label <mission>`, the
  documented form. The troubleshooting skill's archive step now passes `--label` too.
- The pre-commit hook now honours your ruff config's `exclude` and `extend-exclude` for staged files
  (`--force-exclude`), and `git config hacf.lint false` skips its lint step.

### Known issues
- A saved v0.5.x `HACF-uninstall.sh` kept outside the project root deletes
  `<project>/openrig/hacf/` when run. The installer refuses `--rig` while one is at
  `./HACF-uninstall.sh`, but it cannot see a copy saved elsewhere. Delete such copies; never run
  them.
- A launched team was checked only with the shipped `permission_policy: builtin:yolo` and
  `non_interruptive: true` on OpenRig 0.7.16. The default permission mode is untested.
- `rig down --delete` leaves `.claude/plugins/openrig-core/` and `.claude/settings.local.json` in
  the project root (see `docs/OpenRig-Team.md`).
- A nested ruff config inside a root-excluded tree is still linted by the pre-commit hook; give it
  its own exclude, or set hacf.lint false (see `docs/Troubleshooting.md`).

## [0.6.0] - 2026-11-21

### Upgrade warnings (read first)
- **Delete any saved copy of `HACF-uninstall.sh`** from your project and your downloads before you upgrade. A saved v0.5.x uninstaller deletes every project file whose path also exists in the HACF repository, including same-named user files such as `.gitattributes` (your Git LFS rules), `lore_hypergraph.yml`, `SPEC.md`, `project.yaml`, `workspace.yaml` and `docs/*`. Use the uninstaller the v0.6.0 installer writes, or download it fresh.
- **Re-download the installer.** A saved v0.5.x `HACF-install.sh` aborts at `tests/`, because the v0.6.0 repository no longer tracks `spec/` or `tests/`.
- **Releases are unsigned.** v0.6.x ships no release signatures, and any future signing will be SSH-only. A v0.5.x `git verify-commit` cannot verify SSH signatures without a pinned allowed-signers file, so the v0.5.x GPG update path (and its directory-replacing `rmtree`) stays disarmed. Never import a release key globally.
- **URL and branch overrides need flags.** `HACF-install.sh --repo-url/--branch`, `HACF-uninstall.sh --repo-url/--branch` and `/hyper-update --upstream-url/--ref` are the only override paths; the `HACF_REPO_URL`, `HACF_BRANCH` and `HACF_UPSTREAM_URL` environment variables are honored only with `HACF_TEST=1`, and non-`https://` URLs are refused without it. Upstream signers are pinned locally on first trust; a change to the pinned set needs interactive consent.
- **Unattended unsigned updates are refused.** `--allow-unsigned` is refused without a TTY or under `HACF_AUTONOMOUS=1`, so CI cannot update HACF while releases are unsigned. `hyper_migrate.py apply` likewise needs a TTY confirmation, or `--yes` outside `HACF_AUTONOMOUS=1`.

### Added
- **OpenRig 0.6.13 topology**: missions and slices at the repo root (`SPEC.md`, `project.yaml`, `workspace.yaml`, `missions/<mission>/slices/<slice>/`), read, linted and tracked by `hyper_spec.py`; scopes with root-collision detection and a DAG in `hyper_scope.py`; `hyper_openrig.py` as the single pinned manifest writer (dot-IDs, prefix `OPR`). Legacy flat MiniPRDs are still read through v0.6.x.
- **Component ledger** `hyper_ledger.py`: the single, locked, validated, non-regressive writer of `architecture.yml` (`hacf.ledger/v2`), with edge editing and JSON review patches that replace the free-text audit rewrite. `hypergraph_updater.py` keeps its positional CLI and gains `--from-diff`.
- **Optional code graph** `hyper_codegraph.py` (codebase-memory-mcp 0.12.1, off by default).
- **Lore hypergraph**: `lore_hypergraph.yml`, immutable `lore/canon/` bodies, generated `lore/MAP.md` and `lore/CANON.md`, `hyper_lore.py`, and `/hyper-lore-approve` for one-node-at-a-time approval by the user.
- **Agent firewall** `hyper_firewall.py`: renders `.agentignore` into Claude Code deny and ask rules plus a PreToolUse hook for gated lore verbs, and best-effort ignore files for Windsurf, Cursor and Roo. It is not a security boundary outside the sandboxed engine.
- **Headless engine** `hyper_engine.py` and `hyper_executors.py`: one git worktree and a sandboxed `claude -p` per slice, an integrator, and an explicit `land` that refuses ledger drift; `hyper_gates.py` for pipeline gates.
- **Migration** `hyper_migrate.py` (`detect`, `plan`, `apply`, `rollback`): journaled, backed up and byte-identically reversible conversion of v0.5.x specs (archived ones included) into missions.
- **Uninstaller** driven by `.agents/hacf-manifest.json`, with a legacy-hash fallback for v0.5.x installs.
- **Install from a local checkout**: `HACF-install.sh --source=PATH [--ref=REF]` installs one commit of a local HACF git checkout (never its working tree; uncommitted changes warn and are not installed), and `HACF-uninstall.sh --source=PATH [--ref=REF]` takes HACF's code from one. `--ref` defaults to `HEAD` for the installer and to the manifest's `installed_commit` for the uninstaller; `--source` cannot be combined with `--repo-url` or `--branch`.
- **Manifest `source` and `ides` keys**: `.agents/hacf-manifest.json` records `source` as `{kind: local, commit}` or `{kind: remote, url, branch, commit}` (never a local path) and the IDE selection as `ides`.
- **Per-machine source file** `.agents/state/install/source.json` (gitignored): the absolute path, ref and commit of a `--source` install. A later remote install removes it.
- **A project uninstaller**: the installer writes `./HACF-uninstall.sh` into the project and records it in the manifest; upgrades refresh it; uninstall deletes it last, after the manifest, and only when it is unchanged.
- The recorded live-test fixtures `dev/tests/fixtures/recorded/S04/18-21-*.json`, `dev/tests/fixtures/recorded/S08/01-09-*.json` and `dev/tests/fixtures/recorded/S11/01-09-*.json` keep the absolute paths of the machine they were recorded on, unedited, because they are evidence.

### Changed
- **`--ides` is honored under `-y`**: a non-interactive install configures only the tools you name.
- **The statusLine (`npx -y ccstatusline@latest`) is installed only with `--statusline`**; `-y` never downloads third-party code.
- **No Cline ignore file**: `.clineignore` is deprecated and no longer rendered.
- **Slice and mission ids use the prefix `OPR`** (for example `OPR.0.6.0.29`).
- **Installer, `/hyper-update` and uninstaller are consent-first and manifest-driven**: per-file sync that never deletes unknown files, managed blocks with an exact grammar that leave OpenRig's blocks untouched, no silent append to customized instruction files (a `*.hacf-v0.6.0.md` sidecar instead), and merge-driver attributes in `.git/info/attributes` instead of a tracked root `.gitattributes`.
- **The HACF repository no longer tracks `spec/` or `tests/`**; its own specs now live in `missions/`.
- `/hyper-orchestrator` and the daemon are thin wrappers over the engine.
- **The installed pre-commit hook never runs `uv` or downloads**: it takes ruff from `.venv/bin/ruff`, else from `PATH`, else skips the lint with a warning.
- **Upgrades keep the recorded IDE selection**: under `-y` an upgrade without `--ides` configures the IDEs in the manifest's `ides`; interactively, the prompt is prefilled with them (Enter keeps them).
- **Plain uninstall and upgrade use the recorded local source**: in a project installed with `--source`, `HACF-uninstall.sh` and `HACF-install.sh` with no `--source`, `--repo-url` or `--branch` use the checkout in `.agents/state/install/source.json`, and refuse (changing nothing) when it is missing or no longer matches the install.
- **Shipped files no longer cite HACF's internal design ids.**
- **An empty `--ides=` on an upgrade keeps the recorded selection** under `-y`, or prefills it interactively, like no `--ides` at all (before 0.6.0 it meant all IDEs).
- The managed `.gitignore` block also ignores HACF's bytecode (`.agents/**/__pycache__/`); an upgrade adds the line. The installer and uninstaller write no bytecode, and uninstall deletes HACF's `__pycache__` directories (only those holding nothing but `.pyc` files).
- Uninstall removes the `merge.hacf-lore` and `merge.hacf-generated` git config sections (unless you changed them), and deletes `<git-common-dir>/info/attributes` when it held only HACF's block; `--dry-run` lists both.

### Removed
- `hyper_fix.py` (replaced by the engine's executors), Final Truth, the unfilled memory templates and the `spec/handoffs/` rule.
- The deprecated templates `.agents/schemas/MiniPRD_template.md`, `.agents/schemas/SuperPRD_Template.md` and `.agents/schemas/hypergraph_schema.md` (their schemas live in `AGENTS.md`).

### Known issues
1. HACF's lock files stay in `<git-common-dir>/hacf/locks/`: `lore.lock`, `spec.lock` and `migrate.lock`, empty files inside `.git` that git never tracks. A normal install plus uninstall leaves `lore.lock` and `spec.lock`, and a refused or failed `hyper_migrate.py apply` leaves `migrate.lock`. Deleting a lock file would race a process holding or waiting on it, so neither the commands nor the uninstaller remove them. Delete `<git-common-dir>/hacf/` by hand when no HACF command is running.
2. `/hyper-update` after a local-source install refuses, because the installed commit is not in the upstream's history: `upstream <url> @ <commit> does not descend from the installed commit <installed_commit> (a downgrade or a rewritten history); rerun with --allow-downgrade to accept it`. **Do not use `--allow-downgrade` for this**: it turns off rollback protection. Re-run `HACF-install.sh --source=<checkout>` instead. The refusal clears once the installed commit is in the history of the upstream `main`.
3. `.agents/state/install/source.json` stays after uninstall, because the uninstaller never deletes `.agents/state/`.
4. Narrowing `--ides` on an upgrade does not remove the files of the IDEs left out.
5. The installer and `/hyper-update` do not cover local sources the same way: `/hyper-update` has no `--source`.
6. A fresh install that selects Claude Code (with the default `--firewall=auto`) writes `.claude/settings.json` twice, a merge and then the firewall render, and the render backs up the just-merged copy to `.agents/.backup/<timestamp>/.claude/settings.json`. That backup is safe to delete.

## [0.5.9] - 2026-07-23

### Changed
- **`hyper-process-document` and `hyper-handoff` skills**: Output filenames now use a date-only stamp (`process_<YYYYMMDD>_<slug>.md`, `handoff_<YYYYMMDD>.md`) instead of a full `<YYYYMMDD_HHMMSS>` timestamp, with a `_v2`/`_v3` suffix appended to disambiguate multiple documents written on the same date. Agents now run workflows autonomously, so a wall-clock time-of-day in the filename no longer reflects when the underlying work was actually done.

## [0.5.8] - 2026-07-21

### Added
- **AI-agent repository safeguards**: Two new git hooks distributed by `HACF-install.sh` — `commit-msg` (`.agents/scripts/commit-msg`) sanitizes agent tracking trailers (`Claude-Session:` → `Agentic Coding Assisted: Claude Code`), and `pre-push` (`.agents/scripts/pre-push`) blocks pushing experimental `research/*` and `swimlane/*` branches.
- **`.agents/rules/git-workflow.md`**: New always-on rule documenting protected branches, protected paths, and how to handle hook rejections. Referenced from the "Always-On Coding Rules" table in `AGENTS.md` and its `.agents/install-templates/` counterpart.
- **Safe Sandboxing & Automation guidance**: Added to `CLAUDE.md`, `GEMINI.md`, and `AGENTS.md` (and their `.agents/install-templates/` counterparts) instructing agents to use `research/`/`swimlane/` branch prefixes for experimental work.
- **`HACF-install.sh` — new `--files=` targets**: `commit-msg`, `pre-push` (git hooks, chmod+x), and `git-workflow-rules` (→ `.agents/rules/git-workflow.md`).

### Changed
- **`.agents/scripts/pre-commit`**: Now blocks committing forbidden internal paths (`spec/process/`, `spec/handoffs/`) before running its existing ruff lint/format checks.
- **`HACF-install.sh` — `install_hook()`**: Generalized to install all three git hooks (`pre-commit`, `commit-msg`, `pre-push`) instead of only `pre-commit`.

## [0.5.7] - 2026-07-03

### Added
- **`HACF-install.sh` — `--files=` flag**: Surgical file install targeting individual named files without overwriting existing files. Skips the mode menu and IDE selection; clones the repo, copies only the specified targets, and exits. Always uses repair semantics — skips any destination that already exists.
- **`HACF-install.sh` — `FILE_TARGETS` map**: Six named targets for `--files=`: `pre-commit` (git hook → `.git/hooks/pre-commit`, chmod+x), `pyproject-template` (ruff config template → `.agents/schemas/project-templates/pyproject.toml`), `python-rules`, `testing-rules`, `security-rules`, `package-rules` (each to its `.agents/rules/` path).

## [0.5.6] - 2026-07-03

### Added
- **`HACF-install.sh` — mode selection menu**: Interactive upgrade mode now presents a numbered menu (full / skills-only / system-only / IDE-only / repair / dry-run) before proceeding. Fresh installs skip the menu and run the full install automatically.
- **`HACF-install.sh` — `--mode=` flag**: All six modes are accessible non-interactively via `--mode=<full|skills|system|ide|repair|dry-run>` for CI and scripted use.
- **`HACF-install.sh` — dry-run mode**: Prints every action that would be taken (`[DRY-RUN] would copy …`) without modifying any files.
- **`HACF-install.sh` — skills-only mode**: Updates `.agents/skills/` and the IDE skill bridge directories (`.claude/commands/`, `.windsurf/workflows/`) without touching system dirs, static IDE rules, or config files.
- **`HACF-install.sh` — system-only mode**: Updates `.agents/scripts/`, `.agents/schemas/`, `.agents/config/`, `.agents/rules/`, `.agents/install-templates/`, `tests/`, `.agentignore`, and the git pre-commit hook — without touching `.agents/skills/` or skill bridges.
- **`HACF-install.sh` — IDE-only mode**: Updates IDE directories and config files (`.claude/`, `.windsurf/`, `.cursor/`, `.clinerules/`, `.roo/`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) without touching `.agents/`.
- **`HACF-install.sh` — repair mode**: Installs only missing pieces; skips any file or directory already present. Safe to run on a partial install without overwriting customizations.
- **`HACF-install.sh` — `SKILL_BRIDGE_DIRS`**: New array (`".claude/commands"`, `".windsurf/workflows"`) listing IDE directories that contain per-skill bridge files. Skills mode auto-detects which of these are installed and syncs only those.
- **`HACF-install.sh` — `AGENT_SYSTEM_SUBDIRS`**: New array enumerating system subdirectories within `.agents/` (`scripts`, `schemas`, `config`, `rules`, `install-templates`). Excludes `memory/` (user-generated content) and `skills/` (managed separately).

### Changed
- **`HACF-install.sh`**: Refactored linear install body into named functions (`install_system_dirs`, `install_skills_dir`, `install_skill_bridges`, `install_core_dirs`, `install_core_files`, `install_ide_dirs`, `install_ide_files`, `set_permissions`, `install_python_deps`, `install_hook`) routed by `case "$MODE"`.
- **`HACF-install.sh`**: IDE selection menu is skipped for `skills` and `system` modes, which do not require IDE context.
- **`HACF-install.sh`**: `.gitignore` update prompt is shown only for modes that install IDE files (`install`, `full`, `ide`, `repair`, `dry-run`).
- **`HACF-install.sh`**: Done banner adapts to the active mode (e.g. "Skills update complete!", "System update complete!").

## [0.5.5] - 2026-06-24

### Added
- **`hyper-tutorial-audit` skill**: Run after `/hyper-tutorial-run` to turn tutorial failures into a structured, constraint-aware goal prompt. Interviews the user (max 2 questions per round) about their goal and what the fix agent may/may not change, reviews failures already visible in the conversation context, and generates a paste-ready prompt for a new Claude Code fix session. Never re-runs tutorial commands; read-only during the audit phase. Optionally saves the goal prompt to `tutorials/<name>/audit_<YYYY-MM-DD>.md`.

## [0.5.4] - 2026-06-23

### Added
- **`hyper-process-document` skill**: Documents the process, methodology, and decisions of a session as a reproducible narrative saved to `spec/process/`. Retrospective and human-readable — distinct from `/hyper-handoff` (which is forward-looking for the next agent). Accepts an optional title argument.
- **`spec/process/` directory**: New workspace directory for process documents generated by `/hyper-process-document`.
- **`.agents/schemas/project-templates/pyproject.toml`**: New `pyproject.toml` template with ruff linting and formatting configuration for projects scaffolded by `/hyper-init`. Includes Google docstring convention, isort, and `{{REPO_NAME}}`/`{{PROJECT_DESCRIPTION}}`/`{{PACKAGE_NAME}}` placeholder substitution.
- **`pyproject.toml`** (HACF root): Added ruff configuration for the HACF framework's own Python scripts.
- **`.agents/scripts/pre-commit`**: New git pre-commit hook script. Runs `uv run ruff check .` and `uv run ruff format --check .` before every commit. Gracefully skips if `uv` is not installed.

### Changed
- **`hyper-tutorial` skill**: Renamed to `hyper-tutorial-run` for clarity (trigger: `/hyper-tutorial-run`). No behavioral changes.
- **`.gitignore`**: Added `tests/fixtures/*` / `!tests/fixtures/.gitkeep` to prevent test fixture files from being accidentally committed, matching the existing `tests/candidate_outputs/` pattern.
- **`HACF-install.sh`**: During upgrade, IDE config files (CLAUDE.md, AGENTS.md, GEMINI.md) now display a unified diff before prompting yes/no. Files that are already identical are reported as "already up to date" without prompting.
- **`HACF-install.sh`**: When no `.git` directory is detected during a fresh install, the installer now offers to run `git init` interactively instead of just asking "install anyway?".
- **`HACF-install.sh`**: Automatically installs `.agents/scripts/pre-commit` into `.git/hooks/pre-commit` during both fresh installs and upgrades (with diff+prompt on upgrade). Pre-commit hook runs ruff lint checks before every commit.
- **`HACF-install.sh`**: Added `spec/process/` to the spec directory scaffold (alongside `active/`, `compiled/`, `archive/`).
- **`.agents/rules/python.md`**: Added `## Linting Configuration` section with concrete ruff `[tool.ruff]` TOML block — Google docstring convention, isort config, and line-length 88.
- **`.agents/rules/testing.md`**: Added `### 4. Lint (Mandatory)` section — `uv run ruff check .` and `uv run ruff format --check .` must exit 0 before every PR.
- **`.agents/rules/package-management.md`**: Added required dev dependencies section — every project must include `uv add --dev ruff` and `uv add --dev pytest`.
- **`.agents/skills/hyper-init/SKILL.md`**: Added Step 2b to scaffold `pyproject.toml` from `.agents/schemas/project-templates/pyproject.toml` with placeholder substitution, and runs `uv add --dev ruff` and `uv add --dev pytest`.

## [0.5.3] - 2026-06-06

### Changed
- **`install.sh`**: Renamed to `HACF-install.sh` for clearer project identity and to avoid collisions with other tools' install scripts.
- **`uninstall.sh`**: Renamed to `HACF-uninstall.sh` for consistency with the above rename.
- **`HACF-install.sh`**: Added `--preserve-custom` flag. When set, skips overwriting `CLAUDE.md`, `GEMINI.md`, and `AGENTS.md` during upgrades — preserving per-project agent instruction customizations while still updating `.agents/`, `.claude/commands/`, and other bridge directories. Compatible with `-y` for non-interactive upgrades.
- **`README.md`**: Updated all installer references from `install.sh`/`uninstall.sh` to `HACF-install.sh`/`HACF-uninstall.sh`; added `--preserve-custom` usage to the Upgrading section.

## [0.5.2] - 2026-06-06

### Changed
- **`.claude/settings.json`**: Added `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` env var (set to `60`) to trigger auto-compaction at 60% of context capacity rather than the default ~95%, improving token efficiency across long agent sessions.
- **`.claude/settings.json`**: Added `attribution` block (`commit` and `pr` fields) for commit and PR attribution configuration.
- **`hyper-publish` skill**: Removed IP protection framing from mtime-touching behavior description.

## [0.5.1] - 2026-06-06

### Added
- **`hyper-contextualize` skill**: Audits and fixes HACF agent instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) in installed projects to ensure HACF is framed as a development toolchain, not the project subject. Three fix modes: Replace with install templates, Inject framing banner only, or Per-file diff. Reports HACF bleed found in `README.md` without modifying it.
- **`hyper-handoff` skill**: Compacts the current conversation into a structured handoff document saved to the OS temp directory. References existing artifacts (PRDs, commits, specs) by path rather than reproducing them. Includes a "Suggested Skills" section for the next session. Redacts sensitive information. Accepts an optional argument describing what the next session will focus on. Adapted from Matt Pocock's [`mattpocock/skills`](https://github.com/mattpocock/skills) (MIT License).
- **`hyper-grill-docs` skill**: Relentless domain-sharpening interview that challenges terminology against `CONTEXT.md`, cross-references stated behavior against the codebase, stress-tests domain boundaries with concrete scenarios, and writes ADRs inline when decisions are hard-to-reverse, surprising, and trade-off-driven. Ships with `CONTEXT-FORMAT.md` and `ADR-FORMAT.md` format references. Adapted from Matt Pocock's [`mattpocock/skills`](https://github.com/mattpocock/skills) (MIT License).
- **`ATTRIBUTION.txt`** files in `.agents/skills/hyper-handoff/` and `.agents/skills/hyper-grill-docs/` acknowledging source adaptation from Matt Pocock's skills repo.

### Changed
- **`hyper-architect` skill**: Redesigned interview mode — one question per turn (down from two), each question leads with a `Recommended: [X]` answer so the user can accept or redirect without composing answers from scratch. Codebase-first rule added: reads `architecture.yml` and existing code before asking anything derivable from the project state. Decision-tree traversal added: resolves dependencies depth-first before opening sibling branches.
- **`install.sh`** success banners: Fixed stale command names (`/discover` → `/hyper-discover`, `/baseline` → `/hyper-baseline`); added `/hyper-contextualize` suggestion to both fresh-install and upgrade banners.
- **`README.md`**: Added `## 🙏 Acknowledgements` section crediting Zevi Arnovitz (core workflow concept) and Matt Pocock (hyper-grill-docs, hyper-handoff, grill-me inspiration).

## [0.5.0] - 2026-06-04

### Added
- **Dynamic Workflow Engine** — five new scripts enabling fully automated parallel MiniPRD execution:
  - **`hyper_orchestrator.py`**: Fans each SuperPRD/MiniPRD pair out to an isolated Git branch via `ThreadPoolExecutor` (max 8 workers), spawns one Anthropic API subagent per pair, then runs a sequential rebase pipeline. Enforces global `fcntl` mutex, 6-point startup validation gate, API rate budget, idempotency via `_provenance` checks in `architecture.yml`, `SIGTERM`/`SIGINT` handler, structured JSON-Lines logging to `.agents/logs/`, and 50-entry `FAILED_WORKFLOWS.md` rotation.
  - **`hyper_daemon.py`**: Execute → Audit → Oracle → Fix loop (max 5 iterations). Supports orchestrated mode (`--orchestrated` flag, called by `hyper_orchestrator`) and standalone mode. Enforces `stop_reason` guard (`TOKEN_OVERRUN` on `max_tokens`), `pytest --collect-only` pre-flight (`NO_TESTS_COLLECTED`), AST-based spec drift detection at 40% threshold (`SPEC_DRIFT`), and hard 5-iteration cap (`ORACLE_FAILURE`).
  - **`hyper_fix.py`**: Bug-fix agent triangulating SuperPRD + MiniPRD + pytest error trace. Enforces prompt injection hardening via XML delimiters, pre-call token estimation (95% context ceiling guard), spec drift detection, and ORACLE_FAILURE delegation. Parses LLM patches via `# FILE: path` + fenced code blocks.
  - **`hyper_resolve_conflict.py`**: AI conflict resolver for git rebase conflicts. Enforces file-type whitelist (`{.py, .md, .json, .toml}`), unconditional blocking of `architecture.yml/yaml`, confidence gate ≥ 85, post-resolution syntax validation (`ast.parse` / `yaml.safe_load` / `json.loads`), and write-only-on-pass semantics.
  - **`semantic_graph_merger.py`**: Deterministic YAML merger for `architecture.yml` conflicts. Never uses AI. Enforces exclusive `fcntl` locks, duplicate-node conflict policy (identical = deduplicate, differing = `REBASE_CONFLICT` abort), extension normalization, 4-point post-merge schema validation, and pre-merge backup with restore on failure.
- **`.agents/install-templates/`**: New directory containing project-facing versions of `CLAUDE.md`, `AGENTS.md`, and `GEMINI.md`. Install templates add a "HACF as a Toolchain" framing banner (preventing agents in installed projects from conflating the user's project with the HACF framework), remove HACF-internal migration notices and upgrade-maintenance documentation, and preserve all schema definitions, skill references, and system mandates.
- **`.python-version`**: Pinned Python 3.11+ required for framework scripts.
- **Integration test suites** (30 tests): `test_dynamic_orchestrator.py` (10 tests covering mutex, startup validation, branch collision, TOKEN_OVERRUN, NO_TESTS_COLLECTED, hung worker timeout, SIGTERM, idempotency), `test_autonomous_resolution.py` (10 tests covering conflict resolver whitelist, binary detection, JSON decode guard, confidence assertion, confidence gate, syntax override, error field), `test_provenance_integration.py` (tests for `semantic_graph_merger` routing guard, duplicate node policies, schema validation, concurrent write protection, and pre-merge backup restore).

### Changed
- **`hypergraph_updater.py`**: Added provenance staging lifecycle subcommands (`write-provenance`, `merge-provenance`, `cleanup-provenance`) with exclusive `fcntl` locking.
- **`install.sh`**: Added `FILE_SOURCE_OVERRIDE` associative array. IDE config files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) are now installed from `.agents/install-templates/` rather than the repo root, ensuring installed projects receive project-framed agent instructions.
- **`hyper_update_core.py`**: Added `SENSITIVE_FILE_UPSTREAM_SOURCES` dict. Upgrade comparison for `CLAUDE.md`, `AGENTS.md`, and `GEMINI.md` now reads from `.agents/install-templates/` in the upstream repo rather than the repo root, so upgrade diffs are computed against the correct install-template versions.
- **`hyper-architect` skill**: Schema reference updated from `CLAUDE.md` to `AGENTS.md` (aligns with actual schema location in installed projects).
- **`spec/compiled/architecture.yml`**: Six dirty nodes (`hypergraph_updater`, `hyper_orchestrator`, `hyper_daemon`, `hyper_fix`, `hyper_resolve_conflict`, `semantic_graph_merger`) reconciled to `clean` after Dynamic Workflow Engine audit.

### Fixed
- **Git Tracking**: Removed `spec/compiled/` files (`architecture.yml`, `SuperPRD.md`) from Git tracking to respect `.gitignore` and framework standards.
- **Context bleed in installed projects**: `CLAUDE.md`, `AGENTS.md`, and `GEMINI.md` installed into user projects were previously framed for HACF development, causing agents to conflate user projects with the HACF framework. Install templates now provide correct project-facing context.

### Removed
- **Legacy integration tests**: Pre-v0.5.0 integration test stubs in `tests/integration/` removed; replaced by the three new deterministic test suites above.

## [0.4.3] - 2026-05-17

### Added
- **`hyper-init` skill**: Scaffolds a new project with standard repository documentation from generic templates.
- **Project Templates**: Added generalized templates for `CHANGELOG.md`, `CITATION.cff`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `DEVELOPMENT.md`, `README.md`, and `SECURITY.md` in `.agents/schemas/project-templates/`.
- **Standard Repo Files**: Bootstrapped the Hypergraph framework repository itself with the new `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md`, `DEVELOPMENT.md`, and `CITATION.cff` files based on the new templates.

### Changed
- **`hyper-document` skill**: Updated to include guidelines for maintaining the new standard repository documents in sync with the templates.
- **`README.md`**: Added `/hyper-init` instruction to the New Project setup guide.
- **`AGENTS.md`**: Registered `/hyper-init` in the master available skills index.
- **`GEMINI.md`**: Updated the list of available skills to include all 30 prefixed skills in alphabetical order, resolving stale legacy names.

## [0.4.2] - 2026-05-14

### Added
- **Enhanced `/hyper-publish` skill**: AI-proposes commit messages from CHANGELOG `[Unreleased]` + git diff; uses human-in-the-loop approval gates at each step (7 decision points); supports optional PR creation with auto-drafted descriptions from changelog.
- **Helper scripts for `/hyper-publish`**: 
  - `generate_commit_message.py` — reads CHANGELOG and recent commits to suggest subject/body
  - `generate_pr_description.py` — formats PR body from changelog with Summary and Test plan sections
  - `setup_permissions.py` — patches `.claude/settings.json` to pre-approve git/gh commands (eliminates per-invocation prompts)
- **Command Normalization**: Renamed `/clear` command to `/hyper-clear` to resolve naming conflict with Claude Code's built-in `/clear` command. All references updated across framework.
- **Examples and Templates for `/hyper-publish`**: 
  - `examples/example_commit_messages.md` — 5 real commit patterns from framework history
  - `examples/example_pr_description.md` — example PR description format
  - `resources/commit_template.md` — blank commit message template with guidelines
  - `resources/pr_description_template.md` — blank PR body template with section structure
- **`hyper-tutorial-generator` skill**: New `/hyper-tutorial-generator` command that converts existing integration tests or user-provided files into polished markdown tutorials via iterative LLM collaboration. Two input modes (Integration Test or User Files); section-by-section drafting with HITL approval gates; auto-scaffolds tutorial directory structure with supporting subdirectories (input_files/, output_files/, code_samples/, screenshots/).

### Changed
- **AskUserQuestion enforcement across 18 skills**: Standardized all structured user-facing choice prompts to explicitly invoke the `AskUserQuestion` tool instead of relying on freeform conversation turns. Affected skills: `hyper-sop` (phase selection), `hyper-troubleshooting` (symptom triage + follow-up), `hyper-update` (Replace/Merge/Skip gate + per-section merge approval), `hyper-execute` (re-implement confirmation + confidence gate), `hyper-resolve` (forced trade-off choices + NFR approval), `hyper-architect` (phase advance confirmation), `hyper-tutorial` (all 6 readiness checks), `hyper-deepdive` (integration question), `hyper-document` (version bump gate), `hyper-peer-review` (input method), `hyper-create-issue` (issue type + priority), `hyper-stitch-design` (style reference), `hyper-template-architect` (source document gate), `hyper-new-workflow` (name confirmation), `hyper-prompt-engineer` (output format + export), `hyper-co-research` (scoping gate), `hyper-consult-cto` (clarifying questions), `hyper-learning-opportunity` (depth selection + between-level readiness). Open-ended free-text interview questions (e.g., Architect phase questions) remain as freeform input.
- **`hyper-execute` and `hyper-audit` skills**: Enhanced with Haiku sub-agents for cost optimization. `/hyper-execute` delegates file pre-loading to a Haiku sub-agent (Step 2.5) before implementation. `/hyper-audit` delegates YAML reconciliation to a Haiku sub-agent (Phase 3) for mechanical node updates. Both include fallback logic to operate manually if sub-agent fails.
- **`install.sh`**: `spec/` directory is now scaffolded (empty subdirs created) instead of copied from framework. Ensures users start with clean slate for their own specification files, not framework's internal development history.
- **`.agents/memory/activeContext.md`**: Updated all references from `/clear` to `/hyper-clear`; noted command rename rationale.
- **`spec/compiled/architecture.yml`**: Updated context_clearing node to reference hyper-clear skill path and command name.
- **`.claude/settings.json`**: Added `"permissions": {"allow": ["Bash(git *)", "Bash(gh *)", "Bash(touch *)"]}` to pre-approve framework commands without per-invocation prompts.

### Removed
- **Deprecated `/clear` command**: Removed `.claude/commands/clear.md` command bridge and `.agents/skills/clear/` directory. Users must use `/hyper-clear` instead (same functionality, no naming conflict).

## [0.4.1] - 2026-05-04

### Added
- **`hyper-publish` skill**: New `/hyper-publish` command that updates `mtime` on all git-changed files to the current system time before committing and pushing. Supports `--dry-run` flag, optional CHANGELOG version promotion, and `$ARGUMENTS`-based commit message passthrough.
- **`hyper-update` skill**: Smart framework upgrade command with GPG signature verification, customization preservation, and backup management. Auto-updates framework files while guiding users through section-by-section merging of sensitive files (CLAUDE.md, AGENTS.md, IDE rules).
- **`hyper-recover` command**: File restoration from timestamped backups with meta-backup protection. List available backups and restore specific files from specific dates.
- **GPG Signature Verification**: Cryptographic verification of upstream commits before framework fetch. Fails-fast on invalid/missing signatures with installation guidance.
- **Timestamped Backup System**: ISO 8601 UTC backup directories (`.agents/.backup/YYYY-MM-DDTHH-MM-SSZ/`) with lazy creation, 30-day retention policy, and automatic cleanup.
- **Merge State Tracking**: JSON lock file (`.merge-in-progress.lock`) persists merge state across interrupts. Supports resume from last approved section and stale lock detection (>24 hours).
- **Backup Lifecycle Management**: Audit trail logging (JSON format) to `.agents/logs/hyper-update.log` with log rotation (1MB rotation, 10-file retention). Includes backup age warnings and meta-backup protection during recovery.

## [0.4.0] - 2026-05-03

### Added
- **Hybrid Model Orchestration**: Three-tier model routing system (Opus/Sonnet/Haiku) for cost-optimized skill execution. Routes simple deterministic tasks to Haiku (~70% cost reduction), complex reasoning to Opus, with fallback logic and comprehensive logging.
- **`model_router.py`**: Core module implementing model assignment logic, heuristic-based routing decisions, Opus fallback with alerting, and version compatibility checking.
- **`heuristic_classifier.py`**: YAML-based rule engine for automatic model tier suggestions during skill creation. Analyzes tool count, reasoning intensity, I/O complexity to recommend appropriate model.
- **`.agents/config/heuristic_rules.yaml`**: Declarative rule definitions for model tier classification with per-rule confidence scoring and model mapping (thinking tokens, costs, latency).
- **Skill Metadata System**: Per-skill `META.yml` configuration files in `.agents/skills/hyper-*/` with model assignment, version pinning, and override management.
- **`meta_loader.py`**: MetaLoader class for reading/validating skill metadata with schema validation and fallback defaults.
- **`override_manager.py`**: OverrideManager class for managing model assignment overrides with scope lifecycle (single_run/permanent), persistence, and terminal warning on activation.
- **Thinking Token Ceiling Enforcement**: Per-model defaults (Opus 20k, Sonnet 10k, Haiku 2k) with optional per-skill overrides via META.yml.
- **`thinking_token_monitor.py`**: ThinkingTokenMonitor class for resolving and logging thinking token ceilings with META.yml override support.
- **`ceiling_enforcer.py`**: CeilingEnforcer class for detecting ceiling breaches, emitting structured warnings with recovery suggestions (task splitting, temporary overrides), and tracking utilization metrics.
- **Output Token Budget Enforcement**: 50k output token ceiling with heuristic estimation formula (code_lines/40 + doc_pages*500 + test_cases*100).
- **`token_budget_checker.py`**: BudgetChecker class for validating estimated output tokens against 50k ceiling and suggesting task split points.
- **`token_budget_reconciler.py`**: TokenBudgetReconciler class for post-execution variance tracking (estimated vs. actual tokens) with investigation flag for >20% deviation.
- **Context Compaction Engine**: Automatic debate transcript compression preserving trade-off reasoning (both positions + resolution + risks), with interrupt recovery.
- **`compaction_engine.py`**: CompactionEngine class for extracting and compacting debate transcripts into Final Truth documents with archived full history links.
- **`interrupt_detector.py`**: InterruptDetector class for detecting incomplete compactions and auto-triggering compaction before /hyper-execute.
- **Context Clearing Mechanism**: Idempotent session context flushing via `/hyper-clear` command with state preservation (specs, metrics, performance data retained).
- **`clear` skill**: New `.agents/skills/hyper-clear/SKILL.md` implementing idempotent context clearing with post-audit hook integration.
- **Persistent Rules Migration**: Schema consolidation from `.agents/schemas/` into CLAUDE.md to reduce per-message token overhead (~10-15% reduction).
- **`final_truth_template.md`**: Schema for compacted debate output format with trade-off context preservation and archive links.
- **`META_template.md`**: Schema for per-skill metadata files with model assignment, version pinning, and override management guidance.
- **7 Integration Test Suites**: Comprehensive test documentation covering model routing, skill metadata, context compaction, thinking token ceilings, and token budget enforcement (46 tests total, all passing).

### Changed
- **`hyper-architect` skill**: Now routes to Opus by default; documents model assignment in execution logs.
- **`hyper-redteam` skill**: Now routes to Sonnet by default; logs thinking token usage separately from input/output.
- **`hyper-execute` skill**: Routes to Haiku by default; checks for missing compaction files and auto-compacts before proceeding; updated to support cost metrics collection.
- **`hyper-resolve` skill**: Automatically triggers context compaction after completion; outputs both full debate history and compacted Final Truth document.
- **`hyper-audit` skill**: Automatically triggers `/hyper-clear` after completion; updated to reconcile token-budget-enforcer node.
- **`CLAUDE.md`**: Added comprehensive "Schema Definitions" section with embedded SuperPRD, MiniPRD, and Hypergraph schemas (~800 lines consolidated); deprecated `.agents/schemas/` files with 6-week migration window (deadline: 2026-06-17).
- **`AGENTS.md`**: Updated skill descriptions for model routing, thinking token monitoring, and token budget enforcement; added `/hyper-clear` command documentation.
- **`spec/compiled/architecture.yml`**: Added 7 new nodes (context_clearing, context_compaction, model_router, skill_metadata, thinking_token_monitor, token_budget_enforcer, rules_migration); all marked clean and verified.
- **`.agents/memory/activeContext.md`**: Updated with Token Efficiency implementation status; all 7 MiniPRDs audited and archived.

### Removed
- Deprecated `.agents/schemas/` files (SuperPRD_Template.md, MiniPRD_template.md, hypergraph_schema.md) marked with deprecation headers; old files retained until 2026-06-17 for backward compatibility.

## [0.3.5] - 2026-03-15

### Changed
- **`hyper-execute` skill**: Added Step 1 — Memory Check. The skill now reads `.agents/memory/activeContext.md` before touching the MiniPRD. If the target MiniPRD is listed as complete or already audited, execution halts with a warning that explains the collision, provides the manual archive command as a fallback, and requires explicit user confirmation before proceeding.
- **`AGENTS.md`**: Updated `hyper-execute` description to reflect the memory check step.

## [0.3.4] - 2026-03-15

### Changed
- **`hyper-document` skill**: Expanded from a minimal 5-step outline to a full per-target documentation guide. Now covers `README.md`, `CHANGELOG.md`, `docs/MasterSOP.md`, `docs/Tutorial.md`, `docs/Troubleshooting.md`, `docs/Whitepaper.md`, `AGENTS.md`, `.agents/memory/` files, and `skills-info.md`. Each target includes explicit update triggers and style rules (tone, formatting, heading levels, prohibited language).
- **`AGENTS.md`**: Updated `hyper-document` skill description to reflect expanded scope.

## [0.3.3] - 2026-03-15

### Changed
- **`hyper-audit` skill**: Added Phase 4 — MiniPRD Archival. After a successful audit, the MiniPRD is automatically moved from `spec/compiled/` to `spec/archive/` (renamed with `_AUDITED` suffix). Since `spec/archive/` is blocked by `.agentignore`, the completed MiniPRD no longer surfaces in subsequent `/hyper-execute` runs.
- **`hyper-execute` skill**: Added a note in the halt/report step informing developers that a passing audit will archive the MiniPRD automatically.

## [0.3.2] - 2026-03-15

### Changed
- **`README.md`**: Documented the `hyper-` naming convention — added explanations in the directory structure section (`.agents/skills/`, `.claude/commands/`) and a callout block in the Setup section clarifying that the prefix prevents collisions with project-specific skills and commands.

## [0.3.1] - 2026-03-15

### Changed
- **Skill namespace prefix**: All 25 skills renamed from `<name>` to `hyper-<name>` to prevent collisions with project-specific skills in consumer repos.
  - `.agents/skills/<name>/` → `.agents/skills/hyper-<name>/`
  - `.claude/commands/<name>.md` → `.claude/commands/hyper-<name>.md`
  - `.windsurf/workflows/<name>.md` → `.windsurf/workflows/hyper-<name>.md`
  - All slash command invocations updated (`/architect` → `/hyper-architect`, etc.)
  - All references in `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `README.md`, rule bridges, and `docs/` updated accordingly.

## [0.3.0] - 2026-03-15

### Added
- **Multi-IDE Support**: Full support for Windsurf, Cursor, Cline, Roo Code, GitHub Copilot, and Zed in addition to existing Claude Code and Gemini CLI/Antigravity support.
- **`AGENTS.md`**: New universal cross-IDE always-on manifest at the repository root. Consumed natively by Windsurf, Cursor, Roo Code, GitHub Copilot, and Zed.
- **`.windsurf/`**: New directory with rule bridges (`rules/`) and workflow bridges (`workflows/`) — one thin file per skill and coding standard.
- **`.cursor/rules/`**: New directory with `.mdc` rule bridges using Cursor's YAML frontmatter (`globs`, `alwaysApply`) for contextual activation.
- **`.clinerules/`**: New directory with plain markdown rule bridges for Cline.
- **`.roo/`**: New directory with mode-aware rule bridges (`rules/` for all modes, `rules-code/` for code mode only).
- **`sop` skill**: Created missing `.agents/skills/hyper-sop/SKILL.md` — the skill existed as a `.claude/commands/` entry but had no backing SKILL.md.
- **`install.sh` IDE selection menu**: Interactive numbered menu to select which IDE(s) to install support for; supports `--ides=` flag and `-y` for non-interactive installs.
- **`install.sh` `.gitignore` prompt**: After installation, offers to append installed IDE-specific paths to the project's `.gitignore`.

### Changed
- **Zero-duplication architecture**: `.agents/skills/*/SKILL.md` is now the single source of truth. All IDE directories (`.claude/commands/`, `.windsurf/workflows/`, etc.) contain only 4-line thin bridge files that reference the central skill.
- **`.claude/commands/`**: All 25 command files converted to thin bridges. Previously, 7 files (architect, redteam, resolve, audit, discover, baseline, sop) contained full duplicate skill content.
- **`CLAUDE.md`**: Slimmed from ~103 lines to ~40 lines. Removed duplicate content now covered by `AGENTS.md`; retained only Claude Code-specific tool name overrides and task tracking mandate.
- **`GEMINI.md`**: Same treatment as `CLAUDE.md` — slimmed to Gemini CLI-specific tool overrides only, references `AGENTS.md` for shared content.
- **`.agents/skills/hyper-new-workflow/SKILL.md`**: Fixed scaffold target from `.agents/workflows/` to `.agents/skills/*/SKILL.md` to prevent regenerating the removed duplication layer.
- **`.agents/skills/hyper-architect/SKILL.md`**: Fixed truncated Phase 5 — content was cut off mid-sentence; full action steps restored.
- **`install.sh`**: Rewrote with modular `IDE_DEFS` array, upgrade-mode detection, migration block, and per-component update prompts.
- **`README.md`**: Full rewrite to document the no-duplication architecture, all new IDE bridge directories, per-IDE integration sections, and updated install.sh features.

### Removed
- **`.agents/workflows/`**: Entire directory deleted. Was a third redundant copy of skill content (older and less complete than `.agents/skills/`). All 17 workflow files removed.

## [0.2.3] - 2026-02-22

### Changed
- **Workflows**: Replaced the automated git-history approach in the `/hyper-document` workflow with an explicit, interactive user prompt for semantic versioning.
- **Workflows**: Upgraded the `/hyper-document` workflow to gracefully structure and label stamped release sections derived from the `[Unreleased]` block.

## [0.2.2] - 2026-02-22

### Added
- **Agent Resources**: Added new directories `.agents/memory/`, `.agents/rules/`, and `.agents/schemas/` housing agent rule templates and schema templates (`DESIGN_Template.md`, `PRD_Template.md`, `plan_Template.md`, `todo_Template.md`).
- **Workflows**: Duplicated and formatted agent skills into the `.agents/workflows/` directory for Antigravity integration (e.g., `code-auditor.md`, `consult-cto.md`, `create-issue.md`, `create-plan.md`, `execute.md`, `explore.md`, `review.md`, etc.).
- **Gemini CLI Integration**: Added `GEMINI.md` to automate Hypergraph framework orchestration using Gemini CLI's Skills and autonomous tool execution.
- **Maintainability Tools**: Added `.gitignore` to prevent project-specific draft specifications from being accidentally committed.
- **Standard Dependency Management**: Added `requirements.txt` to replace manual `pip install` instructions.
- **Project Tracking**: Added `CHANGELOG.md` to record development history and architectural shifts.
- **Tutorial Visibility**: Updated `README.md` to point more clearly to the `Tutorial.md` and `GEMINI.md` guides.

### Changed
- **Documentation Structure**: Moved `MasterSOP.md`, `Troubleshooting.md`, `Tutorial.md`, and `Whitepaper.md` to a new `docs/` directory, updating `README.md` links accordingly.
- **Documentation**: Enhanced `README.md` to include references to Gemini CLI's native multi-agent capabilities.
- **Workflow**: Updated the repository's core mandates to prioritize automated state management when operated by Gemini CLI.
- **Workflows**: Refined formatting of agent workflows in `.agents/workflows/` by adding standard titles and updating legacy PRD references to the new `SuperPRD` format.
- **Documentation**: Updated the `/hyper-document` workflow to explicitly mandate `README.md` updates alongside the `CHANGELOG.md`.
- **Documentation**: Updated `README.md` to document the `.agents/workflows/` directory.

### Removed
- **Archived Workflows**: Deleted the obsolete `.agents/workflows/archive/` directory.
- **Workflows**: Deleted obsolete `.agents/workflows/review.md` in favor of newer workflow structures.


## [0.2.0] - 2026-02-21

### Added
- Created `skills-info.md` to document the purpose and usage of each agent skill.
- Created `baseline` skill directory (`.agents/skills/hyper-baseline/SKILL.md`).
- Created `discover` skill directory (`.agents/skills/hyper-discover/SKILL.md`) with its own `hypergraph_schema.md` and `hypergraph_updater.py`.

### Changed
- **Major Skill Directory Refactor**: Transitioned from flat markdown files in `.agents/skills/` to dedicated skill folders (e.g., `.agents/skills/hyper-architect/SKILL.md`).
- Copied necessary resources (`hypergraph_schema.md`, `MiniPRD_template.md`) and scripts (`archive_specs.py`, `hypergraph_updater.py`) directly into their respective skill directories to make them self-contained.
- Overhauled `README.md` to reflect the new directory structure and refined workflow.
- Updated `MasterSOP.md`, `Tutorial.md`, `Troubleshooting.md`, and `Whitepaper.md` to align with the new structure.

### Removed
- Redundant `Coding_4_Whitepaper.md` file.
- Archived the old flat workflow files into `.agents/workflows/archive/`.

## [0.1.0] - 2026-02-21

### Added
- Fleshed out `.agents/workflows/` by adding detailed markdown files for `architect.md`, `audit.md`, `baseline.md`, `discover.md`, `redteam.md`, and `resolve.md`.
- Added new workflow instructions to `MasterSOP.md`.

### Changed
- Renamed the `.agent` directory to `.agents`.

## [0.0.1] - 2026-02-21

### Added
- Initial commit establishing the core Hypergraph Coding Agent Framework.
- `.agentignore` to prevent AI context collapse.
- Core documentation: `README.md`, `Whitepaper.md`, `Coding_4_Whitepaper.md`, `MasterSOP.md`, `Tutorial.md`, and `Troubleshooting.md`.
- `MiniPRD_template.md` and `hypergraph_schema.md` schemas.
- Deterministic Python scripts: `archive_specs.py` and `hypergraph_updater.py`.
- Initial agent skill prompts: `architect.md`, `audit.md`, `redteam.md`, and `resolve.md`.
- Directory structure for specifications (`spec/active/`, `spec/archive/`, `spec/compiled/`) and tests (`tests/candidate_outputs/`, `tests/fixtures/`) with `.gitkeep` files.
