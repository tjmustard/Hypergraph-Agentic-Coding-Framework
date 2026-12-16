---
name: hyper-lore-approve
description: Walks one PROPOSED or stale lore node at a time through the nonce, warrant and ticket gate. Use when the user wants to approve, reject or retire lore, or review a stale CANON node.
---

# Lore Approve

This skill puts one lore node at a time through the CANON gate. The gate is harness-assisted and procedural, not a security boundary. Git history and review are the provenance.

## Rules

- One node per approval, one id per gated command. There is no approve-all and no batching in this flow. Many nodes at once go through the person's own page and command ("Many nodes" below).
- Never run a gated verb (`approve`, `reject`, `retire`, `reopen`, `review`, `supersede`) through a script, test, make target or check. Run it as one direct Bash call, so that the PreToolUse hook can issue its ticket.
- Never run `apply-review`. It is the person's own command, denied to agents in every permission mode.
- Call every script with `python3`.

## Many nodes

Use this when the person wants to decide many PROPOSED nodes in one sitting. You prepare the page and check what the person pastes back; the person decides and applies. This path is procedural too: approval stops accidents and rule-following agents, not a determined seat.

**Which flow applies.** Bulk approval is on since v0.6.9 (the person approved the decision that adds this path); a release turns it on only after the person approves the superseding decision. While it is off, `review-page` ends with `note: apply-review refuses for now: …`: tell the person, and use the single-node flow in "How to use it". A stale CANON node always takes the single-node flow, because `apply-review` skips it.

1. Run `python3 .agents/scripts/hyper_lore.py review-page` (add `--all-projects` only when the person asks) and tell the person where the page is: the command prints its path.
2. The person opens the page and chooses each node individually. For every choice except keep they write a warrant, or for an approve press that node's "Use example" button if they choose to; you never choose it for them. Then they press "Copy chosen decisions" ("Save file" appears only if the copy fails).
3. The person pastes into the session. Write the pasted text verbatim with your file-write tool to `.agents/state/lore/review-exports/<batch_id>.json` in the project you work in, with no edit and never over an existing file of that name. Run `python3 .agents/scripts/hyper_lore.py review-check <that path>`, which writes nothing, and show the person its whole report and the one line it prints.
4. The person runs that line, `python3 .agents/scripts/hyper_lore.py apply-review <export.json>`, in their own terminal. The agent never runs `apply-review`. A seat never runs `apply-review`.

**The paste.** Save exactly what the person pasted: never choose, add or change a decision or a warrant, and never write an export the person did not paste. Because the agent writes the saved file from the paste, the list of chosen nodes that `apply-review` shows at the terminal, with its count and manifest prefix, is the person's check of what will apply: tell them to read it before they answer.

**Consolidated nodes.** A consolidated node lists every member that approval moves to SUPERSEDED; the request binds each member's status and text, and approval refuses if any changed. Read the members before you ask the person.

**From your phone (remote batch).** Only in the project's lore session, never from a rig seat. When the person pastes a remote page's decisions JSON, save it verbatim with your file-write tool to `.agents/state/lore/remote/<batch_id>.decisions.json` (never over an existing file). From the project root, run `python3 .agents/scripts/hyper_lore.py review-check --channel remote-batch --batch <batch_id> --decisions .agents/state/lore/remote/<batch_id>.decisions.json`, which writes nothing, and show its report. Then run the one line it prints, once, in this session, exactly as printed: this one form of `apply-review` is the exception to step 4. The person's answer to Claude Code's own prompt, which lists every decision and effect, is the confirmation; never answer or retry it for them.

## Supersede

Use this when a CANON or retired node is already listed in the `supersedes` of a newer CANON node and the person wants it marked superseded. It is the single-node flow of "How to use it" with three differences. Never run it from a seat, a script or any remote path.

- **Request.** Run `python3 .agents/scripts/hyper_lore.py approval-request <ID> --supersede-by <NEW>`. It refuses unless `<NEW>` is CANON and already lists `<ID>` in its `supersedes`, and `<ID>` is CANON or RETIRED and not a user decision. Never add the `supersedes` entry to make it pass: the newer record must already say it.
- **Ask.** Show both nodes, and use **AskUserQuestion** with the options 'Supersede (marked superseded by <NEW>)' and 'Keep'. On 'Keep', run `python3 .agents/scripts/hyper_lore.py approval-cancel <ID>`.
- **Run.** After the warrant step, the Supersede command is `python3 .agents/scripts/hyper_lore.py supersede <ID> --by <NEW> --nonce <nonce> --warrant-file .agents/state/lore/pending/<ID>.warrant.md`, as one direct Bash call. The prompt reads "Mark <ID> superseded …; by: <NEW>". A request made with `--supersede-by` serves no other verb.

Approving a node that a CANON node already supersedes needs no extra step: the request shows "already superseded by", and the approval gives the node that back-link unless it is a user decision.

## How to use it

1. **Check the mode.** Run `python3 .agents/scripts/hyper_gates.py mode`. If it prints `autonomous`, refuse to run: say a person must make this decision, and stop. Then run `python3 .agents/scripts/hyper_lore.py preflight` as one direct Bash call. If the gate hook refuses it, tell the user to switch to default or acceptEdits (Shift+Tab) and stop before step 2; never collect a warrant first. With change files on, if a command is refused because of where it runs, tell the person to run `hyper_pr.py lore --decide` in their own terminal, and stop. Exit 0 is not proof of the mode, because only a loaded gate hook can refuse it. In the permission modes bypassPermissions, dontAsk and plan the gated command is denied, and `auto` is refused too, so tell the user to switch to default or acceptEdits (Shift+Tab) before continuing.

2. **Pick one node.** Use the id the user named. Otherwise run `python3 .agents/scripts/hyper_lore.py list --json` and pick one PROPOSED or stale node. Stale nodes come first.

3. **Request approval.** Run `python3 .agents/scripts/hyper_lore.py approval-request <ID>`. It prints the exact hashed body, its sha, the nonce and the affected ids. Only one request may be pending, and it expires after 30 minutes.

   **Drafted warrant.** When drafted warrants are enabled, first write a one-sentence draft (at most 200 characters) of why the node should be CANON, from the node's own body and anchors, with the Write tool to `.agents/state/lore/pending/<ID>.draft.md`, and run `python3 .agents/scripts/hyper_lore.py approval-request <ID> --draft-file .agents/state/lore/pending/<ID>.draft.md` instead. The draft and its sha are frozen into the pending request before the person is asked. If the command says drafted warrants are not enabled yet, run it without `--draft-file`.

4. **Ask.** Show the body, anchors, provenance and related nodes (`python3 .agents/scripts/hyper_lore.py show <ID>`). In the question body, list every id the approval supersedes, retires or re-anchors, writing "none" for an empty group. Use **AskUserQuestion** with exactly these options:
   - PROPOSED node: 'Approve (becomes CANON)', 'Reject (kept in the graveyard)', 'Keep PROPOSED', 'Skip'.
   - Stale CANON node: 'Still valid', 'Retire', 'Keep stale'.

5. **Keep or Skip.** On 'Keep PROPOSED', 'Skip' or 'Keep stale', run `python3 .agents/scripts/hyper_lore.py approval-cancel <ID>` and go to step 9.

6. **Get the warrant.** On any other answer, ask for the warrant in the user's own words. Write it with the Write tool to `.agents/state/lore/pending/<ID>.warrant.md`. It must be non-empty and differ from the node's title.

   **With a frozen draft.** Show the draft beside the question and ask for the warrant in the person's own words, or the exact reply `use draft`. Only the literal reply `use draft` (case and surrounding whitespace ignored, nothing else in the reply) lets you write the warrant file as a first line `warrant_source: accepted_draft` followed by the draft's exact text. Any other reply is written as `warrant_source: own` followed by the person's text. Never choose the draft for the person, never offer to use drafts for several nodes, and say plainly that the permission prompt, which shows the source and the text, is the person's check.

7. **Run the gated command.** Run the one command for the answer as one direct Bash call:
   - Approve: `python3 .agents/scripts/hyper_lore.py approve <ID> --nonce <nonce> --warrant-file .agents/state/lore/pending/<ID>.warrant.md`
   - Reject: `python3 .agents/scripts/hyper_lore.py reject <ID> --nonce <nonce> --warrant-file .agents/state/lore/pending/<ID>.warrant.md`
   - Retire: `python3 .agents/scripts/hyper_lore.py retire <ID> --nonce <nonce> --warrant-file .agents/state/lore/pending/<ID>.warrant.md`
   - Still valid: `python3 .agents/scripts/hyper_lore.py review <ID> --still-valid --nonce <nonce> --warrant-file .agents/state/lore/pending/<ID>.warrant.md`

   Claude Code shows its native prompt with the id, title, warrant and affected ids. If the hook denies because of the permission mode, tell the user to switch to default or acceptEdits (Shift+Tab) and retry.

8. **Check the result.** The script consumes the ticket, checks the nonce, sha and warrant, records the approval and rebuilds the index. If it exits non-zero, report its message and do not retry with changed inputs.

9. **Continue only after a new answer.** Ask whether to take another node, and start again at step 2 for one more.

10. **Recommend the commit.** End by recommending a commit that touches only lore paths (`lore_hypergraph.yml`, `lore/`). List the changed paths and let the user make the commit; this skill does not commit. On a lore branch (`hacf/pr/lore-…`) with change files on, recommend `hyper_pr.py lore` instead of a commit: it commits, pushes and switches the checkout back.
