# Lore and the CANON Gate

Lore is the project's memory of *why*: the decisions, stories and binding rules that outlive any one
feature. Agents read it before they plan and propose new entries as they work; **only a person turns a
proposal into CANON**. This guide covers the store, the approval flow, what the gate does and does not
guarantee, and how to protect lore on a team.

Every command is `python3 .agents/scripts/hyper_lore.py <command>`; `--help` lists them. Exit codes:
0 ok, 1 validation, 2 usage, 3 lock, 4 refused, 5 conflict.

## The store

| Path | What it holds |
|---|---|
| `lore_hypergraph.yml` | The lore graph (`schema: hacf.lore/v1`): every node's id, type, status, anchors, approval and history. Written only by `hyper_lore.py`. |
| `lore/ADRs/` | Decision bodies (`ADR-NNNN-…`) |
| `lore/STORIES/` | Story bodies (`STORY-NNNN-…`) |
| `lore/proposed/` | Canon bodies waiting for approval (`lore/proposed/<ID>.md`) |
| `lore/canon/<ID>.md` | Immutable approved bodies. Every node that has ever been CANON has one; nothing edits it afterwards. |
| `lore/MAP.md` | Start here. A hand-written intro plus a generated region: Canon, Proposed, Stale, Graveyard, Stories and "Where things live". |
| `lore/CANON.md` | Generated: the bodies of every CANON node, concatenated in id order. |

`MAP.md`'s generated region and `CANON.md` are rebuilt by `hyper_lore.py index` and, when `lore/MAP.md`
exists, after every graph write; `validate` fails when they are out of date. Do not edit them by hand.

### How the store is created

A fresh project gets its store from the installer: the scaffold (`hyper_scaffold.py apply`) runs

```bash
python3 .agents/scripts/hyper_lore.py init
```

when `lore_hypergraph.yml` is missing. `init` writes an empty `hacf.lore/v1` graph (no nodes, every id
counter at 0) through the same locked compare-and-swap writer as every other command, then generates
`lore/MAP.md` and `lore/CANON.md` exactly as `index` does. It **refuses** (exit 4, nothing written) when
`lore_hypergraph.yml` already exists in any form — a graph, an empty or unparsable file, or a symlink —
so it never overwrites your lore. It is also refused inside an engine phase (`HACF_OUTBOX` set). Without
`init`, `propose` and `note` still create the graph on first use.

### Statuses and the graveyard

| Status | Meaning |
|---|---|
| PROPOSED | Written by an agent or imported; waiting for a person. A PROPOSED node with `origin: user-decision` already binds agents until it is rejected. No verb creates a new `user-decision` node (the existing ones stay binding); a person makes a decision binding by approving it to CANON. |
| CANON | Approved by a person. Binding on every agent. A **stale** CANON node (its anchors changed or vanished) stays binding until it is retired or superseded. |
| REJECTED | Turned down; node and body are kept. |
| SUPERSEDED | Replaced by a newer CANON node. |
| RETIRED | No longer applies. |

REJECTED, SUPERSEDED and RETIRED nodes form the **graveyard**: agents cite their ids so a buried idea is
not proposed again, but never follow them. `MAP.md` lists the newest 20 rejections with their warrants;
`hyper_lore.py list --status REJECTED` lists all of them.

### What agents write

Agents propose (`propose --type decision|story|canon`), record field notes (`note`) and mark nodes stale
(`stale`). `/hyper-resolve` turns each trade-off into a PROPOSED decision; `/hyper-execute` writes notes;
the ledger's blast-radius update marks lore anchored to a changed component stale. None of this can make
anything CANON.

## The approval flow

Approval happens in `/hyper-lore-approve`, or in `/hyper-audit` Phase 3.5 for the nodes a slice
proposed. Both follow the same steps, one node per approval — there is no approve-all. Many nodes at once
take a separate path that the person runs ([below](#the-lore-gate-is-procedural)):

1. **One request.** `approval-request <ID>` prints the exact body that will be hashed, its sha256, a
   random nonce and every id the approval would supersede or retire. It writes a pending record under
   `.agents/state/lore/pending/` that expires after 30 minutes; only one request may be pending.
2. **Your answer.** The agent shows you the body, anchors and related nodes and asks: Approve, Reject,
   Keep PROPOSED or Skip (for stale CANON: Still valid, Retire or Keep stale).
3. **Your warrant.** For Approve, Reject, Retire or Still valid, the agent asks for your reason in your
   own words and saves it as the warrant file.
4. **The gated command.** The agent runs, for example,
   `hyper_lore.py approve <ID> --nonce <n> --warrant-file <f>`. In Claude Code, the HACF PreToolUse
   hook turns that command into Claude Code's own permission prompt, showing the id, title, warrant and
   affected ids. Before it asks, the hook writes a **single-use ticket** under
   `.agents/state/lore/tickets/`, bound to the verb, id and nonce and valid for 120 seconds. If you
   deny the prompt, the command does not run and the unused ticket simply expires.
5. **The script's checks.** `hyper_lore.py` consumes the matching ticket and checks the nonce, that the
   body's sha is unchanged, that the warrant is non-empty and differs from the title, and that git
   `user.name` and `user.email` are set. It records the approval and history, moves an approved body to
   `lore/canon/<ID>.md`, applies any supersession and regenerates the index.

**Tools without a PreToolUse hook** (Cursor, Cline, Roo, Windsurf, a plain terminal): with no ticket,
the gated verb proceeds only when stdin and stdout are a TTY and you type the node id at its
confirmation prompt (the ticketless TTY fallback). Otherwise it exits 4.

**Permission modes.** Lore approvals need Claude Code's **default or acceptEdits** mode. The gate hook
denies the gated verbs (approve, reject, retire, reopen, review, supersede) in bypassPermissions, dontAsk and plan
mode with "switch to default or acceptEdits (Shift+Tab) and retry". `apply-review` is denied to an agent
in every permission mode, and never gets a ticket. The one exception is `apply-review --channel remote-batch`:
while its switch (`LORE_REMOTE_BATCH`) is on, the hook asks the person about that one form, in default mode
only ([below](#approving-a-batch-from-your-phone)). `auto` is refused like
bypassPermissions, and `hyper_lore.py preflight`, which `/hyper-lore-approve` runs at step 1, gives the
refusal before you are asked for a warrant (its exit 0 proves nothing without the hook). Every gated verb, `apply-review` included, is also
refused under `HACF_AUTONOMOUS=1`, which the workflow engine sets: an engine run can propose lore, never
approve it.

After an approval session, `/hyper-lore-approve` recommends a commit that touches only lore paths; it
does not commit for you.

### When a newer record already supersedes it

**At approve.** If a CANON node already lists the node you approve in its `supersedes`, approving it
gives it that back-link: it becomes SUPERSEDED with `superseded_by` naming that CANON node (the lowest
id when several do), and it still records your approval, warrant and canon file. Its history reads
`PROPOSED -> SUPERSEDED`. The request names that node as "already superseded by", and so does Claude
Code's prompt. A node with `origin: user-decision` is the exception: it becomes CANON as before and is
never superseded as a side effect, and `validate` keeps printing its notice. So is a node you reopened
after that same CANON node superseded it: reopening it was your choice, and re-approving it makes it
CANON again. Only the single-node approve does this; a batch's approve is unchanged.

**The supersede verb.** For a CANON or RETIRED node that a newer CANON node already lists in its
`supersedes`, the person can mark it superseded:

1. `approval-request <ID> --supersede-by <NEW>` refuses unless `<NEW>` exists, is CANON and lists `<ID>`
   in its `supersedes`, and `<ID>` is CANON or RETIRED and not a user decision. The verb never adds the
   `supersedes` entry: the newer record must already say it. The pending record names `<NEW>` and binds
   its status and body, and it serves `supersede` only.
2. `supersede <ID> --by <NEW> --nonce <n> --warrant-file <f>` goes through the same gate as retire: your
   warrant, Claude Code's prompt ("Mark <ID> superseded …; by: <NEW>", the successor read from the
   pending record) and the hook's ticket, or the TTY confirmation. It is denied in bypassPermissions,
   dontAsk, plan and auto.
3. In the write the script checks those conditions again, and refuses if `<NEW>` changed status or body
   since the request. Then `<ID>` becomes SUPERSEDED with `superseded_by: <NEW>`, its history records the
   move and your warrant, and nothing else changes; nothing is deleted.

`supersede` is terminal only: it is never on the review page, in `apply-review` or `review-check`, or on
any remote path. No seat runs it.

### Approving from your phone

You can take one node through the same flow from a phone, through a **lore session**:

- a plain Claude Code session in the project, started outside any rig, in the default permission mode,
  with Remote Control on;
- on its own terminal-multiplexer socket, with no OpenRig environment, and restarted by a user timer.

A rig seat is not a lore session, because other seats can type into its prompt.

Open the lore session remotely and paste two blocks, one at a time:

1. the edits to make to the proposed record, ending with the sentence `Show the diff and stop.`
2. after you have read the diff, this line alone:

   ```text
   /hyper-lore-approve <ID>
   ```

The gate hook's permission prompt is your confirmation: read the id, title, warrant and affected ids
there before you answer. Setting up the session is the operator's task; HACF does not install it.

### Approving a batch from your phone

The remote batch is on (`LORE_REMOTE_BATCH`). It does nothing until `host.yml`'s `lore_review_remote`
lists the project.

1. **Opt the project in.** Add its rig name to `lore_review_remote: [<rig>]` in `host.yml`, with that rig's
   root under `projects`. The list is empty by default. Do not list a project whose lore must not leave the
   machine.
2. **Make the page.** From that project, run `hyper_lore.py review-page --remote [--drafts <file>]
   [--max N] [--exclude <id>]...`. It writes one page for that one project, which it names only as "this
   project", never by its rig name or a path, and a manifest that stays on your machine and keeps the rig
   name. It writes nothing when the payload scan finds something or cannot run, or when a path the page
   would show is on the never-read list. The scanner is `--scanner`, else `$HACF_PAYLOAD_SCAN`, else the
   repository's `openrig/hacf/bin/hacf-payload-scan.py`, else the one in the rig's live spec,
   `<OpenRig home>/specs/<rig>/bin/` (`$OPENRIG_HOME`, else `~/.openrig`). Each folder and file on either
   default path must be a real one, owned by you and not writable by others, and the live spec's `rig.yaml`
   must name the rig; otherwise the page is refused, naming only the check that failed. The live spec is
   found at `<OpenRig home>/specs/<rig>/` whatever `rig specs ls` reports, where `<rig>` is the project's
   `lore_review_remote` name; a project whose spec dir has another name is refused (no scanner found) until
   `host.yml` names it. A node whose own text the scan refuses can be left off with `--exclude <id>` and
   decided in the terminal: it is then on no part of the page, its export, the manifest or the batch
   record.
3. **Publish it.** The advisor publishes the page unchanged as a private page. HACF itself sends nothing
   anywhere. Publish the page under its own title (`Lore review <batch id>`) and batch id only. Never name
   the project in the published page's title, in the message or row that carries its link, or in a renamed
   file: the scan does not see those.
4. **Decide.** You choose each node individually: approve, reject, modify or clarify. Nothing is
   pre-selected and nothing selects all. The page lists what approving each node also moves. Each decision
   needs your own warrant, or that node's drafted warrant copied with its "Use draft" button; for modify
   and clarify the box asks what should change or what is unclear. Four kinds of node stay in the
   terminal: one that would supersede or retire a node left off with `--exclude`, or holds one as a
   member; one with a pending single-node request; one that would supersede or retire a node you decided
   yourself; and one whose body, or an effect's body, is missing or unusable. A `--drafts` draft for an
   excluded node, or for a node sent to the terminal that way, is dropped with a notice.
5. **Paste.** Press "Copy decisions" and paste into the project's lore session (see above). Its agent saves
   the paste unchanged to `.agents/state/lore/remote/<batch_id>.decisions.json`. That is the only place the
   decisions file goes; `.agents/state/lore/review-exports/` belongs to the terminal path. The agent then
   runs the read-only `review-check --channel remote-batch --batch <batch_id> --decisions <file>`, and then
   the line it prints, `apply-review --channel remote-batch --batch <batch_id> --decisions <file>`.
6. **Confirm.** Claude Code's permission prompt shows the batch id, the number of decisions, the manifest
   prefix, every node as `<id>:<a|r|m|c>:<o|d>` (the decision, then your own words or the draft) and, under
   each approved node, every effect by id and title. Answering it is your confirmation.

The apply refuses the whole batch if any effect changed since the page was made, and records the effects you
were shown (`effects_shown`). The prompt's ticket is single-use and lasts 300 seconds; after that the
command says "ticket expired, re-run". The hook refuses the command in every mode but default, whenever an
`OPENRIG_*` variable is set, from any folder but the project's root, and in any form but that one plain
command.

**A batch that will not fit.** The prompt holds 500 characters. A longer list is refused with "too many
effects for a remote prompt: use the terminal" and is never shortened. The page shows the length as you
choose. To split by hand, work in rounds: choose only as many nodes as fit, paste and apply them, then run
`review-page --remote` again and take the next ones from the new page, because an applied batch cannot be
used twice. `--max N` makes a smaller page of the first N nodes. A node you sent back with modify or clarify
stays PROPOSED and appears again. A single node whose effects do not fit on their own is decided in the
terminal.

**What these checks stop.** They stop accidents and agents that follow the rules; they are not a boundary:
a seat on the same account can start its own session or type into the lore session.

## Consolidating lore

Consolidation replaces a group of related records with one. It is on (`LORE_CONSOLIDATE`).

**What it is.** A PROPOSED decision or story made by an agent, with context `consolidation` and a table that
says, member by member, what it carries forward and what it drops and why. The architect drafts it with
`/hyper-lore-consolidate`, the red-team seat checks it with `hyper_lore.py consolidate check`, and only the
person approves it. A node the person decided (`origin: user-decision`) is never consolidated, and stories
and decisions are never mixed.

**What moves and what stays.** Approval moves the listed members, PROPOSED or CANON, to SUPERSEDED, each
keeping its stale reason. Nothing is deleted: every node, body and canon file stays. Members still appear in
`list` and `show` and in `MAP.md`'s graveyard, and `list --superseded-by <id>` lists them.

**Reopening.** The gated `reopen` takes a SUPERSEDED node back to PROPOSED; a node that was CANON needs
approval again, and that approval is refused unless its body is byte for byte its canon file. Superseded members can be reopened too.

**The review page.** Members are nested under their consolidated node, read-only, with no choice of their
own. To decide a member alone, make the page again with `review-page --exclude <id>`, naming the
consolidated node. The page states its load as `<N> decisions, <M> member bodies`.

**Applying.** `apply-review` prints `<N> decisions; <M> members move to SUPERSEDED`, and you type N, then the
manifest's first 8 characters. It skips a consolidated node whose members changed since the page, or that
shares a member with another chosen node.

**One sitting.** At most 6 consolidated nodes in the first sitting, then at most 12; at most 40 member
bodies in the first sitting, then at most 80. There is no limit on how many members one node replaces; a
node larger than the budget is reviewed alone.

## The lore librarian

The librarian (`/hyper-lore-librarian`) judges the lore against a release, so that records the
release made wrong come back to you. It proposes and never decides.

**Who runs it, and when.** The lead, after a release push, in a project where `lore/librarian/`
exists; a project without that folder is not affected. The first run happens on your word and
creates the folder. Fresh subagents, given no earlier verdict, read the records the release could
have made wrong. It runs once per tag, unless your row asks for a second pass.

**The values.** A PROPOSED record gets one of approve, wait or obsolete. A CANON record gets one of
keep, supersede, replace or retire. A CANON record stays binding until you act.

**The page.** `hyper_lore.py review-page --remote --verdicts <file>` shows only the recommended
approvals, each with one "Approve with this draft" tap, and the recommended rejections with the
reason read-only. The one tap is for approve only; a reject keeps two taps and your own warrant.

**What it writes.** A verdict file, `lore/librarian/<tag>.json`, and a report beside it,
`<tag>.md`, committed together and alone. The report holds one issue list, for the records that
need your call, and the commands to run in your lore session for records a newer one supersedes.

**Place mode.** New records written from your answers are read once more, alone, to say where each
fits (`plan --tag <tag> --place <id>...`, report `<tag>-place-<n>`). A record gets one place round
per tag; issues found there wait for the next release.

**The release check.** From a project's first report on, `hyper_readme.py`'s `check --release`
exits 3 when the previous release's report is missing; a release before the first report is never
asked for. You choose between running the librarian and recording a skip.

**Budget.** The plan prints the estimated tokens before any subagent starts. Over budget, it stops
and the lead asks you; no record is dropped to fit.

**What it never does.** It writes no lore, runs no lore verb, talks to no one and decides nothing.

## The lore gate is procedural

On both paths below, approval stops accidents and rule-following agents, not a determined seat. A record
of a bulk apply says what it can: it shows a human-run path; it cannot prove that a person, not a seat,
chose. A seat that fakes a terminal, fills in the page or an export itself, or writes the graph directly
is not stopped.

**One node.** The conversation above: `approval-request`, your answer and warrant, then the gated command.

**Many nodes.** Bulk approval is on since v0.6.9 (the person approved the decision that adds this
path); a release turns it on only after the person approves the superseding decision. That decision
supersedes the earlier conversational-gate decision where they differ, which is on bulk approval; the
earlier decision's other protections stay binding.

1. A seat may run `python3 .agents/scripts/hyper_lore.py review-page [--all-projects]`. It writes one
   offline page of every PROPOSED node, and every stale CANON node, with its effects, and records the
   batch's id, nonce, expiry (24 hours by default) and body hashes in each project. It changes no node.
   The seat tells the person where the page is.
2. The person chooses each node individually (nothing is pre-selected and no control sets more than one).
   Every choice except keep needs a warrant: the person writes it, or for an approve presses that node's
   "Use example" button, which fills its box with `Approved: <id> <title>`. The person then presses "Copy
   chosen decisions", which puts a `hacf.lore-review/v1` export on the clipboard. "Save file" appears only
   when the copy fails.
3. The person pastes into their agent session. The agent saves the paste verbatim to
   `.agents/state/lore/review-exports/<batch_id>.json` (git-ignored), never over an existing file, and runs
   the read-only `python3 .agents/scripts/hyper_lore.py review-check <that file>`. It shows the person the
   report: what would apply, be kept or be skipped and why, and the one line to run.
4. The person runs that line, `python3 .agents/scripts/hyper_lore.py apply-review <export.json>`, in their
   own terminal. The agent never runs `apply-review`.

Because the agent writes the saved file from the paste, the list of chosen nodes that `apply-review` shows
at the terminal, with its count and manifest prefix, is the person's check of what will apply. Read it
before answering.

**What `apply-review` checks.** It refuses the whole batch, writing nothing, when:

- it runs under `HACF_AUTONOMOUS=1` or `HACF_OUTBOX`, the switch is off, or stdin and stdout are not a
  terminal;
- the export is not exactly `hacf.lore-review/v1`: an unknown key, a missing or repeated key, an id that
  is not one lore id (no wildcard, range or "all"), a node or project named twice, an unknown decision,
  or a malformed value;
- a project's root is not the top of a git work tree, has no lore graph, or has no batch record for the
  batch; the batch id, nonce, creation time or expiry differ from that record; the batch was already used
  or has expired; or git `user.name` and `user.email` are not set there.

It skips one node, and reports why, when the node is not in the graph; it supersedes another chosen node,
or is superseded by one (both are skipped); it is not PROPOSED; its body file is missing or unusable; its
body changed since the export or since the page was made, or it is not in the batch record; a
single-node approval request is pending for it; or the warrant is empty or only repeats the title. Each
decision also carries `warrant_source` (`example`, `typed` or `none`; an export without it is refused as
made by an older page). A node marked `example` whose decision is not approve, or whose warrant is not
exactly the example for its current title, is skipped (`the example warrant does not match`); a node marked
`typed` whose warrant is exactly the example is skipped (`marked typed but it is the example`). The value
is kept in the node's history. A keep decision writes nothing. `apply-review` has no retire or review: a stale CANON node is skipped as not
PROPOSED, so decide it with the single-node flow.

It then shows every node that will apply, with its decision, title and what it supersedes or retires,
and asks for two answers read from `/dev/tty`, never from stdin, an argument or the environment: the
number of decisions, and the manifest's first 8 characters. Any other answer writes nothing.

**What it writes.** Each project is one locked write, all or nothing, which first re-checks the batch
record, each node's status, body and pending requests, and what it supersedes. If one project fails, the
others stay applied, the command exits 1, and a new page is needed for the rest. Approve makes the node
CANON and reject makes it REJECTED; modify and clarify leave it PROPOSED, write your words to
`.agents/state/lore/review-feedback/`, and send one queue row to the project's rig lead when `host.yml`
maps one. Each applied node's history records the batch id, the export's hash and "procedural: a
human-run path; it cannot prove a human chose".

**Review it afterwards.** `validate` lists every applied batch (id, node count, date and who), so you can
check that you recognise each one; `list --json` shows each node's batch id.

### What an approval records

An approval and its history entry may also carry these keys. A record without them stays valid, and no old
record is rewritten.

| Key | Meaning |
|---|---|
| `warrant_source` | `own` or `accepted_draft`. `page_example` is how `list` and `show` name an older page record whose warrant was the page's example. |
| `draft_sha256` | The hash of the drafted warrant, with `accepted_draft` only. |
| `channel` | `single`, `terminal` or `remote-batch` are accepted; today only the remote apply writes it. |
| `batch_id`, `batch_nodes` | The remote batch and the ids decided in it. |
| `effects_shown` | For a remote approve, each effect as shown: `id`, `title`, `kind`, `status`, `sha`. |

The remote page's two files are:

- the manifest, `hacf.lore-review-remote-manifest/v1`, kept on your machine: `schema`, `batch_id`, `nonce`,
  `created_at`, `expires_at`, `project` (the rig name), `nodes` (each id's body hash and effects), `drafts`
  (each text and its hash), `page_sha256`, `export_sha256`;
- the decisions file, `hacf.lore-review-decisions/v1`, that you paste: `schema`, `batch_id`,
  `manifest_sha256`, `decisions` (each `id`, `decision`, `warrant`, `warrant_source`).

**Why no seat runs these verbs.** An approval is the person's own decision, and the gate cannot tell who
answered: it can only rely on seats following the rule. No seat runs `apply-review`, and a seat runs a
single-node gated verb only to carry out the answer you gave it, behind the permission prompt.

## What the gate guarantees, and what it does not

The CANON gate is **procedural**: it makes sure a cooperating agent cannot make CANON without a person
answering a prompt or running `apply-review` themselves. It is not a security boundary.

**Remaining bypasses:**

- **A faked terminal or a seat-made export.** A process that gives `apply-review` or a single-node verb a
  terminal it controls can answer the prompts itself.
- **A deliberately forged ticket.** Anyone (or any process) that writes a well-formed ticket file with the
  right verb, id and nonce passes the ticket check.
- **Direct Python writes to `lore_hypergraph.yml`.** The firewall's Edit denies stop the agent's file
  tools, not a Python or Node process that opens the file itself.

**`approved_by` is attribution, not identity.** It is copied from git `user.name` and `user.email`,
which anyone can set. `validate` checks the graph's format; it cannot tell a forged approval record from a
real one. Git history and code review are the provenance: `hyper_lore.py list --status CANON
--with-commit` shows the commit that made each node CANON.

## Teams: merges and CODEOWNERS

**Branch merges are not gated.** A branch whose `lore_hypergraph.yml` gained a CANON node merges cleanly
through the `hacf-lore` merge driver, and its canon file comes with it. If CANON matters on your team,
protect the lore paths in review. A `CODEOWNERS` file is recommended (optional):

```text
# .github/CODEOWNERS
/lore_hypergraph.yml   @your-org/lore-owners
/lore/canon/**         @your-org/lore-owners
/lore/CANON.md         @your-org/lore-owners
```

Pair it with branch protection that requires a code-owner review.

**Merge drivers.** `hyper_lore.py install-drivers` (run by the scaffold) installs two drivers
repo-locally: `hacf-lore` merges `lore_hypergraph.yml` by node id (a union of nodes and history; a real
conflict exits with a report naming `renumber`), and `hacf-generated` rebuilds `lore/MAP.md`'s region and
`lore/CANON.md` from the merged graph. Their config goes into `git config --local`, and their attributes
into the managed block `merge-drivers` of `$(git rev-parse --git-common-dir)/info/attributes` — never into
a tracked `.gitattributes`, so your own attributes (Git LFS rules, for example) are never touched. Each
clone runs the installer or `install-drivers` once to get them.

<a id="mcp-server-entries"></a>
## Code-graph MCP entries

If the project selects the codebase-memory-mcp code-graph backend, the installer adds an entry to the
tracked `.mcp.json` (Claude Code), `.cursor/mcp.json` (Cursor) and `.roo/mcp.json` (Roo). These files are
committed, so **every teammate who accepts that project server runs it on their machine.** Which entry
is written depends on how the installer installed the server:

| Install method | Entry |
|---|---|
| uvx (no `uv` on PATH, `uvx` found), or nothing installed | `uvx codebase-memory-mcp@0.12.1`: the version is pinned exactly |
| uv-tool (`uv tool install codebase-memory-mcp==0.12.1`) or the vendor script (curl) | `codebase-memory-mcp`: unpinned; each teammate runs whatever binary of that name is on their PATH |

Review the entry before you accept it, and remove it by hand if your team does not want it; rerunning
the installer with `--code-graph=none` does not remove it.

## Limits in one place

- The CANON gate is procedural, not a security boundary (see the bypasses above).
- The agent firewall (`.agentignore` rendered into permission rules) is not a security boundary either:
  it does not cover Python or Node subprocesses that open files themselves, or commands that read files
  without naming them.
- OS-level enforcement exists only in the workflow engine's sandboxed phases: agent phases use bwrap on
  Linux and `sandbox-exec` on macOS; the oracle sandbox (bwrap) is Linux-only.
- A remote batch's ticket lasts 300 seconds, and a list over 500 characters is refused: "too many effects
  for a remote prompt: use the terminal".
- A consolidation sitting holds at most 6 consolidated nodes and 40 member bodies the first time, then 12
  and 80.

See also: [MasterSOP](MasterSOP.md), [Troubleshooting](Troubleshooting.md#lore).
