# Token findings: output discipline and terseness

This page records one finding from the token-cost study of the Hypergraph Agentic Coding Framework (HACF) team: what asking the execute seat to be terse did, and what it did not. The full ledger is maintained outside this repository. Every number here is copied from it as stated there.

**Status legend.** *measured* means seen in 1-2 runs. *anecdote* means a single report with no instrument behind it. **Dollars are list-price estimates**, computed from published per-token rates applied to token counts. They are not a bill, and they do not carry over to other plans.

## Terse output on a cheap-model seat rarely pays

**Status: measured (n = 1).**

Output is the smallest of the three cost sinks. In the short measurement window, output was 17.7% of cost ($302), and thinking tokens are counted inside output (28% of output tokens were thinking). On cached multi-agent work, output is a small share of spend, so output rules rarely change the bill much.

Trial B gave the Sonnet execute seat a "smallest diff, terse output" instruction. Its output fell to 77.1k tokens, against 91.1k-111.6k in the other four runs (15-31% less). The execute seat cost $4.54, within the $3.65-$4.98 range of the other runs. The whole run cost $13.09, or $11.95 without a stray wake. The saving from the terse output was about $0.30 of that run.

**Advice.** Before you tune output, check output's share of your own spend. Terseness rules on a cheap-model seat rarely pay. If you aim them at anything, aim them at expensive output.

## Smaller diffs came mostly from fewer tests

**Status: measured (n = 1).**

Over the three slices in Trial B, the terse run inserted fewer lines, but the reduction was not spread evenly:

- test lines: 526, against 910-933 in the comparison runs (-43%);
- code lines: 328, against 407-428 (about -20%);
- docs and proof lines: 491, against 269-311 (+60-80%).

The test suite at the end had 4,547 passing tests, against 4,608 in the comparison run: 61 fewer.

Every slice still met its contract and passed audit, so the audit did not see the lost tests.

**Advice.** When you change output or diff guidance, track test lines and test counts separately from code lines.

## Two slips the terse run had and no other run had

**Status: anecdote (n = 1, one occurrence each).**

1. The run committed an absolute home-directory path into a proof file. A privacy test caught it one slice later.
2. The run wrote "exit 0" into a proof before reading the result. The actual exit code was 1. The builder deleted the claim before commit.

Both are the failure modes the mission handoff warned about: too terse, with verification skipped.

## What HACF already checks, and what it does not

**Home paths (shipped, with a limit).** The release tool, `dev/release_export.py`, has built-in strict literals for the generic home roots (`/home/` and `/Users/`). They are applied by `scan --tree worktree` and `scan --tree head`, and at the release gate on the export. The test `test_no_home_interpreter_in_spec_or_missions` in `dev/tests/private_records/test_release_dag_records.py` also checks tracked `spec/` and `missions/` text. These checks look at the tree at one point, not at every commit. The published export is a single commit per release, so an intermediate commit is never published.

**Claimed exit codes against logged results (not shipped; proposed).** No check compares an exit code claimed in a proof with a logged result. The proposal is to add one. It is not built.

## Where this sits

Measured: output's share of cost, and the Trial B terseness result (n = 1).
Anecdote: the two slips (n = 1).
Not measured: terseness aimed at the expensive Opus seats. It has not been tried, so no claim is made about it.
