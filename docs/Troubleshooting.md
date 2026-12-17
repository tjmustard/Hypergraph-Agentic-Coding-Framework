# **Troubleshooting Guide: Agent Failure States**

Large Language Models are probabilistic engines. Even with rigid constraints, they occasionally fail. This guide shows how to diagnose and recover from the most common failure states in the Hypergraph Agentic Coding Framework (v0.6.0). Every command uses `python3`.

`<spec>` below is a slice `SPEC.md` (`missions/<mission>/slices/<NN-slug>/SPEC.md`, by path or dot-id) or a legacy flat `spec/compiled/MiniPRD_*.md`, which is still read until v0.7.0.

## **1\. Context Bloat & Hallucination**

**The Symptom:** The Builder writes code for features that were discussed during the interview but rejected or changed during resolution.

**The Cause:** The context window is polluted with old drafts. The workbench was probably not archived.

**The Fix:**

1. Halt the agent.
2. Ensure `.agentignore` contains `spec/archive/` (the installer renders it into each IDE's rules).
3. Archive the stale drafts:
   ```bash
   python3 .agents/scripts/archive_specs.py --paths spec/active/Draft_PRD.md spec/active/RedTeam_Report.md --label <Feature_Name>
   ```
4. Open a **completely new context window** and run `/hyper-execute <spec>`.

<a id="ledger"></a>
## **2\. Ledger Desynchronization**

**The Symptom:** `/hyper-audit` cannot reconcile the ledger, or `/hyper-redteam` reports the wrong blast radius.

**The Cause:** The Builder did not run the blast-radius update, so `spec/compiled/architecture.yml` does not know the code changed.

**The Fix:**

1. Identify the files `/hyper-execute` changed and their node ids in the ledger (`python3 .agents/scripts/hyper_ledger.py show`), then mark them:
   ```bash
   python3 .agents/scripts/hypergraph_updater.py spec/compiled/architecture.yml <node_id_1> <node_id_2>
   ```
   Check the exit code: 1 means it wrote nothing (for example, a node id the ledger does not have).
2. Open a **new context window** and run `/hyper-audit <spec>` to reconcile the `needs_review` nodes.

## **3\. Broken or Missing Ledger**

**The Symptom:** A script exits 4 ("does not load as YAML"), or the engine's preflight says there is no ledger.

**The Fix:**

| Situation | Command |
|---|---|
| No ledger | `python3 .agents/scripts/hyper_ledger.py init`, then `/hyper-discover` |
| What is wrong? | `python3 .agents/scripts/hyper_ledger.py validate` (`--json` for a report, `--strict` to fail on any finding or `needs_review`) |
| What did a change drop? | `python3 .agents/scripts/hyper_ledger.py validate --against-ref HEAD` |
| A plain description scalar breaks the YAML | `python3 .agents/scripts/hyper_ledger.py repair-text --dry-run`, then without `--dry-run` |
| A v1 or mixed ledger | `python3 .agents/scripts/hyper_ledger.py migrate-v2` |
| A write left it worse | `git checkout -- spec/compiled/architecture.yml` (when it is tracked), then re-run `/hyper-audit` |

Never edit `architecture.yml` by hand: `hyper_ledger.py` is its single validated writer, and a write that would add an error is refused (exit 5).

**Exit 3 ("timed out waiting for the ledger lock"):** another writer holds `$(git rev-parse --git-common-dir)/hacf/locks/ledger.lock`. You ran two builders at once, or the engine is running. Wait for it; never delete the lock while a writer is alive.

## **4\. Red Team "Scope Creep"**

**The Symptom:** The Red Team report suggests entirely new product features instead of technical vulnerabilities.

**The Fix:**

1. Do not pass this report to the Resolution Agent.
2. Delete `spec/active/RedTeam_Report.md`.
3. Open a new context window and re-run with a strict override: `/hyper-redteam Analyze the Draft PRD. CRITICAL: Identify technical vulnerabilities ONLY. Reject any product feature suggestions.`

## **5\. The "Infinite Loop" Interview**

**The Symptom:** The Architect keeps asking the same clarifying questions and never writes the Draft PRD.

**The Fix:**

1. Give a specific, quantified answer (instead of "make it secure", say "AES-256 encryption and JWTs with a 15-minute expiry").
2. If it is still stuck: "Stop questioning. Force transition to Phase 5 and generate the Draft PRD immediately."

## **6\. A Finished Spec Shows Up Again**

**The Symptom:** `/hyper-execute` picks up a slice or MiniPRD that was already built and audited.

**The Cause:** The audit did not complete. A slice's status lives in its `SPEC.md` frontmatter; a legacy MiniPRD stays pending while it is in `spec/compiled/`.

**The Fix:** Open a **new context window** and run `/hyper-audit <spec>`. On a pass it records the slice as audited, or archives the legacy MiniPRD to `spec/archive/MiniPRD_<Name>_AUDITED.md` with `archive_specs.py --miniprd <spec>`. `python3 .agents/scripts/hyper_spec.py status` lists each slice's status. Never move files into `spec/archive/` by hand.

<a id="lore"></a>
## **7\. Lore**

| Symptom | Fix |
|---|---|
| A fresh project has no `lore_hypergraph.yml` | `python3 .agents/scripts/hyper_lore.py init` writes an empty graph, `lore/MAP.md` and `lore/CANON.md`. It refuses (exit 4, nothing written) when the graph already exists. |
| `lore/MAP.md` or `lore/CANON.md` is out of date | `python3 .agents/scripts/hyper_lore.py index` |
| Is the graph valid? | `python3 .agents/scripts/hyper_lore.py validate` (read-only) |
| An approval is refused with "switch to default or acceptEdits" | Switch Claude Code to default or acceptEdits mode (Shift+Tab) and run `/hyper-lore-approve` again. Other modes are refused by design. |
| Exit 3 ("lore.lock") | Another lore write holds `$(git rev-parse --git-common-dir)/hacf/locks/lore.lock`; wait and retry. |
| A merge conflict in `lore_hypergraph.yml` | Install the repo-local merge drivers: `python3 .agents/scripts/hyper_lore.py install-drivers` |

How the gate works: [Lore](Lore.md).

## **8\. Workflow Engine**

| Symptom | Fix |
|---|---|
| Preflight: `sandbox_unavailable` | Install `bwrap` and `socat` (Linux; on Ubuntu 24.04 AppArmor can also block bwrap) or make `sandbox-exec` available (macOS, agent phases only). Only if you accept the risk: `--allow-unsandboxed-oracle` for oracles, `--allow-unsandboxed` for agent phases. |
| Preflight refuses an unverified executor | Pass `--unverified-executor` if you accept it; the run records it. `codex-cli` and `gemini-cli` are unverified and need it as well as `--allow-unsandboxed`. |
| The run stopped with `budget_exceeded` | Raise the cap for this run with `--max-budget-usd-per-run <usd>`, then `run --resume <run_id>`. |
| `land` refuses with a ledger drift report (exit 5) | `python3 .agents/scripts/hyper_engine.py land <run_id> --rebase-ledger` replays the run's ledger entries; a per-node conflict report means a person must reconcile those nodes. |
| Old worktrees and `swimlane/hacf/*` branches pile up | `python3 .agents/scripts/hyper_engine.py gc`, then `gc --apply` |

Details: [MasterSOP](MasterSOP.md#the-workflow-engine).

## **9\. Updates and Migration**

| Symptom | Fix |
|---|---|
| The update refuses an unsigned upstream in CI | Expected: releases are unsigned in v0.6.x and `--allow-unsigned` needs a TTY. Update from a terminal. |
| The update refuses a non-descendant upstream | Pass `--allow-downgrade` only if you meant to move back. |
| `HACF-install.sh` says `refusing a plain re-run: the recorded HACF checkout <path> is at <head sha>, but this project is installed at <installed sha>.` | The local checkout this project was installed from has moved. Nothing was written. Reinstall what is installed with `bash <path>/HACF-install.sh --ref=<installed sha>`, or move to the checkout's HEAD with `bash <path>/HACF-install.sh --ref=<head sha>` (both lines are printed ready to copy). |
| `hyper_migrate.py rollback` lists drifted paths and restores nothing | Files changed since the apply. Save your edits, then `python3 .agents/scripts/hyper_migrate.py rollback --journal .agents/state/migrations/v0.6.0.json --force`. |

Details: [Migration Rules](MIGRATION_RULES.md#updating-hacf-adr-0010).

## **10\. Git Hooks**

### The pre-commit hook lints a file my ruff config excludes

- **v0.6.0:** HACF's pre-commit hook passed the staged `*.py` paths to ruff explicitly. For explicit
  paths, ruff ignores `exclude` and `extend-exclude` unless it gets `--force-exclude`, so the hook
  linted and blocked files the project had excluded.
- **v0.6.1:** the hook calls `ruff check --force-exclude` and `ruff format --check --force-exclude`, so
  it lints the staged files that `ruff check .` from the project root would lint. Upgrade to get the
  new hook. A v0.6.0 workaround (a root `force-exclude = true`, with a nested `.ruff.toml`) keeps
  working.
- **Known limit:** a nested ruff config (a `pyproject.toml` with `[tool.ruff]`, a `ruff.toml` or a
  `.ruff.toml`) inside a root-excluded directory is still linted. For an explicit path, ruff takes
  the settings from the nearest config, so the root's exclusions never apply to that file. Give the
  nested directory its own exclusion: a `.ruff.toml` beside the nested config, holding
  `exclude = ["*"]`.
- **Skip the lint:** `git config hacf.lint false` turns the hook's lint step off for this repository,
  and `git config --unset hacf.lint` turns it back on. For a single commit, use
  `git -c hacf.lint=false commit`. The hook prints `lint skipped (git config hacf.lint=false)`. The
  forbidden-path check (`spec/process/`) still runs.
- **Security findings:** the hook runs the rules your ruff config selects. Add `S` to your ruff
  `select` to lint for security findings; HACF's own lint does. Nothing is installed or changed for you.

### The pre-commit hook and this machine's home path (opt-in, per clone)

- **Turn it on:** `git config hacf.homePaths refuse` makes the hook refuse a commit whose added lines
  hold this machine's home path. `warn` prints the same hits and lets the commit go. Unset, the hook
  prints nothing and starts no process for this check. Any other value prints one line, `hacf.homePaths=<value> is not
  refuse or warn; the home-path check did not run`, and the commit goes on. `git config --unset
  hacf.homePaths` turns it off again. The setting belongs to one clone; it is not tracked.
- **What is checked:** the lines the commit adds, read from the staged diff. A hit is a home root (the
  Linux one or the macOS one) followed by your login name, or your `$HOME` (or its resolved path) when it is absolute
  and not `/`. The next character must be the end of the line or one a name cannot hold (anything
  outside letters, digits, `.`, `_` and `-`), so another user's path and `<your name>x` are not hits.
  Case is as written. A binary file is read as text, and a file moved with no edit adds no line.
- **What is not checked:** file names, commit messages, a path in an encoded form (`%2F`), and any
  line the commit does not add.
- **The report:** `<file>:<line>: this machine's home path` for each hit, and never the text that
  matched. A commit that cannot be checked (the script is missing, or it exits with anything but 0 or
  1) is blocked with one line, as the data guard does.
- **A fixture that holds the path:** `git config --add hacf.homePathAllow <path-prefix>` excuses every
  file whose path in the repository starts with the literal prefix (`fixtures/` excuses
  `fixtures/a.json`, not `fixturesx/a.json`). Add one key for each prefix.
- **Limits:** `git commit --no-verify` skips the hook, and so does merge, cherry-pick, rebase and am.
  The check code is the branch's own tree (`.agents/scripts/hyper_scans.py`), and a branch's commits
  can change it; only your clone's `git config` decides whether it runs. HACF's own release scan reads
  the finished tree.
- **Where the hook is:** MAIN has no pre-commit hook installed. A build clone gets the kit's hook
  through the mission's recipe (`cp .agents/scripts/pre-commit .git/hooks/pre-commit`, mode 755).
