---
name: hyper-lore-consolidate
description: "Drafts consolidated lore decisions for the person to approve: groups related nodes, writes one PROPOSED decision per group that supersedes its members, and checks it. Never approves."
---

# Lore Consolidate

This skill turns a group of related lore nodes into one PROPOSED node that supersedes them. It only drafts and checks. Nothing is deleted.

## Who does what

- The architect drafts.
- The red-team seat checks (`python3 .agents/scripts/hyper_lore.py consolidate check`) and reads each coverage table before the review page is made. A bare `consolidate check` covers only the PROPOSED consolidated nodes; name its id to check one that is already approved.
- The person alone approves, rejects, reopens, supersedes or applies. A seat never approves, rejects, reopens, supersedes or applies lore.

## Steps

1. Run `python3 .agents/scripts/hyper_lore.py consolidate plan`. Add `--max N` only if the person asked for a size.
2. Choose the groups for this sitting, within the limits below. Read every member body of each chosen group before writing anything.
3. For each group, write one body: current truth first, then the coverage table. The table sits in its own section, has one row per member, and each row says what was carried forward or why it was dropped:

   ```markdown
   ## Supersedes and carries forward

   | member | status at draft | carried forward as | dropped (why) |
   | --- | --- | --- | --- |
   ```

   - "status at draft" is each member's actual status at draft time (CANON or PROPOSED), never a constant.
   - A stale CANON member's row names its stale reason and what changed.

   Then propose it:

   ```bash
   python3 .agents/scripts/hyper_lore.py propose --type <the members' type> --context consolidation \
     --supersedes <every member> --anchors-components <union of the members' components> \
     --title '<title>' --body-file <file>
   ```

4. Run `python3 .agents/scripts/hyper_lore.py consolidate check <ids>`. It must exit 0; fix what it reports and run it again.
5. Hand the ids to the person's sitting: the review page or `/hyper-lore-approve`.

## Limits per sitting

- at most 6 consolidated nodes in the first sitting, then at most 12
- at most 40 member bodies in the first sitting, then at most 80
- a node is never split: one larger than the budget is reviewed alone, in its own sitting
- there is no limit on how many members one consolidated node replaces

## Never

- Consolidate a user decision (`origin: user-decision`).
- Mix stories and decisions: stories go with stories, decisions with decisions.
- Delete, edit or move any node, body or canon file.
- Pre-tick or select-all anything.
- Draft a member that already belongs to another live consolidated node.

## What the person sees

The person sees each consolidated node beside its members. On approval, members move to SUPERSEDED, stay searchable and can be reopened with `/hyper-lore-approve` (reopen).

## The switch

`LORE_CONSOLIDATE` is a release switch, not something a seat changes. It is on: the person approved the consolidation decision record.
