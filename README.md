<div align="center">
    <img src="./media/icons/web/icon-256.webp" alt="HACF logo: a pentagon-shaped network of blue and amber nodes above the letters HACF" width="200" height="200"/>
    <h1>Hypergraph Agentic Coding Framework (Coding 4.1)</h1>
    <h3><em>A staged, fresh-context pipeline for AI-assisted coding: specify, attack, resolve, build, audit. Run it stage by stage yourself, or as a team of OpenRig agent seats.</em></h3>
</div>

<p align="center"><img src="./media/banner/flagship/banner-flagship-1024x572.webp" alt="HACF at a glance: the pipeline Architect, Red Team, Resolve, Execute, Audit; a lore hypergraph whose records move from PROPOSED to CANON; a component ledger; and slices checked in sandboxed worktrees" width="100%"/></p>

<!-- hacf:pitch -->
<p align="center">
    <strong>HACF turns a feature request into a specification that is drafted, attacked and resolved in separate fresh-context stages before any code is written, then builds it one slice at a time and audits each slice against that specification. Each stage can run as its own long-lived agent seat in an OpenRig team, with a lead seat handing the work along. Project state lives in files that scripts write, not in an agent's memory, and a decision an agent proposes binds the other agents only after a person approves it. It has grown release by release:</strong>
</p>

- the staged pipeline, its deterministic scripts, support for more IDEs and the installer (v0.0.1–v0.5.8);
- date-only file names for process and handoff documents (v0.5.9);
- missions and slices, the lore graph with its CANON gate, ledger v2 and the sandboxed workflow engine (v0.6.0);
- a seven-seat OpenRig team spec you can copy into your project (v0.6.1);
- an OpenRig version contract with a range probe (v0.6.2);
- the framework's new name, and the team's role table and context guard (v0.6.3);
- per-role context caps, startup trim and the two-line commit footer (v0.6.4);
- an upgrade path that carries seat configuration into a running team's spec (v0.6.5);
- per-seat model configuration with cost and token telemetry (v0.6.6);
- per-seat config v2, seat presets and a progress report (v0.6.7);
- host operations: a heavy-job scheduler, pause, resume, park and restore across rigs (v0.6.8);
- a README standard with its checker, safety guards and procedural bulk lore approval (v0.6.9);
- rig state continuity, two-lane host scheduling with memory measurement, and fixes to the watcher and context guard (v0.6.10);
- remote CPU test runners: allow-listed jobs run on a machine you set up, with local fallback (v0.6.11);
- lore approval from your phone, drafted warrants, lore consolidation, a per-seat dirty-tree guard and per-seat Compact instructions (v0.6.12);
- a second CPU heavy lane admitted on measured RAM, off by default, with a kit check and a job report for tuning (v0.6.13);
- a data-licence guard a project adopts, and one safe-licence list with BSL-1.0 (Boost) (v0.6.14);
- OpenRig 0.7.31 accepted, and a remote lore review page that finds the kit's scanner, names no project and takes `--exclude` (v0.6.15);
- data-guard records for restricted files that are already published, adoption decided by schema, a lore supersede verb, and OpenRig 0.7.32 accepted (v0.6.16);
- landing work by pull request on a protected main, for one team: ledger and lore writes travel with the branch, and HACF never pushes main (v0.6.17);
- checks before landing, each off until you turn it on: credential shapes, this machine's home path in a commit, dependency licences and destructive migrations, with a check that every user story of a mission has a slice (v0.6.18);
- a lore librarian that sorts the lore after each release into a report and a curated review page with one tap per record, and OpenRig 0.8.0 accepted (v0.6.19);
- OpenRig 0.8.3 and 0.8.4 accepted, a seat's launch line judged on every accepted OpenRig version, a quickstart for the team kit, and small fixes (v0.6.20).
<!-- /hacf:pitch -->

<p align="center">
    <a href="https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework/releases/latest"><img src="https://img.shields.io/badge/release-v0.6.20-blue" alt="Latest Release"/></a>
    <a href="https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework/stargazers"><img src="https://img.shields.io/github/stars/tjmustard/Hypergraph-Agentic-Coding-Framework?style=social" alt="GitHub stars"/></a>
    <a href="https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework/blob/main/LICENSE"><img src="https://img.shields.io/github/license/tjmustard/Hypergraph-Agentic-Coding-Framework" alt="License"/></a>
</p>


---

## Table of Contents

- [🤔 What is the Hypergraph Agentic Coding Framework?](#-what-is-the-hypergraph-agentic-coding-framework)
- [✨ Features](#-features)
- [⚡ Get Started](#-get-started)
- [📚 Core Architecture](#-core-architecture)
- [👥 Running HACF with an OpenRig Team](#-running-hacf-with-an-openrig-team)
- [📂 Directory Structure](#-directory-structure)
- [🤖 Supported Integrations & Commands](#-supported-integrations--commands)
- [📖 Detailed Tutorials & Scripts](#-detailed-tutorials--scripts)
- [📖 Standard Operating Procedure (SOP)](#-standard-operating-procedure-sop)
- [🎯 Models and Cost Control](#-models-and-cost-control)
- [❓ Troubleshooting Overview](#-troubleshooting-overview)
- [🚧 Known Issues and Limitations](#-known-issues-and-limitations)
- [🤝 Support](#-support)
- [🗺️ Roadmap](#-roadmap)
- [📚 References](#-references)
- [📄 License](#-license)

## 🤔 What is the Hypergraph Agentic Coding Framework?

The Hypergraph Agentic Coding Framework (HACF) is a set of agent skills, Python scripts and git hooks that you install **into** your own repository. It works on the **Specification Alignment Problem**: an agent that holds a whole specification in one context window tends to drift, forgetting a constraint or inventing a requirement. HACF's answer, in the spirit of **Coding 4.1** (you write the intent and make the decisions, agents write the syntax and hand the work between stages), is structure:

- **A staged pipeline.** Architect, red team and resolve turn your intent into a mission spec and one spec per slice; execute builds one slice; audit checks it against that slice's proof contract. Each stage starts in a fresh context window and reads the files the previous stage wrote.
- **State written by scripts.** Specs, the component ledger and the lore graph are files with schemas, written by validating scripts rather than edited freehand by an agent.
- **Human-gated decisions.** Agents propose decisions; only a person approves one into binding canon (CANON) or promotes a novel test output to a fixture. A decision the person made is recorded as such and binds at once.

**What "hypergraph" means now.** The hypergraph is HACF's *context* graph, the **lore**: decisions (ADRs), stories and binding canon in `lore_hypergraph.yml` and `lore/`, which agents read as constraints. It does not model your code. Code is tracked by the **component ledger**, a coarse map of components and their files, and, when you turn it on, by an optional **code graph** built by a separate tool (see [Core Architecture](#-core-architecture)).

### From Coding 4.0 to Coding 4.1

Coding 4.0 was HACF as five skills you ran in order: `/hyper-architect`, `/hyper-redteam`, `/hyper-resolve`, `/hyper-execute` and `/hyper-audit`, each in a new context window. Coding 4.1 keeps those stages and their files, and adds a way to run them as a team of [OpenRig](https://www.openrig.dev) agents.

| | Coding 4.0: you run the stages | Coding 4.1: an OpenRig team runs the stages |
|---|---|---|
| Who moves work between stages | You, by starting the next `/hyper-*` skill | `orch-lead`, which dispatches each stage to its seat as a queue row |
| Where the fresh context comes from | A new context window per stage, opened by you | One long-lived seat per stage: 7 seats in 4 pods (orch, spec, build, desk) |
| Audit FAIL and Replan | You rerun `/hyper-execute` or `/hyper-resolve` | Queue handoffs: FAIL goes back to `build-execute` (at most 5 iterations); a stopped slice goes back to `spec-resolve` |
| Docs after the last slice | You run `/hyper-document` | `desk-scribe` writes the docs commit; nothing is pushed |
| Parallel slice builds | `hyper_engine.py run`, sandboxed worktrees | The same engine, available in either mode |
| Project state | Files written by `hyper_scope.py`, `hyper_spec.py`, `hyper_ledger.py`, `hyper_lore.py` | The same files, written by the same scripts |
| Human gates | Architect interview, forced trade-offs, CANON approval, candidate-output promotion | The same gates, reached through decision rows on the human channel |
| Starting it | Nothing to start | `bash HACF-install.sh --rig`, then `rig up` by hand |

**Why 4.1 and not 5.0.** The handoffs between stages are automated; the judgement is not. The architect still interviews you one question at a time, resolve still makes you choose between forced trade-offs, only you approve a lore node into CANON (`/hyper-lore-approve`, a review page whose result you apply, or Phase 3.5 of `/hyper-audit`), and only you promote a novel test output into `tests/fixtures/`. A seat that needs one of those decisions posts a decision row and waits for your answer.

The five skills still work on their own, with no OpenRig installed. OpenRig support is partial and is described as it stands in [Running HACF with an OpenRig Team](#-running-hacf-with-an-openrig-team).

## ✨ Features

What each release added or changed, oldest first. [CHANGELOG.md](CHANGELOG.md) has the full record.

### The first releases (v0.0.1–v0.5.8)

- A staged pipeline of agent skills (architect, red team, resolve, execute, audit), with `/hyper-discover` and `/hyper-baseline` for existing code and the `hyper-` prefix on every skill.
- Deterministic scripts for state: `hypergraph_updater.py` for the blast radius and `archive_specs.py` for the memory flush.
- One source of skills in `.agents/skills/`, bridged to Claude Code, Gemini CLI / Antigravity, Windsurf, Cursor, Cline and Roo Code, with GitHub Copilot and Zed reading `AGENTS.md`.
- The first parallel workflow engine, and three-tier model routing for skills.
- `HACF-install.sh` with upgrade modes, `--dry-run` and `--files=`, plus `pre-commit`, `commit-msg` and `pre-push` git hooks.

### Date-only document names (v0.5.9)

- `hyper-process-document` names its output `process_<YYYYMMDD>_<slug>.md`, and `hyper-handoff` names its output `handoff_<YYYYMMDD>.md`.
- A second document written on the same date gets a `_v2` or `_v3` suffix.
- The time of day left the file names: agents run workflows autonomously, so it no longer said when the work was done.

### Missions, lore and the workflow engine (v0.6.0)

- Missions and slices at the repository root, read, linted and tracked by `hyper_spec.py`.
- A validated, locked component ledger written by `hyper_ledger.py`, and an optional code graph (off by default).
- The lore hypergraph, with one-node-at-a-time approval by the user through `/hyper-lore-approve`.
- The agent firewall rendered from `.agentignore` (not a security boundary).
- The headless engine `hyper_engine.py`: one git worktree and a sandboxed session per slice, with an explicit `land`.
- A consent-first, manifest-driven installer, updater and uninstaller, and a reversible migration from v0.5.x.

### The OpenRig team (v0.6.1)

- A seven-seat team spec under `openrig/hacf/` that runs the pipeline one stage per seat.
- `HACF-install.sh --rig` copies the spec into your project, only when you ask.
- [docs/OpenRig-Team.md](docs/OpenRig-Team.md): starting a per-project team and recovering it.
- OpenRig 0.6.13 and 0.7.16 accepted.

### The OpenRig version contract (v0.6.2)

- `.agents/config/openrig_contract.yml` lists the OpenRig versions HACF calls.
- A range probe: an unlisted version inside the range is called only after an isolated probe passes.
- `hyper_openrig.py contract show` and `contract probe`, and an opt-out in `.agents/local/hacf.yml`.
- OpenRig 0.7.21 accepted.

### The new name and the team guard (v0.6.3)

- The framework was renamed to the Hypergraph Agentic Coding Framework (still HACF).
- A per-role table of the native tools each seat denies (`roles.yml`, `seat-rules.py`).
- A fail-closed context guard, dry-run by default.
- A local-checkout install stays pinned to its installed commit on a plain re-run.

### Context caps and checkpoints (v0.6.4)

- Per-role context caps for the guard, and checkpoint watchdogs for the builder and the lead.
- A trimmed start-up: per-role tool denies, and the account's claude.ai connectors turned off for the team.
- The two-line commit footer, added by the `commit-msg` hook when it is missing.
- `hyper_spec.py lint` gained `--min-confidence` and `--mission-close`.
- `view-layout.sh` arranges a team's Herdr view.

### Updating an existing team (v0.6.5)

- `seat-config-upgrade.py` (`plan`, `apply`, `restore`) carries HACF's seat configuration into a live rig spec.
- A saved copy of the installer that checks its own hash.
- `--no-mcp-entry` and `--mcp-entry`.
- A per-project daemon runtime for HACF's own code-graph runs, and `index --if-stale`.
- A privacy scan of the working tree.

### Per-seat models (v0.6.6)

- The per-seat config format: HACF's `seat-config.yml` defaults and your own `overrides.yml`.
- The upgrade plan prints each seat's model change, with an Opus rollback.
- Tiered defaults for the builder and the scribe, the two seats that held in the H5 experiment.
- Telemetry in dollars and tokens per slice.

### Seat config v2 and progress reports (v0.6.7)

- `tools`, `skills`, `instructions` and `harness` per seat, and a top-level `routing`.
- Six seat presets, none selected by default.
- `progress-report.py`, a read-only progress report, and `herdr-view.py` for a team's view.
- OpenRig 0.7.23 accepted.
- A daily OpenRig watcher self-test, upgrade requests and an outbox.

### Host operations (v0.6.8)

- A heavy-job scheduler that runs one heavy job at a time on a host.
- Slice boundaries, pause, resume, park and restore for rigs, and an idle point before maintenance.
- Opt-in auto-park, disabled unless you turn it on.
- A cross-rig status view.
- OpenRig 0.7.24 accepted.

### README standard, safety guards and bulk lore approval (v0.6.9)

- A README standard: `hyper_readme.py check`, `/hyper-readme-kit`, `hyper_media.py` and the templates.
- Safety guards, none of them a security boundary: the lore origin gate, stricter `pre-commit` and `pre-push` hooks, a grant lint, seat-rule merging, never-read denies and per-role git ban lists.
- Bulk lore approval on an offline review page, applied by you in your own terminal. The gate is procedural.
- Installed rules follow the project's language, with a new Node set.
- OpenRig 0.7.26 accepted.

### State continuity, host lanes and watcher fixes (v0.6.10)

- Rig state continuity: `hacf-state.py` (`plan`, `scan`, `init`, `sync`, `push`, `restore`, `verify`) keeps an `age`-encrypted snapshot of a rig's working state in a private git repo and restores it at the same paths.
- Two heavy-job lanes, one GPU job and one CPU job at once when both fit, with a swap-in guard. They are off by default.
- The scheduler records each job's peak memory over its whole process tree, and measures GPU use instead of treating any listed GPU process as busy.
- Kit findings: the README kit's project files are created only when you opt in (`--readme-kit`), and a roadmap item keeps its citation when it moves from Planned to Built.
- Watcher and context-guard fixes: no duplicate upgrade request after an upgrade made during the watcher's run, no false checker break from an older baseline, and a Claude seat with no context sample since its launch is reported.

### Remote CPU test runners (v0.6.11)

- Allow-listed CPU jobs can run on a machine you set up, with `hacf-host.py job run --runner <name>` or `--runner-tier linux|macos|any`. HACF's own `check` stays local, and a verdict job goes to macOS only when the shipped `pyproject.toml` marks it.
- You set the runner up first: install `hacf-runner-exec.py` and its config on it (`openrig/hacf/OPS.md`, "Remote runners"), then add a `remote:` section to `host.yml`. Until then nothing changes.
- A job's payload is an exact tree of the work tree, scanned before it ships, with the public `v*` history bundled where the project declares it; a hit refuses the job (exit 2), and a scan that cannot answer runs it here.
- When a runner is down, blocked or busy too long, the job falls back to the local queue; a job that was sent never also runs here.
- `hacf-host.py runner check <name>` is a read-only look at a runner, and `job status` shows runners, the remote queue and the last 24 hours' local fallbacks.

### Lore from your phone, consolidation, the per-seat guard and Compact instructions (v0.6.12)

- Drafted warrants, single-node and batch lore approval from a phone, and lore consolidation are on.
- Two things you do first: list a project in `host.yml`'s `lore_review_remote` for the remote batch, and run `seat-config-upgrade.py apply` for Compact instructions (OpenRig 0.7.21+).
- A single-node warrant that begins `Approved: <id>`, or equals the page's example, is refused, and the terminal bulk page's example is unchanged. `auto` is refused for every gated lore verb.
- A seat drafts consolidated lore with `/hyper-lore-consolidate`, only you approve it, and a superseded node can be reopened.
- The context guard judges a dirty project tree per seat, so one seat's uncommitted slice no longer blocks another's restart.
- The team's culture file and every compaction core carry a licence-first rule for third-party code.

### A second CPU heavy lane (v0.6.13)

- The second CPU lane is off: `cpu_lanes` is read only with `heavy_lanes: 2`, and both are off by default.
- A job beside another is admitted on the others' measured RAM, and up to three jobs hold at once.
- Lane acquire lines carry `kit=`, an older kit's unseen join is reported as a `mixed-kit` alarm, and `hacf-host.py job report` summarises the log for tuning.
- Turning it on is `OPS.md`'s recipe in order, and it waits until every kit on the host is at this release.

### The data-licence guard and one safe-licence list (v0.6.14)

- The guard is off until a project adopts it, by committing a `SOURCES.yml` that declares `schema: hacf.sources/v1` at the project root.
- Once adopted, every data file in the guarded set needs a recorded licence verdict, checked at commit and at push by git object id.
- Research-use data is kept in a private store outside the repository, never in git.
- The licence rule now lists BSL-1.0 (Boost) as safe and covers data. Adoption steps are in `openrig/hacf/OPS.md`.

### OpenRig 0.7.31 and the remote lore page (v0.6.15)

- The remote lore review page finds the payload scanner in the project's checkout or in its rig's live spec, guarded: owned by you, no symlink, not writable by others.
- The page names the project only as "this project"; the local manifest keeps the name.
- `--exclude` works with `--remote`, and a node that would move an excluded node is left for the terminal.
- OpenRig 0.7.31 accepted.

### Published files, adoption by schema and the lore supersede verb (v0.6.16)

- If a restricted file was published before your project adopted the data guard, you can accept it for that push address. Pushes there stop being refused for that file; every new copy, path or address is still refused.
- The data guard is on only when your `SOURCES.yml` declares its schema, so a file of your own with that name changes nothing.
- In a project that has adopted the guard, its push hook wins over Git LFS, and each push reminds you to run `git lfs push`. A project that has not adopted keeps its LFS hook.
- `hyper_lore.py supersede` marks an older lore record replaced by a newer one that lists it. Only you can run it, in a terminal.
- `hacf-host.py status` says when a job waits because it must run alone, and until when, instead of blaming memory.
- A slice proof keeps a git ref for the commit it names, so `git gc` cannot delete it.
- OpenRig 0.7.32 accepted.

### Landing work by pull request (v0.6.17)

- Change files, off until you turn them on: a branch's ledger and lore writes become small tracked files, so your ledger and lore change only when the branch lands.
- `hyper_pr.py open` pushes the branch as `hacf/pr/<name>` for a pull request, and you merge it on your host. HACF never pushes main and never merges into it.
- `hyper_pr.py land` folds the landed change files into your ledger and moves local main forward. New lore records follow in a pull request of their own (`hyper_pr.py lore`), where you can approve them before the merge.
- `hyper_pr.py check` says `recommend`, `ask` or `stop` before you merge, with its reasons.
- Only you run `open`, `land`, `lore` and `abandon`; a seat that tries is refused.
- One page tells you how, and what your host needs first: [docs/PULL_REQUESTS.md](docs/PULL_REQUESTS.md).
- A new icon and diagram banner at the top of this README.

### Checks before landing (v0.6.18)

- `hyper_scans.py` runs four checks, each local and offline: `secrets` (credential shapes, each from its issuer's published format), `home-paths` (this machine's home path), `licences` (each locked package's declared licence against the one safe list; nothing is installed) and `migrations` (destructive SQL without an expand-and-contract marker). It names the file and line, never the matched text.
- Each check is off in your project until you turn it on: under `scans:` in `.agents/local/hacf.yml` for `hyper_pr.py check`, which reads the setting from the base branch, and with `git config hacf.homePaths refuse` for the commit hook.
- `hyper_spec.py proof` can check each test run a proof cites against the job log, and `hyper_spec.py jobs --name` prints the line to cite.
- `hyper_stories.py` lists each user story of a mission and the slices that cover it. Resolve runs it, and the red team can check the slices against the stories on its own.
- Pull requests: `land` and `lore` name an earlier landed branch once, `open` refuses a branch named like a state file, an override counts only when `open` wrote it, and a push that cannot ask for a passphrase says what works.
- HACF's own lint includes ruff's security rules, and its release gate scans for credential shapes, checks licences and writes a software bill of materials.

### The lore librarian and OpenRig 0.8.0 (v0.6.19)

- `/hyper-lore-librarian`: after a release push, in a project that keeps a `lore/librarian/` folder, fresh subagents sort the lore records the release could have made wrong: a PROPOSED record into approve, wait or obsolete, a CANON record into keep, supersede, replace or retire. `hyper_librarian.py` plans the pass and prints its cost first, then writes a per-release report and verdict file under `lore/librarian/`. It never writes lore.
- `hyper_lore.py review-page --remote --verdicts <file>` makes a curated page from the verdicts: each recommended approval has "Approve with this draft", one tap for that record only, and each recommended rejection shows its reason. `--only <id>` limits a remote page to named records.
- CANON records are re-checked at each release. A record that needs rewriting stays binding until you approve its replacement, and the supersede commands are printed for your lore session.
- `hyper_readme.py check --release` exits 3 when a project that keeps librarian reports has none for the previous release.
- OpenRig 0.8.0 is accepted, and an unlisted 0.8.x is probed as an unlisted 0.7.x is.
- hacf rig: the lead's context warning is at 300,000 tokens and fires again after a compaction.
- The data guard reads a path or ref name holding a line break other than a newline whole, and `verdict --oid` of a restricted old version prints its deny verdict. A `## Covers` line with no story ids is reported like a missing one.

### OpenRig 0.8.3 and 0.8.4, and a quickstart for the team kit (v0.6.20)

- OpenRig 0.8.3 and 0.8.4 are accepted. With your download consent, HACF's `npx` fallback fetches 0.8.4.
- Compaction detection judges a seat's launch line on every accepted OpenRig version from 0.7.21 to 0.8.4, so `seat-config-upgrade.py` no longer holds the compaction hook at review on those versions for that reason alone.
- `openrig/hacf/QUICKSTART.md`: what the hacf team is, that its seats run with permission prompts off, and how to start, stop and clean up a team.
- `hyper_readme.py check --release` asks for the previous release's librarian report only once the project kept a report for that release or an earlier one.
- The audit seat's compaction rules allow the audit guidance's Phase 3 run of `hypergraph_updater.py`, which never passes `--apply`.

## ⚡ Get Started

### Supported Platforms

| Platform | Status |
|---|---|
| Linux (Ubuntu 22.04+, Debian 12+) | Supported and tested |
| WSL2 | Supported and tested |
| macOS | Best-effort: needs bash >= 4 (`brew install bash`); the engine's bwrap oracle sandbox is Linux-only |

Every script needs `python3` >= 3.10 and PyYAML >= 5.4. Every command in these docs uses `python3`.

### New Project

HACF is a toolchain you install **into** your own repository. Never clone the HACF repository and build your project inside it.

1.  Create your project directory and make it a git repository:
    ```bash
    mkdir my-project && cd my-project
    git init
    ```
2.  Download the installer and run it from the project root:
    ```bash
    curl -sSL https://raw.githubusercontent.com/tjmustard/Hypergraph-Agentic-Coding-Framework/main/HACF-install.sh -o HACF-install.sh
    bash HACF-install.sh
    ```
3.  Run `/hyper-init` to generate standard repository docs (`README.md`, `CONTRIBUTING.md`, …), then `/hyper-architect` to specify your first feature.
    - Run `/hyper-readme-kit` for the walkthrough that takes your README to the standard, with its roadmap file, icon and banner.

### Installing into an Existing Repo

Download the installer fresh every time and run it from your project root:

```bash
curl -sSL https://raw.githubusercontent.com/tjmustard/Hypergraph-Agentic-Coding-Framework/main/HACF-install.sh -o HACF-install.sh && bash HACF-install.sh
```

The installer checks git, bash >= 4, `python3` >= 3.10 and PyYAML >= 5.4 before it writes anything, then:

1. asks which IDE(s) to support (or takes `--ides=`);
2. copies `.agents/` (skills, scripts, schemas, rules, config) and the IDE bridges;
3. runs the project scaffold, `python3 .agents/scripts/hyper_scaffold.py apply` (see below);
4. writes the HACF managed block into `AGENTS.md`, `CLAUDE.md` and `GEMINI.md`, keeping every byte outside it;
5. merges its Claude Code settings and renders the agent firewall from `.agentignore`;
6. installs the git hooks: `pre-commit` (staged files only), `commit-msg` (drops an agent commit's `Claude-Session:` line and adds its missing `Agentic-Framework` line, else rewrites `Claude-Session:` to `Agentic Coding Assisted: Claude Code`) and `pre-push`, an accident guard that blocks pushing `research/*` and `swimlane/*` branches, and any pushed commit (branch or tag, peeled to its commit) that no ordinary local branch contains, and refuses a tag that is not `v*` unless a per-clone `git config --local hacf.allowTag` glob allows it (remote-tracking refs never count as containing, and a global value is ignored). In a project that has adopted the data-licence guard, `pre-commit` and `pre-push` also run its checks. A Git LFS `pre-push` hook is replaced, with a backup, in a project that has adopted the guard, and kept in one that has not;
7. writes `.agents/hacf-manifest.json`, which the uninstaller and `/hyper-update` use.

**What the scaffold creates.** `hyper_scaffold.py apply` creates only what is missing and reports each item as `created`, `kept`, `adopted` or `skipped`; a second run writes nothing. It creates the root `SPEC.md`, `project.yaml`, `workspace.yaml` and `missions/` (OpenRig manifests are adopted unchanged); the lore tree `lore/ADRs/`, `lore/STORIES/`, `lore/proposed/` and `lore/canon/`; and, when no lore graph exists, an empty `lore_hypergraph.yml` with `lore/MAP.md` and `lore/CANON.md`, written by `python3 .agents/scripts/hyper_lore.py init`. An existing lore graph is kept unchanged. It also writes `.agents/local/hacf.yml`, `.agents/state/.gitignore`, `.agents/memory/activeContext.md`, the `spec/` and `tests/` directories, a managed block in `.gitignore`, and the lore merge drivers (repo-local git config plus `<git-common-dir>/info/attributes`, never a tracked `.gitattributes`). A root item that already exists and is not HACF's or OpenRig's stops the scaffold before it writes anything.

#### Installer flags

```bash
bash HACF-install.sh                         # interactive
bash HACF-install.sh --ides=claude,cursor    # these IDEs only
bash HACF-install.sh -y --ides=claude        # defaults for every question; consents to nothing
bash HACF-install.sh --dry-run               # print every write, merge and download; write nothing
```

| Flag | Meaning |
|---|---|
| `-y`, `--yes` | Answer every question with its default. It never consents to a download or third-party code. |
| `--ides=a,b` \| `all` | IDEs: `claude`, `antigravity`, `windsurf`, `cursor`, `cline`, `roo`, `universal` |
| `--mode=M` | Upgrade mode: `full`, `skills`, `system`, `ide`, `repair`, `dry-run` |
| `--files=a,b` | Install the named files only, skipping existing ones |
| `--preserve-custom` | Leave `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` untouched |
| `--dry-run` | Print every write, merge and download; write nothing |
| `--install-deps` | Consent to `python3 -m pip install --user pyyaml` when PyYAML is missing |
| `--code-graph=none\|codebase-memory-mcp` | Select the code-graph backend |
| `--install-code-graph` | Consent to installing codebase-memory-mcp 0.12.1 |
| `--statusline` | Consent to a statusLine that runs `npx -y ccstatusline@latest` |
| `--migrate` | Print (or, interactively, run) the v0.6.0 migration plan |
| `--firewall=auto\|off` | Render `.agentignore` into each selected IDE (default `auto`) |
| `--repo-url=URL` | Upstream repository; `https://` only |
| `--branch=NAME` | Upstream branch (default `main`) |
| `--source=PATH` | Install from a commit of a local HACF git checkout instead of cloning (see below) |
| `--ref=REF` | Commit, branch or tag in `--source` (default `HEAD`). Without `--source`, on a project installed from a local checkout: move to `REF` in that checkout |
| `--rig[=DEST]` | Copy HACF's OpenRig team spec to `openrig/hacf/` (or DEST); never over an existing path |
| `--readme-kit` | Install the README kit's project files: `docs/ROADMAP.md`, the `readme` key, and `tests/test_hacf_readme.py` for Python projects |

Each consent flag is the consent for its own action; `-y` never downloads third-party code (the installer still clones the HACF upstream). The upstream changes only through `--repo-url` and `--branch`. The environment overrides `HACF_REPO_URL`, `HACF_BRANCH` and `HACF_UPSTREAM_URL` apply only with `HACF_TEST=1` (the end-to-end tests), and a non-`https://` upstream is refused outside tests. Every consent prompt and log line prints the effective upstream URL and commit.

If you select the codebase-memory-mcp backend, the installer adds it to the tracked `.mcp.json`, `.cursor/mcp.json` and `.roo/mcp.json`, and every teammate who accepts that project server runs it. The entry depends on how the installer installed the server: after the uvx method, or when it installed nothing, the entry runs `uvx codebase-memory-mcp@0.12.1` (exact pin); after the uv-tool or vendor-script method, it runs the unpinned `codebase-memory-mcp` command, so each teammate gets whatever binary of that name is on their PATH. See [docs/Lore.md](docs/Lore.md#mcp-server-entries).

To run HACF with a per-project OpenRig team, see [docs/OpenRig-Team.md](docs/OpenRig-Team.md).

#### Install from a local checkout (unpushed HACF)

```bash
bash /path/to/hacf/HACF-install.sh --source=/path/to/hacf [--ref=<commit|branch|tag>]
```

- Only the commit is installed, never the checkout's working tree. A dirty checkout gets a warning, and its uncommitted changes are not installed. No network is used for HACF itself, but `--dry-run` with `--source` still fetches the commit into a temp dir.
- The full sha is printed before anything is written.
- The committed manifest records only `source: {kind: local, commit}`. The checkout's absolute path goes only to the gitignored, per-machine `.agents/state/install/source.json`.
- A plain re-run of `HACF-install.sh` (no `--source`, `--repo-url` or `--branch`) uses the recorded checkout and reinstalls the manifest's `installed_commit`. If the checkout's `HEAD` has moved to another commit, the re-run refuses, writes nothing, and prints the two commands to choose from: `--ref=<installed sha>` to reinstall what is installed, or `--ref=<head sha>` to move. `--source=<the recorded checkout>` without `--ref` is pinned the same way; `--source` naming another checkout installs that checkout's `HEAD`. To move, pass `--ref` alone: on a project installed from a local checkout, `--ref` no longer needs `--source`. This protects re-runs of a v0.6.3+ installer; a checkout moved to an older commit runs that commit's older installer. A plain `HACF-uninstall.sh` uses the recorded checkout and the installed commit (`--ref` defaults to the manifest's `installed_commit`). Both refuse, and change nothing, when the recorded source is gone or no longer matches the install: pass `--source=<checkout>`, or `--repo-url=<https url>` to use a remote instead.
- Every install saves a copy of the installer at `.agents/state/hacf/installer/HACF-install.sh` (git-ignored) and records its sha256 in the manifest. Re-run it with no flags to reinstall from the recorded source and pin:
  `bash .agents/state/hacf/installer/HACF-install.sh`. The copy first checks its own sha256 against the manifest and refuses on a mismatch. This is corruption detection, not a boundary against a seat that can write the repo: such a seat can change the copy and the manifest together.
- `--source` cannot be combined with `--repo-url` or `--branch`, on either script.
- `/hyper-update` cannot update a local-source install yet; see the [0.6.0 known issues](CHANGELOG.md#060---2026-11-21).

#### Surgical file install

`--files=` adds individual files without touching anything else and never overwrites an existing file:

| Target | Installs |
|---|---|
| `pre-commit` | `.agents/scripts/pre-commit` → `.git/hooks/pre-commit` |
| `commit-msg` | `.agents/scripts/commit-msg` → `.git/hooks/commit-msg` (deletes `Claude-Session:` on a commit with the `Agentic-Assistant:` footer; otherwise rewrites it; adds the `Agentic-Framework` line when it is missing on a commit that has the `Agentic-Assistant` line, never guessing the version; portable) |
| `pre-push` | `.agents/scripts/pre-push` → `.git/hooks/pre-push` |
| `pyproject-template` | ruff config template → `.agents/schemas/project-templates/pyproject.toml` |
| `python-rules` | `.agents/rules/python.md` |
| `testing-rules` | `.agents/rules/testing.md` |
| `security-rules` | `.agents/rules/security.md` |
| `package-rules` | `.agents/rules/package-management.md` |
| `git-workflow-rules` | `.agents/rules/git-workflow.md` |

> **Naming convention:** all framework skills and commands use the `hyper-` prefix (e.g. `hyper-architect`, `/hyper-redteam`) so they never collide with your own.

### Upgrading an Existing Installation

**First, delete any saved copy of HACF-uninstall.sh** from your project and your downloads. A saved v0.5.x uninstaller deletes every project file whose path also exists in the HACF repository, including `.gitattributes` (your Git LFS rules), `lore_hypergraph.yml`, `SPEC.md`, `project.yaml`, `workspace.yaml` and `docs/*`. The installer warns about `./HACF-uninstall.sh` and offers to replace it, but it cannot see copies saved elsewhere.

Then:

- **Always re-download the installer** (the `curl` command above). A saved v0.5.x installer copies the system directories and then aborts at `tests/`, leaving a half-upgraded project; run a fresh installer to complete it.
- Re-running the installer in a project that has `.agents/hacf-manifest.json` (or a v0.5.x `.agents/scripts/hypergraph_updater.py`) switches to upgrade mode, with a menu or `--mode=`. Files you changed are backed up to `.agents/.backup/<timestamp>/` before they are replaced.
- To move v0.5.x specs to the v0.6.0 layout, run the migration (see [Migrating specs to v0.6.0](#migrating-specs-to-v060)).

### Updating with `/hyper-update`

After installation, `/hyper-update` upgrades the framework files and keeps your work. The agent runs only the read-only preview, `python3 .agents/scripts/hyper_update_core.py --dry-run`, and gives you the command to run in your own terminal.

- **Releases are unsigned in v0.6.x.** An unsigned upstream needs your consent in a terminal: the prompt, or `--allow-unsigned`. `--allow-unsigned` needs a TTY and is refused under `HACF_AUTONOMOUS=1`, so **unattended CI updates are not possible** while releases are unsigned. Every consent is logged to `.agents/logs/update-consent.jsonl` with the URL and commit.
- **Any future release signing will use SSH signatures only.** Never import a signing key into a global keyring or global git config. Allowed signers are pinned machine-locally in `.agents/state/upstream-trust.json` on first trust; the upstream's `.agents/config/upstream.yml` is only a proposal, and a change to the pinned set needs your interactive consent.
- **Anti-rollback:** an upstream commit that does not descend from the installed one is refused unless you pass `--allow-downgrade`.
- The upstream changes only through `--upstream-url <https-url>` and `--ref <ref>`.
- Only `.agents/skills/`, `.agents/scripts/` and `.agents/schemas/` are synced; `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` and `.agentignore` get only their HACF block. Your specs, tests, lore, missions and settings are never synced.

Details: [docs/MIGRATION_RULES.md](docs/MIGRATION_RULES.md#updating-hacf-adr-0010).

### Migrating specs to v0.6.0

```bash
python3 .agents/scripts/hyper_migrate.py detect     # report the legacy signals; writes nothing
python3 .agents/scripts/hyper_migrate.py plan       # print the action list; writes nothing
python3 .agents/scripts/hyper_migrate.py apply      # backup and journal first; needs a typed yes on a TTY
python3 .agents/scripts/hyper_migrate.py verify
```

`apply` asks for a typed `yes` in a terminal; `rollback --journal .agents/state/migrations/v0.6.0.json` restores the pre-apply tree and refuses when files changed since the apply (`--force` overrides). Legacy flat `spec/compiled/MiniPRD_*.md` files are still read until v0.7.0 (no earlier than 2027-01-31).

### Uninstalling

**First, delete any saved copy of HACF-uninstall.sh** that is older than v0.6.0: a saved v0.5.x uninstaller deletes every project file whose path exists in HACF, including `.gitattributes` (Git LFS rules), `lore_hypergraph.yml`, `SPEC.md`, `project.yaml`, `workspace.yaml` and `docs/*`. Use the uninstaller the v0.6.0 installer wrote, or download it fresh:

```bash
bash HACF-uninstall.sh --dry-run   # list every deletion; change nothing
bash HACF-uninstall.sh             # interactive
bash HACF-uninstall.sh -y          # no questions; consents to nothing else
```

The v0.6.0 uninstaller deletes only files listed in `.agents/hacf-manifest.json` whose content is unchanged (without a manifest, only files whose hash is a known HACF release file), plus the v0.5.x leftovers described below, and removes the HACF blocks, rules, hooks and MCP entries, the lore merge-driver git config (and `info/attributes` when nothing else is left in it) and HACF's `__pycache__` bytecode. It never touches `SPEC.md`, `project.yaml`, `workspace.yaml`, `lore/`, `missions/`, `spec/`, `tests/` or your own root files. `--delete-code-graph` consents to deleting the project's codebase-memory-mcp index. After a v0.5.x upgrade it also removes the legacy `.claude/commands/hyper-tutorial.md` and `.windsurf/workflows/hyper-tutorial.md` pointers only when their content matches HACF's known copy, and a `<STEM>.hacf-v0.6.0.md` sidecar only when it equals the HACF block still in its instruction file (a finished merge). Anything else at those paths is kept and reported, because it may hold an unfinished merge. In manifest mode it then removes `.agents/state/install/source.json`, the per-machine install record, after the saved installer copy and only when no step failed; if a step failed, the record is kept and a re-run finds the checkout through it.

## 📚 Core Architecture

### Core Architectural Pillars

1.  **Staged, fresh-context pipeline**: specification and building are split into stages run by separate agents (architect, red team, resolve, execute, audit), each starting in a fresh context window and reading the previous stage's files rather than its conversation. In an OpenRig team each stage is its own seat, so the separation is part of the topology (see [Running HACF with an OpenRig Team](#-running-hacf-with-an-openrig-team)).
2.  **The lore hypergraph (context)**: decisions, stories and binding canon live in `lore_hypergraph.yml` and `lore/`, written only by `hyper_lore.py`. A node is PROPOSED until a person approves it into CANON. Agents treat CANON, and any decision the person made themselves, as binding constraints. See [docs/Lore.md](docs/Lore.md).
3.  **The component ledger (code, coarse)**: `spec/compiled/architecture.yml` (`hacf.ledger/v2`) maps specs to components, each with its `files:` globs and edges. `hyper_ledger.py` is its single validated writer.
4.  **Script-computed blast radius**: `hypergraph_updater.py` (the name is historical; it writes the ledger) and `hyper_ledger.py impact` compute which components a change touches from the git diff and the ledger's globs, widened by the optional code graph below. Agents do not guess dependencies.
5.  **Missions and slices**: Specs are `SPEC.md` scopes: the project's `SPEC.md`, a mission per feature (`missions/<m>/SPEC.md`, the SuperPRD) and a slice per module (`missions/<m>/slices/<NN-slug>/SPEC.md`, the MiniPRD).
6.  **Lifecycle management**: `archive_specs.py` flushes finished specs into `spec/archive/`, which agents never read.
7.  **Candidate Artifact Protocol**: The project's generator (the command that produces the output, run with its output path) writes a novel output to `tests/candidate_outputs/`; seats do not write, read or grade there, and only a person promotes it to `tests/fixtures/`.

### The Optional Code Graph

HACF does not build a code graph itself. With `--code-graph=codebase-memory-mcp`, the installer selects [codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) 0.12.1 (MIT licence) as the backend, and installs it only with the separate consent flag `--install-code-graph`. The default backend is `none`.

- **What it adds.** The backend indexes your code. `python3 .agents/scripts/hyper_codegraph.py` exposes `search` (symbols by name), `symbol_impact` (a symbol's inbound callers) and `diff_impact` (the files a change reaches). `hypergraph_updater.py --from-diff` adds the components that `diff_impact` reaches to the ledger's blast radius: the code graph can widen the radius, never narrow it. `/hyper-discover` takes its structural edges from the code graph instead of reading the code.
- **With `--code-graph=none`**, the blast radius comes from the git diff plus the ledger's `files:` globs alone.
- **The index goes stale after every commit.** Only the installer and `/hyper-discover` run `hyper_codegraph.py index`. Once HEAD moves past the indexed commit, `diff_impact` reports `stale_index` and `--from-diff` falls back to the globs, saying so in one stderr line, until someone runs `python3 .agents/scripts/hyper_codegraph.py index` again.
- The component ledger stays either way: it is the coarse map from specs to components that every stage uses.

### Deterministic Tooling

Every entry point is a `python3 .agents/scripts/<name>.py` command:

| Role | Entry point | Purpose |
|---|---|---|
| Ledger | `hyper_ledger.py` | Single writer of `architecture.yml`: `init`, `validate`, `impact`, `ensure-node`, `review-template`, `apply-review`, `mark`, `remove-node`, `repair-text`, `change-files` |
| Ledger | `hypergraph_updater.py` | Blast radius: positional node ids, or `--from-diff <rev-range>` |
| Pull requests | `hyper_pr.py`, `hyper_changes.py` | `hyper_pr.py`: `open`, `status`, `abandon`, `land`, `lore`, `check`, for landing a branch through a pull request (HACF never pushes main); `hyper_changes.py`: the change files behind `hyper_ledger.py change-files`, off until you turn them on |
| Checks | `hyper_scans.py` | `secrets`, `home-paths`, `licences`, `migrations`: local, offline checks before work lands, each off in a project until it is turned on; they name the file and line, never the matched text |
| Code graph | `hyper_codegraph.py` | Optional backend adapter: `index`, `status`, `search`, `symbol_impact`, `diff_impact`, `doctor` |
| Specs | `hyper_spec.py`, `hyper_jobs.py`, `hyper_stories.py`, `archive_specs.py` | Lint and progress of `SPEC.md` scopes, with the proof job check (`hyper_jobs.py`); the user stories each slice covers (`hyper_stories.py`); the only writer of `spec/archive/` |
| Scopes | `hyper_scope.py`, `hyper_openrig.py` | Project, mission and slice scopes; OpenRig manifests |
| Lore | `hyper_lore.py`, `hyper_gates.py`, `hyper_librarian.py` | Lore graph writer (`init`, `propose`, `note`, `index`, …) and the CANON gate; the lore librarian's `plan`, `packet`, `check` and `report`, which write only under `lore/librarian/` and never lore |
| Firewall | `hyper_firewall.py`, `hyper_gate_hook.py` | Render `.agentignore` into tool rules; the PreToolUse gate hook |
| Data licences | `hyper_data.py`, `hyper_licences.py` | The data-licence guard (`adopt`, `validate`, `inventory`, `verdict`, …), off until a project adopts it; the one safe-licence list |
| README standard | `hyper_readme.py`, `hyper_media.py` | `check` the README, roadmap and CHANGELOG; make the icon and banner sizes |
| Engine | `hyper_engine.py` | Parallel workflow engine: `preflight`, `run`, `status`, `land`, `gc` |
| Migration | `hyper_migrate.py` | v0.5.x to v0.6.0: `detect`, `plan`, `apply`, `verify`, `rollback` |
| Install | `hyper_scaffold.py`, `hyper_blocks.py` | Project scaffold; HACF managed blocks in shared files |

### The Workflow Engine

`hyper_engine.py run` runs every mission's slices in parallel (in `hyper_scope.py dag` order; with no missions, every legacy `spec/compiled/MiniPRD_*.md` in sequence) without the Anthropic SDK, and has no mission selector. Each slice gets its own git worktree on a `swimlane/hacf/<run>/…` branch, and each agent phase is a headless, sandboxed `claude -p` session. The engine itself makes every git write, checks each slice's diff against its declared files, runs the slice's oracle in a bwrap sandbox and integrates passing slices on one serialized thread. Your main checkout stays byte-identical until you run `hyper_engine.py land`. Flags and limits: [docs/MasterSOP.md](docs/MasterSOP.md#the-workflow-engine).

## 👥 Running HACF with an OpenRig Team

This is the Coding 4.1 way to run HACF. HACF works on its own. It also ships the spec of a seven-seat [OpenRig](https://www.openrig.dev) team, [`openrig/hacf/`](openrig/hacf/), in which each pipeline stage is its own long-lived agent seat, so the fresh context between stages is a fact of the topology. OpenRig support is real but partial, and moving forward release by release; this section says what is there today.

```mermaid
flowchart TB
    subgraph openrig_generic["OpenRig (generic): the daemon, not part of HACF's team spec"]
        or_queue[("Daemon and queue: durable work rows between seats")]
        or_channel["Human channel: decision and update rows"]
    end
    human(["Person: answers decision rows, alone promotes candidate outputs and approves CANON lore"])

    subgraph orch["orch: Coordination"]
        orch_lead["orch-lead: holds the sequence"]
    end
    subgraph spec["spec: Specification Engine"]
        spec_architect["spec-architect: Draft_PRD"]
        spec_red_team["spec-red-team: RedTeam_Report"]
        spec_resolve["spec-resolve: mission and slice specs"]
    end
    subgraph build["build: Execution Engine"]
        build_execute["build-execute: code for one slice"]
        build_audit["build-audit: verdict against the proof contract"]
    end
    subgraph desk["desk: Record"]
        desk_scribe["desk-scribe: docs and the docs commit"]
    end
    subgraph hacf_state["HACF state: deterministic scripts write the files, not agent memory"]
        st_scope["hyper_scope.py: project, mission and slice scopes"]
        st_spec["hyper_spec.py: spec lint and progress"]
        st_ledger["hyper_ledger.py: architecture.yml and blast radius"]
        st_lore["hyper_lore.py: lore graph, PROPOSED to CANON"]
        st_engine["hyper_engine.py: sandboxed parallel slice runs"]
    end

    orch_lead -->|"delegates_to"| spec_architect
    orch_lead -->|"delegates_to"| spec_red_team
    orch_lead -->|"delegates_to"| spec_resolve
    orch_lead -->|"delegates_to"| build_execute
    orch_lead -->|"delegates_to"| build_audit
    orch_lead -->|"delegates_to"| desk_scribe
    orch_lead -.->|"can_observe"| spec_red_team
    orch_lead -.->|"can_observe"| build_audit
    spec_architect -->|"delegates_to: Draft_PRD"| spec_red_team
    spec_red_team -->|"delegates_to: RedTeam_Report"| spec_resolve
    build_execute -->|"delegates_to: the slice build"| build_audit

    spec_resolve ==>|"next stage: one slice at a time"| build_execute
    build_audit ==>|"FAIL: back to execute, at most 5 iterations"| build_execute
    build_audit ==>|"PASS on the last slice"| desk_scribe
    orch_lead ==>|"Replan: a stopped slice goes back to resolve"| spec_resolve
    desk_scribe ==>|"update: docs commit, nothing pushed"| or_channel
    orch_lead -.->|"dispatches every stage as a queue row"| or_queue
    orch_lead -.->|"decision rows"| or_channel
    or_channel -.->|"asks"| human
    human -.->|"answers"| orch_lead
    spec_resolve -.->|"creates the mission and slices"| st_scope
    spec_resolve -.->|"lints the specs"| st_spec
    spec_resolve -.->|"proposes trade-off decisions"| st_lore
    build_execute -.->|"ensure-node, blast-radius update"| st_ledger
    build_audit -.->|"apply-review reconciles"| st_ledger
    build_audit -.->|"offers PROPOSED lore for approval"| st_lore
    human -.->|"alone approves CANON"| st_lore
    st_engine -.->|"reads the slice DAG"| st_scope
    st_engine -.->|"ledger writes"| st_ledger
```

The diagram is checked against [`openrig/hacf/rig.yaml`](openrig/hacf/rig.yaml) by `dev/tests/docs/test_readme_mermaid.py`: every seat, pod and spec edge (`delegates_to`, `can_observe`) must match. The lead dispatches every stage as a queue row; the thick arrows show the order work moves in. The audit fix loop and Replan are queue handoffs, not topology edges.

The **HACF state** box is the same whether a seat or you run a stage. Seats never edit specs, the ledger or the lore by hand: they call these scripts, which validate every write. `hyper_engine.py` is the separate, OpenRig-free way to build every slice in parallel; it reads the same scopes and writes the same ledger.

- **Get the team spec.** `bash HACF-install.sh --rig` copies it to `openrig/hacf/` in your project (or `--rig=<dir>` elsewhere) and names the rig `<slug>-hacf`. The copy is yours: upgrades never refresh it. Planning, launching and recovering a team are in [docs/OpenRig-Team.md](docs/OpenRig-Team.md); the seats and how work moves are in [openrig/hacf/README.md](openrig/hacf/README.md).
- **Recommended team view.** `openrig/hacf/bin/view-layout.sh --rig <rig>` arranges a team's Herdr view with the lead on top, the build row, then the spec row; see [Recommended team view](docs/OpenRig-Team.md#recommended-team-view). `view-layout.sh` is deprecated: `openrig/hacf/bin/herdr-view.py --rig <rig>` also fixes the seats' window sizes, reopens a detached view, takes the layout from the rig spec and closes idle shells.
- **Which OpenRig versions HACF calls.** HACF's spec scripts call `rig` for two things, `rig proof add` and `rig scope audit`, and the version contract covers those two. The lore review's feedback row and the team kit's own tools (host operations, the context guard, the team view) call other `rig` commands outside it. `.agents/config/openrig_contract.yml` lists the accepted versions, 0.6.13, 0.7.16, 0.7.21, 0.7.23, 0.7.24, 0.7.26, 0.7.31, 0.7.32, 0.8.0, 0.8.3 and 0.8.4, and two probed ranges, 0.7.x with x at least 16 and 0.8.x: an unlisted version in either range is called only after an isolated probe passes. With any other version, HACF writes the OpenRig manifests and proof artifacts itself and prints a warning; with no `rig` on `PATH` it writes them silently.
- **Launching is manual and not covered by HACF's tests.** You start a team yourself with `rig up` (run `--plan` first). HACF recorded one throwaway launch, on OpenRig 0.7.16, with the shipped `permission_policy: builtin:yolo` and `non_interruptive: true`: the seats run with permission prompts off. Other permission modes are untested, and `rig down --delete` leaves `.claude/plugins/openrig-core/` and `.claude/settings.local.json` behind (see the [0.6.1 known issues](CHANGELOG.md#061---2026-11-22)).
- **Maintainer tooling, not installed into projects.** `dev/openrig_compat.sh <version>` checks a new OpenRig release against HACF in isolation, and an optional daily watcher (`dev/openrig_watch.sh`, a systemd user timer) runs it on each new release. The watcher's notifications are settings, `HACF_WATCH_NOTIFY_CMD` and `HACF_WATCH_ROW_DESTINATION`, both unset by default, and its evidence root defaults to `${XDG_STATE_HOME:-~/.local/state}/hacf/evidence`. See [DEVELOPMENT.md](DEVELOPMENT.md#openrig-compatibility).

## 📂 Directory Structure

What HACF creates and uses in your project after an install:

| Path | Purpose |
|---|---|
| `SPEC.md` | Project system of record (`hacf_type: SystemOfRecord`) |
| `project.yaml`, `workspace.yaml` | OpenRig project and workspace manifests |
| `lore_hypergraph.yml` | The context hypergraph: the lore graph (`hacf.lore/v1`), written only by `hyper_lore.py` |
| `lore/` | `MAP.md` (start here), `CANON.md`, `ADRs/`, `STORIES/`, `proposed/`, immutable `canon/`; `librarian/` only in a project that runs the lore librarian: its per-release reports, which are not lore records |
| `SOURCES.yml`, `DATA_ATTRIBUTION.md` | Optional, only in a project that adopts the data-licence guard: each data file's licence verdict, and the attribution for CC BY data |
| `missions/<mission>/` | `SPEC.md` (SuperPRD), `mission.yaml`, `slices/<NN-slug>/SPEC.md` (MiniPRD) |
| `spec/active/` | Workbench: `Draft_PRD.md`, `RedTeam_Report.md` (temporary) |
| `spec/compiled/` | `architecture.yml` (the component ledger, v2); legacy flat `MiniPRD_*.md` |
| `.agents/ledger/changes/`, `.agents/ledger/lore-applied.txt` | Only in a project that turned change files on: a branch's ledger and lore writes as tracked files, and the lore entries that have become records |
| `openrig/hacf/` | Optional: the OpenRig team spec, copied only by `--rig` |
| `spec/archive/` | Written only by `archive_specs.py`; agents never read it |
| `spec/process/` | Process documents; blocked from commits by the hooks |
| `tests/candidate_outputs/` | Unverified outputs awaiting human review; agents never read it |
| `tests/fixtures/` | Verified baselines promoted by a person |
| `.agents/` | `skills/` (the source of truth for every IDE), `scripts/`, `schemas/`, `rules/`, `config/`, `install-templates/`, `memory/activeContext.md`, `local/hacf.yml`, `state/` (machine-local) |
| `.claude/`, `.windsurf/`, `.cursor/`, `.clinerules/`, `.roo/` | Thin IDE bridges to `.agents/` |
| `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` | Always-on agent instructions; HACF owns only its managed block in your copies |
| `docs/` | Human guides: [SOP](docs/MasterSOP.md), [Tutorial](docs/Tutorial.md), [Lore](docs/Lore.md), [Troubleshooting](docs/Troubleshooting.md), [Whitepaper](docs/Whitepaper.md), [Token findings](docs/Token-Findings.md), [Pull requests](docs/PULL_REQUESTS.md) |

## 🤖 Supported Integrations & Commands

### Architecture: No Duplication

All skill content lives **once** in `.agents/skills/*/SKILL.md`. Every IDE reads from that single source:

```
.agents/skills/hyper-architect/SKILL.md  ← source of truth
    ↑ referenced by:
    .claude/commands/hyper-architect.md      (Claude Code)
    .windsurf/workflows/hyper-architect.md   (Windsurf)
    AGENTS.md                          (Cursor, Roo Code, Copilot, Zed)
    GEMINI.md                          (Gemini CLI / Antigravity)
```

### Claude Code

Native support via `CLAUDE.md` and `.claude/commands/`. Each command is a one-line bridge to `.agents/skills/`. See **[CLAUDE.md](./CLAUDE.md)** for Claude Code-specific tool overrides.

Available slash commands: `/hyper-architect`, `/hyper-redteam`, `/hyper-resolve`, `/hyper-audit`, `/hyper-execute`, `/hyper-discover`, `/hyper-baseline`, `/hyper-clear`, `/hyper-document`, `/hyper-sop`, `/hyper-status`, `/hyper-consult-cto`, `/hyper-co-research`, `/hyper-deepdive`, `/hyper-publish`, `/hyper-grill-docs`, `/hyper-handoff`, `/hyper-contextualize`, and more: see `.claude/commands/` for the full list.

> **Models:** skills and engine phases use the model ids of `.agents/config/orchestration.yml` (see [Models and Cost Control](#-models-and-cost-control)).

### Gemini CLI / Antigravity

Native support via `.agents/skills/` (Antigravity's native skill format) and `GEMINI.md`. See **[GEMINI.md](./GEMINI.md)** for Gemini CLI-specific tool overrides.

### Windsurf

Support via `.windsurf/rules/` (coding standards) and `.windsurf/workflows/` (slash command bridges). All files reference `.agents/` content.

### Cursor

Support via `.cursor/rules/*.mdc` with YAML frontmatter for glob-based activation. The `hypergraph-agent.mdc` rule is always-on and directs Cursor to read `AGENTS.md` and skill files by name.

### Cline

Support via `.clinerules/` directory with plain markdown rule bridges to `.agents/rules/`.

### Roo Code

Support via `.roo/rules/` (all modes) and `.roo/rules-code/` (code mode only), with rule bridges to `.agents/rules/`.

### GitHub Copilot / Zed / Others

Support via `AGENTS.md` at the repository root, which is the universal always-on standard read by Copilot Workspace, Zed, and any IDE supporting the `AGENTS.md` protocol.

## 📖 Detailed Tutorials & Scripts

> [!NOTE]
> Want a deeper dive into the workflow, or to drive the scripts yourself?
> **See the guides in the [`docs/`](docs/) directory**, starting with the [Tutorial](docs/Tutorial.md).

## 📖 Standard Operating Procedure (SOP)

*(For full details, see the [Master SOP](docs/MasterSOP.md))*

The workflow is strictly sequential, and every phase boundary needs a **fresh context window**. The sequence is the same whether you run each skill yourself (Coding 4.0) or an OpenRig team runs it (Coding 4.1); in a team, the seats take the place of the new windows and the human steps below still come to you.

### Phase -1: Legacy Onboarding (Existing Projects)
1.  **Discover**: `/hyper-discover` scans the code and initializes the ledger (`architecture.yml`).
2.  **Baseline**: `/hyper-baseline` writes the project's `SPEC.md`, the system of record.

### Phase 1: The Specification Engine (Conversational)
1.  **Requirements (`/hyper-architect`)**: a one-question-at-a-time interview that reads CANON lore as constraints. Writes `spec/active/Draft_PRD.md`.
2.  **Adversarial Analysis (`/hyper-redteam`)**: new context window. Hunts for failures inside the ledger's blast radius. Writes `spec/active/RedTeam_Report.md`.
3.  **Trade-off Resolution (`/hyper-resolve`)**: new context window. Forced trade-offs (Option A vs B); compiles the mission's SuperPRD and its slices' MiniPRDs. Each trade-off becomes a PROPOSED lore decision.
4.  **Memory Flush**: `python3 .agents/scripts/archive_specs.py --paths spec/active/Draft_PRD.md spec/active/RedTeam_Report.md --label <feature>` clears the workbench.

### Phase 2: The Execution Engine (Building)
1.  **Build (`/hyper-execute`)**: implements one slice and runs the blast-radius update. Field notes go to the lore notes.
2.  **Verify (`/hyper-audit`)**: new context window. Checks the build against the slice's proof contract, reconciles the ledger and offers the slice's PROPOSED lore to you for approval (Phase 3.5).
3.  **Parallel (optional)**: `python3 .agents/scripts/hyper_engine.py run` runs every mission's slices (or, with no missions, every legacy MiniPRD) in sandboxed worktrees, then `hyper_engine.py land` applies the result.
4.  **Context Clearing (`/hyper-clear`)**: flushes conversation history; specs and metrics are kept.

### Phase 3: Novel Test Protocol (Human-in-the-Loop)
1.  The project's generator (the command that produces the output, run with its output path) writes novel outputs to `tests/candidate_outputs/`; seats do not write, read or grade there.
2.  A person reviews them.
3.  Only that person moves them to `tests/fixtures/` and updates the slice's proof contract.

## 🎯 Models and Cost Control

Model ids come from the `models` map of `.agents/config/orchestration.yml`: opus `claude-opus-5-5`, sonnet `claude-sonnet-5-5`, haiku `claude-haiku-5-5`, fable `claude-fable-5-1`. `phase_models` picks the engine's execute and audit models. A skill's optional `META.yml` names its `assigned_model` tier and pins `model_version`:

```yaml
# .agents/skills/hyper-handoff/META.yml
assigned_model: sonnet
model_version: "claude-sonnet-5-5"
```

The engine caps spending per phase (`autonomy.max_budget_usd_per_phase`) and per run (`autonomy.max_budget_usd_per_run`, default 50.0 USD): when the run budget is reached, scheduling stops and the run records `budget_exceeded`. `model_router.py`, `thinking_token_monitor.py` and `token_budget_checker.py` still provide per-skill routing and token ceilings.

## ❓ Troubleshooting Overview

*(For an in-depth guide, see [Troubleshooting.md](docs/Troubleshooting.md))*

-   **Agents citing stale or finished specs**: usually a forgotten archive. Run `python3 .agents/scripts/archive_specs.py --paths <files>` (or `--miniprd <path>`).
-   **Desynchronization**: the builder skipped the blast-radius update. Run `python3 .agents/scripts/hypergraph_updater.py spec/compiled/architecture.yml <node_id>`.
-   **Broken ledger**: `python3 .agents/scripts/hyper_ledger.py validate` names the problem; `repair-text` folds description scalars that break YAML; `init` writes an empty ledger.
-   **Lore index out of date**: `python3 .agents/scripts/hyper_lore.py index` regenerates `lore/MAP.md` and `lore/CANON.md`.
-   **Lore approval refused**: switch Claude Code to default or acceptEdits mode (Shift+Tab) and retry. See [docs/Lore.md](docs/Lore.md).
-   **Scope Creep**: the Red Team suggests features. Re-run `/hyper-redteam` with a strict scope.
-   **Infinite Loop**: vague answers to the Architect. Give quantified technical details.

## 🚧 Known Issues and Limitations

- **Open items per release** are in the "Known issues" lists of [CHANGELOG.md](CHANGELOG.md).
- **HACF's own development records** (its lore, missions and specs) are kept private; this repository holds the product.
- **Some tests are left out of the public v0.6.0-v0.6.2 trees**: test files that read HACF's private history, and 3 sets of recorded live-session captures that carry account metadata, with the tests that read them. Left out: v0.6.0, 9 test files with 100 test functions; v0.6.1, 13 files with 126; v0.6.2, 13 files with 127. From v0.6.3, 110 of those 127 are back in the public suite and the recorded captures ship as keep-list-cleaned copies; the 17 that read HACF's private records stay in `dev/tests/private_records/`, the one test directory still left out.
- **The repository moved** to <https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework>. An existing install keeps its pinned old URL and works through GitHub's redirect; to move it, run `/hyper-update --upstream-url https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git`.
- **The optional code graph:** HACF's own code-graph runs get a per-project daemon (v0.6.5), but the server Claude Code launches from `.mcp.json` still shares one codebase-memory-mcp daemon per user (a host-neutral `env` block for that entry is deferred, unplanned). codebase-memory-mcp caps a project name (derived from the checkout path) at 128 characters: use a shorter checkout path.
- **A record correction:** the v0.6.0 export commit message says the S04, S08 and S11 recorded fixtures ship unedited; they were left out of v0.6.0-v0.6.2 and ship cleaned from v0.6.3 (see [CHANGELOG.md](CHANGELOG.md)).
- **Releases are unsigned** in v0.6.x (see [Updating with `/hyper-update`](#updating-with-hyper-update)).
- **The code graph's index goes stale** after every commit until it is re-indexed (see [The Optional Code Graph](#the-optional-code-graph)); `/hyper-execute` refreshes it with `index --if-stale` before its blast-radius step when a backend is selected.
- **Fixed in v0.6.6:** KI-3, K10, D2, KI-6 and K9 (see "Corrections to earlier Known issues" in [CHANGELOG.md](CHANGELOG.md)).
- **Deferred, unplanned** (no version is promised): KI-1, KI-2, KI-4, KI-5, K11, `symbol_impact --include-tests`, the `.mcp.json` `env` block for the code-graph daemon, and the shared uv caches.
- **Known limits** (shipped as they are, in [CHANGELOG.md](CHANGELOG.md)): KI-6, a user's save of `.claude/settings.json` in the milliseconds between HACF's write and its hash can skip the backup of that one save during one install (the original file is always backed up first); K9, a legacy `*.hacf-v0.6.0.md` sidecar edited between the uninstall's confirmation and its removal, inside one run, loses that edit.
- **The OpenRig team's context guard and checkpoint watchdogs** are armed per rig, by a host line the operator adds for that rig; a team with no such line has neither.
- **The bare denies of the `claude-in-chrome` and `easel` MCP servers** ship in the role table. Measured on 7 live seats: those tools are gone, `codebase-memory-mcp` stays, and 9 of 9 rules hold; no token saving is claimed.
- **A rig `env:` key** is stored by OpenRig 0.7.23 only when a rig is created, so `ENABLE_CLAUDEAI_MCP_SERVERS` reaches only the seats of rigs created with it (`openrig/hacf/OPS.md`). A draft for an upstream report is not yet filed.
- **`harness: agy`** (or any community harness) in a seat config is validated and reported but not applied: OpenRig 0.7.23 has no per-seat path for a community harness.
- **The progress report** leaves Lint / format / types, Licence check, Regressions caught and the recommended / not split of Decisions 'not recorded' by design. Its "tracked" rule skips an audited slice that has no `PROGRESS.md` at the tag, and for a release with no such file the reason can name the wrong cause; both are left for a later release.
- Host operations: HACF trees older than v0.6.8 take the heavy-job lock directly and can run ahead of the priority queue; with the lanes off, the default, only one heavy job still runs at a time.
- Host operations: Auto-park is off by default, and its supervisor runs only with a systemd user session (Linux).
- Host operations: OpenRig gaps found while building the host layer (no held rig state, no row-arrival hook, best-effort snapshots, no per-rig memory figure) are drafted for an upstream report, not filed.
- Host operations: The park and restore cycle ran live on OpenRig 0.7.23 only, with one seat; 0.7.24 has not been run live. The grace rule fixed after the trial has had no dry-run trial, and the test rig's row closing is tested with fakes only.
- Host operations: A rig whose HACF kit is older than v0.6.7 is never parked.
- Host operations: The effect of idle pane output on the auto-park grace is not measured.
- Host operations: A signal sent straight to the `job run` process frees the heavy-job lock after its 10 second grace.
- Host operations: Changes to host scripts outside HACF are not made, and the advisor experiment's run is not part of this release.
- State continuity: a plain `restore` clone has no `boundaries` branch and no hooks, so `sync` and `push` exit 2 there; `restore --take-lease` leaves a ready checkout.
- State continuity: a SIGTERM or an `age` failure is tested only through `restore`; in `sync` it is untested.
- Host operations: a `--gpu` job queued by an older kit that fits in memory, and is held only by that kit's own GPU check, still holds a reservation until every rig on the host runs a rig spec that carries the measured GPU check.
- Host operations: while the second CPU lane holds, an older kit's CPU job queues behind its ticket while that ticket fits the free memory or holds a reservation, and otherwise can join without counting it; a current kit reports that as a `mixed-kit` alarm. This ends when every kit on the host is current.
- Host operations: an older kit's `--gpu` job can join beside the second CPU lane's holder without counting it; a current kit only reports it, as a `mixed-kit` alarm.
- Host operations: a job's first run over its declared memory is not caught at admission; the headroom, the holder's peak margin, the swap guard and the operator's watch stand behind it.
- Host operations: the lanes are off by default and have run real jobs on one Linux host only; three jobs at once have not been seen there.
- Host operations: `host_gate.py status --json` prints the legacy holder record, including its token.
- Host operations: the idle point and slice boundaries do not see a job running on a remote runner, so a remote job can still be running when the host reads as idle.
- Host operations: the commit and tag messages of the published history that a remote job carries are not scanned; every bundled commit is already on the published branch.
- Host operations: no job has run on a real runner yet; the first run is a host step, and the macOS test failures, wall times and peak memory of a runner are not yet measured.
- Host operations: a runner's block file, its 15-minute lead and the stop it causes are tested only against fake block files.
- Host operations: a remote job's payload follows `git archive`, so it honours `export-ignore` and ships a submodule as an empty directory, and a file marked assume-unchanged or skip-worktree can hide an edit from the clean-tree check.
- Host operations: a SIGKILL of the runner entry itself leaves its job running past the slot lock until the next host action, and a process that leaves the job's process group survives unless the installed sweep runs.
- Host operations: the runner's one-commit repository follows the payload's `.gitignore`, so a file that is tracked but ignored is on disk and not committed.
- Host operations: a caller that stops reading a remote job's output blocks the relay, and Ctrl-C waits behind it.
- Host operations: the runner entry is checked against Python 3.9 by syntax only, because no 3.9 interpreter was available.
- Host operations: HACF's own `check` is not a verdict on macOS, and the `linux_only` and `needs_git_history` markers are applied to no test.
- Host operations: a remote job from a clone whose `origin` is not the published repository is refused (exit 2); run it from the main checkout or a public clone.
- `--readme-kit` with `--files=`, `--mode=skills`, `--mode=ide` or `--mode=repair` writes no kit file and does not say so.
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
- Compact instructions have not run on a live seat, the KEEP hook's command has not run inside Claude Code, and that the keys reach a seat only when its rig is created was measured for one key only; a per-seat relaunch does not deliver them (measured on two rigs).
- Two rig spec copies with one rig name share one compact record, and a failed installer rename leaves a record for a missing copy.
- `HACF-install.sh --rig` adds the system-prompt key only; the hook stays `review` until `apply` runs on the launched rig.
- Lore: a remote apply prompt the person refuses leaves its single-use 300 s ticket bound to that batch and those bytes.
- Data guard: for a file with no `SOURCES.yml` entry, the push check sees one path per file, so a file committed under both a guarded and an unguarded path can be missed; a file with a verdict is matched by its git object id under any path.
- Data guard: submodules and Git LFS object uploads are not guarded; the guard sees an LFS pointer file only.
- Data guard: it is an accident guard. A clone without HACF's hooks, `--no-verify`, `-c core.hooksPath`, or a tool that pushes with your credentials is not guarded; in a project that has adopted it, `hyper_data.py validate` reports a clone whose hooks differ from the kit's.
- Data guard: in a repository that once deleted and re-added `SOURCES.yml`, a push by URL is refused; push to a named remote.
- Data guard: an invalid `SOURCES.yml` that names the guard's schema on a stale remote-tracking branch blocks pushes until `git fetch --prune` removes it.
- Data guard: `hash-store --write` and `adopt --from-ts` rewrite `SOURCES.yml` and drop every comment except its leading block.
- Data guard: its push walk has been timed on a synthetic repository only.
- Upgrade: the installer replaces a `pre-push` hook that differs from the kit's, and keeps a backup. In a project that has adopted the data guard this includes a Git LFS hook, so pushes then upload no LFS objects; run `git lfs push <remote> <branch>` after each push.
- Lore: approving in a batch (`apply-review`) a record that an approved record already supersedes leaves it approved without a back-link; `validate` reports it as a notice, and `supersede` sets it.
- Data guard: a push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, can remove that file or its schema unseen. The commit check still refuses the removal; push to a named remote.
- Host operations: a job that the 7-day over-budget rule holds waits until it can start alone, but another rig's job may still join beside it once it runs.
- Upgrade: when a file in `.git/hooks` is a symlink, the installer writes the kit's hook into the file the link points to; the old bytes are in the backup.
- Lore: on the remote review page, an offered node's `supersedes` or `relates to` row can show the bare id of a node left off with `--exclude`; that node's title, body and effects are not on the page.
- Lore: the remote review page shows node text as written, so a node whose text names a private item keeps the page refused until it is left off with `--exclude`.
- Pull requests: a revert of a landed pull request leaves the ledger as it was; flag its nodes on a branch. When its lore still waits, `lore` and `check` stop and name the entries: `abandon` the lore branch, then run `lore`.
- Pull requests: only one clone lands. Run `open`, `land` and `lore` in that clone; landing from a second clone is not supported.
- Pull requests: in a project with an accepted-published data record, each `hacf/pr/` branch is created on the host first, by hand, before `open` pushes to it.
- Pull requests: HACF runs git without a terminal, so a push that needs a typed password or passphrase fails. Git's own message is shown, and HACF says that it is not known whether the push arrived; use an SSH agent or a stored credential.
- Pull requests: on a server that falls back to git's older protocols, a remote `hacf/pr/` branch that is a symbolic link to a missing branch, or to a branch other than main, is not detected, so a push can create a stray branch or move that other branch.
- Ledger: a `.json` file put by hand under `.agents/ledger/changes/` makes every ledger write refused, even with change files off, and the refusal's advice to copy the ledger from the clone that lands does not help; move that file out of the folder.
- Checks: nothing looks up known vulnerabilities in dependencies; `hyper_scans.py licences` judges licences only.
- Checks: the secret scan knows HACF's own list of credential shapes, each taken from its issuer's published format. It is not a general secret scanner, and a credential in any other format is not found.
- Checks: HACF ships no CI template. Each check runs on your machine: in the commit hook, in `hyper_pr.py check`, or in HACF's own `check.sh` and release gate.
- Checks: the commit check for this machine's home path reads added lines only. It does not see file names, commit messages, or a path written in an encoded form.
- Checks: the remote runner's pre-ship scan keeps its own copy of the home-folder roots; a test keeps the two copies equal.
- Checks: the PyYAML that the installer installs (with `pip install --user`, no pinned version) is not judged by the licence check and is not in the bill of materials; both read `uv.lock` only.
- Proofs: the job check finds a cited run whose exit code differs from the job log; it does not prove that a run happened. A cited run of HACF's release gate always gets a warning, because the gate's lines in the log carry no exit code.
- Pull requests: an override counts only when `open` recorded it in this clone's pull-request state, but anything that can write that state, a seat included, can still make one count. It guards against accidents, not forgery.
- Hooks: the gate hook asks before a shell command that names the lore script in text it cannot clear, such as the `--body` of a `rig queue` call, or after a part of the command it does not know; write such text to a file and pass `--body-file`. Plain `git add` and `git commit` that name the lore script do not ask.
- hacf rig: an idle compaction (from about 200,000 tokens by default) can still come before the lead's 300,000-token warning; the lead keeps its state block current.
- Lore librarian: by default a pass re-reads a record only when it names a function, class, shell function or heading the release changed, or quotes an identifier on a changed line, plus a rotation of 20 records; a claim made false through a file the record does not anchor waits until the rotation reaches it. `plan --selector files` (or `librarian.selector: files`) and `plan --full` read more.
- Host operations: a rig whose heavy job went over its memory budget runs its heavy jobs alone for 7 days, however small the overrun, and nothing lifts the hold sooner; with two lanes on, while its job waits at the head of the order both lanes are held, so a job that would fit the free lane waits too.
- Data guard: `adopt` says to switch the guard to on; `guard: on` written without quotes in `.agents/local/hacf.yml` is read as true, and the commit hook then refuses every commit, saying `data.guard` must be warn or on. Write `guard: "on"`.
- Lore librarian: the skill tells a subagent to give an inaccurate record's `wait` a `rewrite:` line; written as its own key, it makes `report` refuse the verdict file. Put the rewrite inside `missing`.
- Lore: on the librarian's page, approving a record that supersedes a PROPOSED record leaves that record PROPOSED (a consolidated record's members excepted); the page says so, and you reject it on a later page.
- Data guard: the commit check reads a carriage return in a file name as a newline; whether a path or glob in `SOURCES.yml` can then miss that file has not been tested.
- **Per-seat models** (v0.6.6): build-execute (`claude-sonnet-5-5`, medium) and desk-scribe (`claude-haiku-5-5`) ship as tiered defaults because they held in the H5 experiment; every other seat, including orch-lead, stays on `claude-opus-5-5`. The result is directional, in API list-price dollars, not the bill (`dev/telemetry/h5-v066.md`). The shipped model ids age while HACF is parked: override a retired id in `overrides.yml`. A fresh `rig up` runs each seat on the harness default until the commands seat-config-upgrade prints are run, and restoring to v0.6.5 leaves `overrides.yml`, which v0.6.5 does not read.
- **Live seats' first-turn context** (about 48.7k-50.4k tokens) is above the headless probe's 36.9k-41.9k; not re-measured in v0.6.6.

## 🤝 Support

For support, bug reports, or feature requests, please open a GitHub issue.

## 🙏 Acknowledgements

- **[Zevi Arnovitz](https://zeviarnovitz.com/)**: the core Architect → Red Team → Resolve → Execute → Audit workflow that forms the backbone of this framework was shaped by his thinking and collaboration.
- **[Matt Pocock](https://github.com/mattpocock)**: the `/hyper-grill-docs` and `/hyper-handoff` skills are adapted from his [`mattpocock/skills`](https://github.com/mattpocock/skills) repository (MIT License). The grill-me interview approach in `/hyper-architect` was also inspired by his work. His originals are excellent; go check them out.

## 🗺️ Roadmap

The plan is kept in [docs/ROADMAP.md](docs/ROADMAP.md).

### Built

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
- v0.6.19: a lore librarian (a skill that sorts the lore after each release into a report and a curated review page, one tap per record, and writes no lore), OpenRig 0.8.0 accepted, the lead's context warning at 300,000 tokens that fires again after a compaction, and fixes to the data guard, story coverage and HACF's own tests
- v0.6.20: OpenRig 0.8.3 and 0.8.4 accepted, a seat's launch line judged on every accepted OpenRig version from 0.7.21, a quickstart for the team kit, and fixes to the release check's librarian step, the audit seat's compaction rules and the upgrade copy test

### Planned

- v0.6.21: fairer host scheduling (a hold after a memory overrun that is scaled to the overrun, ends early after clean jobs, holds a free lane only after a wait, and can be lifted by the operator) and more tests at once (CPU use measured per job, and an opt-in CPU share per job, off by default)
- v0.6.22: several teams on one machine, support for commits made without HACF, signed land commits, teams on different machines, and the first part of organization mode (named approvers sign, not one person)
- v0.6.23: the rest of organization mode: server-side checks, and setup docs for each git host; and review lenses on each pull request (a security lens and a licence lens, run by the team's own audit seat on this machine, not in CI; the person posts any comment)
- v0.6.24: containment: the commands a seat runs for tests and builds run in a box (no network, other folders hidden), a switch that cuts one seat off pushing, the network or writing while it runs and gives it back, and a throwaway preview of a pull request that uses test data only
- v0.7.0: planning and testing driven by the code graph, with one risk tier. It starts later than planned, because the four versions above now come first: about 48 to 58 slices of work by the last counts, which is an estimate, not a date. Legacy flat MiniPRDs are no longer read (no earlier than 2027-01-31)
- v0.7.1: the rest of the earlier v0.7.0 list, in [docs/ROADMAP.md](docs/ROADMAP.md)
- Agent compatibility: Aider
- Agent compatibility: Continue.dev
- Deferred, unplanned (no version is promised): KI-1, KI-2, KI-4, KI-5, K11, `symbol_impact --include-tests`, the `.mcp.json` `env` block, shared uv caches
- Other deferred items, and the items carried from v0.6.16, are listed in [docs/ROADMAP.md](docs/ROADMAP.md)

## 📚 References

No paper or published method is cited in this README or in `docs/`.

## 📄 License

HACF is written by Thomas J. L. Mustard Ph.D. This project is licensed under the terms of the MIT open source license. Please refer to the [LICENSE](./LICENSE) file for the full terms.
