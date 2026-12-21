---
name: hyper-lore-librarian
description: "After a release, sorts each lore record in fresh-context subagents and writes a per-release report and verdict file. Proposes only: it never writes lore."
---

# Lore Librarian

This skill judges the lore against a release. A script picks the records the release could have made wrong, fresh subagents judge them, and the script writes a report. The librarian proposes and never decides.

## Who runs it

- The lead, after a release push in a project that has `lore/librarian/`, or on the person's word (the first run).
- Never from a hook or the workflow engine. With `HACF_AUTONOMOUS=1` the script refuses.
- It talks to no one: the lead takes the result to the person.

## Never

- Write lore. Run no `hyper_lore.py` verb: no `propose`, `note`, `stale`, `supersede` or gated verb, from this session or a subagent.
- Drop or trim a selected node for cost.
- Edit a subagent's batch file. A change is `report --override`, with its reason.

## Steps

1. Plan:

   ```bash
   python3 .agents/scripts/hyper_librarian.py plan --tag <tag>
   ```

   It prints the nodes to read, why, and the estimate. On exit 1 stop and hand the plan to the lead: the lead asks the person; never drop nodes. With the person's approval the lead runs it again with `--budget <tokens> --row <the person's row id>`. A second pass for one tag needs `--again <the person's row id>`. Exit 3 means it cannot tell: report why.

2. Split the read set into batches of at most 12 ids, keeping a node and the PROPOSED nodes it supersedes in one batch. Run at most 4 subagents at once (Agent tool, general-purpose type). Give each only:
   - its ids;
   - the output of `python3 .agents/scripts/hyper_librarian.py packet <ids>`;
   - the verdict rules below;
   - its batch file path, `.agents/state/librarian/<tag>/batch-NN.json`.

   Tell each: do not read `lore/librarian/`; run no `hyper_lore.py` verb; edit or create no file but the batch file. Give it no earlier verdict, no report path and none of your own reasoning.

3. Report:

   ```bash
   python3 .agents/scripts/hyper_librarian.py report --tag <tag> .agents/state/librarian/<tag>/batch-*.json
   ```

   It refuses when any lore file changed since the plan: plan again. When it refuses a verdict, or you have a reason to change one, add `--override <ID>=<value> --override-reason "<why>"`, one reason for each override; the report records them.

4. Hand the lead the report path, the page command it printed and the issue list from the report ("Issues for the person", one row body to paste). The terminal list is the person's, in their lore session; never run it. The report is committed alone, in one commit that touches only `lore/librarian/`. In a project that lands through pull requests, it lands through the person's lore lane (`hyper_pr.py lore`), like any lore change.

## Place mode

When new records have been written from the person's answers, read just those, once:

```bash
python3 .agents/scripts/hyper_librarian.py plan --tag <tag> --place <id>...
```

Name the new ids, all PROPOSED, and any PROPOSED record one of them supersedes (the plan prints a
note when one is missing). It refuses an id a place report for this tag already holds: one place
round per record. Then follow steps 2 and 3, with the batch files in
`.agents/state/librarian/<tag>-place-<n>/` and `report --tag <tag> --place <n>`. The report is
`lore/librarian/<tag>-place-<n>.json` and `.md`; its page command names the place ids. Its issues
are listed "For the next release": send the person none of them now.

## Verdict rules

Give these to each subagent. Check every claim of the body against the code and the other rules before judging it.

The batch file is JSON: `{"verdicts": {"<ID>": {"value": "...", "sha": "...", ...}}}`, one entry per id given, with the `sha` from the packet.

A PROPOSED node gets one of:

| value | when | also required |
|---|---|---|
| `approve` | true today and worth keeping | `draft`: one sentence, 1-200 characters, saying why it should be CANON; not its title, no node id |
| `wait` | cannot be decided yet; or approving it would supersede or retire a user decision (`origin: user-decision`): say it needs the person's call; or important but inaccurate | `missing`: `<what>, produced by <who or what>`; for an inaccurate one, `rewrite: <what it should say>` |
| `obsolete` | no longer true or no longer needed | `reason`; `successor` when a node replaces it |

When a node you `approve` supersedes a PROPOSED node, that node is `obsolete` with `successor` set to the approved one.

A CANON node gets exactly one of:

| value | when | also required |
|---|---|---|
| `keep` | still valid; a stale node is "keep stale", with what changed in `evidence` | nothing |
| `supersede` | a newer record lists it in `supersedes` | `successor`: that record |
| `replace` | the rule needs rewriting | `reason`: why, and what it should say |
| `retire` | only when following the rule now would make an agent do wrong | `reason`: what is wrong |

A CANON entry never carries `draft` or `missing`. Nothing changes a CANON node: it stays binding until the person acts.

Every entry also carries `evidence`: one line naming a `file:line` checked, or the node it conflicts with. `with` lists ids that must be decided together. `draft` goes only with `approve`, `reason` only with `obsolete`, `replace` and `retire`, `missing` only with `wait`. `reason`, `evidence` and `missing` are one line of 1-200 characters.
