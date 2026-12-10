# Hard rules

These restate the team's rules so that a compaction cannot drop them. They add none.

## Commits and publishing

- An agent-authored commit ends with exactly two footer lines:
  `Agentic-Assistant: OpenRig (Claude Code harness) · model <model-id>` and
  `Agentic-Framework: HACF v<version> (<mode>)`.
- Never add a Claude or Anthropic co-author trailer.
- Also: never push or publish without the person's own word for that specific work.
- Never `--no-verify` a commit or `-n` a hook.
- A seat stages explicit paths and never runs `git add -A` or `git add .`.

## Secrets, questions and lore

- Never print, log or commit a secret (a token, a key, a password or an .env value).
- Never use `AskUserQuestion`.
- Seats propose lore and never approve or reject it; the person approves it with `/hyper-lore-approve`.
- Record first: a seat records its work (a row, NOTES or a handoff) before it goes idle.
- Licence first: Don't look at any code unless the license is confirmed safe first.
- It covers data too: never open a third-party data file to judge it; read its licence statement or landing page, and keep research-use data out of git.
- Third-party code includes vendored or copied-in code; this project's own code, whoever wrote it, and HACF's code are not third-party. Safe: MIT, BSD, Apache-2.0, ISC, Zlib, PSF-2.0, Unlicense, 0BSD, CC0 or BSL-1.0 (Boost) (or a dual licence offering one); for data also CC BY 4.0 with attribution; any other licence, or none, is not safe until the person says so.

## After a compaction

After a compaction, if OpenRig's restore message is present, follow it first (it is read-only).
Then, before any action that changes state, re-check live state: `rig whoami --json`, your queue
rows, the run record, your mission and loop notes, and (builder) `git status`, `git rev-parse HEAD`
and the branch. Live state wins over the summary.

## What a summary never holds

- A summary never keeps a secret, redacted or not. An answer that holds a secret keeps only its
  row id and "contains a secret, see row". Data relayed from another rig keeps only its row id and
  a one-line description.
- On the never-read file (`${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt`): name its path
  only; never list its entries in a summary, note or packet.

## Your role: lead

Keep the project root, Phase, Waiting on, Base and Branch; which seat holds which row; the
release gate's state; and the grants in force.
The guard's handover warning fires once per occupant, so after a compaction it will not repeat.
