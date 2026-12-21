#!/usr/bin/env python3
"""hyper_lore.py — the single validated writer of the HACF lore hypergraph.

The graph is `lore_hypergraph.yml` (`schema: hacf.lore/v1`) at the top level of the git work
tree of the working directory, never of the directory holding this file; the bodies it points
at live under `lore/`. Normative design: HACF's v0.6.0 design notes (not shipped): the lore
hypergraph, progress/proof/notes and lore sections.

CLI:
    validate [--strict] [--json] [--origin-gate [--against <rev>] [--graph <file>]]
    show <ID>
    list [--status S] [--stale] [--json] [--with-commit] [--superseded-by ID]
    graph --json
    consolidate plan [--json] [--max N]              (read-only; no default group size)
    consolidate check [<ID> ...]                     (read-only; default: the PROPOSED ones)
    propose --type decision|story|canon --title T --body-file F [--anchors-components a,b]
            [--anchors-files g1,g2] [--anchors-symbols s1,s2] [--planned-components a,b]
            [--planned-files g1,g2] [--relates-to ids] [--supersedes ids] [--source S]
            [--context C]
    note (--mission <dir> | --legacy --source <MiniPRD path>) --text T [--kind K]
         [--agent A] [--slice S] [--anchors a,b]
    stale [--nodes a,b] [--files g1,g2] --reason R
    resolve-anchors
    approval-request <ID> [--draft-file F] [--supersede-by <NEW>]
                                             (--draft-file: LORE_DRAFT_WARRANT, on)
    approval-cancel <ID>
    approve | reject | retire | reopen <ID> --nonce N --warrant-file F
    review <ID> --still-valid --nonce N --warrant-file F
    supersede <ID> --by <NEW> --nonce N --warrant-file F    (the person's terminal only)
    apply-review <export.json>                       (the person's own terminal; ships off)
    review-page [--all-projects] [--out <file>] [--ttl-hours 24] [--exclude <id>]...
                [--drafts <file>]       (LORE_DRAFT_WARRANT, on)
    review-page --remote [--drafts <file>] [--max <n>] [--out <file>] [--ttl-hours 24]
                [--exclude <id>]... [--scanner <file>]      (LORE_REMOTE_BATCH, on)
    review-page --remote --verdicts <file> [--only <id>]...
    review-check <export.json>                       (read-only; prints the apply-review line)
    apply-outbox <dir>
    sync
    index
    init
    import --drafts [<path> ...] | --adr-dirs <dir> [<dir> ...] [--context C]
    merge-driver <base> <ours> <theirs> <path>        (git's hacf-lore driver: %O %A %B %P)
    merge-generated <base> <ours> <theirs> <path>     (git's hacf-generated driver)
    renumber <old> <new>
    install-drivers

Exit codes: 0 ok, 1 validation, 2 usage, 3 lock (validate --origin-gate: unknown), 4 refused,
5 conflict.

Write protocol (R22.1): every graph write takes the fcntl lock
`$(git rev-parse --git-common-dir)/hacf/locks/lore.lock` before the graph is opened (a bounded
wait, then exit 3), mutates it in memory, validates it (a write that adds an error, deletes a
node, rewrites history or lowers an id counter exits 1 with nothing written) and replaces the
file compare-and-swap (temp file, fsync, os.replace, directory fsync, file mode kept; a change
by an unlocked writer since the read exits 5). With HACF_OUTBOX set, propose, note and stale
write one entry `<6-digit sequence>-<op>.json` = `{"tool": "hyper_lore", "op", "args"}`
(hyper_ledger's outbox format) and take no lock; resolve-anchors, sync, approval-request and
the gated verbs are refused (exit 4). `apply-outbox` replays only propose, note and stale.

Semantics:
- No graph: validate, show, list and graph print "no lore graph (lore_hypergraph.yml missing)"
  and exit 0; stale, resolve-anchors, sync and stale_from_impact() do nothing; propose and note
  create an empty hacf.lore/v1 graph on first use.
- `init` (R49) creates the lore store of a fresh project: holding lore.lock it writes the empty
  hacf.lore/v1 graph compare-and-swap, then generates lore/MAP.md and lore/CANON.md as `index`
  does, and prints the files written. When lore_hypergraph.yml exists in any form (a graph, an
  empty or unparsable file, a symlink) it exits 4 and writes nothing. hyper_scaffold.py apply
  runs it when the graph is missing.
- `validate --origin-gate` also errors on every `origin: user-decision` node unless the graph
  at `--against` (default HEAD) holds that id as a user-decision with the same body sha, both
  as recorded and as on disk: no verb creates or changes one. A PROPOSED or CANON one that is
  REJECTED, RETIRED or SUPERSEDED at that rev is an error too. A rev with no graph allows none,
  and an unborn branch read as the default HEAD has no graph (a new project's first commit).
  When git cannot tell (no work tree, no such commit, an unreadable graph at the rev) it
  prints `origin gate: unknown (<reason>)` and exits 3. `--graph <file>` checks that graph
  instead of the working one; bodies are still read from the work tree. It is an accident
  guard, not a security boundary: whoever can commit can skip it.
- validate is read-only. Anchors to component ids tombstoned in the ledger's `removed_nodes`,
  and files anchors that match no existing path, are stale warnings for PROPOSED and CANON
  nodes; an anchor to an id that is neither a ledger node nor tombstoned is an error. A missing
  or unreadable ledger leaves component anchors unchecked, with a warning. Pointers must be
  repo-relative paths under `lore/`, not symlinks, and exist; a sha mismatch is a warning
  (`content_changed_since_approval` for CANON). A CANON node without `lore/canon/<ID>.md` is
  an error (R8). CANON nodes that are stale, or would be marked stale, are listed for the
  gated stale review. Exit 0 with only warnings, 1 on errors; --strict fails on warnings too.
- stale, stale_from_impact() and sync mark only PROPOSED and CANON nodes, write only when a
  node's stale state changes and keep the first reason. Stale is cleared only by a gated
  `review --still-valid` (CANON) or by supersession; approve keeps it.
- sync recomputes `content_sha256` of PROPOSED nodes from their pointer files and marks CANON
  nodes stale for a sha mismatch (content_changed_since_approval) or a removed anchor.
- resolve-anchors moves planned components that are ledger nodes, and planned files globs
  that match an existing path, into `anchors`.
- Bodies: decision and story bodies live in `lore/ADRs/` and `lore/STORIES/` (the pointer);
  canon bodies wait in `lore/proposed/<ID>.md`. On approval a canon body moves to the immutable
  `lore/canon/<ID>.md` (the pointer follows); a decision or story keeps its file and approval
  writes a byte-identical copy to `lore/canon/<ID>.md`, so every node that has held CANON has
  an immutable canon file. Nothing writes a canon file after it exists (renumber renames one
  byte-for-byte).
- note line: `- <YYYY-MM-DD> [<kind>] (agent:<A>, slice <S>) <text> anchors: <a, b|none>`.
  `--mission` appends it under `## Notes` of `<dir>/NOTES.md` (which must exist); `--legacy`
  appends it under `## Field Notes (legacy)` of `.agents/memory/activeContext.md` (the section
  is created at the end when missing; S is the --source path) and refuses any change to the
  bytes from `## v0.6.0 Bootstrap Operating Procedure (read first)` through
  `<!-- END v060-completed -->`. Both take lore.lock and write compare-and-swap. --kind
  defaults to field-note, --agent to unknown, --slice to $HACF_SLICE, else unknown. Notes never
  go to spec/process/.

Gate (R6, R7, R23; D7). The guarantee is procedural, not a security boundary: a deliberately
forged ticket and a direct Python write to lore_hypergraph.yml remain possible.
- `approval-request <ID>` prints the exact hashed body (the pointer file), its sha256, the nonce
  and every id the approval would supersede (the CANON ids in the node's `supersedes`), retire
  (the node itself when it is CANON) or re-anchor (always empty: no hacf.lore/v1 verb changes
  another node's anchors). It writes `.agents/state/lore/pending/<ID>.json`:
      {"schema": "hacf.lore-pending/v1", "id", "title", "content_sha256", "nonce",
       "created_at", "expires_at", "affects": {"supersedes": [..], "retires": [..],
       "reanchors": [..]}}
  with `nonce` = secrets.token_hex(16) and `expires_at` = `created_at` + 30 minutes. Only one
  unexpired request may be pending; expired and unreadable records are cleared automatically.
  It is refused under HACF_OUTBOX and HACF_AUTONOMOUS=1. `approval-cancel <ID>` deletes it.
- Gated verbs: approve (PROPOSED -> CANON), reject (PROPOSED -> REJECTED, node and file kept),
  retire (CANON -> RETIRED), reopen (REJECTED -> PROPOSED), `review --still-valid` (clears
  stale on a stale CANON node) and supersede (CANON or RETIRED -> SUPERSEDED, below). Every
  other (status, verb) pair exits 4 with nothing written.
- Back-link at approve (B30): when a CANON node Y lists the approved node X in `supersedes`, X
  becomes SUPERSEDED with `superseded_by: Y` (the first such Y in id order), keeps its approval
  and canon file, and its history entry reads `PROPOSED -> SUPERSEDED`, ref `approve nonce <N>
  (already superseded by Y)`. The request records Y as `affects.superseded_by_canon`. A node
  with `origin: user-decision` becomes CANON as before (E3), and validate's notice reports it.
  No back-link names a Y the node was superseded by and then reopened from (P332): that reopen
  was the person's choice. Only the single gated approve does this; apply-review's is unchanged.
- `approval-request <old> --supersede-by <new>` is the request for supersede and serves no other
  verb. It refuses unless <old> is CANON or RETIRED and not a user decision (E3), and <new> is
  CANON and lists <old> in `supersedes` (the verb never adds that entry). The record adds
  `"supersede_by": "<new>"` and binds <new>'s status and body sha under `affects_bound`.
  `supersede <old> --by <new>` needs that request, with the same <new>, then the warrant and
  the ticket or TTY confirmation as retire; in the write it checks those conditions again and
  the bound status and sha (drift refuses), sets <old> SUPERSEDED, `superseded_by: <new>`,
  `stale: false`, and appends {from: CANON|RETIRED, to: SUPERSEDED, warrant, ref: `supersede
  nonce <N> (by <new>)`}. Nothing else changes and nothing is deleted. It is never offered on
  the review page, apply-review, review-check or any remote path.
  Before any write each one requires: HACF_AUTONOMOUS unset (or 0) and HACF_OUTBOX unset; one
  <ID>; the pending record of that id with the same nonce, unexpired, whose sha equals the
  pointer file's current sha; a --warrant-file that is non-empty and differs from the title;
  git config user.name and user.email (approved_by = "Name <email>": attribution, not
  identity, never from arguments). Then a ticket, else a TTY confirmation:
- Ticket: a file under `<repo>/.agents/state/lore/tickets/` (written by the PreToolUse hook)
  whose JSON is
      {"schema": "hacf.lore-ticket/v1", "verb", "id", "nonce", "created_at", "expires_at"}
  with `verb` one of approve|reject|retire|reopen|review|supersede and `expires_at` at most
  120 s after `created_at`. It must match this invocation's verb, id and nonce and be unexpired;
  it is deleted on use (method `AskUserQuestion+PreToolUse-ask+ticket`). Expired or malformed
  tickets never match.
- Without a matching ticket the verb proceeds only when stdin and stdout are TTYs and the user
  types the node id at the prompt (method `tty-confirm`); otherwise exit 4. The script never
  tries to learn Claude Code's permission mode (R7).
- Timestamps are written with `+00:00` and parsed through `_runtime.parse_ts()`, which also
  accepts `Z` (R19).

Bulk review (`apply-review <export.json>`; off until LORE_GATE_V2 is True):
- The person runs it in their own terminal. It is procedural: a human-run path; it cannot prove
  a human chose. It stops accidents and rule-following agents, not a determined seat.
- Refused under HACF_OUTBOX and HACF_AUTONOMOUS=1, while the switch is off, and without a
  terminal on stdin and stdout. The gate hook denies it to an agent's shell in every mode.
- The export (`hacf.lore-review/v1`) is exactly {kind: "tj-lore-review", schema, batch_id,
  nonce, created_at, expires_at, projects: [{root, decisions: [{id, decision, warrant,
  content_sha256, warrant_source}]}]}, decision one of approve|reject|keep|modify|clarify,
  warrant_source one of example|typed|none. Anything else exits 2; an export without
  warrant_source came from an older page, and a new page is needed.
  Its manifest is the sha256 of its canonical JSON (sorted keys, no spaces, UTF-8).
- Every project needs `.agents/state/lore/review-batches/<batch_id>.json` = {batch_id, nonce,
  created_at, expires_at, nodes: {id: sha}} with the same values, unused and unexpired, else the
  whole batch is refused (exit 4).
- A decided id is skipped (one `skipped <root>:<id>: <reason>` line) when it is not in the graph,
  is not PROPOSED, has another body sha than the export or the batch record, has a pending
  single-node request, is one end of a supersedes pair inside the batch, or has an empty or
  title-only warrant. It is also skipped when warrant_source is `example` but the decision is not
  approve or the warrant is not exactly `Approved: <id> <title>` (the graph's current title),
  and when it is `typed` but the warrant is exactly that. `keep` writes nothing. Ids not in the
  export are never touched.
- It shows each node that will apply and its effects, then reads the number of decisions and the
  manifest's first 8 characters from /dev/tty. Any mismatch writes nothing.
- One locked graph write per project, all or nothing, and the batch record is marked used.
  modify and clarify keep the node PROPOSED, write
  `.agents/state/lore/review-feedback/<batch_id>.md` and, where host.yml `projects` maps the root,
  create one row to `orch-lead@<rig>`. Exit 0 when every project applied, else 1.
- Each applied node's history entry carries `review: {batch_id, decision, path, export_sha256,
  note, warrant_source}`; validate prints one line per applied batch and `list --json` shows the
  batch id.

Review page (`review-page`; not gated: it changes no node):
- It lists the current project, or with --all-projects each rig of host.yml `lore_review`,
  resolved through `projects`; a missing or empty list is refused. A root that a line of
  `${XDG_CONFIG_HOME:-~/.config}/hacf/never-read.txt` matches (fnmatch, itself or a folder
  above it) is refused before any project is read.
- Per project: every PROPOSED node and every CANON node that is stale, with one radio group
  (approve, reject, keep, modify, clarify; none checked), an empty warrant box and a "Use
  example" button that fills that node's box with `Approved: <id> <title>`, for approve only.
  No control sets more than one node. "Copy chosen decisions" puts the export on the clipboard;
  "Save file" appears only when that fails. The page computes no hash and makes no request
  (CSP default-src 'none').
- It writes apply-review's batch record into each listed project and the page, mode 0600, never
  over an existing file: by default under the project's .agents/state/lore/review-pages/, or
  ${XDG_STATE_HOME:-~/.local/state}/hacf/lore-review/ with --all-projects. Refused under
  HACF_OUTBOX.
- --exclude <id> (repeatable) leaves a node off the page and out of the batch record. With
  LORE_CONSOLIDATE on, each consolidated node shows its members nested and read-only (no control
  of their own), the header states "<n> decisions, <m> member bodies", and the batch record also
  holds `consolidated` {id: {supersedes, members: {id: sha}}} and `consolidated_status`
  {id: {member: status}}; apply-review skips a consolidated node whose members drifted.

Remote review page (`review-page --remote`; LORE_REMOTE_BATCH, on; writes no node):
- For the one project host.yml `lore_review_remote` lists (never --all-projects). The page and its
  export name it only as "this project" (REMOTE_PAGE_LABEL, fixed); the local manifest keeps the
  rig name, which binds apply-review to the project. It offers every PROPOSED node with approve,
  reject, modify or clarify, lists each node's effects (what approving also supersedes or
  retires, bound to each target's status and body sha) and the phone-prompt lines, and warns when
  the chosen batch would not fit REMOTE_REASON_MAX (500) characters. A node with a pending
  request, or an effect on an `origin: user-decision` node, is listed under "Decide these in your
  terminal" with no control.
- `--exclude <id>` (repeatable) leaves a node off the page, the export, the manifest and the batch
  record (`notice: --exclude <id>: not on the page` for an id that is not a PROPOSED node); a node
  that would supersede or retire an excluded one, or holds it as a member, is listed for the
  terminal, and a draft for either is dropped with a notice.
- `--drafts <file>` ({id: one sentence}) shows each node's draft read-only beside "Use draft";
  `--max <n>` keeps the first n nodes. `--only <id>` (repeatable; not with --exclude) leaves off
  every PROPOSED node not named, the same way.
- `--verdicts <file>` (hacf.lore-verdicts/v1; not with --drafts) shows only the recommended
  approvals, each with its draft and "Approve with this draft", then the recommended rejections
  with the reason read-only. A waiting, unjudged or changed node is left off, and a node an
  approval supersedes is held (unless consolidated: it stays listed under that approval).
  The page builds hacf.lore-review-decisions/v1 to copy; it
  has no save, no storage, no network. No root, path, user name or nonce is on the page.
- A path the page would show that a never-read line matches refuses (the line number only), and
  nothing is written without a `clean` scan by hacf-payload-scan.py: --scanner, else a non-empty
  $HACF_PAYLOAD_SCAN (a missing one refuses), else <repo>/openrig/hacf/bin/ when <repo>/openrig
  exists, else <OpenRig home>/specs/<rig>/bin/ when that spec dir exists and its rig.yaml names
  the rig; every component of either must be a real dir or file owned by this user and not
  writable by others, or the page is refused naming only the failed guard.
- It writes the page and `.agents/state/lore/remote/<batch>.manifest.json` (local, 0600) and the
  usual batch record. The embedded strings keep `{N}` (count of chosen nodes) and `{S}` (o own
  words, d the node's draft) for the page to fill; lines are joined with a newline.
- With LORE_DRAFT_WARRANT on, the terminal page also takes --drafts: "Use draft" replaces "Use
  example" for a drafted node and the export says `typed`.

Review check (`review-check <export.json>`; read-only, not gated, so an agent may run it):
- It writes nothing: no graph or lore file, ledger, batch record (the nonce stays unused),
  ticket, pending record, feedback file or lock. It runs with the switch off, and under
  HACF_AUTONOMOUS=1 and HACF_OUTBOX.
- It prints the export's path, manifest sha256 and prefix; each project's root and batch status;
  for each decision `would apply`, `would keep` or `would skip` with apply-review's reason; the
  count; and, only when every project's batch is valid and something would apply, the one
  apply-review line for the person to run. It warns when the export is in a git work tree and
  not git-ignored.
- Exit 0 when the line is printed, 1 when a batch would be refused or nothing would apply, 2 for
  an export apply-review refuses as malformed.

Index (S05b; R8, R20.6, R26):
- `lore/MAP.md` is a hand-written intro plus the generated region `lore-map` (markers
  `<!-- BEGIN HACF GENERATED: lore-map -->` / `<!-- END HACF GENERATED: lore-map -->`, counted
  only as whole lines at column 0 outside fenced code; duplicate, nested or unbalanced HACF
  markers exit 5 with nothing written; EOL style, BOM and final newline kept). The region lists
  Canon, Proposed, Stale, Graveyard (SUPERSEDED and RETIRED nodes, then the newest 20 REJECTED
  nodes with their warrants, then ``full list: `hyper_lore.py list --status REJECTED` ``),
  Stories and "Where things live", sorted by id; it is built from the graph alone.
- `lore/CANON.md` is, in id order, `<!-- lore:<ID> -->`, the bytes of `lore/canon/<ID>.md` (a
  newline added when they lack one) and `<!-- /lore:<ID> -->` for every CANON node; nothing else.
- `index` writes MAP.md's region (creating MAP.md with a one-line intro) and CANON.md where they
  differ, clears `.agents/state/lore/needs-index`, then runs resolve-anchors. Every graph write
  regenerates both files afterwards when `lore/MAP.md` exists; a failure there leaves the write
  in place and touches needs-index. validate reports a stale MAP.md region, a CANON.md that
  differs from the rebuild (or is missing while MAP.md exists), unbalanced or duplicate CANON.md
  markers and a needs-index file as errors naming `hyper_lore.py index`.

Importers, merges and maintenance (S05b; R10, R22.6, R25.3):
- `import --drafts` reads files under lore/ADRs/ and lore/STORIES/ whose frontmatter has
  `hacf_lore_draft: 1` (or the given paths) without changing them: one PROPOSED node each,
  pointer = the file, content_sha256 = its bytes; id_counters rise to the highest imported
  number; then resolve-anchors. The same id and sha again is skipped; another sha or pointer
  exits 5. A draft with `origin: user-decision` refuses the whole import (exit 1).
- `import --adr-dirs` moves each `NNNN-slug.md` body verbatim to `lore/ADRs/ADR-NNNN-slug.md`
  (a taken id is renumbered from id_counters), keeps `legacy: {source, status}`, maps statuses
  (proposed and accepted -> PROPOSED, deprecated -> RETIRED, "superseded by N" -> SUPERSEDED
  when N was imported from the same directory, anything else -> PROPOSED), writes
  `lore/canon/<ID>.md` for RETIRED and SUPERSEDED imports, leaves a redirect stub at each old
  path and a stub README.md in each source directory (an existing README.md is kept).
- `merge-driver` merges lore_hypergraph.yml by id: union of nodes, 3-way merge of each field
  (list fields as sets), union of history ordered by `at`, the maximum id_counters. A status
  conflict, an id added on both sides with another pointer or sha, or any other double change
  exits 1 with a report naming `renumber`, leaving ours. A merged user-decision node that ours
  lacks, or that differs from ours in origin or body sha, is named on stderr; the merge goes
  on as before.
- `merge-generated` rebuilds lore/CANON.md, and MAP.md's region after a `git merge-file` of the
  hand-written parts, from the merged graph, which it computes from HEAD, the merge head
  (GITHEAD_<sha> or MERGE_HEAD) and their merge base, reading canon files from either side.
  Without that (rebase, cherry-pick, octopus, a graph conflict) it keeps ours, touches
  `.agents/state/lore/needs-index` and exits 0.
- `renumber <old> <new>` refuses an existing <new> (exit 5), renames the node, rewrites other
  nodes' relates_to, supersedes and superseded_by and `lore_refs` in missions/**/SPEC.md
  (hyper_spec's splice, compare-and-swap, under spec.lock), renames the pointer and canon files
  byte-for-byte, and reports commit messages and lore bodies naming <old> without rewriting.
- `install-drivers` writes repo-local `git config --local merge.hacf-lore.*` and
  `merge.hacf-generated.*` and the `merge-drivers` managed block of
  `$(git rev-parse --git-common-dir)/info/attributes`; idempotent; never a .gitattributes.
- index, init, import, renumber and install-drivers are refused under HACF_OUTBOX (exit 4).

Change files (`hyper_ledger.py change-files on`; hyper_changes.py). With the mode on, `propose`
and `stale` write a change file instead of the graph (a proposal gets its id when the branch
lands, and links to another one as `change:<producer>/<file>`), the commands in
DECISION_COMMANDS run only on the base branch, or on a lore branch when there is a remote
(exit 5 elsewhere), and `list`, `show` and lore-check name what waits (`pending_stale`).
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import copy
import fcntl
import fnmatch
import functools
import hashlib
import html
import io
import json
import os
import posixpath
import re
import secrets
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple, TextIO

import _runtime
import hyper_changes
import hyper_ledger
import hyper_openrig
import hyper_scope
import hyper_spec

try:
    import yaml
except ImportError:  # main() calls _runtime.require_runtime() first, which reports it
    yaml = None  # type: ignore[assignment]

EXIT_OK = 0
EXIT_VALIDATION = 1
EXIT_USAGE = 2
EXIT_LOCK = 3
EXIT_UNKNOWN = 3  # validate --origin-gate: git cannot tell
EXIT_REFUSED = 4
EXIT_CONFLICT = 5

GRAPH_REL = "lore_hypergraph.yml"
SCHEMA = "hacf.lore/v1"
PENDING_SCHEMA = "hacf.lore-pending/v1"
TICKET_SCHEMA = "hacf.lore-ticket/v1"
PENDING_REL = ".agents/state/lore/pending"
TICKETS_REL = ".agents/state/lore/tickets"
STATE_REL = ".agents/state"
ACTIVE_CONTEXT_REL = ".agents/memory/activeContext.md"
NO_GRAPH = "no lore graph (lore_hypergraph.yml missing)"

LOCK_NAME = "lore.lock"
LOCK_TIMEOUT = 30.0  # seconds a write waits for lore.lock before exit 3
LOCK_POLL = 0.05
GIT_TIMEOUT = 60
PENDING_TTL = timedelta(minutes=30)
TICKET_TTL = timedelta(seconds=120)
CLOCK_SKEW = timedelta(seconds=5)  # a ticket created this far in the future still counts

OUTBOX_ENV = hyper_ledger.OUTBOX_ENV
OUTBOX_TOOL = "hyper_lore"
OUTBOX_OPS = ("propose", "note", "stale")
# Every command is in one set (change files, MiniPRD 0617-04 MR 3). With the mode on:
DECISION_COMMANDS = (  # they write the graph, its index or its approval state: one place only
    "approval-request", "approve", "reject", "retire", "reopen", "review", "supersede",
    "apply-review", "sync", "index", "resolve-anchors", "import", "init", "renumber",
    "apply-outbox",
)  # fmt: skip
CHANGE_FILE_COMMANDS = ("propose", "stale")  # they record a change file
DIRECT_COMMANDS = (  # they write, but neither the graph nor a decision: everywhere
    "note", "approval-cancel", "review-page", "install-drivers", "merge-driver",
    "merge-generated",
)  # fmt: skip
READ_COMMANDS = (
    "validate", "show", "list", "consolidate", "graph", "preflight", "review-check",
)  # fmt: skip
AUTONOMOUS_ENV = "HACF_AUTONOMOUS"
SLICE_ENV = "HACF_SLICE"
RUN_ID_ENV = "HACF_RUN_ID"

TYPE_PREFIX = {"decision": "ADR", "story": "STORY", "canon": "CANON"}
PREFIX_TYPE = {prefix: kind for kind, prefix in TYPE_PREFIX.items()}
TYPE_DIRS = {"decision": "lore/ADRs", "story": "lore/STORIES"}
PROPOSED_DIR = "lore/proposed"
CANON_DIR = "lore/canon"
STATUSES = ("PROPOSED", "CANON", "REJECTED", "SUPERSEDED", "RETIRED")
DEAD_STATUSES = ("REJECTED", "RETIRED", "SUPERSEDED")
LIVE = ("PROPOSED", "CANON")  # the statuses stale marking applies to; they bind a user decision
USER_DECISION = "user-decision"
ORIGINS = (USER_DECISION, "design-choice", "agent", "import")
TICKET_METHOD = "AskUserQuestion+PreToolUse-ask+ticket"
TTY_METHOD = "tty-confirm"
APPLY_METHOD = "apply-review"
METHODS = (TICKET_METHOD, TTY_METHOD, APPLY_METHOD)

# turned on by the release that ships bulk approval, only after the person approves the
# superseding decision record
LORE_GATE_V2 = True
# on: the person approved the drafted-warrant decision record; off, a warrant is read and
# recorded exactly as before
LORE_DRAFT_WARRANT = True
# on: the person approved the decision record that adds the remote single-node path; off, the
# gate hook decides every gated verb and mode as it did without that path
LORE_REMOTE_SINGLE = True
PREFLIGHT_LINE = (
    "preflight: no refusal; this proves the mode only when the lore gate hook is loaded"
)
# lore consolidation; on: the person approved its decision record
LORE_CONSOLIDATE = True
CONSOLIDATE_OFF = (
    "refused: lore consolidation is not enabled yet (the release enables it after the person "
    "approves its decision record)"
)
# remote batch approval: `review-page --remote`; on: the person approved the gate decision
# record and the test batch passed
LORE_REMOTE_BATCH = True
REMOTE_OFF = (
    "refused: remote batch approval is not enabled yet (the release enables it after the person "
    "approves the gate decision and the test batch passes)"
)
REMOTE_NOT_LISTED = "refused: this project is not listed in host.yml lore_review_remote"
REMOTE_ONE = "refused: --remote takes one project, the current one"
REMOTE_SCHEMA = "hacf.lore-review-remote/v1"
REMOTE_MANIFEST_SCHEMA = "hacf.lore-review-remote-manifest/v1"
REMOTE_DECISIONS_SCHEMA = "hacf.lore-review-decisions/v1"
REMOTE_REL = ".agents/state/lore/remote"
REMOTE_REASON_MAX = 500
REMOTE_CHOICES = (("approve", "a"), ("reject", "r"), ("modify", "m"), ("clarify", "c"))
REMOTE_TITLE_MAX = 120
# Fixed, never configurable: the only name the remote page and its export give the project (the
# local manifest keeps the rig name). No caller can pass a name in, so none reaches the page.
REMOTE_PAGE_LABEL = "this project"
REMOTE_EXCLUDED_EFFECT = "it would change a node left off with --exclude"
DRAFT_OFF = (
    "refused: drafted warrants are not enabled yet (the release enables them after the person "
    "approves the gate decision)"
)
DRAFT_MAX = 200
DRAFT_SHAPE = "refused: the draft must be one sentence of at most 200 characters"
NAMES_NODE = "the warrant names the node, not why it should be CANON"
DRAFT_MISMATCH = "refused: an accepted draft must equal the drafted warrant exactly"
DRAFT_AS_OWN = (
    "refused: this is the drafted warrant; record it as accepted_draft only on the person's "
    '"use draft"'
)
SOURCE_HEADER = "warrant_source:"
OWN, ACCEPTED_DRAFT = "own", "accepted_draft"
HEADER_SOURCES = (OWN, ACCEPTED_DRAFT)
GATE_OFF = (
    "bulk approval is not enabled yet (the release enables it after the person approves the gate "
    "decision)"
)
PROCEDURAL = "procedural: a human-run path; it cannot prove a human chose"
REVIEW_KIND = "tj-lore-review"
REVIEW_SCHEMA = "hacf.lore-review/v1"
REVIEW_BATCHES_REL = ".agents/state/lore/review-batches"
REVIEW_FEEDBACK_REL = ".agents/state/lore/review-feedback"
REVIEW_KEYS = ("kind", "schema", "batch_id", "nonce", "created_at", "expires_at", "projects")
REVIEW_PROJECT_KEYS = ("root", "decisions")
REVIEW_DECISION_KEYS = ("id", "decision", "warrant", "content_sha256", "warrant_source")
REVIEW_RECORD_KEYS = ("batch_id", "decision", "path", "export_sha256", "note", "warrant_source")
WARRANT_SOURCES = ("example", "typed", "none")  # example: the page's fixed text, chosen as it is
# decision -> the status it leaves a PROPOSED node in (keep writes nothing)
REVIEW_STATUS = {
    "approve": "CANON",
    "reject": "REJECTED",
    "modify": "PROPOSED",
    "clarify": "PROPOSED",
}
DECISIONS = (*REVIEW_STATUS, "keep")
FEEDBACK_DECISIONS = ("modify", "clarify")
BATCH_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
RIG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
RIG_TIMEOUT = 60

NODE_KEYS = (
    "id",
    "type",
    "title",
    "status",
    "origin",
    "context",
    "pointer",
    "content_sha256",
    "anchors",
    "planned",
    "relates_to",
    "supersedes",
    "superseded_by",
    "stale",
    "stale_reason",
    "legacy",
    "provenance",
    "approval",
    "history",
)
ANCHOR_KEYS = ("components", "files", "symbols")
PLANNED_KEYS = ("components", "files")
PROVENANCE_KEYS = ("created_by", "created_at", "source", "session_id", "run_id")
APPROVAL_KEYS = (
    "approved_by",
    "approved_at",
    "warrant",
    "warrant_sha256",
    "method",
    "content_sha256",
    "nonce",
)
HISTORY_KEYS = ("at", "from", "to", "by", "warrant", "ref")
# Optional keys of an approval record and of a history entry (the required keys stay as above).
# slice 15 writes channel, batch_id and batch_nodes; a record without any of them stays valid.
RECORD_SOURCES = (OWN, ACCEPTED_DRAFT, "page_example")
CHANNELS = ("single", "terminal", "remote-batch")
OPTIONAL_RECORD_KEYS = (
    "warrant_source",
    "draft_sha256",
    "channel",
    "batch_id",
    "batch_nodes",
    "effects_shown",
)
EFFECT_KEYS = ("id", "title", "kind", "status", "sha")
TOP_KEYS = ("schema", "id_counters", "nodes")

# Gated verb -> (required statuses, new status). review also requires the node to be stale.
# reopen lists SUPERSEDED too, but accepts it only while LORE_CONSOLIDATE is on. supersede needs a
# request made with --supersede-by and a CANON successor that lists the node (OPR.99.0.31.3).
TRANSITIONS = {
    "approve": (("PROPOSED",), "CANON"),
    "reject": (("PROPOSED",), "REJECTED"),
    "retire": (("CANON",), "RETIRED"),
    "reopen": (("REJECTED", "SUPERSEDED"), "PROPOSED"),
    "review": (("CANON",), "CANON"),
    "supersede": (("CANON", "RETIRED"), "SUPERSEDED"),
}

ID_RE = re.compile(r"^(ADR|STORY|CANON)-(\d{4,})$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
NONCE_RE = re.compile(r"^[0-9a-f]{32}$")
KIND_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,127}$")  # --agent and --slice values
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SLUG_MAX = 60

NOTES_HEADING = "## Notes"
LEGACY_NOTES_HEADING = "## Field Notes (legacy)"
PROTECTED_START = "## v0.6.0 Bootstrap Operating Procedure (read first)"
PROTECTED_END = "<!-- END v060-completed -->"
BODY_BEGIN = "----- BEGIN HASHED BODY -----"
BODY_END = "----- END HASHED BODY -----"

# Index (S05b)
MAP_REL = "lore/MAP.md"
CANON_MD_REL = "lore/CANON.md"
MAP_REGION = "lore-map"
MAP_INTRO = "# Lore map\n"  # the one-line intro of a MAP.md that index creates
NEEDS_INDEX_REL = ".agents/state/lore/needs-index"
GRAVEYARD_CAP = 20  # newest REJECTED nodes MAP.md lists (R20.6)
FULL_LIST_LINE = "full list: `hyper_lore.py list --status REJECTED`"
INDEX_HINT = "run `python3 .agents/scripts/hyper_lore.py index`"
SUMMARY_MAX = 200  # characters of a title, warrant or stale reason in MAP.md
GENERATED_NOTE = (
    "Generated by `hyper_lore.py index` from `lore_hypergraph.yml`; "
    "edits inside this region are overwritten."
)
WHERE_THINGS_LIVE = (
    "- `lore_hypergraph.yml`: the lore graph (`hacf.lore/v1`); only `hyper_lore.py` writes it",
    "- `lore/ADRs/` and `lore/STORIES/`: decision and story bodies (each node's pointer)",
    "- `lore/proposed/`: canon bodies waiting for approval",
    "- `lore/canon/`: approved bodies, immutable after approval",
    "- `lore/CANON.md`: every CANON body in id order, generated by `hyper_lore.py index`",
    "- `SPEC.md` and `missions/`: the project spec and its missions",
    "- `.agents/memory/activeContext.md`: what is being worked on now",
)
CANON_MARK_RE = re.compile(r"^<!-- (/?)lore:([A-Za-z]+-\d+) -->$")
LINK_SAFE_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Importers
DRAFT_KEY = "hacf_lore_draft"
LEGACY_ADR_RE = re.compile(r"^(\d{1,9})-(.+)\.md$")
REDIRECT_MARK = "<!-- hacf-lore-redirect: "
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
STATUS_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?status(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$",
    re.IGNORECASE,
)

# Merge drivers and install-drivers (R10)
ATTRIBUTES_BLOCK = "merge-drivers"
ATTRIBUTE_LINES = (
    "lore_hypergraph.yml merge=hacf-lore",
    "lore/MAP.md merge=hacf-generated",
    "lore/CANON.md merge=hacf-generated",
)
DRIVER_CONFIG = (
    ("merge.hacf-lore.name", "HACF lore graph: by-id merge with a union of history"),
    ("merge.hacf-lore.driver", "python3 .agents/scripts/hyper_lore.py merge-driver %O %A %B %P"),
    ("merge.hacf-generated.name", "HACF generated lore files: regenerated, never one side kept"),
    (
        "merge.hacf-generated.driver",
        "python3 .agents/scripts/hyper_lore.py merge-generated %O %A %B %P",
    ),
)
HASH_MARKER_RE = re.compile(
    r"^# (BEGIN|END) HACF (MANAGED BLOCK|GENERATED): ([a-z][a-z0-9-]{0,63})$"
)
GITHEAD_RE = re.compile(r"^GITHEAD_([0-9a-f]{40}|[0-9a-f]{64})$")
MERGE_HINT = (
    "resolve a status conflict in lore_hypergraph.yml by hand; resolve an id collision with "
    "`python3 .agents/scripts/hyper_lore.py renumber <old> <new>` on one side; then run "
    "`hyper_lore.py validate`"
)

Finding = hyper_ledger.Finding


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LoreError(Exception):
    """A failure that ends a command; `code` is its exit code."""

    code = EXIT_USAGE

    def __init__(self, message: str, details: list[str] | tuple[str, ...] = ()) -> None:
        """Keep the one-line message and the detail lines printed under it."""
        super().__init__(message)
        self.details = list(details)


class UsageError(LoreError):
    """Bad arguments, an unknown node or a missing file (exit 2)."""

    code = EXIT_USAGE


class ValidationFailed(LoreError):
    """The graph does not parse, or a write would add an error (exit 1)."""

    code = EXIT_VALIDATION


class LockTimeout(LoreError):
    """lore.lock was not free within the bounded wait (exit 3)."""

    code = EXIT_LOCK


class Refused(LoreError):
    """A gate precondition, a forbidden transition or a mode refusal (exit 4)."""

    code = EXIT_REFUSED


class Conflict(LoreError):
    """A file changed since it was read, or a target file already exists (exit 5)."""

    code = EXIT_CONFLICT


# ---------------------------------------------------------------------------
# Repository, paths, lock and small helpers
# ---------------------------------------------------------------------------


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """Run git with an argv list (never a shell) and capture its output; never raises on exit."""
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(["git", *args], 127, "", str(exc))


def repo_top() -> Path:
    """Return the work-tree top level of the working directory (never this file's)."""
    top = hyper_ledger.repo_toplevel(Path.cwd())
    if top is None:
        raise UsageError("not inside a git work tree; run hyper_lore.py from the repository")
    return top.resolve()


def graph_path(top: Path) -> Path:
    """Return `<top>/lore_hypergraph.yml`."""
    return top / GRAPH_REL


def common_dir(top: Path) -> Path:
    """Return `$(git rev-parse --git-common-dir)`, shared by every worktree, as a real path."""
    proc = _git(["rev-parse", "--git-common-dir"], top)
    text = proc.stdout.strip()
    if proc.returncode != 0 or not text:
        raise UsageError(f"cannot find the git common dir of {top}")
    common = Path(text)
    return (common if common.is_absolute() else top / common).resolve()


def lock_path(top: Path) -> Path:
    """Return `<git common dir>/hacf/locks/lore.lock`, shared by every worktree (R22.1)."""
    return common_dir(top) / "hacf" / "locks" / LOCK_NAME


@contextlib.contextmanager
def lore_lock(top: Path, timeout: float | None = None) -> Iterator[Path]:
    """Hold lore.lock; raise LockTimeout after `timeout` (LOCK_TIMEOUT) seconds.

    Callers take it before they open the files they write. The lock directory and
    `.agents/state/` are created on first use.
    """
    timeout = LOCK_TIMEOUT if timeout is None else timeout
    lock = lock_path(top)
    lock.parent.mkdir(parents=True, exist_ok=True)
    (top / STATE_REL).mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockTimeout(
                        f"timed out after {timeout:g}s waiting for the lore lock {lock}"
                    ) from None
                time.sleep(LOCK_POLL)
        yield lock
    finally:
        os.close(fd)  # closing the descriptor releases the lock


def _now() -> datetime:
    """Return the current UTC time (to the second) through _runtime's clock."""
    return _runtime.parse_ts(_runtime.utc_now_iso())


def _parse_aware(value: Any) -> datetime | None:
    """Parse a timestamp with an offset (`Z` or `+00:00`); None when it is not one."""
    if not isinstance(value, str):
        return None
    try:
        parsed = _runtime.parse_ts(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_text(text: str) -> str:
    return _sha_bytes(text.encode("utf-8"))


def _read_text(path: Path) -> str:
    """Return a file's text exactly (UTF-8, no newline translation)."""
    try:
        return Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"{path} is not UTF-8 text") from None


def _read_optional(path: Path) -> str | None:
    """Return a file's exact text, or None when it does not exist."""
    try:
        return _read_text(path)
    except FileNotFoundError:
        return None


def _write_plain(path: Path, text: str) -> None:
    """Write text to a file git handed a merge driver (%A), with no newline translation."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _git_blob(top: Path, rev: str, rel: str) -> str | None:
    """Return the exact text of `<rev>:<rel>` (UTF-8, no newline translation), or None."""
    try:
        proc = subprocess.run(
            ["git", "cat-file", "blob", f"{rev}:{rel}"],
            cwd=str(top),
            capture_output=True,
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    try:
        return proc.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


@contextlib.contextmanager
def _spec_errors() -> Iterator[None]:
    """Re-raise hyper_spec's errors as this module's, keeping the exit code."""
    try:
        yield
    except hyper_spec.SpecError as exc:
        kind = {
            EXIT_VALIDATION: ValidationFailed,
            EXIT_LOCK: LockTimeout,
            EXIT_REFUSED: Refused,
            EXIT_CONFLICT: Conflict,
        }.get(getattr(exc, "code", EXIT_USAGE), UsageError)
        raise kind(str(exc)) from None


def _printable(text: str) -> str:
    """Return text without ANSI sequences and control characters, for prompts."""
    return CONTROL_RE.sub("", ANSI_RE.sub("", text))


def _single_line(value: str, what: str) -> str:
    """Return value stripped; refuse an empty value or one holding control characters."""
    value = value.strip()
    if not value:
        raise UsageError(f"{what} is empty")
    if CONTROL_RE.search(value):
        raise UsageError(f"{what} must be one line without control characters")
    return value


def _split(value: str | None) -> list[str]:
    """Split a comma-separated flag value into its non-empty, de-duplicated items."""
    if not value:
        return []
    return list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))


def _cas_write(path: Path, original: str | None, text: str) -> None:
    """Write text compare-and-swap (hyper_openrig.cas_write); a change is a Conflict (exit 5)."""
    try:
        hyper_openrig.cas_write(path, original, text)
    except hyper_openrig.OpenRigError as exc:
        raise Conflict(str(exc)) from None


def _symlink_in(top: Path, rel: str) -> str | None:
    """Return the first path component of rel (under top) that is a symlink, or None."""
    current = top
    for part in rel.split("/"):
        current = current / part
        if current.is_symlink():
            return str(current.relative_to(top).as_posix())
    return None


def _pointer_problem(rel: Any) -> str | None:
    """Return why a pointer is not a plain repo-relative path under lore/, or None."""
    if not isinstance(rel, str) or not rel:
        return "is not a non-empty string"
    if rel.startswith("/") or "\\" in rel:
        return "is not a repo-relative posix path"
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "has an empty, . or .. segment"
    if parts[0] != "lore" or len(parts) < 2:
        return "is not under lore/"
    if set("*?[]") & set(rel):
        return "holds glob characters"
    return None


def _ensure_lore_dir(top: Path, rel_dir: str) -> Path:
    """Create a directory under lore/ (refusing one reached through a symlink); return it."""
    link = _symlink_in(top, rel_dir)
    if link is not None:
        raise Refused(f"{link} is a symlink; hyper_lore.py writes only regular files")
    directory = top / rel_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _unlink_quietly(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)


# ---------------------------------------------------------------------------
# Graph load and dump
# ---------------------------------------------------------------------------


def empty_graph() -> dict:
    """Return a new, empty hacf.lore/v1 graph."""
    return {"schema": SCHEMA, "id_counters": {"ADR": 0, "STORY": 0, "CANON": 0}, "nodes": []}


def parse_graph(text: str, label: str = GRAPH_REL) -> dict:
    """Parse graph text with yaml.safe_load; raise ValidationFailed naming the line."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
        where = f"{label}:{mark.line + 1}:{mark.column + 1}" if mark is not None else label
        raise ValidationFailed(f"{where}: YAML parse error: {problem}") from None
    if not isinstance(data, dict):
        raise ValidationFailed(f"{label}: the graph root must be a mapping")
    return data


def read_graph(top: Path) -> tuple[str | None, dict | None]:
    """Return (text, data) of the graph, or (None, None) when there is no graph."""
    path = graph_path(top)
    if path.is_symlink():
        raise ValidationFailed(f"{GRAPH_REL} is a symlink; the graph must be a regular file")
    try:
        text = _read_text(path)
    except FileNotFoundError:
        return None, None
    return text, parse_graph(text)


_DUMPER: Any = None


def _dumper() -> Any:
    """Return the SafeDumper subclass the graph is written with (built on first use)."""
    global _DUMPER
    if _DUMPER is None:

        class LoreDumper(yaml.SafeDumper):
            """SafeDumper that never writes anchors or aliases."""

            def ignore_aliases(self, data: Any) -> bool:
                """Write every shared object in full, never as an alias."""
                return True

        _DUMPER = LoreDumper
    return _DUMPER


def dump_graph(data: dict) -> str:
    """Return the graph as YAML with key order kept."""
    return yaml.dump(
        data, Dumper=_dumper(), sort_keys=False, default_flow_style=False, allow_unicode=True
    )


def nodes_of(data: dict | None) -> list[dict]:
    """Return the graph's node mappings (empty when absent)."""
    nodes = data.get("nodes") if isinstance(data, dict) else None
    return [node for node in nodes if isinstance(node, dict)] if isinstance(nodes, list) else []


def node_map(data: dict | None) -> dict[str, dict]:
    """Map each node id to its node (the first one when an id repeats)."""
    index: dict[str, dict] = {}
    for node in nodes_of(data):
        if isinstance(node.get("id"), str):
            index.setdefault(node["id"], node)
    return index


def binding(node: dict) -> bool:
    """Return True for a binding node: CANON (stale or not), or a PROPOSED user decision."""
    status = node.get("status")
    return status == "CANON" or (status == "PROPOSED" and node.get("origin") == "user-decision")


def _anchor_list(node: dict, group: str, key: str) -> list[str]:
    value = node.get(group)
    items = value.get(key) if isinstance(value, dict) else None
    return [item for item in items if isinstance(item, str)] if isinstance(items, list) else []


def _id_list(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# Ledger and work-tree views (read-only)
# ---------------------------------------------------------------------------


class LedgerView(NamedTuple):
    """The component ids anchors are checked against."""

    ids: set[str] | None  # None when the ledger is missing or unreadable
    removed: set[str]
    problem: str | None


def read_ledger_view(top: Path) -> LedgerView:
    """Return the ledger's node ids and `removed_nodes` tombstones (v1 or v2)."""
    path = top / hyper_ledger.LEDGER_REL
    if not path.is_file():
        return LedgerView(None, set(), f"no ledger at {hyper_ledger.LEDGER_REL}")
    try:
        _, data = hyper_changes.load_view(hyper_ledger, path)  # a branch's own nodes count
    except hyper_ledger.LedgerError:
        return LedgerView(None, set(), f"the ledger {hyper_ledger.LEDGER_REL} does not load")
    return LedgerView(set(hyper_ledger.node_index(data)), hyper_ledger.removed_ids(data), None)


class TreeView:
    """The work tree's existing paths, listed once on first use."""

    def __init__(self, top: Path) -> None:
        """Remember the top level; nothing is listed yet."""
        self.top = top
        self._paths: list[str] | None = None

    def paths(self) -> list[str]:
        """Return the tracked and untracked (not ignored) paths that exist on disk."""
        if self._paths is None:
            proc = _git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], self.top)
            names = proc.stdout.split("\0") if proc.returncode == 0 else []
            self._paths = sorted(
                {name for name in names if name and os.path.lexists(self.top / name)}
            )
        return self._paths

    def matches(self, pattern: str) -> bool:
        """Return True when the glob matches an existing path (a literal path may be ignored)."""
        if not set("*?[]") & set(pattern) and os.path.lexists(self.top / pattern.rstrip("/")):
            return True
        return any(hyper_ledger.glob_match(pattern, path) for path in self.paths())


def _files_intersect(anchor: str, given: str) -> bool:
    """Return True when an anchor glob and a given path or glob overlap."""
    return (
        anchor == given
        or hyper_ledger.glob_match(anchor, given)
        or hyper_ledger.glob_match(given, anchor)
    )


# ---------------------------------------------------------------------------
# Validation (read-only)
# ---------------------------------------------------------------------------


class Report(NamedTuple):
    """What validate found: the findings and the CANON nodes for the gated stale review."""

    findings: list[Finding]
    review: list[tuple[str, list[str]]]  # (CANON id, reasons)


class _Checker:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(self, severity: str, rule: str, node: str, detail: str, message: str) -> None:
        self.findings.append(Finding(severity, rule, node, detail, message))

    def error(self, rule: str, node: str, detail: str, message: str) -> None:
        self.add("error", rule, node, detail, message)

    def warning(self, rule: str, node: str, detail: str, message: str) -> None:
        self.add("warning", rule, node, detail, message)


def _canon_rel(node_id: str) -> str:
    return f"{CANON_DIR}/{node_id}.md"


def _location_problem(node: dict, rel: str) -> str | None:
    """Return where a node's pointer must be when rel breaks that rule, else None.

    Canon bodies: lore/proposed/<ID>.md while PROPOSED or REJECTED, else lore/canon/<ID>.md
    (R8). Decisions and stories: lore/ADRs/<ID>[-<slug>].md and lore/STORIES/<ID>[-<slug>].md.
    """
    node_id, kind, status = node.get("id"), node.get("type"), node.get("status")
    if not isinstance(node_id, str) or kind not in TYPE_PREFIX:
        return None
    if kind == "canon":
        folder = PROPOSED_DIR if status in ("PROPOSED", "REJECTED") else CANON_DIR
        expected = f"{folder}/{node_id}.md"
        return None if rel == expected else expected
    folder, name = rel.rsplit("/", 1)
    named = name == f"{node_id}.md" or (name.startswith(f"{node_id}-") and name.endswith(".md"))
    return (
        None if folder == TYPE_DIRS[kind] and named else f"{TYPE_DIRS[kind]}/{node_id}[-<slug>].md"
    )


def _file_state(top: Path, rel: str) -> tuple[str, str | None]:
    """Return ("ok", sha) or (problem rule, None) for a pointer-like path under top."""
    if _symlink_in(top, rel) is not None:
        return "pointer_symlink", None
    path = top / rel
    if not path.is_file():
        return "pointer_missing", None
    return "ok", _sha_bytes(path.read_bytes())


def anchor_causes(node: dict, ledger: LedgerView, tree: TreeView) -> list[tuple[str, str, str]]:
    """Return (rule, detail, message) for each removed or unknown anchor of a node."""
    causes = []
    if ledger.ids is not None:
        for component in _anchor_list(node, "anchors", "components"):
            if component in ledger.ids:
                continue
            if component in ledger.removed:
                causes.append(
                    (
                        "anchor_removed",
                        component,
                        f"anchor to removed component {component} (tombstoned in the ledger)",
                    )
                )
            else:
                causes.append(
                    (
                        "anchor_unknown",
                        component,
                        f"anchor to unknown component {component} "
                        "(neither a ledger node nor tombstoned)",
                    )
                )
    for pattern in _anchor_list(node, "anchors", "files"):
        if hyper_ledger.glob_problem(pattern) is None and not tree.matches(pattern):
            causes.append(
                ("anchor_file_missing", pattern, f"files anchor {pattern} matches no existing path")
            )
    return causes


def stale_causes(node: dict, top: Path, ledger: LedgerView, tree: TreeView) -> list[str]:
    """Return why sync would mark a CANON node stale (sha mismatch, removed anchors)."""
    reasons = []
    pointer = node.get("pointer")
    rel = pointer.get("path") if isinstance(pointer, dict) else None
    shas = []
    if _pointer_problem(rel) is None:
        shas.append(_file_state(top, rel)[1])
    if node.get("type") != "canon" and isinstance(node.get("id"), str):
        shas.append(_file_state(top, _canon_rel(node["id"]))[1])
    expected = node.get("content_sha256")
    if any(sha is not None and sha != expected for sha in shas):
        reasons.append("content_changed_since_approval")
    for rule, detail, _ in anchor_causes(node, ledger, tree):
        if rule == "anchor_removed":
            reasons.append(f"anchor_removed:{detail}")
        elif rule == "anchor_file_missing":
            reasons.append(f"anchor_file_missing:{detail}")
    return reasons


def _check_top(out: _Checker, data: dict) -> None:
    if data.get("schema") != SCHEMA:
        out.error("schema", "", "", f"schema must be {SCHEMA}")
    for key in data:
        if key not in TOP_KEYS:
            out.error("unknown_key", "", str(key), f"unknown top-level key {key!r}")
    counters = data.get("id_counters")
    if not isinstance(counters, dict) or set(counters) != set(PREFIX_TYPE):
        out.error("id_counters", "", "", "id_counters must map exactly ADR, STORY and CANON")
    else:
        for prefix, value in counters.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                out.error("id_counters", "", prefix, f"id_counters.{prefix} must be an int >= 0")
    if not isinstance(data.get("nodes"), list):
        out.error("nodes", "", "", "nodes must be a list")


def _check_lists(out: _Checker, nid: str, node: dict) -> None:
    for group, keys in (("anchors", ANCHOR_KEYS), ("planned", PLANNED_KEYS)):
        value = node.get(group)
        if not isinstance(value, dict) or set(value) != set(keys):
            out.error(group, nid, "", f"{group} must map exactly {', '.join(keys)}")
            continue
        for key in keys:
            items = value[key]
            if not isinstance(items, list) or not all(isinstance(i, str) and i for i in items):
                out.error(group, nid, key, f"{group}.{key} must be a list of strings")
                continue
            if key == "files":
                for pattern in items:
                    problem = hyper_ledger.glob_problem(pattern)
                    if problem:
                        out.error(group, nid, pattern, f"{group}.files {pattern!r} {problem}")
    for key in ("relates_to", "supersedes"):
        items = node.get(key)
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            out.error(key, nid, "", f"{key} must be a list of node ids")


def _check_optional(out: _Checker, nid: str, name: str, value: dict) -> None:
    """Check the values of the optional keys an approval or history record may carry."""

    def bad(key: str, why: str) -> None:
        out.error(name, nid, key, f"{name}.{key} {why}")

    source = value.get("warrant_source")
    if "warrant_source" in value and source not in RECORD_SOURCES:
        bad("warrant_source", f"must be one of {', '.join(RECORD_SOURCES)}")
    if "draft_sha256" in value:
        if source != ACCEPTED_DRAFT:
            bad("draft_sha256", f"is allowed only with warrant_source {ACCEPTED_DRAFT}")
        if not isinstance(value["draft_sha256"], str) or not SHA_RE.match(value["draft_sha256"]):
            bad("draft_sha256", "must be a lowercase sha256")
    if "channel" in value and value["channel"] not in CHANNELS:
        bad("channel", f"must be one of {', '.join(CHANNELS)}")
    if "batch_id" in value and not (
        isinstance(value["batch_id"], str) and BATCH_ID_RE.fullmatch(value["batch_id"])
    ):
        bad("batch_id", "is not a batch id")
    if "batch_nodes" in value:
        nodes = value["batch_nodes"]
        if not isinstance(nodes, list) or not all(
            isinstance(item, str) and ID_RE.match(item) for item in nodes
        ):
            bad("batch_nodes", "must be a list of lore ids")
    if "effects_shown" in value:
        shown = value["effects_shown"]
        if not isinstance(shown, list) or not all(
            isinstance(item, dict)
            and set(item) == set(EFFECT_KEYS)
            and all(isinstance(field, str) for field in item.values())
            and ID_RE.match(item["id"])
            and item["kind"] in ("supersedes", "retires")
            and item["status"] in STATUSES
            and SHA_RE.match(item["sha"])
            for item in shown
        ):
            bad("effects_shown", f"must be a list of {{{', '.join(EFFECT_KEYS)}}}")


def _check_record(
    out: _Checker,
    nid: str,
    name: str,
    value: Any,
    keys: tuple[str, ...],
    stamps: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> bool:
    """Check a mapping holds the required keys (plus any optional ones) and parseable timestamps."""
    if (
        not isinstance(value, dict)
        or not set(keys) <= set(value)
        or not set(value) <= set(keys) | set(optional)
    ):
        out.error(name, nid, "", f"{name} must map exactly {', '.join(keys)}")
        return False
    if optional:
        _check_optional(out, nid, name, value)
    for key in stamps:
        if value[key] is not None and _parse_aware(value[key]) is None:
            out.error(name, nid, key, f"{name}.{key} is not a timestamp with an offset")
    return True


def _check_node(out: _Checker, index: int, node: Any, counters: dict) -> str | None:
    """Check one node's fields; return its id when it has a usable one."""
    if not isinstance(node, dict):
        out.error("node", f"nodes[{index}]", "", "a node must be a mapping")
        return None
    raw_id = node.get("id")
    nid = raw_id if isinstance(raw_id, str) else f"nodes[{index}]"
    missing = [key for key in NODE_KEYS if key not in node]
    extra = [str(key) for key in node if key not in NODE_KEYS]
    for key in missing:
        out.error("missing_key", nid, key, f"missing key {key}")
    for key in extra:
        out.error("unknown_key", nid, key, f"unknown key {key!r}")
    match = ID_RE.match(raw_id) if isinstance(raw_id, str) else None
    kind = node.get("type")
    if kind not in TYPE_PREFIX:
        out.error("type", nid, "", f"type must be one of {', '.join(TYPE_PREFIX)}")
    if match is None:
        out.error("id", nid, "", "id must be ADR-NNNN, STORY-NNNN or CANON-NNNN")
    else:
        prefix, number = match.group(1), int(match.group(2))
        if kind in TYPE_PREFIX and TYPE_PREFIX[kind] != prefix:
            out.error("id", nid, "", f"a {kind} node's id must start with {TYPE_PREFIX[kind]}-")
        counter = counters.get(prefix) if isinstance(counters, dict) else None
        if isinstance(counter, int) and number > counter:
            out.error("id_counter", nid, "", f"id is above id_counters.{prefix} ({counter})")
    if node.get("status") not in STATUSES:
        out.error("status", nid, "", f"status must be one of {', '.join(STATUSES)}")
    if node.get("origin") not in ORIGINS:
        out.error("origin", nid, "", f"origin must be one of {', '.join(ORIGINS)}")
    title = node.get("title")
    if not isinstance(title, str) or not title.strip() or CONTROL_RE.search(title):
        out.error("title", nid, "", "title must be a non-empty single line")
    if node.get("context") is not None and not isinstance(node.get("context"), str):
        out.error("context", nid, "", "context must be null or a string")
    if not isinstance(node.get("content_sha256"), str) or not SHA_RE.match(node["content_sha256"]):
        out.error("content_sha256", nid, "", "content_sha256 must be a lowercase sha256")
    _check_lists(out, nid, node)
    if not isinstance(node.get("stale"), bool):
        out.error("stale", nid, "", "stale must be a boolean")
    if node.get("stale_reason") is not None and not isinstance(node.get("stale_reason"), str):
        out.error("stale_reason", nid, "", "stale_reason must be null or a string")
    if node.get("legacy") is not None and not isinstance(node.get("legacy"), dict):
        out.error("legacy", nid, "", "legacy must be null or a mapping")
    _check_record(out, nid, "provenance", node.get("provenance"), PROVENANCE_KEYS, ("created_at",))
    _check_approval(out, nid, node)
    _check_history(out, nid, node)
    return raw_id if match is not None else None


def _check_approval(out: _Checker, nid: str, node: dict) -> None:
    approval = node.get("approval")
    if approval is None:
        if node.get("status") == "CANON":
            out.error("approval", nid, "", "a CANON node needs an approval record")
        return
    if not _check_record(
        out, nid, "approval", approval, APPROVAL_KEYS, ("approved_at",), OPTIONAL_RECORD_KEYS
    ):
        return
    if approval["method"] not in METHODS:
        out.error("approval", nid, "method", f"approval.method must be one of {', '.join(METHODS)}")
    if not isinstance(approval["nonce"], str) or not approval["nonce"]:
        out.error("approval", nid, "nonce", "approval.nonce is missing")
    for key in ("approved_by", "warrant"):
        if not isinstance(approval[key], str) or not approval[key].strip():
            out.error("approval", nid, key, f"approval.{key} is missing")
    if isinstance(approval["warrant"], str) and approval["warrant_sha256"] != _sha_text(
        approval["warrant"]
    ):
        out.error("approval", nid, "warrant_sha256", "approval.warrant_sha256 does not match")
    if node.get("status") == "CANON" and approval["content_sha256"] != node.get("content_sha256"):
        out.error("approval", nid, "content_sha256", "approval.content_sha256 != content_sha256")


def _check_history(out: _Checker, nid: str, node: dict) -> None:
    history = node.get("history")
    if not isinstance(history, list):
        out.error("history", nid, "", "history must be a list")
        return
    for position, entry in enumerate(history):
        name = f"history[{position}]"
        reviewed = isinstance(entry, dict) and "review" in entry  # written by apply-review
        keys = (*HISTORY_KEYS, "review") if reviewed else HISTORY_KEYS
        if not _check_record(out, nid, name, entry, keys, ("at",), OPTIONAL_RECORD_KEYS):
            continue
        if reviewed:
            review = entry["review"]
            if (
                not isinstance(review, dict)
                or set(review) != set(REVIEW_RECORD_KEYS)
                or not all(isinstance(value, str) and value for value in review.values())
                or review["warrant_source"] not in WARRANT_SOURCES
            ):
                out.error(
                    "history",
                    nid,
                    name,
                    f"{name}.review must map exactly {', '.join(REVIEW_RECORD_KEYS)}, with "
                    f"warrant_source one of {', '.join(WARRANT_SOURCES)}",
                )
        if entry["to"] not in STATUSES or (
            entry["from"] is not None and entry["from"] not in STATUSES
        ):
            out.error("history", nid, name, f"{name} from/to must be statuses")
    last = history[-1] if history else None
    if isinstance(last, dict) and last.get("to") != node.get("status"):
        out.error("history", nid, "", "the last history entry does not end in the node's status")


def _check_pointer(out: _Checker, top: Path, nid: str, node: dict) -> None:
    pointer = node.get("pointer")
    rel = pointer.get("path") if isinstance(pointer, dict) else None
    if not isinstance(pointer, dict) or set(pointer) != {"path"}:
        out.error("pointer", nid, "", "pointer must map exactly path")
    problem = _pointer_problem(rel)
    if problem is not None:
        out.error("pointer_outside_lore", nid, str(rel), f"pointer {rel!r} {problem}")
        return
    expected = _location_problem(node, rel)
    if expected is not None:
        out.error("pointer_location", nid, rel, f"pointer {rel} must be {expected}")
    state, sha = _file_state(top, rel)
    if state == "pointer_symlink":
        out.error(state, nid, rel, f"pointer {rel} is or passes through a symlink")
    elif state == "pointer_missing":
        out.error(state, nid, rel, f"pointer {rel} does not exist")
    elif sha != node.get("content_sha256"):
        if node.get("status") == "CANON":
            out.warning(
                "content_changed_since_approval",
                nid,
                rel,
                f"{rel} changed since approval (sha mismatch)",
            )
        else:
            out.warning(
                "content_sha_mismatch",
                nid,
                rel,
                f"content_sha256 does not match {rel} (PROPOSED: run `hyper_lore.py sync`)",
            )


def _check_canon_file(out: _Checker, top: Path, nid: str, node: dict) -> None:
    """A CANON node needs lore/canon/<ID>.md (R8); a decision's copy must keep its sha."""
    if node.get("status") != "CANON":
        return
    rel = _canon_rel(nid)
    state, sha = _file_state(top, rel)
    if state == "pointer_symlink":
        out.error("canon_file_symlink", nid, rel, f"{rel} is or passes through a symlink")
    elif state == "pointer_missing":
        out.error("canon_file_missing", nid, rel, f"CANON node without its canon file {rel}")
    elif node.get("type") != "canon" and sha != node.get("content_sha256"):
        out.warning("content_changed_since_approval", nid, rel, f"{rel} changed since approval")


def validate_graph(
    data: dict, top: Path, ledger: LedgerView | None = None, tree: TreeView | None = None
) -> Report:
    """Check a graph's schema, references, pointers, canon files and anchors (writes nothing)."""
    ledger = read_ledger_view(top) if ledger is None else ledger
    tree = TreeView(top) if tree is None else tree
    out = _Checker()
    _check_top(out, data)
    counters = data.get("id_counters")
    raw_nodes = data.get("nodes") if isinstance(data.get("nodes"), list) else []
    seen: dict[str, dict] = {}
    for index, node in enumerate(raw_nodes):
        nid = _check_node(out, index, node, counters if isinstance(counters, dict) else {})
        if nid is None:
            continue
        if nid in seen:
            out.error("duplicate_id", nid, "", f"id {nid} appears more than once")
            continue
        seen[nid] = node
    review: list[tuple[str, list[str]]] = []
    anchors_seen = False
    for nid, node in seen.items():
        _check_pointer(out, top, nid, node)
        _check_canon_file(out, top, nid, node)
        for key in ("relates_to", "supersedes"):
            for target in _id_list(node.get(key)):
                if target == nid:
                    out.error(key, nid, target, f"{key} names the node itself")
                elif target not in seen:
                    out.warning(
                        f"{key}_dangling", nid, target, f"{key} names unknown node {target}"
                    )
        target = node.get("superseded_by")
        if node.get("status") == "SUPERSEDED":
            if not isinstance(target, str) or target not in seen:
                out.error("superseded_by", nid, "", "a SUPERSEDED node needs superseded_by")
        elif target is not None:
            out.error("superseded_by", nid, "", "superseded_by is set on a node not SUPERSEDED")
        if (
            LORE_CONSOLIDATE
            and node.get("status") == "PROPOSED"
            and node.get("context") == "consolidation"
        ):  # a draft may be mid-edit: a warning, never an error
            for problem in consolidated_problems(data, node, top):
                out.warning("consolidation_invalid", nid, "", problem)
        anchors_seen = anchors_seen or bool(_anchor_list(node, "anchors", "components"))
        for rule, detail, message in anchor_causes(node, ledger, tree):
            if rule == "anchor_unknown":
                out.error(rule, nid, detail, message)
            elif node.get("status") in LIVE:
                out.warning(rule, nid, detail, message)
        if node.get("status") == "CANON":
            reasons = list(
                dict.fromkeys(
                    (
                        [str(node.get("stale_reason") or "stale")]
                        if node.get("stale") is True
                        else []
                    )
                    + stale_causes(node, top, ledger, tree)
                )
            )
            if reasons:
                review.append((nid, reasons))
    if ledger.problem is not None and anchors_seen:
        out.warning("ledger_unavailable", "", "", f"{ledger.problem}; component anchors unchecked")
    return Report(_sorted_findings(out.findings), sorted(review))


def _sorted_findings(findings: list[Finding]) -> list[Finding]:
    """Return findings errors first, then by node, rule, detail and message."""
    return sorted(
        findings, key=lambda f: (f.severity != "error", f.node, f.rule, f.detail, f.message)
    )


def _errors(report: Report) -> list[Finding]:
    return [finding for finding in report.findings if finding.severity == "error"]


def _invariant_problems(
    before: dict | None, after: dict, renamed: dict[str, str] | None = None
) -> list[str]:
    """Return the immutability rules a write breaks: deleted nodes, ids, history, counters.

    renamed maps an old id to its new id (renumber); that node is checked under its new id.
    """
    if before is None:
        return []
    problems = []
    after_index = node_map(after)
    renamed = renamed or {}
    for nid, old in node_map(before).items():
        new = after_index.get(renamed.get(nid, nid))
        if new is None:
            problems.append(f"node {nid} would be deleted (nodes are never deleted)")
            continue
        if new.get("type") != old.get("type"):
            problems.append(f"node {nid} would change type")
        old_history, new_history = old.get("history"), new.get("history")
        if isinstance(old_history, list) and (
            not isinstance(new_history, list) or new_history[: len(old_history)] != old_history
        ):
            problems.append(f"node {nid}: history is append-only")
    old_counters, new_counters = before.get("id_counters"), after.get("id_counters")
    if isinstance(old_counters, dict) and isinstance(new_counters, dict):
        for prefix, value in old_counters.items():
            new_value = new_counters.get(prefix)
            if isinstance(value, int) and (not isinstance(new_value, int) or new_value < value):
                problems.append(f"id_counters.{prefix} would decrease")
    return problems


# ---------------------------------------------------------------------------
# The origin gate: no user-decision node is new or changed
# ---------------------------------------------------------------------------


class _GateUnknown(Exception):
    """git cannot say what the compared rev holds; the message is the reason."""


def _unborn_head(top: Path) -> bool:
    """True inside a work tree whose HEAD names a branch that resolves to no commit."""
    inside = _git(["rev-parse", "--is-inside-work-tree"], top)
    if inside.stdout.strip() != "true":
        return False
    if _git(["symbolic-ref", "-q", "HEAD"], top).returncode != 0:
        return False
    return _git(["rev-parse", "--verify", "-q", "HEAD^{commit}"], top).returncode != 0


def _user_decisions_at(top: Path, rev: str) -> dict[str, list[dict]]:
    """Map each user-decision node id of the graph at rev to its nodes there.

    A rev without a graph holds none, and so does the default HEAD of an unborn branch.
    Every other failure raises _GateUnknown.
    """
    proc = _git(["rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}"], top)
    commit = proc.stdout.strip()
    if proc.returncode != 0 or not commit:
        if rev == "HEAD" and _unborn_head(top):
            return {}
        raise _GateUnknown(f"{rev} names no commit git can read")
    listed = _git(["ls-tree", commit, "--", GRAPH_REL], top)
    if listed.returncode != 0:
        raise _GateUnknown(f"git cannot list the tree of {rev}")
    if not listed.stdout.strip():
        return {}
    text = _git_blob(top, commit, GRAPH_REL)
    if text is None:
        raise _GateUnknown(f"git cannot read {GRAPH_REL} at {rev}")
    try:
        data = parse_graph(text, f"{rev}:{GRAPH_REL}")
    except ValidationFailed as exc:
        raise _GateUnknown(str(exc)) from None
    found: dict[str, list[dict]] = {}
    for node in nodes_of(data):
        if node.get("origin") == USER_DECISION:
            found.setdefault(str(node.get("id")), []).append(node)
    return found


def _body_sha(top: Path, node: dict) -> str | None:
    """Return the sha of the node's body file (the one sync computes), or None."""
    pointer = node.get("pointer")
    rel = pointer.get("path") if isinstance(pointer, dict) else None
    if _pointer_problem(rel) is not None:
        return None
    try:
        return _file_state(top, rel)[1]
    except OSError:
        return None


def origin_gate_findings(top: Path, data: dict, rev: str) -> list[Finding]:
    """Return one error per user-decision node of data new, changed or revived since rev."""
    allowed = _user_decisions_at(top, rev)
    refused = (
        "; no verb creates or changes a user-decision node "
        "(a person makes a decision binding with the approval verbs)"
    )
    out = _Checker()
    for node in nodes_of(data):
        if node.get("origin") != USER_DECISION:
            continue
        nid = str(node.get("id"))
        recorded = node.get("content_sha256")
        before = allowed.get(nid, [])
        dead = [old.get("status") for old in before if old.get("status") in DEAD_STATUSES]
        if not before:
            message = f"{nid} is not a user-decision node at {rev}{refused}"
        elif recorded not in [old.get("content_sha256") for old in before]:
            message = f"{nid} records another body sha than at {rev}{refused}"
        elif dead and node.get("status") in LIVE:
            message = f"user-decision node {nid} re-binds a {dead[0]} node"
        elif _body_sha(top, node) != recorded:
            message = f"{nid} has no body file matching its sha at {rev}{refused}"
        else:
            continue
        out.error("origin_gate", _printable(nid), "", _printable(message))
    return out.findings


# ---------------------------------------------------------------------------
# Locked, validated graph writes
# ---------------------------------------------------------------------------


class _Txn:
    """File effects of one graph write: undo steps on failure, follow-ups after the commit."""

    def __init__(self) -> None:
        self.undo: list[Callable[[], None]] = []
        self.after: list[Callable[[], None]] = []

    def rollback(self) -> None:
        for step in reversed(self.undo):
            with contextlib.suppress(OSError):
                step()

    def finish(self) -> None:
        for step in self.after:
            try:
                step()
            except OSError as exc:
                print(f"warning: hyper_lore.py: follow-up step failed: {exc}", file=sys.stderr)


class WriteResult(NamedTuple):
    """What a locked graph write did."""

    changed: bool
    label: str
    data: dict


def _commit(
    top: Path,
    before_text: str | None,
    before: dict | None,
    after: dict,
    renamed: dict[str, str] | None = None,
) -> bool:
    """Validate after against before and replace the graph; call with lore.lock held."""
    if before is not None and after == before:
        return False
    problems = _invariant_problems(before, after, renamed)
    if problems:
        raise ValidationFailed("refused: the write breaks the graph's invariants", problems)
    ledger, tree = read_ledger_view(top), TreeView(top)
    known = set()
    if before is not None:
        known = {f.identity for f in _errors(validate_graph(before, top, ledger, tree))}
    added = [
        f for f in _errors(validate_graph(after, top, ledger, tree)) if f.identity not in known
    ]
    if added:
        raise ValidationFailed(
            f"refused: the write would add {len(added)} error(s); nothing was written",
            [finding.line() for finding in added],
        )
    text = dump_graph(after)
    if yaml.safe_load(text) != after:
        raise ValidationFailed("refused: the dumped graph does not load back to the same data")
    _cas_write(graph_path(top), before_text, text)
    return True


def write_graph(
    top: Path,
    mutate: Callable[[dict, _Txn], str],
    *,
    create: bool = False,
    timeout: float | None = None,
    renamed: dict[str, str] | None = None,
) -> WriteResult | None:
    """Run one locked, validated, compare-and-swap write of the graph.

    mutate changes the loaded data in place, may record file effects in the _Txn, and returns
    a label. Without a graph the write returns None unless create is True (an empty graph is
    then mutated). Undo steps run when the write fails; follow-ups run after it succeeds, and
    then MAP.md and CANON.md are regenerated when lore/MAP.md exists (S05b).
    """
    txn = _Txn()
    with lore_lock(top, timeout):
        before_text, before = read_graph(top)
        if before is None and not create:
            return None
        after = copy.deepcopy(before) if before is not None else empty_graph()
        try:
            label = mutate(after, txn)
            changed = _commit(top, before_text, before, after, renamed)
        except BaseException:
            txn.rollback()
            raise
        txn.finish()
        if changed:
            _after_write(top, after)
    return WriteResult(changed, label, after)


# ---------------------------------------------------------------------------
# Change files (hyper_changes.py)
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def _ledger_errors() -> Iterator[None]:
    """Re-raise the ledger's errors (the mode's refusals) as this module's, keeping the code."""
    try:
        yield
    except hyper_ledger.LedgerError as exc:
        error = Refused(str(exc), list(getattr(exc, "details", ())))
        error.code = exc.code
        raise error from None


def _changes_on(top: Path) -> bool:
    """Return True when lore writes are change files here; refuse a mode that is unknown."""
    with _ledger_errors():
        return hyper_changes.lore_mode(hyper_ledger, top / hyper_ledger.LEDGER_REL)


def _reading_changes(top: Path) -> bool:
    return hyper_changes.lore_reading(hyper_ledger, top / hyper_ledger.LEDGER_REL)


def waiting_lore(top: Path, data: dict | None) -> hyper_changes.LoreWaiting | None:
    """Return what waits, for a reader of the graph data; None when change files are off."""
    if not _reading_changes(top):
        return None
    with _ledger_errors():
        return hyper_changes.lore_waiting(hyper_ledger, top, data)


def _record_change(top: Path, op: str, args: dict, at: str) -> Path | None:
    """Write args as a change file when the mode is on, else return None.

    The mode is read without the lock first, so that direct mode takes none, and again under
    the ledger lock.
    """
    ledger = top / hyper_ledger.LEDGER_REL
    if not _changes_on(top):
        return None
    with _ledger_errors(), hyper_ledger.ledger_lock(ledger):
        if not hyper_changes.lore_mode(hyper_ledger, ledger):
            return None
        return hyper_changes.record_lore(
            hyper_ledger, ledger, op, args, slice_id=os.environ.get(SLICE_ENV) or None, at=at
        )


def _own_change_path(path: str) -> bool:
    folder = hyper_changes.CHANGES_DIR
    norm = posixpath.normpath(path)
    return norm == folder or norm.startswith(f"{folder}/")


def _preview_stale(top: Path, args: dict) -> list[str]:
    """Return the records of this checkout that the mark would make stale; write nothing."""
    _, data = read_graph(top)
    return _mark_stale(copy.deepcopy(data), _stale_selector(args))


def _wait_until_landed(command: str) -> None:
    """With change files on, let a decision command run only where its commit can be landed."""
    if command not in DECISION_COMMANDS:
        return
    try:
        top = repo_top()
    except UsageError:
        return  # the command reports it
    if not _changes_on(top):
        return
    with _ledger_errors():
        why = hyper_changes.lore_refusal(hyper_ledger, top / hyper_ledger.LEDGER_REL)
    if why:
        raise Conflict(f"{command}: {why}")


# ---------------------------------------------------------------------------
# Outbox
# ---------------------------------------------------------------------------


def outbox_dir() -> Path | None:
    """Return the HACF_OUTBOX directory, or None when it is not set."""
    value = os.environ.get(OUTBOX_ENV)
    return Path(value) if value else None


def write_outbox_entry(directory: Path, op: str, args: dict) -> Path:
    """Write `{"tool": "hyper_lore", "op", "args"}` as the next numbered outbox entry.

    The format is hyper_ledger.write_outbox_entry's (`<6-digit sequence>-<op>.json`, numbered
    after every tool's entries in the directory); the name is claimed with O_EXCL, so no lock
    is taken.
    """
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"tool": OUTBOX_TOOL, "op": op, "args": args}, indent=2, sort_keys=True)
    for _ in range(10000):
        numbers = [
            int(match.group(1))
            for name in os.listdir(directory)
            if (match := hyper_ledger.OUTBOX_ENTRY_RE.match(name))
        ]
        target = directory / f"{max(numbers, default=0) + 1:06d}-{op}.json"
        try:
            fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return target
    raise Conflict(f"could not claim an outbox entry name in {directory}")


def _refuse_outbox(command: str) -> None:
    if outbox_dir() is not None:
        raise Refused(
            f"{command} is refused under {OUTBOX_ENV}: an engine phase records only propose, "
            "note and stale"
        )


# ---------------------------------------------------------------------------
# Argument normalization (shared by the CLI and apply-outbox)
# ---------------------------------------------------------------------------


def _str_list(args: dict, key: str) -> list[str]:
    value = args.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UsageError(f"{key} must be a list of strings")
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


def _components(args: dict, key: str) -> list[str]:
    items = _str_list(args, key)
    for item in items:
        if not hyper_ledger.ID_RE.match(item):
            raise UsageError(f"{key}: {item!r} is not a component id")
    return items


def _globs(args: dict, key: str) -> list[str]:
    items = _str_list(args, key)
    for item in items:
        problem = hyper_ledger.glob_problem(item)
        if problem:
            raise UsageError(f"{key}: {item!r} {problem}")
    return items


def _lore_ids(args: dict, key: str) -> list[str]:
    items = _str_list(args, key)
    for item in items:
        if not ID_RE.match(item):
            raise UsageError(f"{key}: {item!r} is not a lore id (ADR-NNNN, STORY-NNNN, CANON-NNNN)")
    return items


def _optional_line(args: dict, key: str) -> str | None:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise UsageError(f"{key} must be a string")
    return _single_line(value, key)


def normalize_propose(args: dict) -> dict:
    """Return checked propose arguments (body text, not a file path)."""
    kind = args.get("type")
    if kind not in TYPE_PREFIX:
        raise UsageError(f"--type must be one of {', '.join(TYPE_PREFIX)}")
    body = args.get("body")
    if not isinstance(body, str) or not body.strip():
        raise UsageError("the body is empty")
    symbols = _str_list(args, "anchors_symbols")
    for symbol in symbols:
        _single_line(symbol, "anchors_symbols")
    created_at = args.get("created_at")
    if created_at is not None and _parse_aware(created_at) is None:
        raise UsageError("created_at is not a timestamp with an offset")
    return {
        "type": kind,
        "title": _single_line(str(args.get("title") or ""), "--title"),
        "body": body,
        "anchors_components": _components(args, "anchors_components"),
        "anchors_files": _globs(args, "anchors_files"),
        "anchors_symbols": symbols,
        "planned_components": _components(args, "planned_components"),
        "planned_files": _globs(args, "planned_files"),
        "relates_to": _lore_ids(args, "relates_to"),
        "supersedes": _lore_ids(args, "supersedes"),
        "source": _optional_line(args, "source"),
        "context": _optional_line(args, "context"),
        "created_at": created_at,
        "run_id": _optional_line(args, "run_id"),
    }


def normalize_note(args: dict) -> dict:
    """Return checked note arguments."""
    legacy = bool(args.get("legacy"))
    source = _optional_line(args, "source")
    mission = _optional_line(args, "mission")
    if legacy == (mission is not None):
        raise UsageError("note needs exactly one of --mission <dir> or --legacy")
    if legacy and source is None:
        raise UsageError("note --legacy needs --source <MiniPRD path>")
    kind = _optional_line(args, "kind") or "field-note"
    if not KIND_RE.match(kind):
        raise UsageError(f"--kind {kind!r} must match {KIND_RE.pattern}")
    agent = _optional_line(args, "agent") or "unknown"
    slice_id = source if legacy else (_optional_line(args, "slice") or "unknown")
    for flag, value in (("--agent", agent), ("--slice", slice_id)):
        if not TOKEN_RE.match(value):
            raise UsageError(f"{flag} {value!r} must match {TOKEN_RE.pattern}")
    date = args.get("date")
    if not isinstance(date, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise UsageError("date must be YYYY-MM-DD")
    anchors = _str_list(args, "anchors")
    for anchor in anchors:
        _single_line(anchor, "--anchors")
    return {
        "legacy": legacy,
        "mission": mission,
        "source": source,
        "text": _single_line(str(args.get("text") or ""), "--text"),
        "kind": kind,
        "agent": agent,
        "slice": slice_id,
        "anchors": anchors,
        "date": date,
    }


def normalize_stale(args: dict) -> dict:
    """Return checked stale arguments."""
    nodes = _components(args, "nodes")
    files = _str_list(args, "files")
    for item in files:
        _single_line(item, "--files")
    if not nodes and not files:
        raise UsageError("stale needs --nodes or --files")
    return {
        "nodes": nodes,
        "files": files,
        "reason": _single_line(str(args.get("reason") or ""), "--reason"),
    }


NORMALIZE = {"propose": normalize_propose, "note": normalize_note, "stale": normalize_stale}


# ---------------------------------------------------------------------------
# Agent writes: propose, note, stale, resolve-anchors, sync
# ---------------------------------------------------------------------------


def slugify(title: str) -> str:
    """Return a file-name slug of a title (lowercase ASCII words joined by -)."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:SLUG_MAX].rstrip("-")


def _allocate(data: dict, prefix: str) -> str:
    """Return the next id of a prefix and raise its counter (counters never decrease)."""
    counters = data.setdefault("id_counters", {"ADR": 0, "STORY": 0, "CANON": 0})
    used = [
        int(match.group(2))
        for nid in node_map(data)
        if (match := ID_RE.match(nid)) and match.group(1) == prefix
    ]
    current = counters.get(prefix, 0)
    number = max([current if isinstance(current, int) else 0, *used]) + 1
    counters[prefix] = number
    return f"{prefix}-{number:04d}"


def _body_rel(kind: str, node_id: str, title: str) -> str:
    if kind == "canon":
        return f"{PROPOSED_DIR}/{node_id}.md"
    slug = slugify(title)
    return f"{TYPE_DIRS[kind]}/{node_id}{'-' + slug if slug else ''}.md"


def do_propose(top: Path, args: dict) -> WriteResult:
    """Add one PROPOSED node and write its body verbatim (normalized args)."""
    at = args["created_at"] or _runtime.utc_now_iso()

    def mutate(data: dict, txn: _Txn) -> str:
        kind = args["type"]
        node_id = _allocate(data, TYPE_PREFIX[kind])
        rel = _body_rel(kind, node_id, args["title"])
        _ensure_lore_dir(top, rel.rsplit("/", 1)[0])
        target = top / rel
        if os.path.lexists(target):
            raise Conflict(f"refused: {rel} already exists; nothing was written")
        _cas_write(target, None, args["body"])
        txn.undo.append(lambda: _unlink_quietly(target))
        source = args["source"]
        data["nodes"].append(
            {
                "id": node_id,
                "type": kind,
                "title": args["title"],
                "status": "PROPOSED",
                "origin": "agent",
                "context": args["context"],
                "pointer": {"path": rel},
                "content_sha256": _sha_text(args["body"]),
                "anchors": {
                    "components": args["anchors_components"],
                    "files": args["anchors_files"],
                    "symbols": args["anchors_symbols"],
                },
                "planned": {
                    "components": args["planned_components"],
                    "files": args["planned_files"],
                },
                "relates_to": args["relates_to"],
                "supersedes": args["supersedes"],
                "superseded_by": None,
                "stale": False,
                "stale_reason": None,
                "legacy": None,
                "provenance": {
                    "created_by": "agent",
                    "created_at": at,
                    "source": source,
                    "session_id": None,
                    "run_id": args["run_id"],
                },
                "approval": None,
                "history": [
                    {
                        "at": at,
                        "from": None,
                        "to": "PROPOSED",
                        "by": "agent",
                        "warrant": None,
                        "ref": source,
                    }
                ],
            }
        )
        return f"propose: {node_id} written ({rel})"

    result = write_graph(top, mutate, create=True)
    assert result is not None  # create=True always writes
    return result


def _protected_span(text: str) -> str | None:
    """Return the bytes from the protected procedure heading through the END marker line."""
    if text.startswith(PROTECTED_START):
        start = 0
    else:
        found = text.find("\n" + PROTECTED_START)
        if found < 0:
            return None
        start = found + 1
    end = text.find(PROTECTED_END, start)
    if end < 0:
        return None
    newline = text.find("\n", end)
    return text[start : len(text) if newline < 0 else newline + 1]


def _note_target(top: Path, args: dict) -> tuple[Path, str]:
    """Return (file, heading) a note goes to; refuse spec/process and missing files."""
    if args["legacy"]:
        return top / ACTIVE_CONTEXT_REL, LEGACY_NOTES_HEADING
    mission = Path(args["mission"])
    folder = (mission if mission.is_absolute() else top / mission).resolve()
    try:
        rel = folder.relative_to(top).as_posix()
    except ValueError:
        raise UsageError(f"--mission {args['mission']} is outside the repository") from None
    if rel == "spec/process" or rel.startswith("spec/process/"):
        raise Refused("notes never go to spec/process/")
    if not folder.is_dir():
        raise UsageError(f"--mission {args['mission']} is not a directory")
    return folder / "NOTES.md", NOTES_HEADING


def note_line(args: dict) -> str:
    """Return the NOTES line of normalized note arguments."""
    anchors = ", ".join(args["anchors"]) or "none"
    return (
        f"- {args['date']} [{args['kind']}] (agent:{args['agent']}, slice {args['slice']}) "
        f"{args['text']} anchors: {anchors}"
    )


def do_note(top: Path, args: dict) -> str:
    """Append one note line (normalized args) under lore.lock, compare-and-swap."""
    target, heading = _note_target(top, args)
    line = note_line(args)
    with lore_lock(top):
        # clarifying question 4: note creates the graph too, except with change files on
        if not graph_path(top).exists() and not _reading_changes(top):
            _cas_write(graph_path(top), None, dump_graph(empty_graph()))
            _after_write(top, empty_graph())
        if target.is_symlink() or not target.is_file():
            raise UsageError(
                f"{target.relative_to(top).as_posix()} does not exist or is not a regular file"
                + ("" if args["legacy"] else "; create the mission with hyper_scope.py")
            )
        text = _read_text(target)
        new = hyper_spec.append_line(text, (heading,), line)
        protected = _protected_span(text)
        if protected is not None and _protected_span(new) != protected:
            raise Refused(
                "refused: the note would change the protected v0.6.0 procedure section of "
                f"{ACTIVE_CONTEXT_REL}; nothing was written"
            )
        _cas_write(target, text, new)
    return f"note: appended to {target.relative_to(top).as_posix()}"


def _mark_stale(data: dict, select: Callable[[dict], str | None]) -> list[str]:
    """Mark each live, not yet stale node that select gives a reason for; return their ids."""
    marked = []
    for node in nodes_of(data):
        if node.get("status") not in LIVE or node.get("stale") is True:
            continue
        reason = select(node)
        if reason:
            node["stale"] = True
            node["stale_reason"] = reason
            marked.append(str(node.get("id")))
    return marked


def _stale_selector(args: dict) -> Callable[[dict], str | None]:
    nodes, files = set(args["nodes"]), args["files"]

    def select(node: dict) -> str | None:
        if nodes & set(_anchor_list(node, "anchors", "components")):
            return args["reason"]
        for anchor in _anchor_list(node, "anchors", "files"):
            if any(_files_intersect(anchor, given) for given in files):
                return args["reason"]
        return None

    return select


def do_stale(top: Path, args: dict) -> tuple[list[str], WriteResult | None]:
    """Mark the live nodes whose anchors intersect the given components or files."""
    marked: list[str] = []

    def mutate(data: dict, txn: _Txn) -> str:
        marked.extend(_mark_stale(data, _stale_selector(args)))
        return f"stale: marked {', '.join(marked)}" if marked else "stale: no change"

    return marked, write_graph(top, mutate)


def stale_from_impact(node_ids: list[str], changed_paths: list[str]) -> list[str]:
    """Mark lore anchored to an impact stale (reason `impact`); return the marked ids.

    Called by hypergraph_updater's post-impact hook. It does nothing without a graph, writes
    nothing when nothing changes, records an outbox entry under HACF_OUTBOX, and never raises:
    a failure is a warning on stderr and an empty result.
    """
    try:
        found = hyper_ledger.repo_toplevel(Path.cwd())
        top = found.resolve() if found is not None else None
        if top is None:
            return []
        outbox = outbox_dir()
        if outbox is None and _reading_changes(top):
            return _record_impact(top, node_ids, changed_paths)
        if not graph_path(top).exists():
            return []
        args = {
            "nodes": [str(item) for item in node_ids if hyper_ledger.ID_RE.match(str(item))],
            "files": [str(item) for item in changed_paths if str(item).strip()],
            "reason": "impact",
        }
        if not args["nodes"] and not args["files"]:
            return []
        if outbox is not None:
            marked = stale_candidates(node_ids, changed_paths)
            if marked:
                write_outbox_entry(outbox, "stale", args)
            return marked
        return do_stale(top, args)[0]
    except Exception as exc:  # the updater must never fail because of lore
        print(f"warning: hyper_lore.stale_from_impact: {exc}", file=sys.stderr)
        return []


def _record_impact(top: Path, node_ids: list[str], changed_paths: list[str]) -> list[str]:
    """The hook with change files on: always record the mark; return the candidates here."""
    files = [str(item) for item in changed_paths if str(item).strip()]
    args = {
        "nodes": [str(item) for item in node_ids if hyper_ledger.ID_RE.match(str(item))],
        "files": [item for item in files if not _own_change_path(item)],
        "reason": "impact",
    }
    if not args["nodes"] and not args["files"]:
        return []
    try:
        path = _record_change(top, "stale", args, _runtime.utc_now_iso())
        if path is None:  # the mode was turned off meanwhile
            return do_stale(top, args)[0]
    except Exception as exc:
        command = ["python3", ".agents/scripts/hyper_lore.py", "stale"]
        for flag in ("nodes", "files"):
            if args[flag]:
                command += [f"--{flag}", ",".join(args[flag])]
        line = shlex.join([*command, "--reason", "impact"])
        line = line if line.isprintable() else hyper_changes._printable(line)
        print(
            f"warning: hyper_lore.stale_from_impact: {exc}; record the mark with: {line}",
            file=sys.stderr,
        )
        return []
    print(f"stale: recorded as change file {path.as_posix()}", file=sys.stderr)
    try:
        return _preview_stale(top, args)
    except Exception as exc:  # the mark is recorded; only the names are missing
        print(f"warning: hyper_lore.stale_from_impact: {exc}", file=sys.stderr)
        return []


def stale_candidates(node_ids: list[str], changed_paths: list[str]) -> list[str]:
    """Return the ids stale_from_impact would mark (reason `impact`), writing nothing.

    The read-only preview: no graph gives [], and it never raises (a failure is a warning on
    stderr and an empty result).
    """
    try:
        found = hyper_ledger.repo_toplevel(Path.cwd())
        top = found.resolve() if found is not None else None
        if top is None or not graph_path(top).exists():
            return []
        args = {
            "nodes": [str(item) for item in node_ids if hyper_ledger.ID_RE.match(str(item))],
            "files": [str(item) for item in changed_paths if str(item).strip()],
            "reason": "impact",
        }
        if not args["nodes"] and not args["files"]:
            return []
        _, data = read_graph(top)
        preview = copy.deepcopy(data)
        return _mark_stale(preview, _stale_selector(args))
    except Exception as exc:  # the updater must never fail because of lore
        print(f"warning: hyper_lore.stale_candidates: {exc}", file=sys.stderr)
        return []


def do_resolve_anchors(top: Path) -> WriteResult | None:
    """Move planned components and files that now exist into anchors (idempotent)."""
    moved: list[str] = []

    def mutate(data: dict, txn: _Txn) -> str:
        ledger, tree = read_ledger_view(top), TreeView(top)
        for node in nodes_of(data):
            planned, anchors = node.get("planned"), node.get("anchors")
            if not isinstance(planned, dict) or not isinstance(anchors, dict):
                continue
            for key, exists in (
                ("components", lambda c: ledger.ids is not None and c in ledger.ids),
                ("files", tree.matches),
            ):
                items = planned.get(key)
                if not isinstance(items, list) or not isinstance(anchors.get(key), list):
                    continue
                ready = [item for item in items if isinstance(item, str) and exists(item)]
                if not ready:
                    continue
                planned[key] = [item for item in items if item not in ready]
                anchors[key] = list(dict.fromkeys([*anchors[key], *ready]))
                moved.extend(f"{node.get('id')}:{item}" for item in ready)
        return (
            f"resolve-anchors: moved {', '.join(moved)}" if moved else "resolve-anchors: no change"
        )

    return write_graph(top, mutate)


def do_sync(top: Path) -> WriteResult | None:
    """Recompute PROPOSED shas; mark CANON nodes stale for a changed body or removed anchor."""
    changes: list[str] = []

    def mutate(data: dict, txn: _Txn) -> str:
        ledger, tree = read_ledger_view(top), TreeView(top)
        for node in nodes_of(data):
            nid = str(node.get("id"))
            pointer = node.get("pointer")
            rel = pointer.get("path") if isinstance(pointer, dict) else None
            if node.get("status") == "PROPOSED" and _pointer_problem(rel) is None:
                state, sha = _file_state(top, rel)
                if state == "ok" and sha != node.get("content_sha256"):
                    node["content_sha256"] = sha
                    changes.append(f"{nid} sha")
            elif node.get("status") == "CANON" and node.get("stale") is not True:
                reasons = stale_causes(node, top, ledger, tree)
                if reasons:
                    node["stale"] = True
                    node["stale_reason"] = "; ".join(reasons)
                    changes.append(f"{nid} stale")
        return f"sync: {', '.join(changes)}" if changes else "sync: no change"

    return write_graph(top, mutate)


# ---------------------------------------------------------------------------
# Index: lore/MAP.md's generated region and lore/CANON.md (R8, R20.6, R26)
# ---------------------------------------------------------------------------


def _id_key(node_id: Any) -> tuple[str, int, str]:
    """Sort key of a lore id: its prefix, then its number; ids that do not parse sort last."""
    match = ID_RE.match(node_id) if isinstance(node_id, str) else None
    if match is None:
        return ("~", 0, str(node_id))
    return (match.group(1), int(match.group(2)), node_id)


def _by_id(nodes: list[dict]) -> list[dict]:
    return sorted(nodes, key=lambda node: _id_key(node.get("id")))


def _summary(value: Any) -> str:
    """Return text as one printable line (whitespace collapsed), capped at SUMMARY_MAX."""
    text = _printable(" ".join(str(value).split()))
    return text if len(text) <= SUMMARY_MAX else text[: SUMMARY_MAX - 3].rstrip() + "..."


def _map_entry(node: dict, note: str = "") -> str:
    """Return `- [ID](path) title` plus note; the path is relative to lore/MAP.md.

    A CANON node links to its canon file, any other node to its pointer.
    """
    nid = str(node.get("id"))
    if node.get("status") == "CANON":
        rel = _canon_rel(nid)
    else:
        pointer = node.get("pointer")
        rel = pointer.get("path") if isinstance(pointer, dict) else None
    label = nid
    if _pointer_problem(rel) is None:
        target = rel[len("lore/") :]
        label = f"[{nid}]({target if LINK_SAFE_RE.match(target) else f'<{target}>'})"
    return f"- {label} {_summary(node.get('title'))}{note}"


def _rejection(node: dict) -> tuple[datetime | None, Any]:
    """Return (time, warrant) of the history entry that last moved a node to REJECTED."""
    history = node.get("history")
    for entry in reversed(history if isinstance(history, list) else []):
        if isinstance(entry, dict) and entry.get("to") == "REJECTED":
            return _parse_aware(entry.get("at")), entry.get("warrant")
    return None, None


def map_rows(data: dict) -> list[str]:
    """Return the lines of MAP.md's generated region; they depend on the graph alone."""
    nodes = _by_id(nodes_of(data))

    def section(title: str, entries: list[str]) -> list[str]:
        return [f"## {title}", "", *(entries or ["- (none)"]), ""]

    canon = [
        _map_entry(n, " (stale; still binding)" if n.get("stale") is True else "")
        for n in nodes
        if n.get("status") == "CANON"
    ]
    proposed = [
        _map_entry(n, f" ({n.get('type')}{'; binding: user decision' if binding(n) else ''})")
        for n in nodes
        if n.get("status") == "PROPOSED" and n.get("type") != "story"
    ]
    stale = [
        _map_entry(n, f" ({n.get('status')}): {_summary(n.get('stale_reason') or 'stale')}")
        for n in nodes
        if n.get("status") in LIVE and n.get("stale") is True
    ]
    buried = [
        _map_entry(
            n,
            f" (SUPERSEDED by {n.get('superseded_by')})"
            if n.get("status") == "SUPERSEDED"
            else " (RETIRED)",
        )
        for n in nodes
        if n.get("status") in ("SUPERSEDED", "RETIRED")
    ]
    rejected = sorted(
        (n for n in nodes if n.get("status") == "REJECTED"),
        key=lambda n: (_rejection(n)[0] or EPOCH, _id_key(n.get("id"))),
        reverse=True,
    )[:GRAVEYARD_CAP]
    for node in rejected:
        at, warrant = _rejection(node)
        day = at.date().isoformat() if at is not None else "date unknown"
        said = _summary(warrant) if isinstance(warrant, str) and warrant.strip() else "(none)"
        buried.append(_map_entry(node, f" (REJECTED {day}) warrant: {said}"))
    stories = [
        _map_entry(n) for n in nodes if n.get("type") == "story" and n.get("status") == "PROPOSED"
    ]
    return [
        GENERATED_NOTE,
        "",
        *section("Canon", canon),
        *section("Proposed", proposed),
        *section("Stale", stale),
        *section("Graveyard", buried),
        FULL_LIST_LINE,
        "",
        *section("Stories", stories),
        "## Where things live",
        "",
        *WHERE_THINGS_LIVE,
    ]


def render_map(text: str | None, data: dict) -> str:
    """Return MAP.md text with its generated region rebuilt from data (bytes outside kept).

    text None (no MAP.md yet) starts from MAP_INTRO. Bad HACF markers are a Conflict (exit 5).
    """
    base = MAP_INTRO if text is None else text
    try:
        return hyper_scope.set_generated_region(base, MAP_REGION, map_rows(data))
    except hyper_spec.SpecError as exc:
        raise Conflict(f"{MAP_REL}: {exc}; nothing was written") from None


def canon_md_text(data: dict, read_canon: Callable[[str], str]) -> str:
    """Return CANON.md: each CANON node's canon file between its lore markers, in id order."""
    parts = []
    for node in _by_id([n for n in nodes_of(data) if n.get("status") == "CANON"]):
        nid = str(node.get("id"))
        body = read_canon(nid)
        tail = "" if not body or body.endswith("\n") else "\n"
        parts.append(f"<!-- lore:{nid} -->\n{body}{tail}<!-- /lore:{nid} -->\n")
    return "".join(parts)


def _canon_reader(top: Path) -> Callable[[str], str]:
    """Return a reader of `lore/canon/<ID>.md` in the work tree (a missing file is refused)."""

    def read(node_id: str) -> str:
        rel = _canon_rel(node_id)
        if _file_state(top, rel)[0] != "ok":
            raise ValidationFailed(
                f"CANON node {node_id} has no canon file {rel} (R8); nothing was written"
            )
        return _read_text(top / rel)

    return read


def canon_marker_problems(text: str) -> list[str]:
    """Return why CANON.md's `<!-- lore:ID -->` markers are not unique and balanced."""
    problems, seen, open_id = [], set(), None
    for number, line in enumerate(text.split("\n"), start=1):
        match = CANON_MARK_RE.match(line.rstrip("\r"))
        if match is None:
            continue
        closing, nid = match.group(1) == "/", match.group(2)
        if not closing:
            if open_id is not None:
                problems.append(f"line {number}: lore:{nid} opens inside lore:{open_id}")
            elif nid in seen:
                problems.append(f"line {number}: lore:{nid} appears more than once")
            seen.add(nid)
            open_id = nid
        elif open_id != nid:
            problems.append(f"line {number}: /lore:{nid} closes no open lore:{nid}")
        else:
            open_id = None
    if open_id is not None:
        problems.append(f"lore:{open_id} is never closed")
    return problems


def _flag_needs_index(top: Path) -> None:
    """Touch `.agents/state/lore/needs-index`; validate fails until index succeeds."""
    path = top / NEEDS_INDEX_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def _regenerate(top: Path, data: dict) -> list[str]:
    """Write MAP.md's region and CANON.md from data where they differ; call with lore.lock held.

    Both files are rendered before either is written, so a refusal writes nothing. A missing
    MAP.md is created from MAP_INTRO. needs-index is cleared. Returns the written paths.
    """
    for rel in (MAP_REL, CANON_MD_REL):
        link = _symlink_in(top, rel)
        if link is not None:
            raise Refused(f"{link} is a symlink; hyper_lore.py writes only regular files")
    old_map = _read_optional(top / MAP_REL)
    old_canon = _read_optional(top / CANON_MD_REL)
    new_map = render_map(old_map, data)
    new_canon = canon_md_text(data, _canon_reader(top))
    _ensure_lore_dir(top, "lore")
    written = []
    for rel, old, new in ((MAP_REL, old_map, new_map), (CANON_MD_REL, old_canon, new_canon)):
        if new != old:
            _cas_write(top / rel, old, new)
            written.append(rel)
    _unlink_quietly(top / NEEDS_INDEX_REL)
    return written


def _after_write(top: Path, data: dict) -> None:
    """Regenerate MAP.md and CANON.md after a graph write when lore/MAP.md exists (lock held).

    A failure does not undo the write; it touches needs-index so validate reports it until
    `index` succeeds.
    """
    if not os.path.lexists(top / MAP_REL):
        return
    try:
        _regenerate(top, data)
    except (LoreError, OSError) as exc:
        with contextlib.suppress(OSError):
            _flag_needs_index(top)
        print(
            f"warning: hyper_lore.py: lore/MAP.md and lore/CANON.md were not regenerated "
            f"({exc}); {INDEX_HINT}",
            file=sys.stderr,
        )


def do_index(top: Path) -> str:
    """Regenerate MAP.md's region (creating MAP.md) and CANON.md, then run resolve-anchors.

    The files are written first, so resolve-anchors sees them; when it moves an anchor the
    graph write regenerates them again, with the same bytes (the region ignores anchors).
    """
    with lore_lock(top):
        _, data = read_graph(top)
        if data is None:
            return f"index: {NO_GRAPH}"
        written = _regenerate(top, data)
    parts = [f"index: wrote {', '.join(written)}" if written else "index: no change"]
    resolved = do_resolve_anchors(top)
    if resolved is not None and resolved.changed:
        parts.append(resolved.label)
    return "; ".join(parts)


def do_init(top: Path) -> str:
    """Create the empty graph, lore/MAP.md and lore/CANON.md; refuse when a graph exists (R49).

    Holding lore.lock: any lore_hypergraph.yml (os.path.lexists: a graph, an empty or
    unparsable file, a symlink) exits 4 with nothing written. Otherwise the empty hacf.lore/v1
    graph is written compare-and-swap and both index files are generated in the same hold.
    The check also runs before the lock, which creates `.agents/state/`, so a refusal of an
    existing graph creates nothing.
    """
    path = graph_path(top)
    refusal = f"{path} already exists; init never overwrites a lore graph"
    if os.path.lexists(path):
        raise Refused(refusal)
    with lore_lock(top):
        if os.path.lexists(path):
            raise Refused(refusal)
        for rel in (MAP_REL, CANON_MD_REL):  # refuse before the graph is written
            link = _symlink_in(top, rel)
            if link is not None:
                raise Refused(f"{link} is a symlink; hyper_lore.py writes only regular files")
        data = empty_graph()
        _cas_write(path, None, dump_graph(data))
        written = [GRAPH_REL, *_regenerate(top, data)]
    return f"init: wrote {', '.join(written)}"


def index_findings(top: Path, data: dict) -> list[Finding]:
    """Return validate's index errors: stale MAP.md region or CANON.md, markers, needs-index."""
    out = _Checker()
    if os.path.lexists(top / NEEDS_INDEX_REL):
        out.error(
            "needs_index",
            "",
            NEEDS_INDEX_REL,
            f"{NEEDS_INDEX_REL} is set (a merge could not regenerate the lore index); {INDEX_HINT}",
        )
    active = os.path.lexists(top / MAP_REL)
    for rel, rule in ((MAP_REL, "map"), (CANON_MD_REL, "canon_md")):
        present = os.path.lexists(top / rel)
        if not present:
            if active and rel == CANON_MD_REL:
                out.error("canon_md_missing", "", rel, f"{rel} is missing; {INDEX_HINT}")
            continue
        if _symlink_in(top, rel) is not None or not (top / rel).is_file():
            out.error(f"{rule}_symlink", "", rel, f"{rel} must be a regular file, not a symlink")
            continue
        try:
            text = _read_text(top / rel)
        except UsageError as exc:
            out.error(f"{rule}_unreadable", "", rel, str(exc))
            continue
        if rel == MAP_REL:
            try:
                expected = render_map(text, data)
            except Conflict as exc:
                out.error("map_markers", "", rel, str(exc).replace("; nothing was written", ""))
                continue
            if expected != text:
                out.error(
                    "map_stale",
                    "",
                    rel,
                    f"{rel}'s generated region differs from what index builds; {INDEX_HINT}",
                )
            continue
        for problem in canon_marker_problems(text):
            out.error("canon_md_markers", "", problem, f"{rel}: {problem}")
        try:
            expected = canon_md_text(data, _canon_reader(top))
        except LoreError:
            continue  # validate_graph reports the CANON node without its canon file
        if expected != text:
            out.error(
                "canon_md_stale", "", rel, f"{rel} differs from what index builds; {INDEX_HINT}"
            )
    return out.findings


# ---------------------------------------------------------------------------
# Gate: pending records, tickets, TTY confirmation and the gated verbs
# ---------------------------------------------------------------------------


def _pending_dir(top: Path) -> Path:
    return top / PENDING_REL


def _load_json(path: Path) -> Any:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _pending_valid(record: Any) -> bool:
    return (
        isinstance(record, dict)
        and record.get("schema") == PENDING_SCHEMA
        and isinstance(record.get("id"), str)
        and isinstance(record.get("nonce"), str)
        and isinstance(record.get("content_sha256"), str)
        and _parse_aware(record.get("created_at")) is not None
        and _parse_aware(record.get("expires_at")) is not None
    )


def _live_pending(top: Path, now: datetime) -> dict[str, dict]:
    """Return the unexpired pending records by id; delete expired and unreadable ones."""
    directory = _pending_dir(top)
    if not directory.is_dir():
        return {}
    live = {}
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json"):
            continue
        path = directory / name
        record = _load_json(path)
        if not _pending_valid(record) or _parse_aware(record["expires_at"]) <= now:
            _unlink_quietly(path)
            continue
        live[record["id"]] = record
    return live


def _body_of(top: Path, node: dict) -> tuple[str, str]:
    """Return (pointer path, body text) of a node; refuse an unusable pointer."""
    pointer = node.get("pointer")
    rel = pointer.get("path") if isinstance(pointer, dict) else None
    problem = _pointer_problem(rel)
    if problem is not None:
        raise Refused(f"{node.get('id')}: pointer {rel!r} {problem}")
    state, _ = _file_state(top, rel)
    if state != "ok":
        raise Refused(f"{node.get('id')}: pointer {rel} is missing or a symlink")
    return rel, _read_text(top / rel)


CONSOLIDATION_HEADING = "## Supersedes and carries forward"
CONSOLIDATION_HEADER = "| member | status at draft | carried forward as | dropped (why) |"
_TABLE_RULE = re.compile(r"^\|[\s:|-]+\|?$")


def _table_members(body: str) -> list[str] | None:
    """Return the member column of the carry-forward table, or None when there is no such table."""
    lines = [line.strip() for line in body.splitlines()]
    if CONSOLIDATION_HEADING not in lines:
        return None
    section: list[str] = []
    for line in lines[lines.index(CONSOLIDATION_HEADING) + 1 :]:
        if re.match(r"#{1,2} ", line):
            break
        section.append(line)
    if CONSOLIDATION_HEADER not in section:
        return None
    rest = section[section.index(CONSOLIDATION_HEADER) + 1 :]
    if not rest or not _TABLE_RULE.match(rest[0]):
        return None
    members = []
    for line in rest[1:]:
        if not line.startswith("|"):
            break
        members.append(line.strip("|").split("|")[0].strip())
    return members


def claims_consolidation(top: Path, node: dict) -> bool:
    """Say whether a node presents itself as consolidated (its context or its table heading)."""
    if node.get("context") == "consolidation":
        return True
    try:
        _, body = _body_of(top, node)
    except (LoreError, OSError, UnicodeDecodeError):
        return False
    return CONSOLIDATION_HEADING in (line.strip() for line in body.splitlines())


def consolidated_problems(data: dict, node: dict, top: Path) -> list[str]:
    """Return why a node is not a structurally valid consolidated node (E1); [] means valid.

    Pure: it reads the graph and the node's body and writes nothing. It does not look at
    LORE_CONSOLIDATE; the callers do.
    """
    nid = node.get("id")
    index = node_map(data)
    kind = node.get("type")
    out: list[str] = []
    if kind not in ("decision", "story"):
        out.append(f"{nid}: type is {kind}, not decision or story")
    if node.get("status") != "PROPOSED":
        out.append(f"{nid}: status is {node.get('status')}, not PROPOSED")
    if node.get("origin") != "agent":
        out.append(f"{nid}: origin is {node.get('origin')}, not agent")
    if node.get("context") != "consolidation":
        out.append(f"{nid}: context is {node.get('context')}, not consolidation")
    members = _id_list(node.get("supersedes"))
    if not members:
        out.append(f"{nid}: supersedes is empty")
    elif len(set(members)) != len(members):
        out.append(f"{nid}: supersedes names a member twice")
    try:
        _, body = _body_of(top, node)
    except (LoreError, OSError, UnicodeDecodeError):
        out.append(f"{nid}: its body cannot be read, so its table cannot be checked")
    else:
        rows = _table_members(body)
        if rows is None:
            out.append(
                f"{nid}: its body has no '{CONSOLIDATION_HEADING}' table with the header "
                f"{CONSOLIDATION_HEADER}"
            )
        else:
            if len(set(rows)) != len(rows):
                out.append(f"{nid}: the table lists a member twice")
            out += [
                f"{nid}: table member {m} is not in supersedes"
                for m in sorted(set(rows) - set(members))
            ]
            out += [
                f"{nid}: supersedes {m} is missing from the table"
                for m in sorted(set(members) - set(rows))
            ]
    for member in dict.fromkeys(members):
        target = index.get(member)
        if target is None:
            out.append(f"{nid}: member {member} does not exist")
            continue
        if target.get("status") not in LIVE:
            out.append(f"{nid}: member {member} is {target.get('status')}, not live")
        if target.get("origin") == "user-decision":
            out.append(f"{nid}: member {member} is a user decision (never consolidated)")
        if target.get("type") != kind:
            out.append(f"{nid}: member {member} is type {target.get('type')}, not {kind}")
        out += [
            f"{nid}: member {member} is already in {other.get('id')}, another consolidated node"
            for other in nodes_of(data)
            if other.get("id") != nid
            and other.get("context") == "consolidation"
            and other.get("status") in LIVE
            and member in _id_list(other.get("supersedes"))
        ]
    return out


def affects(data: dict, node: dict, top: Path | None = None) -> dict[str, list[str]]:
    """Return the ids an approval request names: supersedes, retires and reanchors (R23.3).

    With LORE_CONSOLIDATE on and top given, a node that passes E1 supersedes every listed member
    (PROPOSED and CANON); every other node supersedes its CANON targets only.
    """
    index = node_map(data)
    listed = _id_list(node.get("supersedes"))
    if (
        LORE_CONSOLIDATE
        and top is not None
        and node.get("context") == "consolidation"
        and not consolidated_problems(data, node, top)
    ):
        supersedes = listed
    else:
        supersedes = [t for t in listed if index.get(t, {}).get("status") == "CANON"]
    retires = [node["id"]] if node.get("status") == "CANON" else []
    return {"supersedes": supersedes, "retires": retires, "reanchors": []}


def _gate_node(top: Path, node_id: str) -> tuple[dict, dict]:
    """Return (graph, node) for a gated command; refuse a bad id or a missing node."""
    if not ID_RE.match(node_id):
        raise Refused(f"{node_id!r} is not one lore id (ADR-NNNN, STORY-NNNN or CANON-NNNN)")
    _, data = read_graph(top)
    if data is None:
        raise Refused(NO_GRAPH)
    node = node_map(data).get(node_id)
    if node is None:
        raise Refused(f"no lore node {node_id}")
    return data, node


def _refuse_modes(command: str) -> None:
    if os.environ.get(AUTONOMOUS_ENV, "") not in ("", "0"):
        raise Refused(f"{command} is refused under {AUTONOMOUS_ENV}=1 (R7)")
    _refuse_outbox(command)


def _warrant_problem(text: str, node: dict) -> str | None:
    """Why a warrant or draft only names the node (title, "Approved: <id> ...", the example)."""
    flat = " ".join(text.split()).casefold()
    if re.match(rf"approved:\s*{re.escape(str(node.get('id')))}\b", text, re.IGNORECASE):
        return NAMES_NODE
    if flat == " ".join(_example_warrant(node).split()).casefold():
        return NAMES_NODE
    return None


def _read_draft(path: str, node: dict) -> str:
    """Return the frozen draft: one stripped sentence of 1-200 characters that says why."""
    try:
        text = Path(path).read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"--draft-file {path} is not a readable UTF-8 file ({exc})") from None
    problem = _draft_problem(text, node)
    if problem:
        raise UsageError(problem)
    return text


def _draft_problem(text: str, node: dict) -> str | None:
    """Why a draft breaks slice 08's rules (one sentence, 1-200 characters, says why), or None."""
    if not text or len(text) > DRAFT_MAX or "\n" in text or "\r" in text:
        return DRAFT_SHAPE
    if (
        " ".join(text.split()).casefold()
        == " ".join(str(node.get("title") or "").split()).casefold()
    ):
        return "refused: the draft equals the node's title; it must say why"
    if _warrant_problem(text, node):
        return "refused: the draft names the node, not why it should be CANON"
    return None


def do_approval_request(
    top: Path, node_id: str, draft_file: str | None = None, supersede_by: str | None = None
) -> tuple[dict, str, str]:
    """Write the pending record of one node; return (record, pointer path, body).

    With supersede_by the request is for `supersede` only: it binds the successor (MR 2).
    """
    _refuse_modes("approval-request")
    if draft_file is not None and not LORE_DRAFT_WARRANT:
        raise UsageError(DRAFT_OFF)
    data, node = _gate_node(top, node_id)
    allowed = ("PROPOSED", "CANON", "REJECTED") + (("SUPERSEDED",) if LORE_CONSOLIDATE else ())
    if supersede_by is not None:
        _check_successor(data, node, supersede_by)
    elif node.get("status") not in allowed:
        raise Refused(f"{node_id} is {node.get('status')}; no gated verb applies to it")
    with lore_lock(top):
        now = _now()
        pending = _live_pending(top, now)
        if pending:
            other = sorted(pending)[0]
            raise Refused(
                f"refused: an approval request is pending for {other} (expires "
                f"{pending[other]['expires_at']}); cancel it with `hyper_lore.py approval-cancel "
                f"{other}`"
            )
        data, node = _gate_node(top, node_id)
        if supersede_by is not None:
            _check_successor(data, node, supersede_by)
        rel, body = _body_of(top, node)
        bound = None
        if supersede_by is not None:
            bound = _bind_targets(top, data, [supersede_by])
        elif (
            LORE_CONSOLIDATE
            and node.get("status") == "PROPOSED"
            and claims_consolidation(top, node)
        ):
            problems = consolidated_problems(data, node, top)
            if problems:
                raise Refused("\n".join(f"refused: {line}" for line in problems))
            bound = _bind_targets(top, data, affects(data, node, top)["supersedes"])
        record = {
            "schema": PENDING_SCHEMA,
            "id": node_id,
            "title": node.get("title"),
            "content_sha256": _sha_text(body),
            "nonce": secrets.token_hex(16),
            "created_at": now.isoformat(),
            "expires_at": (now + PENDING_TTL).isoformat(),
            "affects": affects(data, node, top),
        }
        if supersede_by is None and node.get("status") == "PROPOSED":
            successor = canon_successor(data, node)
            if successor is not None:  # MR 6: approving it gives it this back-link
                record["affects"]["superseded_by_canon"] = [successor]
        if supersede_by is not None:
            record["supersede_by"] = supersede_by
        if bound is not None:
            record["affects_bound"] = bound
        if draft_file is not None:
            draft = _read_draft(draft_file, node)
            record["draft"] = draft
            record["draft_sha256"] = _sha_text(draft)
        directory = _pending_dir(top)
        directory.mkdir(parents=True, exist_ok=True)
        _cas_write(directory / f"{node_id}.json", None, json.dumps(record, indent=2) + "\n")
    return record, rel, body


def _bind_targets(top: Path, data: dict, targets: list[str]) -> dict[str, dict[str, str]]:
    """Return {id: {status, sha}} of each target's status and body sha256, as the request saw it."""
    index = node_map(data)
    bound = {}
    for target in targets:
        _, body = _body_of(top, index[target])
        bound[target] = {"status": index[target].get("status"), "sha": _sha_text(body)}
    return bound


def canon_successor(data: dict, node: dict) -> str | None:
    """Return the first CANON node, in id order, whose supersedes lists node (MR 6), else None.

    A user decision has none: it is never superseded as a side effect of its approval (E3). Nor
    is a Y the node was reopened from: its history holds a SUPERSEDED -> PROPOSED reopen after a
    supersession by that Y, the person's own choice to bring it back (lead ruling P332).
    """
    if node.get("origin") == "user-decision":
        return None
    reopened = _reopened_from(node)
    listers = [
        other["id"]
        for other in nodes_of(data)
        if isinstance(other.get("id"), str)
        and other.get("id") != node.get("id")
        and other.get("id") not in reopened
        and other.get("status") == "CANON"
        and node.get("id") in _id_list(other.get("supersedes"))
    ]
    return min(listers, key=_id_key) if listers else None


def _superseded_by_in(entry: dict) -> str | None:
    """Return the successor a history entry into SUPERSEDED names in its ref, else None.

    The ref is the successor's id (approve's target move), `... (by <Y>)` (supersede) or
    `... (already superseded by <Y>)` (the back-link at approve).
    """
    ref = entry.get("ref")
    if entry.get("to") != "SUPERSEDED" or not isinstance(ref, str):
        return None
    if ID_RE.match(ref):
        return ref
    match = re.search(r"\((?:already superseded )?by ([A-Z]+-\d{4,})\)$", ref)
    return match.group(1) if match else None


def _reopened_from(node: dict) -> set[str]:
    """Return every Y the node was superseded by and later reopened from (P332)."""
    history = node.get("history") if isinstance(node.get("history"), list) else []
    out: set[str] = set()
    last: str | None = None
    for entry in history:
        if not isinstance(entry, dict):
            continue
        named = _superseded_by_in(entry)
        if named is not None:
            last = named
        elif entry.get("from") == "SUPERSEDED" and entry.get("to") == "PROPOSED" and last:
            out.add(last)
            last = None
    return out


def _check_successor(data: dict, node: dict, successor: str) -> None:
    """Refuse a supersede the graph does not allow: MR 2's conditions, checked on `data`."""
    node_id = node.get("id")
    if node.get("status") not in TRANSITIONS["supersede"][0]:
        raise Refused(
            f"refused: {node_id} is {node.get('status')}; supersede needs a CANON or RETIRED node"
        )
    if node.get("origin") == "user-decision":
        raise Refused(f"refused: {node_id} is a user decision; it is never superseded (E3)")
    new = node_map(data).get(successor) if ID_RE.match(successor) else None
    if (
        new is None
        or successor == node_id
        or new.get("status") != "CANON"
        or node_id not in _id_list(new.get("supersedes"))
    ):
        raise Refused(f"refused: {successor} must be CANON and list {node_id} in supersedes")


def _check_bound_successor(top: Path, data: dict, record: dict) -> None:
    """Refuse when the successor's status or body sha differs from what the request bound."""
    successor = record["supersede_by"]
    saved = (record.get("affects_bound") or {}).get(successor)
    current = node_map(data).get(successor)

    def drift(why: str) -> Refused:
        return Refused(
            f"refused: {successor} changed since the request ({why}); nothing was written"
        )

    if current is None or not isinstance(saved, dict):
        raise drift("status")
    if current.get("status") != saved.get("status"):
        raise drift("status")
    try:
        _, body = _body_of(top, current)
    except (LoreError, OSError, UnicodeDecodeError):
        raise drift("sha") from None
    if _sha_text(body) != saved.get("sha"):
        raise drift("sha")


def _check_bound(top: Path, data: dict, node: dict, record: dict) -> None:
    """Refuse, naming the first target, when what the request bound no longer holds (E2)."""
    bound = record.get("affects_bound")
    if not isinstance(bound, dict):
        return
    index = node_map(data)
    was = list(record.get("affects", {}).get("supersedes") or [])

    def drift(target: str, why: str) -> Refused:
        return Refused(f"refused: {target} changed since the request ({why}); nothing was written")

    for target in was:
        current = index.get(target)
        saved = bound.get(target)
        if (
            current is None
            or not isinstance(saved, dict)
            or current.get("status") != saved.get("status")
        ):
            raise drift(target, "status")
        try:
            _, body = _body_of(top, current)
        except (LoreError, OSError, UnicodeDecodeError):
            raise drift(target, "sha") from None
        if _sha_text(body) != saved.get("sha"):
            raise drift(target, "sha")
    now = affects(data, node, top)["supersedes"]
    for target in now:
        if target not in was:
            raise drift(target, "added")
    for target in was:
        if target not in now:
            raise drift(target, "removed")


def do_approval_cancel(top: Path, node_id: str) -> bool:
    """Delete one pending record; return True when there was one."""
    if not ID_RE.match(node_id):
        raise UsageError(f"{node_id!r} is not a lore id")
    with lore_lock(top):
        path = _pending_dir(top) / f"{node_id}.json"
        existed = os.path.lexists(path)
        _unlink_quietly(path)
    return existed


def _ticket_matches(ticket: Any, verb: str, node_id: str, nonce: str, now: datetime) -> bool:
    if not isinstance(ticket, dict) or ticket.get("schema") != TICKET_SCHEMA:
        return False
    if (ticket.get("verb"), ticket.get("id"), ticket.get("nonce")) != (verb, node_id, nonce):
        return False
    created, expires = (
        _parse_aware(ticket.get("created_at")),
        _parse_aware(ticket.get("expires_at")),
    )
    if created is None or expires is None:
        return False
    if not timedelta(0) < expires - created <= TICKET_TTL:
        return False
    return created <= now + CLOCK_SKEW and now < expires


def consume_ticket(top: Path, verb: str, node_id: str, nonce: str) -> bool:
    """Delete the first unexpired ticket matching verb, id and nonce; True if one was used."""
    directory = top / TICKETS_REL
    if _symlink_in(top, TICKETS_REL) is not None or not directory.is_dir():
        return False
    now = _now()
    for name in sorted(os.listdir(directory)):
        path = directory / name
        if not _ticket_matches(_load_json(path), verb, node_id, nonce, now):
            continue
        try:
            os.unlink(path)
        except FileNotFoundError:  # another invocation used it first
            continue
        return True
    return False


def tty_confirm(verb: str, node_id: str, title: str) -> bool:
    """Ask for the node id; True only when stdin and stdout are TTYs and the answer matches."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    sys.stdout.write(
        f"hyper_lore.py {verb} {node_id}: {_printable(title)}\n"
        f"No hook ticket. Type the node id ({node_id}) to confirm: "
    )
    sys.stdout.flush()
    answer = sys.stdin.readline()
    return answer.strip() == node_id


def _git_identity(top: Path) -> str:
    """Return "Name <email>" from git config (attribution, not identity: R23.6)."""
    values = []
    for key in ("user.name", "user.email"):
        proc = _git(["config", "--get", key], top)
        value = proc.stdout.strip() if proc.returncode == 0 else ""
        if not value or CONTROL_RE.search(value):
            raise Refused(f"git config {key} is not set; approved_by comes only from git config")
        values.append(value)
    return f"{values[0]} <{values[1]}>"


def _read_warrant(path: str, title: str) -> str:
    """Return the warrant text; refuse a missing, empty or title-equal warrant file."""
    try:
        text = Path(path).read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"--warrant-file {path} is not a readable UTF-8 file ({exc})") from None
    if not text:
        raise Refused(f"--warrant-file {path} is empty; the warrant must be the user's words")
    if " ".join(text.split()).casefold() == " ".join(title.split()).casefold():
        raise Refused("the warrant equals the node's title; it must say why, in the user's words")
    return text


def _read_warrant_source(path: str, node: dict, pending: dict) -> tuple[str, str]:
    """Return (warrant text, source) when drafted warrants are on; refuse what names the node.

    The file's first line may be `warrant_source: own|accepted_draft`; no header means own. An
    accepted draft must be byte-equal to the draft frozen in the pending request, and the
    person's own words may not be that draft.
    """
    title = str(node.get("title") or "")
    try:
        raw = Path(path).read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"--warrant-file {path} is not a readable UTF-8 file ({exc})") from None
    source, text = OWN, raw
    if raw.startswith(SOURCE_HEADER):
        first, _, rest = raw.partition("\n")
        source, text = first[len(SOURCE_HEADER) :].strip(), rest.strip()
        if source not in HEADER_SOURCES:
            raise UsageError(f"refused: warrant_source must be {' or '.join(HEADER_SOURCES)}")
    if not text:
        raise Refused(f"--warrant-file {path} is empty; the warrant must be the user's words")
    if " ".join(text.split()).casefold() == " ".join(title.split()).casefold():
        raise Refused("the warrant equals the node's title; it must say why, in the user's words")
    if problem := _warrant_problem(text, node):
        raise UsageError(f"refused: {problem}")
    draft = pending.get("draft")
    if source == ACCEPTED_DRAFT and (not isinstance(draft, str) or text != draft):
        raise UsageError(DRAFT_MISMATCH)
    if (
        source == OWN
        and isinstance(draft, str)
        and " ".join(text.split()).casefold() == " ".join(draft.split()).casefold()
    ):
        raise UsageError(DRAFT_AS_OWN)
    return text, source


def _check_transition(verb: str, node: dict) -> None:
    required, _ = TRANSITIONS[verb]
    if verb == "reopen" and not LORE_CONSOLIDATE:
        required = ("REJECTED",)
    status = node.get("status")
    if status not in required:
        raise Refused(f"refused: {verb} is not allowed on a {status} node ({node.get('id')})")
    if verb == "review" and node.get("stale") is not True:
        raise Refused(f"refused: review --still-valid needs a stale CANON node ({node.get('id')})")


def _check_pending(top: Path, node: dict, nonce: str) -> tuple[dict, str]:
    """Return (pending record, body sha) when the request matches nonce and the unchanged body."""
    node_id = node["id"]
    path = _pending_dir(top) / f"{node_id}.json"
    record = _load_json(path)
    if not _pending_valid(record) or record["id"] != node_id:
        raise Refused(f"refused: no pending approval request for {node_id} (run approval-request)")
    if _parse_aware(record["expires_at"]) <= _now():
        _unlink_quietly(path)
        raise Refused(f"refused: the approval request for {node_id} expired; request it again")
    if not secrets.compare_digest(record["nonce"].encode(), nonce.encode()):
        raise Refused(f"refused: --nonce does not match the pending request for {node_id}")
    _, body = _body_of(top, node)
    sha = _sha_text(body)
    if sha != record["content_sha256"]:
        raise Refused(f"refused: the body of {node_id} changed since the request; request again")
    return record, sha


def _append_history(
    node: dict,
    at: str,
    old: str,
    new: str,
    by: str,
    warrant: str | None,
    ref: str | None,
    review: dict | None = None,
    source: dict | None = None,
) -> None:
    history = node.get("history")
    if not isinstance(history, list):
        raise ValidationFailed(f"node {node.get('id')}: history is not a list; nothing was written")
    entry = {"at": at, "from": old, "to": new, "by": by, "warrant": warrant, "ref": ref}
    if source is not None:
        entry.update(source)
    if review is not None:
        entry["review"] = review
    history.append(entry)


def _place_canon_file(top: Path, node: dict, body: str, txn: _Txn) -> None:
    """Write lore/canon/<ID>.md once (R8); refuse an existing file with other bytes."""
    rel = _canon_rel(node["id"])
    _ensure_lore_dir(top, CANON_DIR)
    target = top / rel
    if os.path.lexists(target):
        if target.is_symlink() or _sha_bytes(target.read_bytes()) != _sha_text(body):
            raise Conflict(f"refused: {rel} already exists with other content; nothing was written")
        return
    _cas_write(target, None, body)
    txn.undo.append(lambda: _unlink_quietly(target))
    if node.get("type") == "canon":
        old = node["pointer"]["path"]
        node["pointer"] = {"path": rel}
        txn.after.append(lambda: _unlink_quietly(top / old))


def _promote(
    top: Path,
    data: dict,
    node: dict,
    body: str,
    approval: dict,
    supersedes: list[str],
    txn: _Txn,
) -> None:
    """Record one approval: the canon file, the approval record and what it supersedes.

    The caller sets the node's status and appends its history entry.
    """
    index = node_map(data)
    consolidated = (
        LORE_CONSOLIDATE
        and node.get("status") == "PROPOSED"
        and node.get("context") == "consolidation"
        and not consolidated_problems(data, node, top)
    )
    if LORE_CONSOLIDATE:  # E3: a user decision is never superseded; nothing is written
        for target in supersedes:
            old = index.get(target)
            if (
                old is not None
                and old.get("status") in LIVE
                and old.get("origin") == "user-decision"
            ):
                raise Refused(
                    f"{node['id']}: member {target} is a user decision (never consolidated)"
                )
    _place_canon_file(top, node, body, txn)
    node["content_sha256"] = approval["content_sha256"]
    node["approval"] = approval
    for target in supersedes:
        old = index.get(target)
        if old is None:
            continue
        was = old.get("status")
        if was != "CANON" and not (consolidated and was == "PROPOSED"):
            continue
        old["status"] = "SUPERSEDED"
        old["superseded_by"] = node["id"]
        old["stale"] = False
        if not consolidated:  # D10: the reason stays on a consolidated target only
            old["stale_reason"] = None
        _append_history(
            old,
            approval["approved_at"],
            was,
            "SUPERSEDED",
            approval["approved_by"],
            None,
            node["id"],
        )


def do_gated(
    top: Path, verb: str, ids: list[str], nonce: str, warrant_file: str, by: str | None = None
) -> str:
    """Run one gated verb: preconditions, then a ticket or a TTY confirmation, then the write.

    `by` is supersede's successor; it must equal the pending record's supersede_by.
    """
    _refuse_modes(verb)
    if len(ids) != 1:
        raise Refused(f"refused: {verb} takes exactly one id per invocation (there is no batch)")
    node_id = ids[0]
    _, node = _gate_node(top, node_id)
    _check_transition(verb, node)
    record, sha = _check_pending(top, node, nonce)
    bound_to = record.get("supersede_by")
    if verb == "supersede" and (not isinstance(bound_to, str) or bound_to != by):
        raise Refused(
            f"refused: the pending request for {node_id} was not made for --supersede-by "
            f"{_printable(str(by))}"
        )
    if verb != "supersede" and bound_to is not None:
        raise Refused(
            f"refused: the pending request for {node_id} was made for supersede --by "
            f"{_printable(str(bound_to))}; run supersede, or cancel it with "
            f"`hyper_lore.py approval-cancel {node_id}`"
        )
    source: dict | None = None
    if LORE_DRAFT_WARRANT:
        warrant, warrant_source = _read_warrant_source(warrant_file, node, record)
        source = {"warrant_source": warrant_source}
        if warrant_source == ACCEPTED_DRAFT:
            source["draft_sha256"] = record["draft_sha256"]
    else:
        warrant = _read_warrant(warrant_file, str(node.get("title") or ""))
    who = _git_identity(top)
    if consume_ticket(top, verb, node_id, nonce):
        method = TICKET_METHOD
    elif tty_confirm(verb, node_id, str(node.get("title") or "")):
        method = TTY_METHOD
    else:
        raise Refused(
            f"refused: {verb} {node_id} needs a matching hook ticket or a TTY confirmation (R6)"
        )
    _, new_status = TRANSITIONS[verb]
    pending_path = _pending_dir(top) / f"{node_id}.json"

    def mutate(data: dict, txn: _Txn) -> str:
        current = node_map(data).get(node_id)
        if current is None:
            raise Refused(f"no lore node {node_id}")
        _check_transition(verb, current)
        _, body = _body_of(top, current)
        if _sha_text(body) != sha:
            raise Refused(f"refused: the body of {node_id} changed during the request")
        if verb == "approve":
            _check_bound(top, data, current, record)
        if verb == "supersede":  # MR 3: MR 2's conditions again, on the graph being written
            _check_successor(data, current, record["supersede_by"])
            _check_bound_successor(top, data, record)
        at = _runtime.utc_now_iso()
        old_status = current["status"]
        target_status = new_status
        ref = f"{verb} nonce {nonce}"
        if verb == "approve":
            approval = {
                "approved_by": who,
                "approved_at": at,
                "warrant": warrant,
                "warrant_sha256": _sha_text(warrant),
                "method": method,
                "content_sha256": sha,
                "nonce": nonce,
                **(source or {}),
            }
            supersedes = record.get("affects", {}).get("supersedes", []) or []
            _promote(top, data, current, body, approval, supersedes, txn)
            successor = canon_successor(data, current)  # after _promote: what is CANON now
            if successor is not None:  # MR 6: already superseded; the back-link, not CANON
                target_status = "SUPERSEDED"
                current["superseded_by"] = successor
                current["stale"] = False
                current["stale_reason"] = None
                ref += f" (already superseded by {successor})"
        if verb == "review":
            current["stale"] = False
            current["stale_reason"] = None
        if verb == "supersede":
            current["superseded_by"] = record["supersede_by"]
            current["stale"] = False
            ref += f" (by {record['supersede_by']})"
        current["status"] = target_status
        if LORE_CONSOLIDATE and verb == "reopen":
            ref += " (ticket)" if method == TICKET_METHOD else " (tty)"
            if old_status == "SUPERSEDED":
                current["superseded_by"] = None
        _append_history(current, at, old_status, target_status, who, warrant, ref, source=source)
        txn.after.append(lambda: _unlink_quietly(pending_path))
        return f"{verb}: {node_id} {old_status} -> {target_status} ({method})"

    result = write_graph(top, mutate)  # regenerates MAP.md and CANON.md when MAP.md exists
    if result is None:
        raise Refused(NO_GRAPH)
    return result.label


# ---------------------------------------------------------------------------
# Bulk review: apply-review (the person's own terminal; procedural)
# ---------------------------------------------------------------------------


def open_tty() -> TextIO:
    """Open the controlling terminal, the only source of the confirm's answers (never stdin)."""
    return open("/dev/tty", encoding="utf-8", errors="replace")


def _export_error(why: str) -> UsageError:
    return UsageError(f"apply-review: the export {why}")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("an object repeats a key")
    return dict(pairs)


def _exact_keys(value: Any, keys: tuple[str, ...], what: str) -> None:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise _export_error(f"{what} must have exactly the keys {', '.join(keys)}")


def _export_line(value: Any, what: str) -> None:
    if not isinstance(value, str) or not value or CONTROL_RE.search(value):
        raise _export_error(f"{what} must be a non-empty single line")


def _check_export(export: Any) -> None:
    """Refuse (exit 2) anything that is not exactly hacf.lore-review/v1."""
    _exact_keys(export, REVIEW_KEYS, "top level")
    if export["kind"] != REVIEW_KIND or export["schema"] != REVIEW_SCHEMA:
        raise _export_error(f"is not kind {REVIEW_KIND}, schema {REVIEW_SCHEMA}")
    if not isinstance(export["batch_id"], str) or not BATCH_ID_RE.fullmatch(export["batch_id"]):
        raise _export_error("batch_id is not letters, digits, _ and - (at most 64)")
    _export_line(export["nonce"], "nonce")
    for key in ("created_at", "expires_at"):
        if _parse_aware(export[key]) is None:
            raise _export_error(f"{key} is not a timestamp with an offset")
    if not isinstance(export["projects"], list) or not export["projects"]:
        raise _export_error("projects must be a non-empty list")
    roots: set[str] = set()
    for project in export["projects"]:
        _exact_keys(project, REVIEW_PROJECT_KEYS, "a project")
        _export_line(project["root"], "a project root")
        if not os.path.isabs(project["root"]):
            raise _export_error("has a project root that is not an absolute path")
        if os.path.realpath(project["root"]) in roots:
            raise _export_error("names one project twice")
        roots.add(os.path.realpath(project["root"]))
        if not isinstance(project["decisions"], list):
            raise _export_error("decisions must be a list")
        seen: set[str] = set()
        for decision in project["decisions"]:
            older = set(REVIEW_DECISION_KEYS) - {"warrant_source"}
            if isinstance(decision, dict) and set(decision) == older:
                raise _export_error(
                    "has a decision without warrant_source: its review page is older than this "
                    "command, so make a new page with review-page"
                )
            _exact_keys(decision, REVIEW_DECISION_KEYS, "a decision")
            node_id = decision["id"]
            if not isinstance(node_id, str) or not ID_RE.fullmatch(node_id):
                raise _export_error(f"id {_printable(str(node_id))!r} is not one lore id")
            if node_id in seen:
                raise _export_error(f"decides {node_id} twice in one project")
            seen.add(node_id)
            if decision["decision"] not in DECISIONS:
                raise _export_error(f"{node_id}: decision must be one of {', '.join(DECISIONS)}")
            if not isinstance(decision["warrant"], str):
                raise _export_error(f"{node_id}: warrant must be a string")
            sha = decision["content_sha256"]
            if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
                raise _export_error(f"{node_id}: content_sha256 must be a lowercase sha256")
            if decision["warrant_source"] not in WARRANT_SOURCES:
                raise _export_error(
                    f"{node_id}: warrant_source must be one of {', '.join(WARRANT_SOURCES)}"
                )


def load_review(path: str) -> tuple[dict, str]:
    """Return (the checked export, its manifest)."""
    try:
        export = json.loads(Path(path).read_bytes().decode("utf-8"), object_pairs_hook=_unique_keys)
        canonical = json.dumps(export, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        manifest = _sha_bytes(canonical.encode("utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise _export_error(f"cannot be read as JSON ({_printable(str(exc))})") from None
    _check_export(export)
    return export, manifest


class _ReviewProject(NamedTuple):
    """One project of a batch, after its batch record was checked."""

    shown: str  # the export's root, as printed
    top: Path
    decisions: list[dict]
    stored: dict  # the batch record's {id: sha}
    data: dict
    by: str
    consolidated: dict = {}  # the batch record's consolidated {id: {supersedes, members}}
    statuses: dict = {}  # the batch record's consolidated_status {id: {member: status}}


def _batch_path(top: Path, batch_id: str) -> Path:
    return top / REVIEW_BATCHES_REL / f"{batch_id}.json"


class _BatchState(NamedTuple):
    """What one project's batch record says about an export."""

    top: Path | None  # None: the root is not the top of a git work tree
    nodes: dict  # the batch record's {id: sha}; {} without a usable record
    problem: str | None  # not-top, no-record, differs, used or expired; None when valid
    detail: str  # the differing key, or the time it was used or expired
    consolidated: dict = {}  # the record's consolidated key; {} when it has none
    statuses: dict = {}  # the record's consolidated_status key; {} when it has none


def _batch_state(export: dict, project: dict) -> _BatchState:
    """Read one project's batch record (writes nothing)."""
    root = Path(project["root"])
    top = hyper_ledger.repo_toplevel(root) if root.is_dir() else None
    if top is None or top.resolve() != root.resolve():
        return _BatchState(None, {}, "not-top", "")
    top = top.resolve()
    rel = f"{REVIEW_BATCHES_REL}/{export['batch_id']}.json"
    record = None if _symlink_in(top, rel) else _load_json(top / rel)
    if not isinstance(record, dict) or not isinstance(record.get("nodes"), dict):
        return _BatchState(top, {}, "no-record", "")
    nodes = record["nodes"]
    for key in ("batch_id", "nonce", "created_at", "expires_at"):
        if record.get(key) != export[key]:
            return _BatchState(top, nodes, "differs", key)
    if "used_at" in record:
        return _BatchState(top, nodes, "used", str(record["used_at"]))
    if _parse_aware(export["expires_at"]) <= _now():
        return _BatchState(top, nodes, "expired", export["expires_at"])
    extras = [record.get(key) for key in ("consolidated", "consolidated_status")]
    return _BatchState(top, nodes, None, "", *[x if isinstance(x, dict) else {} for x in extras])


def _review_project(export: dict, project: dict) -> _ReviewProject:
    """Refuse (exit 4) the whole batch unless this project issued it and it is still unused."""
    shown = _printable(project["root"])
    state = _batch_state(export, project)
    batch_id = export["batch_id"]
    if state.problem is not None:
        raise Refused(
            {
                "not-top": f"apply-review: {shown} is not the top of a git work tree",
                "no-record": f"apply-review: no batch record for batch {batch_id} in {shown}",
                "differs": f"apply-review: {state.detail} differs from the batch record in {shown}",
                "used": f"apply-review: batch {batch_id} was already used in {shown}",
                "expired": f"apply-review: batch {batch_id} expired at {state.detail}",
            }[state.problem]
        )
    top = state.top
    _, data = read_graph(top)
    if data is None:
        raise Refused(f"apply-review: {shown}: {NO_GRAPH}")
    return _ReviewProject(
        shown,
        top,
        project["decisions"],
        state.nodes,
        data,
        _git_identity(top),
        state.consolidated,
        state.statuses,
    )


def _has_pending(top: Path, node_id: str) -> bool:
    """True when an unexpired single-node approval request names node_id (deletes nothing)."""
    record = _load_json(_pending_dir(top) / f"{node_id}.json")
    return (
        _pending_valid(record)
        and record["id"] == node_id
        and _parse_aware(record["expires_at"]) > _now()
    )


def _supersede_pairs(index: dict[str, dict], decided: set[str]) -> set[str]:
    """Return the decided ids that supersede, or are superseded by, another decided id."""
    paired: set[str] = set()
    for node_id in decided:
        for target in _id_list(index.get(node_id, {}).get("supersedes")):
            if target in decided and target != node_id:
                paired.update((node_id, target))
    return paired


def _example_warrant(node: dict) -> str:
    """The page's fixed example for a node: built from its id and title, written by no agent."""
    return f"Approved: {node.get('id')} {node.get('title') or ''}"


def _source_problem(node: dict, decision: dict) -> str | None:
    """Why warrant_source does not match the warrant and decision, or None."""
    exact = decision["warrant"].strip() == _example_warrant(node)
    approving = decision["decision"] == "approve"
    if decision["warrant_source"] == "example" and not (exact and approving):
        return "the example warrant does not match"
    if decision["warrant_source"] == "typed" and exact:
        return "marked typed but it is the example"
    return None


def _skip_reason(project: _ReviewProject, node: dict, decision: dict) -> tuple[str | None, str]:
    """Return (why the decided node is skipped, or None; the sha of its current body)."""
    node_id = decision["id"]
    if node.get("status") != "PROPOSED":
        return "not PROPOSED", ""
    try:
        _, body = _body_of(project.top, node)
    except (Refused, UsageError):
        return "its body file is missing or unusable", ""
    sha = _sha_text(body)
    if sha != decision["content_sha256"]:
        return "changed since the export", sha
    if node_id not in project.stored:
        return "not in the batch record", sha
    if project.stored[node_id] != sha:
        return "changed since the review page was made", sha
    if _has_pending(project.top, node_id):
        return "a single-node approval request is pending", sha
    warrant = " ".join(decision["warrant"].split()).casefold()
    if not warrant or warrant == " ".join(str(node.get("title") or "").split()).casefold():
        return "the warrant is empty or only repeats the title", sha
    return _source_problem(node, decision), sha


def _member_drift(
    top: Path, data: dict, node: dict, record: Any, statuses: Any
) -> tuple[str, str] | None:
    """Return (member, status|sha|added|removed) for the first drift, or None.

    It compares a consolidated node's members with what the batch record says the person was shown.
    """
    index = node_map(data)
    shown = _id_list(record.get("supersedes")) if isinstance(record, dict) else []
    members = record.get("members") if isinstance(record, dict) else None
    members = members if isinstance(members, dict) else {}
    statuses = statuses if isinstance(statuses, dict) else {}
    current = _id_list(node.get("supersedes"))
    for member in current:
        if member not in shown:
            return member, "added"
    for member in shown:
        if member not in current or member not in index:
            return member, "removed"
    for member in current:
        if statuses.get(member) != index[member].get("status"):
            return member, "status"
        try:
            sha = _sha_text(_body_of(top, index[member])[1])
        except (LoreError, OSError, UnicodeDecodeError):
            return member, "sha"
        if members.get(member) != sha:
            return member, "sha"
    return None


def _consolidated_ids(project: _ReviewProject, index: dict[str, dict]) -> dict[str, list[str]]:
    """Return {id: its current members} for each chosen approve of a consolidated node (E2).

    A node counts when the batch record lists it as consolidated or it is a valid one now.
    """
    found: dict[str, list[str]] = {}
    if not LORE_CONSOLIDATE:
        return found
    for decision in project.decisions:
        node = index.get(decision["id"])
        if (
            decision["decision"] == "approve"
            and node is not None
            and node.get("context") == "consolidation"
            and (
                decision["id"] in project.consolidated
                or not consolidated_problems(project.data, node, project.top)
            )
        ):
            found[decision["id"]] = _id_list(node.get("supersedes"))
    return found


def _consolidated_reason(
    project: _ReviewProject, node: dict, chosen: dict[str, list[str]]
) -> str | None:
    """Why a chosen approve of a consolidated node is skipped (E2, E5), or None."""
    node_id = node["id"]
    for other, members in chosen.items():
        shared = [m for m in chosen[node_id] if m in members]
        if other != node_id and shared:
            return f"shares member {shared[0]} with {other}"
    drift = _member_drift(
        project.top,
        project.data,
        node,
        project.consolidated.get(node_id),
        project.statuses.get(node_id),
    )
    if drift is not None:
        return f"members changed since the review page was made: {drift[0]} ({drift[1]})"
    problems = consolidated_problems(project.data, node, project.top)
    if problems:
        return f"no longer a valid consolidated node ({problems[0]})"
    return None


def _judge_project(project: _ReviewProject) -> Iterator[tuple[str, str, str | dict | None]]:
    """Yield (apply|keep|skip, id, the item or the skip reason) per decision, in export order."""
    index = node_map(project.data)
    paired = _supersede_pairs(index, {decision["id"] for decision in project.decisions})
    chosen = _consolidated_ids(project, index)
    taken: set[str] = set()  # CANON ids an earlier approve of this project already supersedes
    for decision in project.decisions:
        node_id = decision["id"]
        node = index.get(node_id)
        sha = ""
        if node is None:
            reason = "not in the graph"
        elif node_id in paired:
            reason = "supersede pair inside this batch"
        elif decision["decision"] == "keep":
            reason = _source_problem(node, decision)
            if reason is None:
                yield "keep", node_id, None
                continue
        else:
            reason, sha = _skip_reason(project, node, decision)
            if reason is None and node_id in chosen:
                reason = _consolidated_reason(project, node, chosen)
        if reason is not None:
            yield "skip", node_id, reason
            continue
        effects = {"supersedes": [], "retires": []}
        if decision["decision"] == "approve":
            found = affects(project.data, node, project.top)
            effects["supersedes"] = [t for t in found["supersedes"] if t not in taken]
            effects["retires"] = found["retires"]
            taken.update(effects["supersedes"])
        yield (
            "apply",
            node_id,
            {
                "id": node_id,
                "decision": decision["decision"],
                "warrant": decision["warrant"].strip(),
                "warrant_source": decision["warrant_source"],
                "sha": sha,
                "title": _printable(str(node.get("title") or "")),
                **effects,
            },
        )


def _plan_project(project: _ReviewProject) -> list[dict]:
    """Phase 1: check every decided id, print the skips, and return what will apply."""
    items: list[dict] = []
    for verdict, node_id, found in _judge_project(project):
        if verdict == "keep":
            print(f"kept {project.shown}:{node_id} (nothing is written)")
        elif verdict == "skip":
            print(f"skipped {project.shown}:{node_id}: {found}")
        else:
            items.append(found)
    return items


def _effects_text(item: dict) -> str:
    return " ".join(
        f"[{key}: {', '.join(item[key])}]" for key in ("supersedes", "retires") if item[key]
    )


def _show_line(item: dict) -> str:
    line = f"  {item['id']}  {item['decision']}  {item['title']}"
    effects = _effects_text(item)
    return f"{line}  {effects}" if effects else line


def _confirm_review(count: int, manifest: str) -> None:
    """Read the count and the manifest prefix from /dev/tty; any mismatch writes nothing."""
    try:
        terminal = open_tty()
    except OSError as exc:
        raise Refused(f"apply-review: cannot open /dev/tty ({exc}); nothing was written") from None
    with terminal:
        for prompt, expected in (
            ("type the number of decisions: ", str(count)),
            ("type the manifest's first 8 characters: ", manifest[:8]),
        ):
            sys.stdout.write(prompt)
            sys.stdout.flush()
            if terminal.readline().strip() != expected:
                raise Refused("apply-review: the answer does not match; nothing was written")


def _apply_project(project: _ReviewProject, items: list[dict], export: dict, manifest: str) -> None:
    """Phase 2: one locked graph write for one project, all or nothing, batch marked used."""
    top, by, batch_id = project.top, project.by, export["batch_id"]
    record_path = _batch_path(top, batch_id)

    def mutate(data: dict, txn: _Txn) -> str:
        original = _read_optional(record_path)
        record = _load_json(record_path)
        if (
            not isinstance(record, dict)
            or "used_at" in record
            or record.get("nonce") != export["nonce"]
        ):
            raise Refused("the batch record changed or was used after it was checked")
        at = _runtime.utc_now_iso()
        index = node_map(data)
        for item in items:
            node_id, decision = item["id"], item["decision"]
            node = index.get(node_id)
            if node is None or node.get("status") != "PROPOSED" or _has_pending(top, node_id):
                raise Refused(f"{node_id} changed after it was shown")
            _, body = _body_of(top, node)
            if _sha_text(body) != item["sha"]:
                raise Refused(f"the body of {node_id} changed after it was shown")
            if decision == "approve":
                if affects(data, node, top)["supersedes"] != item["supersedes"]:
                    raise Refused(f"what {node_id} supersedes changed after it was shown")
                if LORE_CONSOLIDATE and node_id in project.consolidated:
                    drift = _member_drift(
                        top,
                        data,
                        node,
                        project.consolidated[node_id],
                        project.statuses.get(node_id),
                    )
                    if drift is not None:
                        raise Refused(f"a member of {node_id} changed after it was shown")
                approval = {
                    "approved_by": by,
                    "approved_at": at,
                    "warrant": item["warrant"],
                    "warrant_sha256": _sha_text(item["warrant"]),
                    "method": APPLY_METHOD,
                    "content_sha256": item["sha"],
                    "nonce": export["nonce"],
                    **item.get("record", {}),
                }
                _promote(top, data, node, body, approval, item["supersedes"], txn)
            node["status"] = REVIEW_STATUS[decision]
            _append_history(
                node,
                at,
                "PROPOSED",
                node["status"],
                by,
                item["warrant"],
                f"applied by apply-review batch {batch_id} ({PROCEDURAL})",
                {
                    "batch_id": batch_id,
                    "decision": decision,
                    "path": APPLY_METHOD,
                    "export_sha256": manifest,
                    "note": PROCEDURAL,
                    "warrant_source": item["warrant_source"],
                },
                item.get("record"),
            )
        used = json.dumps({**record, "used_at": at}, indent=2) + "\n"
        _cas_write(record_path, original, used)
        txn.undo.append(lambda: _cas_write(record_path, used, original))
        return f"apply-review batch {batch_id}"

    if write_graph(top, mutate) is None:
        raise Refused(NO_GRAPH)


def _write_feedback(project: _ReviewProject, lines: list[str], batch_id: str) -> Path:
    """Write the modify and clarify words of one project; return the file."""
    rel = f"{REVIEW_FEEDBACK_REL}/{batch_id}.md"
    if _symlink_in(project.top, rel):
        raise Conflict(f"{rel} is or passes through a symlink")
    target = project.top / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join([f"# lore review feedback, batch {batch_id}", "", *lines]) + "\n"
    _cas_write(target, _read_optional(target), text)
    return target


def _host_rigs() -> dict[str, str]:
    """Return host.yml `projects` as {rig: real root}; {} when there is none to read."""
    base = os.environ.get("XDG_CONFIG_HOME", "")
    config = Path(base) if os.path.isabs(base) else Path.home() / ".config"
    try:
        data = yaml.safe_load((config / "hacf" / "host.yml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"warning: host.yml cannot be read, so no feedback row is created ({exc})")
        return {}
    projects = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(projects, dict):
        return {}
    return {
        str(rig): os.path.realpath(root)
        for rig, root in projects.items()
        if RIG_RE.fullmatch(str(rig)) and isinstance(root, str) and os.path.isabs(root)
    }


def _send_feedback(feedback: list[tuple[_ReviewProject, list[str], Path]]) -> None:
    """Create one row per rig that host.yml maps to a project with feedback."""
    for rig, root in sorted(_host_rigs().items()):
        mine = [entry for entry in feedback if str(entry[0].top) == root]
        if not mine:
            continue
        count = sum(len(lines) for _, lines, _ in mine)
        body = "\n\n".join(
            "\n".join([f"{project.shown} (feedback file: {path})", *lines])
            for project, lines, path in mine
        )
        argv = ["rig", "queue", "create", "--destination", f"orch-lead@{rig}"]
        argv += ["--source", "person:apply-review"]
        argv += ["--summary", f"lore review feedback: {count} nodes", "--body", body]
        try:
            proc = subprocess.run(
                argv, capture_output=True, text=True, timeout=RIG_TIMEOUT, check=False
            )
            failed = "" if proc.returncode == 0 else f"rig exited {proc.returncode}"
        except (OSError, subprocess.TimeoutExpired) as exc:
            failed = str(exc)
        if failed:
            files = ", ".join(str(path) for _, _, path in mine)
            print(f"warning: no feedback row for orch-lead@{rig} ({failed}); see {files}")
        else:
            print(f"feedback row created for orch-lead@{rig}")


def do_apply_review(path: str) -> int:
    """Check an export, show what will change, confirm at the terminal and apply it."""
    _refuse_modes("apply-review")
    if not LORE_GATE_V2:
        raise Refused(GATE_OFF)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Refused("apply-review needs a terminal on stdin and stdout: run it yourself")
    export, manifest = load_review(path)
    projects = [_review_project(export, project) for project in export["projects"]]
    plans = [(project, _plan_project(project)) for project in projects]
    count = sum(len(items) for _, items in plans)
    if not count:
        print("apply-review: nothing to apply; nothing was written")
        return EXIT_OK
    print(f"\napply-review is {PROCEDURAL}.")
    for project, items in plans:
        if items:
            print(project.shown)
            for item in items:
                print(_show_line(item))
    shown = sum(1 for _, items in plans if items)
    print(f"apply {count} decisions in {shown} projects (manifest {manifest[:8]})")
    if LORE_CONSOLIDATE:
        moved = sum(len(item["supersedes"]) for _, items in plans for item in items)
        print(f"{count} decisions; {moved} members move to SUPERSEDED")
    _confirm_review(count, manifest)
    return _apply_plans(plans, export, manifest)


def _apply_plans(plans: list[tuple], export: dict, manifest: str) -> int:
    """Apply each project's items, then write and send the modify and clarify feedback."""
    batch_id = export["batch_id"]
    failed = False
    feedback: list[tuple[_ReviewProject, list[str], Path]] = []
    for project, items in plans:
        try:
            _apply_project(project, items, export, manifest)
        except (LoreError, OSError) as exc:
            failed = True
            details = "".join(f"; {line}" for line in getattr(exc, "details", []))
            print(f"not applied {project.shown}: {_printable(str(exc) + details)}")
            continue
        print(f"applied {project.shown}: {len(items)}")
        lines = [
            f"- {item['id']}: {item['decision']}: {_printable(' '.join(item['warrant'].split()))}"
            for item in items
            if item["decision"] in FEEDBACK_DECISIONS
        ]
        if lines:
            try:
                feedback.append((project, lines, _write_feedback(project, lines, batch_id)))
            except (LoreError, OSError) as exc:
                print(f"warning: {project.shown}: no feedback file ({exc}):")
                print("\n".join(lines))
    if feedback:
        _send_feedback(feedback)
    return EXIT_VALIDATION if failed else EXIT_OK


REMOTE_NO_TICKET = (
    "refused: no matching remote-batch ticket (the decisions file changed, or the prompt was "
    "not answered)"
)
REMOTE_TICKET_TTL = timedelta(seconds=300)


class _RemotePlan(NamedTuple):
    """A remote batch that passed every check but the ticket."""

    project: _ReviewProject
    items: list[dict]
    export: dict  # what _apply_project reads: batch_id and nonce
    manifest_sha: str
    export_sha: str  # the decisions file's canonical JSON, as load_review computes an export's
    file_sha: str  # the decisions file's bytes, which the ticket binds


def _refuse_batch(why: str) -> Refused:
    return Refused(f"refused: {why}; nothing was written")


def _effects_now(project: _ReviewProject, index: dict[str, dict], node: dict) -> list[dict]:
    """The effects approving node would have now, bound as review-page --remote bound them."""
    found = affects(project.data, node, project.top)
    targets = [("supersedes", t) for t in found["supersedes"]]
    targets += [("retires", t) for t in found["retires"]]
    for _, target in targets:
        if index.get(target, {}).get("origin") == USER_DECISION:
            raise _refuse_batch(f"{node['id']}: {target} is a user decision (use the terminal)")
    try:
        bound = _bind_targets(project.top, project.data, [t for _, t in targets])
    except (LoreError, OSError, UnicodeDecodeError, KeyError):
        raise _refuse_batch(f"{node['id']}: an effect's body is missing or unusable") from None
    return [
        {"id": t, "title": str(index[t].get("title") or ""), "kind": kind, **bound[t]}
        for kind, t in targets
    ]


def _check_effects(
    project: _ReviewProject, index: dict[str, dict], node: dict, shown: list[dict]
) -> None:
    """Refuse the whole batch, naming the node and target, unless the effects are as listed."""
    now = {item["id"]: item for item in _effects_now(project, index, node)}
    was = {item["id"]: item for item in shown}
    for target in [*was, *now]:
        if was.get(target) != now.get(target):
            why = "added" if target not in was else "removed" if target not in now else "changed"
            raise _refuse_batch(f"{node['id']}: effect {target} was {why} since the page")


def _remote_plan(batch_id: str, decisions_file: str) -> _RemotePlan:
    """Run every check of a remote apply except its ticket (writes nothing)."""
    import hyper_gate_hook  # the hook's own file checks, so both read a batch the same way

    if not LORE_GATE_V2:
        raise Refused(GATE_OFF)
    top = repo_top().resolve()
    label = _remote_label(top)
    try:
        manifest, decisions, raw, data = hyper_gate_hook.load_remote_batch(
            str(top), batch_id, os.path.abspath(decisions_file)
        )
    except (hyper_gate_hook.RemoteProblem, OSError) as exc:
        raise _refuse_batch(_printable(str(exc))) from None
    if manifest.get("project") != label:
        raise _refuse_batch("the manifest was made for another project")
    export = {key: manifest.get(key) for key in ("batch_id", "nonce", "created_at", "expires_at")}
    state = _batch_state(export, {"root": str(top)})
    if state.problem is not None:
        why = {"used": "was already used", "expired": "has expired"}.get(state.problem)
        raise _refuse_batch(f"batch {batch_id} {why or _check_status(state)}")
    _, graph_data = read_graph(top)
    if graph_data is None:
        raise Refused(NO_GRAPH)
    index = node_map(graph_data)
    project = _ReviewProject(
        _printable(str(top)),
        top,
        [
            {
                **entry,
                "content_sha256": manifest["nodes"][entry["id"]].get("sha"),
                "warrant_source": "typed",
            }
            for entry in decisions
        ],
        state.nodes,
        graph_data,
        _git_identity(top),
        state.consolidated,
        state.statuses,
    )
    items: list[dict] = []
    for verdict, node_id, found in _judge_project(project):
        if verdict != "apply":
            raise _refuse_batch(f"{node_id}: {found}")
        items.append(found)
    ids = [entry["id"] for entry in decisions]
    for item, entry in zip(items, decisions, strict=True):
        record = {
            "warrant_source": entry["warrant_source"],
            "channel": "remote-batch",
            "batch_id": batch_id,
            "batch_nodes": list(ids),
        }
        if entry["warrant_source"] == ACCEPTED_DRAFT:
            record["draft_sha256"] = _sha_text(entry["warrant"])
        if item["decision"] == "approve":
            shown = manifest["nodes"][item["id"]]["effects"]
            _check_effects(project, index, index[item["id"]], shown)
            record["effects_shown"] = [dict(effect) for effect in shown]
        item["record"] = record
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return _RemotePlan(
        project,
        items,
        export,
        hyper_gate_hook.remote_manifest_sha(manifest),
        _sha_bytes(canonical.encode("utf-8")),
        _sha_bytes(raw),
    )


def _consume_remote_ticket(top: Path, batch_id: str, file_sha: str) -> None:
    """Use the prompt's ticket for this batch and these decisions bytes, or refuse."""
    directory = top / TICKETS_REL
    if _symlink_in(top, TICKETS_REL) is not None or not directory.is_dir():
        raise Refused(REMOTE_NO_TICKET)
    now = _now()
    wanted = (TICKET_SCHEMA, "apply-review", "remote-batch", batch_id, file_sha)
    keys = ("schema", "verb", "channel", "batch_id", "decisions_sha256")
    used, expired = False, False
    for name in sorted(os.listdir(directory)):
        ticket = _load_json(directory / name)
        if not isinstance(ticket, dict) or tuple(ticket.get(key) for key in keys) != wanted:
            continue
        created = _parse_aware(ticket.get("created_at"))
        expires = _parse_aware(ticket.get("expires_at"))
        if created is None or expires is None:
            continue
        if not timedelta(0) < expires - created <= REMOTE_TICKET_TTL:
            continue
        if created > now + CLOCK_SKEW:
            continue
        if now >= expires:
            expired = True
            continue
        try:
            os.unlink(directory / name)
        except FileNotFoundError:  # another invocation used it first
            continue
        used = True
    if not used:
        raise Refused("ticket expired, re-run" if expired else REMOTE_NO_TICKET)


def _show_remote(plan: _RemotePlan) -> None:
    """Print what the terminal path prints before its confirmation."""
    count = len(plan.items)
    print(f"\napply-review is {PROCEDURAL}.")
    print(plan.project.shown)
    for item in plan.items:
        print(_show_line(item))
    print(f"apply {count} decisions in 1 projects (manifest {plan.manifest_sha[:8]})")
    if LORE_CONSOLIDATE:
        moved = sum(len(item["supersedes"]) for item in plan.items)
        print(f"{count} decisions; {moved} members move to SUPERSEDED")


def do_apply_review_remote(batch_id: str, decisions_file: str) -> int:
    """Apply a remote page's decisions: the prompt's ticket replaces the typed confirmation."""
    if not LORE_REMOTE_BATCH:
        raise UsageError(REMOTE_OFF)
    _refuse_modes("apply-review")
    plan = _remote_plan(batch_id, decisions_file)
    _consume_remote_ticket(plan.project.top, batch_id, plan.file_sha)
    _show_remote(plan)
    return _apply_plans([(plan.project, plan.items)], plan.export, plan.export_sha)


def do_review_check_remote(batch_id: str, decisions_file: str) -> int:
    """Say what the remote apply would do and print the one line to run; writes nothing."""
    if not LORE_REMOTE_BATCH:
        raise UsageError(REMOTE_OFF)
    plan = _remote_plan(batch_id, decisions_file)
    _show_remote(plan)
    print(
        "python3 .agents/scripts/hyper_lore.py apply-review --channel remote-batch "
        f"--batch {batch_id} --decisions {shlex.quote(decisions_file)}"
    )
    return EXIT_OK


def _check_status(state: _BatchState) -> str:
    """The batch status review-check prints."""
    return {
        None: "nonce valid",
        "not-top": "not a git work-tree top here",
        "no-record": "no batch record",
        "differs": f"differs from the batch record ({state.detail})",
        "used": f"used at {_printable(state.detail)}",
        "expired": f"expired at {_printable(state.detail)}",
    }[state.problem]


def _check_project(export: dict, project: dict) -> tuple[str, bool, list[tuple]]:
    """Return (batch status, would apply-review accept the batch, a verdict per decision)."""
    state = _batch_state(export, project)
    status, valid = _check_status(state), state.problem is None
    data = read_graph(state.top)[1] if state.top is not None else None
    if data is None:
        if state.top is not None:
            status, valid = f"{status}; {NO_GRAPH}", False
        why = status if state.top is None else NO_GRAPH
        return status, False, [("skip", d["id"], why) for d in project["decisions"]]
    by = ""
    try:
        by = _git_identity(state.top)
    except Refused as exc:
        status, valid = f"{status}; {exc}", False
    shown = _printable(project["root"])
    planned = _ReviewProject(
        shown,
        state.top,
        project["decisions"],
        state.nodes,
        data,
        by,
        state.consolidated,
        state.statuses,
    )
    return status, valid, list(_judge_project(planned))


def _check_apply_line(item: dict) -> str:
    effects = _effects_text(item)
    warrant = _printable(" ".join(item["warrant"].split()))[:80]
    head = f"would apply {item['id']} {item['decision']}"
    if effects:
        head = f"{head} {effects}"
    return f"{head} warrant ({item['warrant_source']}): {warrant}"


def _not_ignored(path: str) -> bool:
    """True when path is inside a git work tree and git does not ignore it."""
    target = Path(os.path.abspath(path))
    folder = Path(os.path.realpath(target.parent))
    if hyper_ledger.repo_toplevel(folder) is None:
        return False
    return _git(["check-ignore", "-q", "--", target.name], folder).returncode == 1


def do_review_check(path: str) -> int:
    """Say what apply-review would do with an export, writing nothing and taking no lock."""
    export, manifest = load_review(path)
    print(f"export: {_printable(path)}")
    print(f"sha256: {manifest}")
    print(f"manifest prefix: {manifest[:8]}")
    if _not_ignored(path):
        print(f"warning: {_printable(path)} is not git-ignored")
    count, projects, accepted = 0, 0, True
    for project in export["projects"]:
        status, valid, verdicts = _check_project(export, project)
        accepted = accepted and valid
        print(f"project {_printable(project['root'])}: {status}")
        for verdict, node_id, found in verdicts:
            if verdict == "keep":
                print(f"  would keep {node_id}")
            elif verdict == "skip":
                print(f"  would skip {node_id}: {found}")
            else:
                print(f"  {_check_apply_line(found)}")
        applying = sum(1 for verdict, _, _ in verdicts if verdict == "apply")
        count += applying
        projects += bool(applying)
    print(f"would apply {count} decisions in {projects} projects")
    ready = accepted and count > 0
    if ready:
        command = APPLY_HINT.replace("<file>", shlex.quote(path))
        print(f"run in your own terminal: {command}")
    elif not accepted:
        print("apply-review would refuse the whole batch, so there is no line to run")
    if not LORE_GATE_V2:
        print(f"note: apply-review refuses for now: {GATE_OFF}")
    return EXIT_OK if ready else EXIT_VALIDATION


def applied_batches(data: dict) -> list[dict]:
    """Return one {batch_id, nodes, date, by} per apply-review batch in the graph's history."""
    batches: dict[str, dict] = {}
    for node in nodes_of(data):
        history = node.get("history")
        for entry in history if isinstance(history, list) else []:
            review = entry.get("review") if isinstance(entry, dict) else None
            if not isinstance(review, dict):
                continue
            batch = batches.setdefault(
                str(review.get("batch_id")),
                {"at": str(entry.get("at")), "by": str(entry.get("by")), "ids": set()},
            )
            batch["at"] = min(batch["at"], str(entry.get("at")))
            batch["ids"].add(str(node.get("id")))
    return [
        {"batch_id": key, "nodes": len(b["ids"]), "date": b["at"][:10], "by": b["by"]}
        for key, b in sorted(batches.items(), key=lambda item: (item[1]["at"], item[0]))
    ]


def _node_batch(node: dict) -> str | None:
    """Return the batch id of the node's latest apply-review history entry, or None."""
    history = node.get("history")
    for entry in reversed(history if isinstance(history, list) else []):
        review = entry.get("review") if isinstance(entry, dict) else None
        if isinstance(review, dict):
            return str(review.get("batch_id"))
    return None


# ---------------------------------------------------------------------------
# Importers: lore drafts and docs/adr directories
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# review-page: the offline page that builds apply-review's export (writes no node)
# ---------------------------------------------------------------------------

NOT_OPTED_IN = "no projects opted in: add lore_review: [<rig>, …] to host.yml"
APPLY_HINT = "python3 .agents/scripts/hyper_lore.py apply-review <file>"
PAGE_CHOICES = ("approve", "reject", "keep", "modify", "clarify")

PAGE_STYLE = """
body { font-family: system-ui, sans-serif; margin: 0 auto; max-width: 60rem; padding: 1rem; }
header { position: sticky; top: 0; background: Canvas; border-bottom: 1px solid; }
article { border: 1px solid; border-radius: 6px; margin: 1rem 0; padding: 0 1rem 1rem; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; border-left: 3px solid; padding-left: .8rem; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; }
dd { margin: 0; overflow-wrap: anywhere; }
fieldset label { margin-right: 1.2rem; }
textarea { box-sizing: border-box; width: 100%; }
:root { color-scheme: light dark; }
body { background: Canvas; color: CanvasText; }
"""

# The warrant box follows the choice: {choice: (label, placeholder)}. A choice with a placeholder is
# feedback (modify, clarify): the stays line shows and "Use draft" hides. The exported key does not
# change. The line says what _write_feedback (always) and _send_feedback (only a mapped rig) do.
PLAIN_ASK = ("Your warrant (why)", "")
FEEDBACK_ASK = {
    "modify": (
        "What should change (sent to the project lead)",
        "Say what to change in this node",
    ),
    "clarify": (
        "What is unclear (sent to the project lead)",
        "Say what you need explained",
    ),
}
FEEDBACK_STAYS = (
    "This node stays PROPOSED. Your text goes to the project lead: applying saves it to a "
    "feedback file, and sends a queue row only when host.yml maps this project."
)


def _relabel_script(unchosen: tuple[str, str]) -> str:
    """Return the page script's ASK table and relabel(); `unchosen` is the box before a choice."""
    table = dict.fromkeys(("", "approve", "reject", "keep"), unchosen)
    table.update(FEEDBACK_ASK)
    return (
        f"  var ASK = {json.dumps(table)};\n"
        + """\
  function relabel(node) {
    var stays = node.querySelector(".stays");
    if (!stays) {
      return;
    }
    var radio = chosen(node);
    var ask = ASK[radio ? radio.value : ""];
    node.querySelector(".ask").textContent = ask[0];
    node.querySelector("textarea").placeholder = ask[1];
    stays.hidden = !ask[1];
    var draft = node.querySelector("button.draft");
    if (draft) {
      draft.hidden = !!ask[1];
    }
  }
"""
    )


# The copy button (and Save file, shown only after a failed copy) builds exactly this object
# (apply-review's hacf.lore-review/v1):
#   {kind: "tj-lore-review", schema: "hacf.lore-review/v1", batch_id, nonce, created_at,
#    expires_at, projects: [{root, decisions: [{id, decision, warrant, content_sha256,
#    warrant_source}]}]}
# Only nodes with a chosen radio are in decisions, and a project with none is left out.
PAGE_SCRIPT = """
"use strict";
(function () {
  var batch = JSON.parse(document.getElementById("batch").textContent);
  var nodes = Array.prototype.slice.call(document.querySelectorAll("article[data-id]"));
  var counter = document.getElementById("counter");
  var message = document.getElementById("message");
  var save = document.getElementById("save");

  function chosen(node) {
    return node.querySelector("input[type=radio]:checked");
  }
  function words(text) {
    return text.trim().split(/\\s+/).join(" ").toLowerCase();
  }
  function count() {
    counter.textContent = nodes.filter(chosen).length + " chosen of " + nodes.length;
    nodes.forEach(relabel);
  }
  function source(node, warrant) {
    if (!warrant) {
      return "none";
    }
    return warrant === node.dataset.example ? "example" : "typed";
  }
  function offer(node) {
    node.querySelector("button.example").addEventListener("click", function () {
      var radio = chosen(node);
      if (!radio || radio.value !== "approve") {
        message.textContent = "the example is for approve; write your own warrant";
        return;
      }
      node.querySelector("textarea").value = node.dataset.example;
      message.textContent = "";
    });
  }
  function build() {
    var projects = [];
    var problems = [];
    batch.projects.forEach(function (project, index) {
      var decisions = [];
      nodes.forEach(function (node) {
        var radio = chosen(node);
        if (!radio || node.dataset.project !== String(index)) {
          return;
        }
        var id = node.dataset.id;
        var warrant = node.querySelector("textarea").value.trim();
        var title = node.querySelector(".title").textContent;
        if (radio.value !== "keep" && (!warrant || words(warrant) === words(title))) {
          problems.push(id + " needs a warrant (your words, not the title)");
        }
        decisions.push({
          id: id,
          decision: radio.value,
          warrant: warrant,
          content_sha256: project.nodes[id],
          warrant_source: source(node, warrant)
        });
      });
      if (decisions.length) {
        projects.push({ root: project.root, decisions: decisions });
      }
    });
    if (!projects.length) {
      problems.push("nothing is chosen");
    }
    if (problems.length) {
      message.textContent = "Not exported: " + problems.join("; ");
      return null;
    }
    return {
      kind: "tj-lore-review",
      schema: "hacf.lore-review/v1",
      batch_id: batch.batch_id,
      nonce: batch.nonce,
      created_at: batch.created_at,
      expires_at: batch.expires_at,
      projects: projects
    };
  }
  document.addEventListener("change", count);
  document.getElementById("copy").addEventListener("click", function () {
    var data = build();
    if (!data) {
      return;
    }
    var total = data.projects.reduce(function (sum, project) {
      return sum + project.decisions.length;
    }, 0);
    function copied() {
      message.textContent = "Copied " + total + " decisions for batch " + batch.batch_id +
        ". Paste them into your agent session.";
    }
    function failed(error) {
      var reason = (error && (error.message || error.name)) || "the browser refused";
      message.textContent = "Could not copy (" + reason + "). Use Save file.";
      save.hidden = false;
    }
    try {
      if (!navigator.clipboard) {
        throw new Error("no clipboard access");
      }
      navigator.clipboard.writeText(JSON.stringify(data, null, 2)).then(copied, failed);
    } catch (error) {
      failed(error);
    }
  });
  save.addEventListener("click", function () {
    var data = build();
    if (!data) {
      return;
    }
    var blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    var link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "lore-review-" + batch.batch_id + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    message.textContent = "Exported " + link.download;
  });
  nodes.forEach(offer);
  count();
})();
"""


def _swap_once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


PAGE_SCRIPT = _swap_once(
    PAGE_SCRIPT,
    "  function count() {\n",
    _relabel_script(("Warrant (required unless keep)", "")) + "  function count() {\n",
)


# The terminal page with drafts: only the example button's handler differs. A node with a draft has
# "Use draft", which copies that node's draft into its own box for any choice and nothing else; the
# export still says `typed` (apply-review's words), because the person pressed it.
PAGE_SCRIPT_DRAFTS = _swap_once(
    PAGE_SCRIPT,
    'node.querySelector("button.example").addEventListener("click", function () {\n',
    'node.querySelector("button.example,button.draft").addEventListener("click", function () {\n'
    '      if (this.className === "draft") {\n'
    '        node.querySelector("textarea").value = node.dataset.draft;\n'
    '        message.textContent = "";\n'
    "        return;\n"
    "      }\n",
)


class _PageProject(NamedTuple):
    """One project of a review page: its nodes as listed, and the shas the batch record keeps."""

    top: Path
    entries: list[tuple[dict, str | None, dict]]  # (node, body or None when unusable, effects)
    shas: dict[str, str]
    consolidated: dict | None = None  # E2: only with LORE_CONSOLIDATE on
    statuses: dict | None = None  # consolidated_status {id: {member: status}}, same condition
    nested: dict = {}  # {id: [(member node, body or None, stale text or None)]}
    excluded: tuple = ()  # the ids --exclude left off this project's page


def _consolidated_record(top: Path, data: dict, shown: list[dict]) -> dict:
    """Return {id: {supersedes, members: {id: sha}}} for each consolidated-valid PROPOSED node."""
    index = node_map(data)
    record = {}
    for node in shown:
        if (
            node.get("status") != "PROPOSED"
            or node.get("context") != "consolidation"
            or consolidated_problems(data, node, top)
        ):
            continue
        members = _id_list(node.get("supersedes"))
        record[node["id"]] = {
            "supersedes": members,
            "members": {m: _sha_text(_body_of(top, index[m])[1]) for m in members},
        }
    return record


def _config_home() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "")
    return Path(base) if os.path.isabs(base) else Path.home() / ".config"


def _never_read_lines() -> list[tuple[int, str]]:
    """Return (line number, absolute pattern) of the never-read file; refuse one it cannot use.

    The format is seat-rules.py's: one absolute path or glob per line, `~/` for HOME, blank lines
    ignored, and `#` starts a comment at the start of a line or after whitespace. An absent file
    has no lines; anything else unreadable refuses the page. A line with unbalanced parentheses
    refuses; a glob-free line naming no existing path is noted on stderr and still used.
    """
    path = _config_home() / "hacf" / "never-read.txt"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        if path.is_symlink():
            raise Refused(f"refused: the never-read file {path} cannot be read") from None
        return []
    except (OSError, UnicodeDecodeError):
        raise Refused(f"refused: the never-read file {path} cannot be read") from None
    lines = []
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"\s#.*$", "", line)  # a `#` after whitespace starts a comment
        if line.startswith("~/"):
            line = f"{str(Path.home()).rstrip('/')}/{line[2:]}"
        if not line.startswith("/"):
            raise Refused(f"refused: never-read line {number} is not an absolute path")
        if line.count("(") != line.count(")"):
            raise Refused(f"refused: never-read line {number} has unbalanced parentheses")
        if not set(line) & set("*?[") and not os.path.lexists(line):
            print(f"note: never-read line {number} names no existing path", file=sys.stderr)
        lines.append((number, "/" + line.lstrip("/")))
    return lines


def _never_read_match(root: str, lines: list[tuple[int, str]]) -> tuple[int, str] | None:
    """Return the first (line number, line) that matches root, itself or through a folder above."""
    path = Path(os.path.normpath(root))
    for number, line in lines:
        pattern = line.rstrip("/")
        while pattern.endswith(("/*", "/**")):  # everything inside a folder closes the folder
            pattern = pattern.rsplit("/", 1)[0]
        for candidate in (path, *path.parents):
            if fnmatch.fnmatchcase(str(candidate), pattern or "/"):
                return number, line
    return None


def _refuse_never_read(root: str, lines: list[tuple[int, str]]) -> None:
    """Refuse a root that a never-read line matches, itself or through a folder above it."""
    hit = _never_read_match(root, lines)
    if hit:
        raise Refused(
            f"refused: {_printable(root)} matches the never-read list "
            f"(line {hit[0]}: {_printable(hit[1])})"
        )


def _opted_in_roots() -> list[str]:
    """Return the roots of host.yml's `lore_review` rigs, resolved through `projects`."""
    return [root for _, root in _listed_rigs("lore_review", NOT_OPTED_IN)]


def _listed_rigs(key: str, empty: str) -> list[tuple[str, str]]:
    """Return (rig, root) of each rig host.yml's list `key` names, resolved through `projects`."""
    path = _config_home() / "hacf" / "host.yml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = None
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise Refused(f"refused: host.yml cannot be read ({_printable(str(exc))})") from None
    data = data if isinstance(data, dict) else {}
    rigs, projects = data.get(key), data.get("projects")
    if rigs is None or rigs == []:
        raise Refused(empty)
    if not isinstance(rigs, list) or not all(isinstance(rig, str) for rig in rigs):
        raise Refused(f"refused: host.yml {key} is not a list of rig names")
    roots = []
    for rig in rigs:
        root = projects.get(rig) if isinstance(projects, dict) else None
        if not isinstance(root, str) or not os.path.isabs(root):
            raise Refused(
                f"refused: host.yml {key} names {_printable(rig)}, which has no absolute "
                "root in projects"
            )
        roots.append((rig, root))
    return roots


def _remote_label(top: Path) -> str:
    """Return the rig name of host.yml's `lore_review_remote` whose root is this project's top."""
    try:
        rigs = _listed_rigs("lore_review_remote", REMOTE_NOT_LISTED)
    except Refused as exc:
        raise UsageError(str(exc)) from None
    here = os.path.realpath(str(top))
    for rig, root in rigs:
        if os.path.realpath(root) == here:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", rig):
                raise UsageError("refused: the rig name in lore_review_remote is not a plain name")
            return rig
    raise UsageError(REMOTE_NOT_LISTED)


def _review_tops(all_projects: bool) -> list[Path]:
    """Return the git tops to list. Every root passes the never-read list before it is read."""
    never = _never_read_lines()
    if not all_projects:
        _refuse_never_read(os.getcwd(), never)
        top = repo_top()
        _refuse_never_read(str(top), never)
        return [top]
    roots = _opted_in_roots()
    for root in roots:  # by name first: a refused root is not even resolved
        _refuse_never_read(root, never)
    tops: list[Path] = []
    for root in roots:
        real = os.path.realpath(root)
        _refuse_never_read(real, never)
        top = hyper_ledger.repo_toplevel(Path(real)) if os.path.isdir(real) else None
        if top is None or str(top.resolve()) != real:
            raise Refused(f"refused: {_printable(root)} is not the top of a git work tree")
        if Path(real) not in tops:
            tops.append(Path(real))
    return tops


def _page_project(top: Path, data: dict, exclude: frozenset = frozenset()) -> _PageProject:
    """List every PROPOSED node, and every CANON node that is stale or sync would mark stale.

    `exclude` leaves those ids off the page as if they were not listed. With LORE_CONSOLIDATE on,
    a node that is a member of a consolidated one on the page is nested under it, not listed.
    """
    ledger, tree = read_ledger_view(top), TreeView(top)
    entries: list[tuple[dict, str | None, dict]] = []
    shas: dict[str, str] = {}
    left_off: list[str] = []
    for node in _by_id(list(node_map(data).values())):
        status = node.get("status")
        stale = status == "CANON" and (
            node.get("stale") is True or bool(stale_causes(node, top, ledger, tree))
        )
        if not (status == "PROPOSED" or stale) or not ID_RE.fullmatch(node["id"]):
            continue
        if node["id"] in exclude:
            left_off.append(node["id"])
            continue
        try:
            _, body = _body_of(top, node)
            shas[node["id"]] = _sha_text(body)
        except (LoreError, OSError, UnicodeDecodeError):
            body = None
        entries.append((node, body, affects(data, node, top)))
    if not LORE_CONSOLIDATE:
        return _PageProject(top, entries, shas, None, None, {}, tuple(left_off))
    consolidated = _consolidated_record(top, data, [entry[0] for entry in entries])
    index = node_map(data)
    members = {m for record in consolidated.values() for m in record["supersedes"]}
    entries = [entry for entry in entries if entry[0]["id"] not in members]
    shas = {node_id: sha for node_id, sha in shas.items() if node_id not in members}
    consolidated = {k: v for k, v in consolidated.items() if k in shas}
    ledger_stale = {}
    nested: dict[str, list] = {}
    for node_id, record in consolidated.items():
        nested[node_id] = []
        for member_id in record["supersedes"]:
            member = index[member_id]
            try:
                body = _body_of(top, member)[1]
            except (LoreError, OSError, UnicodeDecodeError):
                body = None
            if member.get("stale") is True or (
                member.get("status") == "CANON" and stale_causes(member, top, ledger, tree)
            ):
                ledger_stale[member_id] = member.get("stale_reason") or "sync would mark it stale"
            nested[node_id].append((member, body, ledger_stale.get(member_id)))
    statuses = {
        node_id: {m: index[m].get("status") for m in record["supersedes"]}
        for node_id, record in consolidated.items()
    }
    return _PageProject(top, entries, shas, consolidated, statuses, nested, tuple(left_off))


def _page_text(value: Any) -> str:
    """Escape node text for HTML: controls become visible, and no URL survives in the bytes."""
    shown = "".join(
        f"[U+{ord(char):04X}]"
        if char not in "\n\t" and unicodedata.category(char) in ("Cc", "Cf", "Cs")
        else char
        for char in str(value)
    )
    return html.escape(shown, quote=True).replace("/", "&#47;").replace(":", "&#58;")


def _page_list(value: Any) -> str:
    items = _id_list(value)
    return _page_text(", ".join(items) if items else "none")


def _page_members(node_id: str, members: list) -> str:
    """The read-only nested list of a consolidated node's members: sections, never controls."""
    parts = [
        '<section class="members">'
        f"<h4>Members that approval moves to SUPERSEDED ({len(members)})</h4>\n"
    ]
    for member, body, stale in members:
        shown = _page_text(member["id"])
        parts.append(
            f'<section class="member"><h5>{shown} ({_page_text(member.get("type"))}) '
            f"{_page_text(member.get('title'))}</h5>\n<dl>"
            f"<dt>status</dt><dd>{_page_text(member.get('status'))}</dd>"
            f"<dt>origin</dt><dd>{_page_text(member.get('origin'))}</dd>"
            f"<dt>stale</dt><dd>{_page_text(stale or 'not stale')}</dd></dl>\n"
            f"<pre>\n{_page_text(body) if body is not None else '(body unavailable)'}</pre>\n"
            f"<p>To decide {shown} alone, regenerate the page with "
            f"review-page --exclude {_page_text(node_id)}.</p></section>\n"
        )
    parts.append("</section>\n")
    return "".join(parts)


def _page_node(
    index: int,
    node: dict,
    body: str | None,
    effects: dict,
    sha: str | None,
    members: list | None = None,
    draft: str | None = None,
) -> str:
    node_id, status = node["id"], node.get("status")
    provenance = node.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    rows = [
        ("status", _page_text(status)),
        *[
            (f"anchors {key}", _page_list(_anchor_list(node, "anchors", key)))
            for key in ANCHOR_KEYS
        ],
        ("relates to", _page_list(node.get("relates_to"))),
        ("supersedes", _page_list(node.get("supersedes"))),
        ("origin", _page_text(node.get("origin"))),
        (
            "provenance",
            _page_text("; ".join(f"{key} {provenance.get(key)}" for key in PROVENANCE_KEYS)),
        ),
        ("content sha256", _page_text(sha or "unknown")),
        *[
            (f"approval would {label}", _page_list(effects[key]))
            for key, label in (
                ("supersedes", "supersede"),
                ("retires", "retire"),
                ("reanchors", "re-anchor"),
            )
        ],
    ]
    if node.get("stale") is True or status == "CANON":
        rows.append(("stale", _page_text(node.get("stale_reason") or "sync would mark it stale")))
    head = (
        f"<h3>{_page_text(node_id)} ({_page_text(node.get('type'))}) "
        f'<span class="title">{_page_text(node.get("title"))}</span></h3>\n'
        "<dl>" + "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in rows) + "</dl>\n"
    )
    if body is None:
        return (
            f"<article>{head}<p>Its body file is missing or unusable, so it cannot be decided "
            "here.</p></article>\n"
        )
    note = (
        "<p><strong>apply-review applies decisions to PROPOSED nodes only: it will report this "
        "CANON node as skipped. To retire it or confirm it, use the single-node retire or "
        "review --still-valid verbs.</strong></p>\n"
        if status == "CANON"
        else ""
    )
    name = f"d{index}-{node_id}"
    radios = "".join(
        f'<label><input type="radio" name="{name}" value="{choice}" autocomplete="off"> '
        f"{choice}</label>"
        for choice in PAGE_CHOICES
    )
    example = _page_text(_example_warrant(node))
    attr, shown = "", ""
    button = '<button type="button" class="example">Use example</button>'
    if draft is not None:  # LORE_DRAFT_WARRANT on and --drafts: "Use draft" replaces the example
        attr = f' data-draft="{_page_text(draft)}"'
        shown = f"<p><strong>Draft warrant (read-only):</strong> {_page_text(draft)}</p>\n"
        button = '<button type="button" class="draft">Use draft</button>'
    box = '<textarea rows="3" autocomplete="off"></textarea></label>'
    if status == "CANON":
        asked = f"<label>Warrant (required unless keep){box}"
    else:
        asked = (
            f'<label><span class="ask">Warrant (required unless keep)</span>{box}\n'
            f'<p class="stays" hidden>{FEEDBACK_STAYS}</p>'
        )
    return (
        f'<article data-project="{index}" data-id="{node_id}" data-example="{example}"{attr}>'
        f"{head}<pre>\n{_page_text(body)}</pre>\n{note}"
        f"{_page_members(node_id, members) if members else ''}"
        f"<fieldset><legend>Decision for {node_id}</legend>{radios}</fieldset>\n{shown}"
        f"{asked}\n"
        f"{button}</article>\n"
    )


def render_review_page(
    projects: list[_PageProject], meta: dict, drafts: dict[str, str] | None = None
) -> str:
    """Return the self-contained page: inline style and script, no external reference.

    `drafts` ({id: sentence}, LORE_DRAFT_WARRANT on) gives those nodes "Use draft" in place of
    "Use example"; without it the page is exactly as before.
    """
    script = PAGE_SCRIPT_DRAFTS if drafts else PAGE_SCRIPT
    batch = {
        **meta,
        "projects": [{"root": str(p.top), "nodes": p.shas} for p in projects],
    }
    embedded = json.dumps(batch).replace("<", "\\u003c").replace("/", "\\u002f")
    script_sha = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
    policy = f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_sha}'"
    sections = []
    for index, project in enumerate(projects):
        listed = "".join(
            _page_node(
                index,
                node,
                body,
                effects,
                project.shas.get(node["id"]),
                project.nested.get(node["id"]),
                (drafts or {}).get(node["id"]),
            )
            for node, body, effects in project.entries
        )
        sections.append(
            f"<section><h2>{_page_text(project.top)}</h2>\n"
            f"{listed or '<p>Nothing to review.</p>'}</section>\n"
        )
    total = sum(len(project.shas) for project in projects)
    load = ""
    if LORE_CONSOLIDATE:
        decisions = sum(len(project.entries) for project in projects)
        bodies = sum(len(m) for project in projects for m in project.nested.values())
        load = f"<p>{decisions} decisions, {bodies} member bodies</p>\n"
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Lore review {meta['batch_id']}</title>\n"
        f"<style>{PAGE_STYLE}</style>\n</head>\n<body>\n<header>\n<h1>Lore review</h1>\n"
        f"<p>Batch {meta['batch_id']}, made {_page_text(meta['created_at'])}, expires "
        f"{_page_text(meta['expires_at'])}.</p>\n"
        f'<p><output id="counter">0 chosen of {total}</output> '
        '<button type="button" id="copy">Copy chosen decisions</button> '
        '<button type="button" id="save" hidden>Save file</button></p>\n'
        f'{load}<p id="message" role="status"></p>\n</header>\n'
        "<p>Choose each node on its own. Nodes you leave unchosen stay as they are. A warrant is "
        "required for every decision except keep: write it, or for an approve use that node's "
        "example if you choose it.</p>\n"
        "<p>Then press Copy chosen decisions and paste into your agent session (the agent checks "
        "the export, saves it and prints one line), and run that line in your own terminal.</p>\n"
        f"<p>apply-review is {_page_text(PROCEDURAL)}.</p>\n"
        f"{''.join(sections)}"
        f'<script type="application/json" id="batch">{embedded}</script>\n'
        f"<script>{script}</script>\n</body>\n</html>\n"
    )


def _default_page_path(tops: list[Path], all_projects: bool, batch_id: str) -> Path:
    """An ignored place: the project's state dir, or the user's state dir for several projects."""
    if not all_projects:
        return tops[0] / STATE_REL / "lore" / "review-pages" / f"{batch_id}.html"
    base = os.environ.get("XDG_STATE_HOME", "")
    state = Path(base) if os.path.isabs(base) else Path.home() / ".local" / "state"
    return state / "hacf" / "lore-review" / f"{batch_id}.html"


def do_review_page(
    all_projects: bool,
    out: str | None,
    ttl_hours: int,
    exclude: tuple[str, ...] = (),
    drafts_file: str | None = None,
) -> tuple[Path, int, int]:
    """Write the page and one batch record per project; return (page, nodes, projects)."""
    _refuse_outbox("review-page")
    if drafts_file is not None:
        if not LORE_DRAFT_WARRANT:
            raise UsageError(DRAFT_OFF)
        if all_projects:
            raise UsageError("refused: --drafts takes one project, the current one")
    now = _now().replace(microsecond=0)
    try:
        expires = now + timedelta(hours=ttl_hours)
    except OverflowError:
        raise UsageError("--ttl-hours is too large") from None
    if ttl_hours < 1:
        raise UsageError("--ttl-hours must be at least 1")
    tops = _review_tops(all_projects)
    projects = []
    for top in tops:
        _, data = read_graph(top)
        if data is None:
            print(f"notice: {_printable(str(top))}: {NO_GRAPH}; it is not on the page")
            continue
        projects.append(_page_project(top, data, frozenset(exclude)))
    if not projects:
        raise Refused(NO_GRAPH)
    left_off = {node_id for project in projects for node_id in project.excluded}
    for node_id in dict.fromkeys(exclude):
        if node_id not in left_off:
            print(f"notice: --exclude {_printable(node_id)}: not on the page")
    drafts = None
    if drafts_file is not None:
        proposed = {
            n["id"]: n for p in projects for n, _, _ in p.entries if n.get("status") == "PROPOSED"
        }
        drafts = _load_drafts(drafts_file, proposed)
    batch_id = f"review-{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
    meta = {
        "batch_id": batch_id,
        "nonce": secrets.token_hex(16),
        "created_at": now.isoformat(),
        "expires_at": expires.isoformat(),
    }
    rel = f"{REVIEW_BATCHES_REL}/{batch_id}.json"
    for project in projects:
        if _symlink_in(project.top, rel):
            raise Conflict(f"{rel} is or passes through a symlink in {project.top}")
    page = Path(out) if out else _default_page_path(tops, all_projects, batch_id)
    text = render_review_page(projects, meta, drafts)
    try:  # exclusive and private: it never replaces a file, and it holds the projects' lore
        page.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(page, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise Conflict(f"{page} already exists; name a new file") from None
    except OSError as exc:
        raise UsageError(f"cannot write {page} ({exc})") from None
    written = [page]
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        for project in projects:
            target = project.top / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            record = {**meta, "nodes": project.shas}
            if project.consolidated is not None:
                record["consolidated"] = project.consolidated
                record["consolidated_status"] = project.statuses
            _cas_write(target, None, json.dumps(record, indent=2) + "\n")
            written.append(target)
    except (LoreError, OSError):
        for path in written:  # no page without its records, and no record without its page
            _unlink_quietly(path)
        raise
    return page.resolve(), sum(len(p.shas) for p in projects), len(projects)


# ---------------------------------------------------------------------------
# review-page --remote: one opted-in project's page for the advisor to publish (slice 14)
# ---------------------------------------------------------------------------

# The remote page's script. It builds hacf.lore-review-decisions/v1 and the phone-prompt preview
# from the embedded batch JSON; it has no save, no storage and no network. {N} and {S} in the
# embedded strings are the only format logic: the count of chosen nodes, and o (own words) or d
# (the node's draft, byte for byte).
REMOTE_SCRIPT = """
"use strict";
(function () {
  var batch = JSON.parse(document.getElementById("batch").textContent);
  var nodes = Array.prototype.slice.call(document.querySelectorAll("article[data-id]"));
  var counter = document.getElementById("counter");
  var length = document.getElementById("length");
  var message = document.getElementById("message");
  var preview = document.getElementById("prompt");
  var output = document.getElementById("decisions");

  function chosen(node) {
    return node.querySelector("input[type=radio]:checked");
  }
  function words(text) {
    return text.trim().split(/\\s+/).join(" ").toLowerCase();
  }
  function warrantOf(node) {
    return node.querySelector("textarea").value.trim();
  }
  function sourceOf(node, warrant) {
    var draft = batch.drafts[node.dataset.id];
    return warrant && draft === warrant ? "accepted_draft" : "own";
  }
  function promptText() {
    var lines = [];
    var count = 0;
    nodes.forEach(function (node) {
      var radio = chosen(node);
      if (!radio) {
        return;
      }
      count += 1;
      var letter = sourceOf(node, warrantOf(node)) === "accepted_draft" ? "d" : "o";
      batch.prompt_lines[node.dataset.id][radio.value].forEach(function (line) {
        lines.push(line.replace("{S}", letter));
      });
    });
    return batch.header.replace("{N}", String(count)) + lines.join("\\n");
  }
  function build() {
    var decisions = [];
    var problems = 0;
    nodes.forEach(function (node) {
      var problem = node.querySelector(".problem");
      problem.hidden = true;
      var radio = chosen(node);
      if (!radio) {
        return;
      }
      var warrant = warrantOf(node);
      var title = node.querySelector(".title").textContent;
      if (!warrant || words(warrant) === words(title)) {
        problem.textContent = "This decision needs a warrant (your words, not the title).";
        problem.hidden = false;
        problems += 1;
        return;
      }
      decisions.push({
        id: node.dataset.id,
        decision: radio.value,
        warrant: warrant,
        warrant_source: sourceOf(node, warrant)
      });
    });
    if (problems || !decisions.length) {
      return null;
    }
    return {
      schema: "hacf.lore-review-decisions/v1",
      batch_id: batch.batch_id,
      manifest_sha256: batch.manifest_sha256,
      decisions: decisions
    };
  }
  function refresh() {
    var picked = nodes.filter(chosen);
    var text = picked.length ? promptText() : "";
    var over = text.length > batch.reason_max;
    counter.textContent = picked.length + " chosen of " + nodes.length;
    length.textContent =
      text.length + " of " + batch.reason_max + " characters in the phone prompt";
    preview.textContent = text;
    nodes.forEach(function (node) {
      node.querySelector(".fit").hidden = !(over && chosen(node));
    });
    nodes.forEach(relabel);
    var data = build();
    output.value = data ? JSON.stringify(data, null, 2) : "";
  }
  nodes.forEach(function (node) {
    var button = node.querySelector("button.draft");
    if (button) {
      button.addEventListener("click", function () {
        node.querySelector("textarea").value = batch.drafts[node.dataset.id];
        refresh();
      });
    }
  });
  document.addEventListener("change", refresh);
  document.addEventListener("input", refresh);
  document.getElementById("copy").addEventListener("click", function () {
    var data = build();
    if (!data) {
      message.textContent = "Not copied: choose at least one node and give each a warrant.";
      return;
    }
    var text = JSON.stringify(data, null, 2);
    output.value = text;
    function failed(error) {
      var reason = (error && (error.message || error.name)) || "the browser refused";
      message.textContent =
        "Could not copy (" + reason + "). Select the text in the box and copy it.";
      output.select();
    }
    try {
      if (!navigator.clipboard) {
        throw new Error("no clipboard access");
      }
      navigator.clipboard.writeText(text).then(function () {
        message.textContent =
          "Copied " + data.decisions.length + " decisions. Paste them into the lore session.";
      }, failed);
    } catch (error) {
      failed(error);
    }
  });
  refresh();
})();
"""

REMOTE_SCRIPT = _swap_once(
    REMOTE_SCRIPT,
    "  function promptText() {\n",
    _relabel_script(PLAIN_ASK) + "  function promptText() {\n",
)

# The verdict page's script: "Approve with this draft" chooses approve and fills the draft for its
# own node only. It moves no focus and touches no other node.
REMOTE_SCRIPT_VERDICTS = _swap_once(
    REMOTE_SCRIPT,
    '    var button = node.querySelector("button.draft");\n',
    '    var tap = node.querySelector("button.approve-draft");\n'
    "    if (tap) {\n"
    '      tap.addEventListener("click", function () {\n'
    '        node.querySelector("input[type=radio][value=approve]").checked = true;\n'
    '        node.querySelector("textarea").value = batch.drafts[node.dataset.id];\n'
    "        refresh();\n"
    "      });\n"
    "    }\n"
    '    var button = node.querySelector("button.draft");\n',
)

REMOTE_STYLE = (
    PAGE_STYLE
    + """
.fit, .problem { font-weight: bold; border: 2px solid; padding: .3rem; }
#decisions { font-family: ui-monospace, monospace; }
"""
)

FIT_BANNER = (
    "Too many effects for one phone prompt: decide some of these in your terminal, or choose fewer."
)


# ---------------------------------------------------------------------------
# the lore librarian's verdict file (hacf.lore-verdicts/v1)
# ---------------------------------------------------------------------------

VERDICTS_SCHEMA = "hacf.lore-verdicts/v1"
VERDICT_MODES = ("incremental", "full", "place")
VERDICT_SELECTORS = ("symbols", "files")
VERDICT_VALUES = {
    "PROPOSED": ("approve", "wait", "obsolete"),
    "CANON": ("keep", "supersede", "replace", "retire"),
}
VERDICT_REASONED = ("obsolete", "replace", "retire")
_VERDICT_TOP = ("schema", "tag", "mode", "selector", "graph_sha256", "verdicts", "report")
_VERDICT_KEYS = (
    "value",
    "sha",
    "draft",
    "reason",
    "evidence",
    "missing",
    "successor",
    "with",
    "carried_from",
)
_PATH_ENDINGS = (".py", ".md", ".sh", ".yml", ".yaml", ".json", ".toml", ".txt")


class Verdict(NamedTuple):
    """One node's verdict as written, and whether its sha is still the node's page sha."""

    entry: dict
    current: bool


def page_shas(top: Path, data: dict) -> dict[str, str]:
    """The page's content sha256 of every node it lists (what a verdict's sha binds)."""
    return _page_project(top, data).shas


def _verdict_refused(name: str, rule: str) -> UsageError:
    return UsageError(f"refused: verdicts {_printable(name)}: {rule}")


def _one_line(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= DRAFT_MAX
        and value.strip() != ""
        and value.splitlines() == [value]
    )


def _check_verdict(node_id: str, entry: Any, index: dict[str, dict]) -> None:
    """Refuse one verdict that breaks a rule of the schema."""

    def refuse(rule: str) -> None:
        raise _verdict_refused(node_id, rule)

    if node_id not in index:
        refuse("not a node in the graph")
    if not isinstance(entry, dict):
        refuse("the verdict is not an object")
    for key in entry:
        if key not in _VERDICT_KEYS:
            refuse(f"unknown key {_printable(str(key))}")
    status, value = index[node_id].get("status"), entry.get("value")
    if value not in VERDICT_VALUES.get(status, ()):
        refuse(f"that value is not valid for a {status} node")
    if not isinstance(entry.get("sha"), str):
        refuse("sha must be a string")
    if value == "approve":
        draft = entry.get("draft")
        if not isinstance(draft, str):
            refuse("approve needs a draft")
        problem = _draft_problem(draft.strip(), index[node_id])
        if problem:
            refuse(problem.removeprefix("refused: "))
    elif "draft" in entry:
        refuse("only approve has a draft")
    for key, needed in (("reason", VERDICT_REASONED), ("missing", ("wait",))):
        if value in needed and key not in entry:
            refuse(f"{value} needs {key}")
        if value not in needed and key in entry:
            refuse(f"{value} has no {key}")
    for key in ("reason", "evidence", "missing"):
        if key in entry and not _one_line(entry[key]):
            refuse(f"{key} must be one line of 1-{DRAFT_MAX} characters")
    if "successor" in entry and not (
        isinstance(entry["successor"], str) and entry["successor"] in index
    ):
        refuse("successor is not a node in the graph")
    others = entry.get("with", [])
    if not isinstance(others, list) or not all(isinstance(o, str) and o in index for o in others):
        refuse("with must list nodes in the graph")


def _check_verdict_pairs(verdicts: dict[str, dict], index: dict[str, dict]) -> None:
    """Refuse a PROPOSED supersede pair that the page cannot offer (R827, P437)."""
    for x_id in sorted(verdicts):
        value = verdicts[x_id]["value"]
        for y_id in _id_list(index[x_id].get("supersedes")):
            if y_id == x_id or index.get(y_id, {}).get("status") != "PROPOSED":
                continue
            other = verdicts.get(y_id, {})
            pair = f"{x_id} supersedes {y_id}"
            if value == "approve":
                if other.get("value") != "obsolete" or other.get("successor") != x_id:
                    raise _verdict_refused(
                        x_id, f"{pair}, so {y_id} must be obsolete with successor {x_id}"
                    )
            elif value == "obsolete" and other.get("value") in ("approve", "obsolete"):
                raise _verdict_refused(x_id, f"{pair}: decide one now and put the other in wait")


def load_verdicts(path: str, data: dict, shas: dict[str, str]) -> dict[str, Verdict]:
    """Return {id: Verdict} of a verdict file; refuse (exit 2) one that breaks a rule.

    A stale sha is not refused: its Verdict is not current. The one reader of the schema.
    """
    try:
        doc = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        raise _verdict_refused("file", "not a readable UTF-8 JSON file") from None
    if not isinstance(doc, dict):
        raise _verdict_refused("file", "not a JSON object")
    for key in doc:
        if key not in _VERDICT_TOP:
            raise _verdict_refused("file", f"unknown key {_printable(str(key))}")
    if doc.get("schema") != VERDICTS_SCHEMA:
        raise _verdict_refused("file", f"schema is not {VERDICTS_SCHEMA}")
    if doc.get("mode") not in VERDICT_MODES:
        raise _verdict_refused("file", "mode is not incremental, full or place")
    if doc.get("selector") not in VERDICT_SELECTORS:
        raise _verdict_refused("file", "selector is not symbols or files")
    graph_sha = doc.get("graph_sha256")
    if not (isinstance(graph_sha, str) and re.fullmatch(r"[0-9a-f]{64}", graph_sha)):
        raise _verdict_refused("file", "graph_sha256 is not 64 hex characters")
    if "report" in doc and not isinstance(doc["report"], dict):
        raise _verdict_refused("file", "report is not an object")
    verdicts = doc.get("verdicts")
    if not isinstance(verdicts, dict):
        raise _verdict_refused("file", "verdicts is not an object")
    index = node_map(data)
    for node_id, entry in verdicts.items():
        _check_verdict(node_id, entry, index)
    _check_verdict_pairs(verdicts, index)
    return {
        node_id: Verdict(entry, entry["sha"] == shas.get(node_id))
        for node_id, entry in verdicts.items()
    }


class _VerdictPlan(NamedTuple):
    """What --verdicts leaves off, and what the page says about the rest."""

    left_off: frozenset
    counts: dict  # wait, unjudged, changed, held
    held: dict  # {X: [the Y its approval supersedes, held for a later page]}


def _verdict_plan(
    top: Path, data: dict, verdicts: dict[str, Verdict], excluded: frozenset
) -> _VerdictPlan:
    """Sort every PROPOSED node not already excluded into the page or a reason it is left off.

    A member of a consolidated node the page lists stays nested under it, as without verdicts.
    """
    index = node_map(data)
    ids = [
        n
        for n, node in index.items()
        if node.get("status") == "PROPOSED" and ID_RE.fullmatch(n) and n not in excluded
    ]
    approved = {n for n, v in verdicts.items() if v.entry["value"] == "approve"}
    consolidated = {
        n
        for n in ids
        if LORE_CONSOLIDATE
        and index[n].get("context") == "consolidation"
        and not consolidated_problems(data, index[n], top)
    }
    held: dict[str, list[str]] = {}
    for x_id in sorted(approved - consolidated, key=_id_key):
        for y_id in _id_list(index[x_id].get("supersedes")):
            if y_id != x_id and y_id in ids:
                held.setdefault(x_id, []).append(y_id)
    why: dict[str, str] = {y: "held" for ys in held.values() for y in ys}
    for node_id in ids:
        if node_id in why:
            continue
        verdict = verdicts.get(node_id)
        if verdict is None:
            why[node_id] = "unjudged"
        elif not verdict.current:
            why[node_id] = "changed"
        elif verdict.entry["value"] == "wait":
            why[node_id] = "wait"
    for x_id in consolidated:
        if x_id not in why:
            for member in _id_list(index[x_id].get("supersedes")):
                why.pop(member, None)  # an excluded one was never sorted
    counts = {key: 0 for key in ("wait", "unjudged", "changed", "held")}
    for reason in why.values():
        counts[reason] += 1
    return _VerdictPlan(frozenset(why), counts, held)


def _check_shown_paths(
    top: Path, verdicts: dict[str, Verdict], ids: list[str], never: list[tuple[int, str]]
) -> None:
    """Refuse when a path in a shown draft, reason or evidence line matches the never-read list."""
    for node_id in ids:
        entry = verdicts[node_id].entry
        for key in ("draft", "reason", "evidence"):
            text = entry.get(key, "")
            words = text.split() + re.split(r"[\s`'\"()\[\]{}<>,;=|]+", text)
            for word in words:
                token = word.lstrip("`'\"([{<").rstrip("`'\")]}>.,;:!?")
                token = re.sub(r"(:\d+(-\d+)?)+$", "", token)
                if "/" not in token and not token.endswith(_PATH_ENDINGS):
                    continue
                hit = _never_read_match(
                    os.path.normpath(os.path.join(top, os.path.expanduser(token))), never
                )
                if hit:
                    raise _verdict_refused(
                        node_id, f"its text names a path on the never-read list (line {hit[0]})"
                    )


def _left_off_line(counts: dict) -> str:
    held = f", held {counts['held']}" if counts["held"] else ""
    return (
        f"<p>Left off: {sum(counts.values())} (wait {counts['wait']}, no verdict "
        f"{counts['unjudged']}, changed since read {counts['changed']}{held})</p>\n"
    )


def _verdict_html(entry: dict, held: list[str]) -> str:
    """The read-only lines of one article: the recommendation, its evidence and reason."""
    lines = [f"<p><strong>Recommendation: {_page_text(entry['value'])}</strong></p>"]
    if "evidence" in entry:
        shown = _page_text(entry["evidence"])
        lines.append(f"<p><strong>Evidence (read-only):</strong> {shown}</p>")
    if "reason" in entry:
        lines.append(
            "<p><strong>Why the librarian recommends rejecting (read-only):</strong> "
            f"{_page_text(entry['reason'])}</p>"
        )
    lines += [f"<p>{_page_text(y)} stays PROPOSED; reject it on a later page.</p>" for y in held]
    return "\n".join(lines) + "\n"


class _RemoteNode(NamedTuple):
    """One node the remote page offers, with the effects bound to it at page time."""

    node: dict
    body: str
    effects: dict  # affects(): supersedes, retires, reanchors (ids)
    sha: str
    members: list | None  # slice 13's nested members of a consolidated node
    bound: list[dict]  # [{id, title, kind, status, sha}]


def _load_drafts(
    path: str, nodes: dict[str, dict], dropped: frozenset = frozenset()
) -> dict[str, str]:
    """Read {id: sentence}; each must be for a node on the page and pass slice 08's draft rules.

    A draft for an id in `dropped` (the remote page's --exclude: excluded, or sent to the
    terminal because it would move an excluded node) is left out with a notice instead.
    """
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise UsageError(f"--drafts {path} is not a readable UTF-8 JSON file ({exc})") from None
    if not isinstance(data, dict):
        raise UsageError("refused: --drafts must be a JSON object {id: one sentence}")
    drafts = {}
    for node_id, text in data.items():
        shown = _printable(str(node_id))
        if node_id in dropped:
            print(f"notice: --drafts: draft for {shown} dropped (not offered with --exclude)")
            continue
        if node_id not in nodes:
            raise UsageError(f"refused: draft for {shown}: not a node on the page")
        if not isinstance(text, str):
            raise UsageError(f"refused: draft for {shown}: not a string")
        problem = _draft_problem(text.strip(), nodes[node_id])
        if problem:
            raise UsageError(f"{problem} (draft for {shown})")
        drafts[node_id] = text.strip()
    return drafts


def _prompt_lines(node_id: str, bound: list[dict]) -> dict[str, list[str]]:
    """The D12 lines of each choice; {S} is o or d, filled on the page."""
    lines = {}
    for choice, letter in REMOTE_CHOICES:
        head = f"{node_id}:{letter}:{{S}}"
        if choice == "approve":
            lines[choice] = [head] + [
                f'  {item["kind"]} {item["id"]} "'
                + " ".join(str(item["title"]).split())[:REMOTE_TITLE_MAX]
                + '"'
                for item in bound
            ]
        elif choice == "reject":
            lines[choice] = [head]
        else:
            lines[choice] = [head + " (feedback to the lead)"]
    return lines


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _remote_entries(
    top: Path,
    data: dict,
    project: _PageProject,
    never: list[tuple[int, str]],
    exclude: frozenset = frozenset(),
) -> tuple[list[_RemoteNode], list[tuple[str, str, str]]]:
    """Split the PROPOSED nodes into (offered, [(id, title, reason) for the terminal]).

    An id in `exclude` is already off the page; its paths are not shown, so not checked, and a
    node that would supersede or retire it, or holds it as a member, goes to the terminal.
    """
    index = node_map(data)
    offered: list[_RemoteNode] = []
    terminal: list[tuple[str, str, str]] = []
    for node, body, effects in project.entries:
        if node.get("status") != "PROPOSED":
            continue
        node_id, title = node["id"], str(node.get("title") or "")
        shown = [
            node.get("pointer", {}).get("path") if isinstance(node.get("pointer"), dict) else None
        ]
        shown += _anchor_list(node, "anchors", "files")
        for member, _, _ in project.nested.get(node_id, []):
            if member.get("id") in exclude:
                continue
            shown.append((member.get("pointer") or {}).get("path"))
            shown += _anchor_list(member, "anchors", "files")
        for _, target in [("supersedes", t) for t in effects["supersedes"]] + [
            ("retires", t) for t in effects["retires"]
        ]:
            if target in exclude:
                continue
            pointer = index.get(target, {}).get("pointer")
            shown.append(pointer.get("path") if isinstance(pointer, dict) else None)
            shown += _anchor_list(index.get(target, {}), "anchors", "files")
        for rel in shown:
            if not isinstance(rel, str) or rel.startswith("/") or ".." in rel.split("/"):
                raise UsageError(
                    f"refused: {_printable(node_id)} names a path the page cannot show"
                )
            hit = _never_read_match(os.path.normpath(str(top / rel)), never)
            if hit:
                raise UsageError(
                    "refused: a path the page would show matches the never-read list "
                    f"(line {hit[0]})"
                )
        targets = [("supersedes", t) for t in effects["supersedes"]]
        targets += [("retires", t) for t in effects["retires"]]
        reason = None
        members = [member.get("id") for member, _, _ in project.nested.get(node_id, [])]
        if any(t in exclude for _, t in targets) or any(m in exclude for m in members):
            reason = REMOTE_EXCLUDED_EFFECT
        elif body is None or node_id not in project.shas:
            reason = "its body file is missing or unusable"
        elif _has_pending(top, node_id):
            reason = "a single-node approval request is pending"
        elif any(index.get(t, {}).get("origin") == "user-decision" for _, t in targets):
            reason = "it would supersede a node the person decided (origin user-decision)"
        bound: list[dict] = []
        if reason is None:
            try:
                bindings = _bind_targets(top, data, [t for _, t in targets])
            except (LoreError, OSError, UnicodeDecodeError):
                bindings = None
                reason = "an effect's body file is missing or unusable"
            if bindings is not None:
                bound = [
                    {
                        "id": t,
                        "title": str(index[t].get("title") or ""),
                        "kind": kind,
                        "status": bindings[t]["status"],
                        "sha": bindings[t]["sha"],
                    }
                    for kind, t in targets
                ]
        if reason is not None:
            terminal.append((node_id, title, reason))
            continue
        assert body is not None
        offered.append(
            _RemoteNode(
                node, body, effects, project.shas[node_id], project.nested.get(node_id), bound
            )
        )
    return offered, terminal


def _remote_node_html(
    item: _RemoteNode, index: int, draft: str | None, verdict: str = "", tap: bool = False
) -> str:
    node = item.node
    node_id = node["id"]
    rows = [
        ("status", _page_text(node.get("status"))),
        *[
            (f"anchors {key}", _page_list(_anchor_list(node, "anchors", key)))
            for key in ANCHOR_KEYS
        ],
        ("relates to", _page_list(node.get("relates_to"))),
        ("supersedes", _page_list(node.get("supersedes"))),
        ("origin", _page_text(node.get("origin"))),
        ("content sha256", _page_text(item.sha)),
    ]
    head = (
        f"<h3>{_page_text(node_id)} ({_page_text(node.get('type'))}) "
        f'<span class="title">{_page_text(node.get("title"))}</span></h3>\n'
        "<dl>" + "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in rows) + "</dl>\n"
    )
    effects = ""
    if item.bound:
        listed = "".join(
            f"<li>{_page_text(e['kind'])} {_page_text(e['id'])} {_page_text(e['title'])}</li>"
            for e in item.bound
        )
        effects = (
            f'<section class="effects"><h4>Approving this also:</h4><ul>{listed}</ul></section>\n'
        )
    name = f"d{index}-{node_id}"
    radios = "".join(
        f'<label><input type="radio" name="{name}" value="{choice}" autocomplete="off"> '
        f"{choice}</label>"
        for choice, _ in REMOTE_CHOICES
    )
    drafted, button = "", ""
    if draft is not None:
        drafted = f"<p><strong>Draft warrant (read-only):</strong> {_page_text(draft)}</p>\n"
        button = '<button type="button" class="draft">Use draft</button>\n'
    if tap:
        button += '<button type="button" class="approve-draft">Approve with this draft</button>\n'
    return (
        f'<article data-id="{node_id}">{head}{verdict}'
        f"<pre>\n{_page_text(item.body)}</pre>\n{effects}"
        f"{_page_members(node_id, item.members) if item.members else ''}"
        f"<fieldset><legend>Decision for {node_id}</legend>{radios}</fieldset>\n{drafted}"
        f'<label><span class="ask">{PLAIN_ASK[0]}</span>'
        '<textarea rows="3" autocomplete="off"></textarea></label>\n'
        f'<p class="stays" hidden>{FEEDBACK_STAYS}</p>\n'
        f'{button}<p class="problem" role="alert" hidden></p>\n'
        f'<p class="fit" role="alert" hidden>{FIT_BANNER}</p></article>\n'
    )


def _section(title: str, listed: str) -> str:
    return f"<section><h2>{title}</h2>\n{listed or '<p>Nothing to decide here.</p>'}</section>\n"


def _one_section(offered: list[_RemoteNode], drafts: dict[str, str]) -> str:
    listed = "".join(_remote_node_html(item, 0, drafts.get(item.node["id"])) for item in offered)
    return _section("Decide here", listed)


def _verdict_sections(
    verdicts: dict[str, Verdict],
    held: dict[str, list[str]],
    offered: list[_RemoteNode],
    drafts: dict[str, str],
) -> str:
    out = ""
    for value, title in (
        ("approve", "Recommended: approve"),
        ("obsolete", "Recommended: reject (superseded or obsolete)"),
    ):
        listed = ""
        for item in offered:
            node_id = item.node["id"]
            entry = verdicts[node_id].entry
            if entry["value"] == value:
                extra = _verdict_html(entry, held.get(node_id, []))
                listed += _remote_node_html(item, 0, drafts.get(node_id), extra, value == "approve")
        out += _section(title, listed)
    return out


def render_remote_page(
    offered: list[_RemoteNode],
    terminal: list[tuple[str, str, str]],
    meta: dict,
    export_text: str,
    drafts: dict[str, str],
    script: str = REMOTE_SCRIPT,
    layout: Callable[[list[_RemoteNode], dict[str, str]], str] | None = None,
    note: str = "",
) -> str:
    """Return the self-contained remote page: no root, path, user name or nonce anywhere."""
    script_sha = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
    policy = f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_sha}'"
    embedded = export_text.replace("<", "\\u003c").replace("/", "\\u002f")
    sections = (layout or _one_section)(offered, drafts)
    elsewhere = ""
    if terminal:
        rows = "".join(
            f"<li>{_page_text(i)} {_page_text(t)}: {_page_text(r)}</li>" for i, t, r in terminal
        )
        elsewhere = f"<section><h2>Decide these in your terminal</h2>\n<ul>{rows}</ul></section>\n"
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Lore review {meta['batch_id']}</title>\n"
        f"<style>{REMOTE_STYLE}</style>\n</head>\n<body>\n<header>\n<h1>Lore review</h1>\n"
        f"<p>Lore for {_page_text(REMOTE_PAGE_LABEL)}. Batch {meta['batch_id']}, made "
        f"{_page_text(meta['created_at'])}, expires {_page_text(meta['expires_at'])}.</p>\n"
        f'<p><output id="counter">0 chosen of {len(offered)}</output> '
        '<output id="length"></output></p>\n'
        f'{note}<p id="message" role="status"></p>\n</header>\n'
        "<p>Choose each node on its own; a node you leave unchosen stays as it is. Every decision "
        "needs a warrant in your own words, or that node's own draft copied by its draft "
        "button. Each "
        "node lists what approving it also moves.</p>\n"
        '<p>The prompt your phone will show reads:</p>\n<pre id="prompt"></pre>\n'
        f"{sections}"
        f"{elsewhere}"
        "<section><h2>Your decisions</h2>\n"
        "<p>Press Copy decisions and paste the text into the project's lore session.</p>\n"
        '<textarea id="decisions" rows="8" readonly autocomplete="off"></textarea>\n'
        '<button type="button" id="copy">Copy decisions</button></section>\n'
        f'<script type="application/json" id="batch">{embedded}</script>\n'
        f"<script>{script}</script>\n</body>\n</html>\n"
    )


_SCANNER_NAME = "hacf-payload-scan.py"
_RIG_YAML_MAX = 1 << 20


def _component_fault(path: Path, kind: str) -> str | None:
    """Check one component by lstat: None if absent, else "" when it passes or a fixed fault."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return "cannot be checked"
    if stat.S_ISLNK(info.st_mode):
        return "is a symlink"
    if kind == "dir" and not stat.S_ISDIR(info.st_mode):
        return "is not a directory"
    if kind == "file" and not stat.S_ISREG(info.st_mode):
        return "is not a regular file"
    if info.st_uid != os.getuid():
        return "is not owned by this user"
    if info.st_mode & stat.S_IWOTH:
        return "is writable by others"
    return ""


def _home_fault(path: Path) -> str | None:
    """Check the OpenRig home or its specs dir by stat (links followed): as _component_fault."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError:
        return "cannot be checked"
    if not stat.S_ISDIR(info.st_mode):
        return "is not a directory"
    if info.st_uid != os.getuid():
        return "is not owned by this user"
    if info.st_mode & stat.S_IWOTH:
        return "is writable by others"
    return ""


def _kit_scanner(top: Path, rig: str) -> tuple[str | None, str | None]:
    """Return (path, None), (None, fault) or (None, None): the kit's scanner, by layout.

    Candidate 1 is the repo layout <top>/openrig/hacf/bin/, tried only if <top>/openrig exists;
    candidate 2 is the rig's live spec <OpenRig home>/specs/<rig>/bin/, tried only if
    specs/<rig> exists, and only when its rig.yaml names this rig. Every component is a real dir
    or file owned by this user and not writable by others (group-writable is allowed). A fault is
    a fixed string: it never holds a path, the rig name or rig.yaml's name.
    """
    where = "the repo's kit"
    parts = (("openrig", "dir", "openrig dir"), ("hacf", "dir", "hacf dir"))
    parts += (("bin", "dir", "bin dir"), (_SCANNER_NAME, "file", "scanner"))
    path = top
    for name, kind, shown in parts:
        path = path / name
        fault = _component_fault(path, kind)
        if fault is None:
            break
        if fault:
            return None, f"{where} {shown} {fault}"
    else:
        return str(path), None
    where = "the rig spec's"
    value = os.environ.get("OPENRIG_HOME", "")
    home = Path(value) if value and os.path.isabs(value) else Path.home() / ".openrig"
    for path, shown in ((home, "OpenRig home"), (home / "specs", "specs dir")):
        fault = _home_fault(path)
        if fault is None:
            return None, None
        if fault:
            return None, f"{where} {shown} {fault}"
    spec = home / "specs" / rig
    try:
        os.lstat(spec)
    except FileNotFoundError:
        return None, None
    except OSError:
        return None, f"{where} rig dir cannot be checked"
    parts = (("", "dir", "rig dir"), ("rig.yaml", "file", "rig.yaml"))
    parts += (("bin", "dir", "bin dir"), (f"bin/{_SCANNER_NAME}", "file", "scanner"))
    for name, kind, shown in parts:
        fault = _component_fault(spec / name if name else spec, kind)
        if fault is None:
            return None, f"{where} {shown} is not there"
        if fault:
            return None, f"{where} {shown} {fault}"
    try:
        descriptor = os.open(spec / "rig.yaml", os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as handle:
            raw = handle.read(_RIG_YAML_MAX + 1)
    except OSError:
        return None, f"{where} rig.yaml cannot be checked"
    if len(raw) > _RIG_YAML_MAX:
        return None, f"{where} rig.yaml is over 1 MiB"
    try:
        loaded = yaml.safe_load(raw)
    except Exception:  # noqa: BLE001 - any parse failure is the same fault
        return None, f"{where} rig.yaml is not valid YAML"
    if not isinstance(loaded, dict):
        return None, f"{where} rig.yaml is not a mapping"
    if loaded.get("name") != rig:
        return None, f"{where} rig.yaml names another rig"
    return str(spec / "bin" / _SCANNER_NAME), None


def _scan_remote(
    page_text: str, export_text: str, scanner: str | None, top: Path, rig: str
) -> None:
    """Fail closed: refuse unless hacf-payload-scan.py says `clean` about the page and its JSON."""

    def unscanned(reason: str) -> UsageError:
        return UsageError(f"refused: the page could not be scanned ({reason}); nothing was written")

    path = scanner or os.environ.get("HACF_PAYLOAD_SCAN") or ""
    if not path:
        found, fault = _kit_scanner(top, rig)
        if fault is not None:
            raise unscanned(fault)
        path = found or ""
    if not os.path.isfile(path):
        raise unscanned("no scanner found")
    with tempfile.TemporaryDirectory(prefix="hacf-remote-scan-") as scratch:
        tar_path = os.path.join(scratch, "page.tar")
        with tarfile.open(tar_path, "w") as archive:
            for name, text in (("page.html", page_text), ("export.json", export_text)):
                raw = text.encode("utf-8")
                info = tarfile.TarInfo(name)
                info.size = len(raw)
                archive.addfile(info, io.BytesIO(raw))
        try:
            done = subprocess.run(
                [sys.executable, path, "--tar", tar_path, "--json"],
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
        except (OSError, subprocess.SubprocessError):
            raise unscanned("the scanner did not run") from None
    try:
        report = json.loads(done.stdout)
        result = report.get("result") if isinstance(report, dict) else None
    except ValueError:
        report, result = None, None
    if done.returncode == 1 and result == "hit":
        labels = [str(x) for x in report.get("labels", [])] if isinstance(report, dict) else []
        raise UsageError(
            "refused: the scan found private material ("
            + ", ".join(_printable(x) for x in labels)
            + "); nothing was written"
        )
    if done.returncode != 0 or result != "clean":
        raise unscanned(f"the scanner said {result or 'nothing'}, exit {done.returncode}")


def do_review_page_remote(
    out: str | None,
    ttl_hours: int,
    drafts_file: str | None,
    max_nodes: int | None,
    scanner: str | None,
    exclude: list[str] | tuple[str, ...] = (),
    verdicts_file: str | None = None,
    only: list[str] | tuple[str, ...] = (),
) -> tuple[Path, Path, int, int, int]:
    """Write the remote page, its local manifest and the batch record.

    `exclude` leaves those ids off the page, the export, the manifest and the batch record.
    `only` leaves off every PROPOSED id it does not name, and `verdicts_file` every one the
    librarian does not recommend deciding now, both the same way.

    Returns (page, manifest, offered, left over by --max, decided in the terminal).
    """
    if not LORE_REMOTE_BATCH:
        raise UsageError(REMOTE_OFF)
    _refuse_outbox("review-page")
    now = _now().replace(microsecond=0)
    if ttl_hours < 1:
        raise UsageError("--ttl-hours must be at least 1")
    if max_nodes is not None and max_nodes < 1:
        raise UsageError("--max must be at least 1")
    try:
        expires = now + timedelta(hours=ttl_hours)
    except OverflowError:
        raise UsageError("--ttl-hours is too large") from None
    try:
        (top,) = _review_tops(False)
    except Refused as exc:
        raise UsageError(str(exc)) from None
    label = _remote_label(top)
    try:
        never = _never_read_lines()
    except Refused as exc:
        raise UsageError(str(exc)) from None
    _, data = read_graph(top)
    if data is None:
        raise Refused(NO_GRAPH)
    left_off = frozenset(exclude)
    index = node_map(data)
    if only:
        left_off = frozenset(
            i for i, node in index.items() if node.get("status") == "PROPOSED" and i not in only
        )
    verdicts: dict[str, Verdict] = {}
    plan: _VerdictPlan | None = None
    if verdicts_file is not None:
        verdicts = load_verdicts(verdicts_file, data, page_shas(top, data))
        plan = _verdict_plan(top, data, verdicts, left_off)
        left_off |= plan.left_off
    project = _page_project(top, data, left_off)
    for flag, named in (("--exclude", exclude), ("--only", only)):
        for node_id in dict.fromkeys(named):
            if index.get(node_id, {}).get("status") != "PROPOSED":
                print(f"notice: {flag} {_printable(node_id)}: not on the page")
    offered, terminal = _remote_entries(top, data, project, never, left_off)
    drafts: dict[str, str] = {}
    if drafts_file is not None:
        dropped = left_off | {i for i, _, why in terminal if why == REMOTE_EXCLUDED_EFFECT}
        drafts = _load_drafts(
            drafts_file, {item.node["id"]: item.node for item in offered}, dropped
        )
    if plan is not None:  # sectioned before --max cuts: approvals first
        offered.sort(key=lambda item: verdicts[item.node["id"]].entry["value"] != "approve")
    left = 0
    if max_nodes is not None and len(offered) > max_nodes:
        left = len(offered) - max_nodes
        offered = offered[:max_nodes]
    drafts = {i: t for i, t in drafts.items() if i in {item.node["id"] for item in offered}}
    ids = {item.node["id"] for item in offered}
    script, layout, note = REMOTE_SCRIPT, None, ""
    if plan is not None:
        _check_shown_paths(top, verdicts, [item.node["id"] for item in offered], never)
        drafts = {
            item.node["id"]: verdicts[item.node["id"]].entry["draft"].strip()
            for item in offered
            if verdicts[item.node["id"]].entry["value"] == "approve"
        }
        script = REMOTE_SCRIPT_VERDICTS
        layout = functools.partial(_verdict_sections, verdicts, plan.held)
        note = _left_off_line(plan.counts)
    batch_id = f"review-{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
    meta = {
        "batch_id": batch_id,
        "nonce": secrets.token_hex(16),
        "created_at": now.isoformat(),
        "expires_at": expires.isoformat(),
    }
    manifest = {
        "schema": REMOTE_MANIFEST_SCHEMA,
        **meta,
        "project": label,
        "nodes": {item.node["id"]: {"sha": item.sha, "effects": item.bound} for item in offered},
        "drafts": {
            i: {"text": t, "sha256": hashlib.sha256(t.encode("utf-8")).hexdigest()}
            for i, t in drafts.items()
        },
    }
    manifest_sha = hashlib.sha256(_canonical(manifest).encode("utf-8")).hexdigest()
    export = {
        "schema": REMOTE_SCHEMA,
        "batch_id": batch_id,
        "manifest_sha256": manifest_sha,
        "project": REMOTE_PAGE_LABEL,
        "nodes": {
            item.node["id"]: {
                "sha": item.sha,
                "effects": [{k: e[k] for k in ("id", "title", "kind")} for e in item.bound],
            }
            for item in offered
        },
        "drafts": drafts,
        "prompt_lines": {
            item.node["id"]: _prompt_lines(item.node["id"], item.bound) for item in offered
        },
        "header": f"Remote batch {batch_id}: {{N}} decisions; manifest {manifest_sha[:8]}; ",
        "reason_max": REMOTE_REASON_MAX,
    }
    export_text = json.dumps(export)
    text = render_remote_page(offered, terminal, meta, export_text, drafts, script, layout, note)
    _scan_remote(text, export_text, scanner, top, label)
    manifest["page_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    manifest["export_sha256"] = hashlib.sha256(_canonical(export).encode("utf-8")).hexdigest()
    rel = f"{REVIEW_BATCHES_REL}/{batch_id}.json"
    manifest_rel = f"{REMOTE_REL}/{batch_id}.manifest.json"
    for check in (rel, manifest_rel):
        if _symlink_in(top, check):
            raise Conflict(f"{check} is or passes through a symlink in {top}")
    page = Path(out) if out else _default_page_path([top], False, batch_id)
    written: list[Path] = []
    try:
        for target, content in (
            (page, text),
            (top / manifest_rel, json.dumps(manifest, indent=2) + "\n"),
        ):
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            written.append(target)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(content)
        record = {**meta, "nodes": {item.node["id"]: item.sha for item in offered}}
        if project.consolidated is not None:
            record["consolidated"] = {k: v for k, v in project.consolidated.items() if k in ids}
            record["consolidated_status"] = {
                k: v for k, v in (project.statuses or {}).items() if k in ids
            }
        (top / rel).parent.mkdir(parents=True, exist_ok=True)
        _cas_write(top / rel, None, json.dumps(record, indent=2) + "\n")
        written.append(top / rel)
    except FileExistsError:
        for path in written:
            _unlink_quietly(path)
        raise Conflict(f"{page} already exists; name a new file") from None
    except (LoreError, OSError) as exc:
        for path in written:
            _unlink_quietly(path)
        if isinstance(exc, LoreError):
            raise
        raise UsageError(f"cannot write {page} ({exc})") from None
    return page.resolve(), top / manifest_rel, len(offered), left, len(terminal)


def _repo_rel(top: Path, value: str, what: str) -> str:
    """Return a CLI path (relative to the working directory) as a repo-relative posix path."""
    absolute = Path(os.path.abspath(value))
    path = Path(os.path.realpath(absolute.parent)) / absolute.name
    try:
        rel = path.relative_to(top).as_posix()
    except ValueError:
        raise UsageError(f"{what} {value} is outside the repository") from None
    if rel in ("", "."):
        raise UsageError(f"{what} {value} is the repository itself")
    return rel


def _draft_flag(front: Any) -> bool:
    value = front.get(DRAFT_KEY) if isinstance(front, dict) else None
    return value == 1 and not isinstance(value, bool)


def find_drafts(top: Path) -> list[str]:
    """Return the files under lore/ADRs/ and lore/STORIES/ whose frontmatter marks a draft."""
    found = []
    for folder in (TYPE_DIRS["decision"], TYPE_DIRS["story"]):
        directory = top / folder
        if _symlink_in(top, folder) is not None or not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                front = hyper_spec.parse_frontmatter(_read_text(path)).data
            except (LoreError, hyper_spec.SpecError):
                continue
            if _draft_flag(front):
                found.append(f"{folder}/{path.name}")
    return found


def _timestamp(value: Any, default: str) -> str:
    """Return a timestamp written with its offset (`+00:00` for UTC), else default."""
    parsed = value if isinstance(value, datetime) else _parse_aware(value)
    if not isinstance(parsed, datetime) or parsed.tzinfo is None:
        return default
    return parsed.isoformat()


def _opt_line(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return _printable(text) or None


def draft_node(top: Path, rel: str, at: str) -> dict:
    """Return the PROPOSED node of one draft (status forced; the file is never changed)."""
    folder = rel.rsplit("/", 1)[0]
    if _pointer_problem(rel) is not None or folder not in TYPE_DIRS.values():
        raise UsageError(f"{rel} is not a file under lore/ADRs/ or lore/STORIES/")
    if _symlink_in(top, rel) is not None or not (top / rel).is_file():
        raise UsageError(f"{rel} does not exist or is a symlink")
    raw = (top / rel).read_bytes()
    try:
        front = hyper_spec.parse_frontmatter(raw.decode("utf-8")).data
    except UnicodeDecodeError:
        raise UsageError(f"{rel} is not UTF-8 text") from None
    except hyper_spec.SpecError as exc:
        raise ValidationFailed(f"{rel}: {exc}") from None
    if not _draft_flag(front):
        raise UsageError(f"{rel} is not a lore draft (its frontmatter lacks `{DRAFT_KEY}: 1`)")
    problems: list[str] = []

    def checked(read: Callable[[dict, str], list[str]], value: Any, key: str) -> list[str]:
        try:
            return read({key: value if value is not None else []}, key)
        except UsageError as exc:
            problems.append(str(exc))
            return []

    nid, kind = front.get("id"), front.get("type")
    match = ID_RE.match(nid) if isinstance(nid, str) else None
    if kind not in TYPE_DIRS:
        problems.append("type must be decision or story")
    elif match is None or match.group(1) != TYPE_PREFIX[kind]:
        problems.append(f"id must be {TYPE_PREFIX[kind]}-NNNN")
    else:
        expected = _location_problem({"id": nid, "type": kind, "status": "PROPOSED"}, rel)
        if expected is not None:
            problems.append(f"the file of {nid} must be {expected}")
    title = front.get("title")
    if not isinstance(title, str) or not title.strip() or CONTROL_RE.search(title):
        problems.append("title must be a non-empty single line")
    origin = front.get("origin", "import")
    if origin not in ORIGINS:
        problems.append(f"origin must be one of {', '.join(ORIGINS)}")
    elif origin == USER_DECISION:
        problems.append(
            "origin user-decision cannot be imported; "
            "a person makes a decision binding with the approval verbs"
        )
    context = front.get("context")
    if context is not None and not isinstance(context, str):
        problems.append("context must be a string")
    groups = {}
    for group, keys in (("anchors", ANCHOR_KEYS), ("planned", PLANNED_KEYS)):
        value = front.get(group) or {}
        if not isinstance(value, dict):
            problems.append(f"{group} must be a mapping")
            value = {}
        groups[group] = {
            key: checked(
                _components if key == "components" else _globs if key == "files" else _str_list,
                value.get(key),
                f"{group}.{key}",
            )
            for key in keys
        }
    relates_to = checked(_lore_ids, front.get("relates_to"), "relates_to")
    supersedes = checked(_lore_ids, front.get("supersedes"), "supersedes")
    if problems:
        raise ValidationFailed(f"refused: {rel} is not an importable draft", problems)
    given = front.get("provenance") if isinstance(front.get("provenance"), dict) else {}
    created_at = _timestamp(given.get("created_at"), at)
    return {
        "id": nid,
        "type": kind,
        "title": title.strip(),
        "status": "PROPOSED",
        "origin": origin,
        "context": context,
        "pointer": {"path": rel},
        "content_sha256": _sha_bytes(raw),
        "anchors": groups["anchors"],
        "planned": groups["planned"],
        "relates_to": relates_to,
        "supersedes": supersedes,
        "superseded_by": None,
        "stale": False,
        "stale_reason": None,
        "legacy": None,
        "provenance": {
            "created_by": _opt_line(given.get("created_by")) or "import",
            "created_at": created_at,
            "source": _opt_line(given.get("source")),
            "session_id": _opt_line(given.get("session_id")),
            "run_id": _opt_line(given.get("run_id")),
        },
        "approval": None,
        "history": [
            {
                "at": created_at,
                "from": None,
                "to": "PROPOSED",
                "by": "import",
                "warrant": None,
                "ref": f"import --drafts {rel}",
            }
        ],
    }


def _raise_counter(data: dict, node_id: str) -> None:
    """Raise id_counters to the number of node_id (counters never decrease)."""
    match = ID_RE.match(node_id)
    if match is None:
        return
    counters = data.setdefault("id_counters", {"ADR": 0, "STORY": 0, "CANON": 0})
    current = counters.get(match.group(1))
    counters[match.group(1)] = max(current if isinstance(current, int) else 0, int(match.group(2)))


def _draft_nodes(top: Path, rels: list[str], at: str) -> list[dict]:
    """Return one node per draft; refuse them all, naming every draft that is not importable."""
    nodes: list[dict] = []
    refused: list[tuple[str, ValidationFailed]] = []
    for rel in rels:
        try:
            nodes.append(draft_node(top, rel, at))
        except ValidationFailed as exc:
            refused.append((rel, exc))
    if len(refused) == 1:
        raise refused[0][1]
    if refused:
        raise ValidationFailed(
            f"refused: {len(refused)} files are not importable drafts; nothing was written",
            [f"{rel}: {line}" for rel, exc in refused for line in exc.details or [str(exc)]],
        )
    return nodes


def do_import_drafts(top: Path, rels: list[str]) -> list[str]:
    """Import draft files as PROPOSED nodes, then resolve anchors; return the report lines."""
    at = _runtime.utc_now_iso()
    nodes = _draft_nodes(top, list(dict.fromkeys(rels)), at)
    ids = [node["id"] for node in nodes]
    repeated = sorted({nid for nid in ids if ids.count(nid) > 1})
    if repeated:
        raise UsageError(f"refused: more than one draft claims {', '.join(repeated)}")
    report: list[str] = []

    def mutate(data: dict, txn: _Txn) -> str:
        index = node_map(data)
        conflicts = []
        for node in nodes:
            old = index.get(node["id"])
            if old is not None and (
                old.get("pointer") != node["pointer"]
                or old.get("content_sha256") != node["content_sha256"]
            ):
                conflicts.append(
                    f"{node['id']}: the graph has {old.get('pointer')} sha "
                    f"{str(old.get('content_sha256'))[:12]}; {node['pointer']['path']} has sha "
                    f"{node['content_sha256'][:12]} (run `hyper_lore.py sync` after editing a "
                    "PROPOSED body, or renumber the colliding id)"
                )
        if conflicts:
            raise Conflict("refused: a draft differs from its node; nothing was written", conflicts)
        added = []
        for node in _by_id(nodes):
            if node["id"] in index:
                report.append(f"skipped {node['id']}: already imported with the same content")
                continue
            data["nodes"].append(node)
            _raise_counter(data, node["id"])
            added.append(node["id"])
            report.append(f"imported {node['id']} (PROPOSED) from {node['pointer']['path']}")
        return f"import --drafts: {len(added)} imported, {len(nodes) - len(added)} skipped"

    result = write_graph(top, mutate, create=True)
    assert result is not None  # create=True always writes
    resolved = do_resolve_anchors(top)
    report.append(result.label)
    if resolved is not None:
        report.append(resolved.label)
    return report


class LegacyAdr(NamedTuple):
    """One `NNNN-slug.md` of a docs/adr directory, read for import."""

    rel: str  # repo-relative path of the file
    folder: str  # repo-relative path of its directory
    number: int
    slug: str
    text: str
    title: str
    status: str  # the graph status it maps to
    legacy_status: str | None
    successor: int | None  # the legacy number of the ADR that supersedes it


def legacy_status_text(text: str) -> str | None:
    """Return a legacy ADR's status: frontmatter `status`, a `Status:` line or `## Status`."""
    try:
        front = hyper_spec.parse_frontmatter(text)
        data, body = front.data, front.body
    except hyper_spec.SpecError:
        data, body = None, text
    if isinstance(data, dict) and data.get("status") is not None:
        return str(data["status"])
    lines = body.split("\n")
    in_section = False
    for line, code in zip(lines, hyper_spec._fenced(lines)):
        if code:
            continue
        stripped = line.strip()
        heading = HEADING_RE.match(stripped) if stripped.startswith("#") else None
        if heading:
            if in_section:
                return None  # an empty Status section
            in_section = heading.group(1).strip().casefold() == "status"
            continue
        if in_section and stripped:
            return stripped
        match = STATUS_LINE_RE.match(line)
        if match and match.group(1):
            return match.group(1)
    return None


def map_legacy_status(raw: str | None) -> tuple[str, str | None, int | None]:
    """Map a legacy status to (graph status, legacy.status word, superseding legacy number)."""
    clean = re.sub(r"[*`]", "", raw or "").strip().casefold()
    word = re.match(r"[a-z]+", clean)
    if word is None:
        return "PROPOSED", None, None
    first = word.group(0)
    if first == "superseded":
        found = re.search(r"\bby\b\D*?(\d+)", clean)
        return "SUPERSEDED", first, int(found.group(1)) if found else None
    if first == "deprecated":
        return "RETIRED", first, None
    return "PROPOSED", first, None  # proposed, accepted (Q36) and anything else


def _legacy_title(text: str, slug: str) -> str:
    """Return a legacy ADR's H1 without its `N.` numbering, else its slug as words."""
    try:
        body = hyper_spec.parse_frontmatter(text).body
    except hyper_spec.SpecError:
        body = text
    lines = body.split("\n")
    for line, code in zip(lines, hyper_spec._fenced(lines)):
        if not code and line.startswith("# "):
            title = re.sub(r"^\d+\.\s*", "", " ".join(_printable(line[2:]).split()))
            if title:
                return title
    return " ".join(slug.replace("-", " ").replace("_", " ").split()) or "Untitled decision"


def legacy_adrs(top: Path, folder: str) -> tuple[list[LegacyAdr], list[str]]:
    """Return the ADR files of one directory in number order, and lines for skipped files.

    Redirect stubs (files already moved) are skipped silently; other unreadable files are
    left in place and reported.
    """
    entries, report = [], []
    for path in sorted((top / folder).iterdir(), key=lambda p: p.name):
        match = LEGACY_ADR_RE.match(path.name)
        if match is None:
            continue
        rel = f"{folder}/{path.name}"
        if path.is_symlink() or not path.is_file():
            report.append(f"skipped {rel}: not a regular file (left in place)")
            continue
        try:
            text = _read_text(path)
        except UsageError:
            report.append(f"skipped {rel}: not UTF-8 text (left in place)")
            continue
        if text.startswith(REDIRECT_MARK):
            continue
        status, word, successor = map_legacy_status(legacy_status_text(text))
        number, slug = int(match.group(1)), match.group(2)
        entries.append(
            LegacyAdr(
                rel, folder, number, slug, text, _legacy_title(text, slug), status, word, successor
            )
        )
    entries.sort(key=lambda entry: (entry.number, entry.rel))
    return entries, report


def _relative_link(target: str, folder: str) -> str:
    """Return the posix path from a repo-relative folder to a repo-relative target."""
    return os.path.relpath(target, folder or ".").replace(os.sep, "/")


def redirect_stub(entry: LegacyAdr, node: dict) -> str:
    """Return the stub left at a moved ADR's old path (its first line marks it as a stub)."""
    rel = node["pointer"]["path"]
    return (
        f"{REDIRECT_MARK}{rel} -->\n"
        f"# Moved: {entry.title}\n\n"
        f"This ADR moved, byte-for-byte, to [{rel}]({_relative_link(rel, entry.folder)}). "
        f"It is lore node {node['id']} in `lore_hypergraph.yml`, imported by "
        "`hyper_lore.py import --adr-dirs`.\n"
    )


def readme_stub(folder: str) -> str:
    """Return the README.md left in an imported docs/adr directory."""
    target = TYPE_DIRS["decision"]
    return (
        f"{REDIRECT_MARK}{target}/ -->\n"
        f"# These decision records moved to {target}/\n\n"
        "The architecture decision records of this directory were imported into the HACF lore "
        f"graph (`lore_hypergraph.yml`). Their bodies now live, byte-for-byte, in "
        f"[{target}/]({_relative_link(target, folder)}/); each file left here is a redirect "
        "stub naming its new path. Propose new decisions with "
        "`python3 .agents/scripts/hyper_lore.py propose --type decision`.\n"
    )


def _undo_write(path: Path, written: str, original: str | None) -> Callable[[], None]:
    """Return an undo step that puts back original (None: removes the file it created)."""

    def undo() -> None:
        with contextlib.suppress(LoreError, OSError):
            if original is None:
                _unlink_quietly(path)
            else:
                _cas_write(path, written, original)

    return undo


def _check_adr_dir(top: Path, folder: str) -> None:
    if folder == "lore" or folder.startswith("lore/"):
        raise UsageError(f"--adr-dirs {folder} is inside lore/; import a docs/adr directory")
    if _symlink_in(top, folder) is not None:
        raise Refused(f"--adr-dirs {folder} is or passes through a symlink")
    if not (top / folder).is_dir():
        raise UsageError(f"--adr-dirs {folder} is not a directory")


def _legacy_index(data: dict) -> dict[tuple[str, int], str]:
    """Map (source directory, legacy number) to the node id of every imported legacy ADR."""
    found: dict[tuple[str, int], str] = {}
    for node in nodes_of(data):
        legacy = node.get("legacy")
        source = legacy.get("source") if isinstance(legacy, dict) else None
        if not isinstance(source, str) or not isinstance(node.get("id"), str):
            continue
        folder, _, name = source.rpartition("/")
        match = LEGACY_ADR_RE.match(name)
        if match:
            found.setdefault((folder, int(match.group(1))), node["id"])
    return found


def do_import_adr_dirs(top: Path, folders: list[str], context: str | None) -> list[str]:
    """Import the docs/adr directories given (only those) and return the report lines."""
    context = _single_line(context, "--context") if context is not None else None
    at = _runtime.utc_now_iso()
    run_id = os.environ.get(RUN_ID_ENV) or None
    report: list[str] = []
    batches: list[tuple[str, list[LegacyAdr]]] = []
    for folder in dict.fromkeys(folders):
        _check_adr_dir(top, folder)
        entries, skipped = legacy_adrs(top, folder)
        report.extend(skipped)
        batches.append((folder, entries))

    def mutate(data: dict, txn: _Txn) -> str:
        known = _legacy_index(data)
        taken = set(node_map(data))
        created: list[tuple[LegacyAdr, dict]] = []
        for _, entries in batches:
            for entry in entries:
                node_id = f"ADR-{entry.number:04d}"
                slug = slugify(entry.slug)
                rel = f"{TYPE_DIRS['decision']}/{node_id}{'-' + slug if slug else ''}.md"
                if node_id in taken or os.path.lexists(top / rel):
                    node_id = _allocate(data, "ADR")
                    rel = f"{TYPE_DIRS['decision']}/{node_id}{'-' + slug if slug else ''}.md"
                    report.append(
                        f"renumbered {entry.rel}: ADR-{entry.number:04d} is taken; it is {node_id}"
                    )
                else:
                    _raise_counter(data, node_id)
                if os.path.lexists(top / rel):
                    raise Conflict(f"refused: {rel} already exists; nothing was written")
                _ensure_lore_dir(top, TYPE_DIRS["decision"])
                _cas_write(top / rel, None, entry.text)
                txn.undo.append(_undo_write(top / rel, entry.text, None))
                taken.add(node_id)
                known[(entry.folder, entry.number)] = node_id
                node = {
                    "id": node_id,
                    "type": "decision",
                    "title": entry.title,
                    "status": entry.status,
                    "origin": "import",
                    "context": context,
                    "pointer": {"path": rel},
                    "content_sha256": _sha_text(entry.text),
                    "anchors": {"components": [], "files": [], "symbols": []},
                    "planned": {"components": [], "files": []},
                    "relates_to": [],
                    "supersedes": [],
                    "superseded_by": None,
                    "stale": False,
                    "stale_reason": None,
                    "legacy": {"source": entry.rel, "status": entry.legacy_status},
                    "provenance": {
                        "created_by": "import",
                        "created_at": at,
                        "source": entry.rel,
                        "session_id": None,
                        "run_id": run_id,
                    },
                    "approval": None,
                    "history": [
                        {
                            "at": at,
                            "from": None,
                            "to": entry.status,
                            "by": "import",
                            "warrant": None,
                            "ref": f"import --adr-dirs {entry.rel}",
                        }
                    ],
                }
                data["nodes"].append(node)
                created.append((entry, node))
        index = node_map(data)
        for entry, node in created:
            if node["status"] != "SUPERSEDED":
                continue
            successor = known.get((entry.folder, entry.successor))
            if successor is None or successor == node["id"] or successor not in index:
                node["status"] = node["history"][0]["to"] = "PROPOSED"
                report.append(
                    f"{entry.rel}: its superseding ADR was not imported from {entry.folder}; "
                    "imported as PROPOSED (legacy.status superseded)"
                )
                continue
            node["superseded_by"] = successor
            supersedes = index[successor].get("supersedes")
            if isinstance(supersedes, list) and node["id"] not in supersedes:
                supersedes.append(node["id"])
        for entry, node in created:
            if node["status"] in ("RETIRED", "SUPERSEDED"):
                _place_canon_file(top, node, entry.text, txn)  # R8: every ex-canon status
            stub = redirect_stub(entry, node)
            _cas_write(top / entry.rel, entry.text, stub)
            txn.undo.append(_undo_write(top / entry.rel, stub, entry.text))
            legacy = f", legacy.status {entry.legacy_status}" if entry.legacy_status else ""
            report.append(f"imported {entry.rel} -> {node['id']} ({node['status']}{legacy})")
        moved = {entry.folder for entry, _ in created}
        for folder, _ in batches:
            readme = top / folder / "README.md"
            try:
                current = _read_optional(readme) if not readme.is_symlink() else ""
            except (UsageError, OSError):
                current = ""  # unreadable: kept, like any README that is not an HACF stub
            if current is not None and current.startswith(REDIRECT_MARK):
                continue
            if current is not None:
                report.append(f"kept {folder}/README.md (it is not an HACF stub)")
            elif folder in moved:
                stub = readme_stub(folder)
                _cas_write(readme, None, stub)
                txn.undo.append(_undo_write(readme, stub, None))
                report.append(f"wrote the stub {folder}/README.md")
        return f"import --adr-dirs: {len(created)} imported"

    result = write_graph(top, mutate, create=True)
    assert result is not None  # create=True always writes
    report.append(result.label)
    return report


# ---------------------------------------------------------------------------
# Merge drivers: hacf-lore (the graph) and hacf-generated (MAP.md, CANON.md)
# ---------------------------------------------------------------------------

_MISSING = object()
_CONFLICT = object()
LIST_KEYS = ("relates_to", "supersedes")
GROUP_KEYS = ("anchors", "planned")


def _merge_scalar(base: Any, ours: Any, theirs: Any) -> Any:
    """3-way merge of one value; _CONFLICT when both sides changed it differently."""
    if ours == theirs:
        return ours
    if base is not _MISSING and ours == base:
        return theirs
    if base is not _MISSING and theirs == base:
        return ours
    return _CONFLICT


def _merge_list(base: Any, ours: Any, theirs: Any) -> list:
    """3-way merge of a list as a set: what either side removed goes, what either added stays."""
    b, o, t = (value if isinstance(value, list) else [] for value in (base, ours, theirs))
    removed = [item for item in b if item not in o or item not in t]
    merged: list = []
    for item in o + t:
        if item not in removed and item not in merged:
            merged.append(item)
    return merged


def _merge_history(ours: Any, theirs: Any) -> list:
    """Return the union of two histories, de-duplicated and ordered by `at` (stable)."""
    seen, merged = set(), []
    for entry in (ours if isinstance(ours, list) else []) + (
        theirs if isinstance(theirs, list) else []
    ):
        key = json.dumps(entry, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            merged.append(entry)
    return sorted(
        merged,
        key=lambda e: (_parse_aware(e.get("at")) if isinstance(e, dict) else None) or EPOCH,
    )


def _merge_node(nid: str, base: dict | None, ours: dict, theirs: dict, problems: list[str]) -> dict:
    """3-way merge of one node present on both sides; double changes go to problems."""
    merged: dict = {}
    for key in dict.fromkeys([*ours, *theirs]):
        b = base.get(key, _MISSING) if base is not None else _MISSING
        o, t = ours.get(key, _MISSING), theirs.get(key, _MISSING)
        if key == "history":
            value: Any = _merge_history(o, t)
        elif key in LIST_KEYS:
            value = _merge_list(b, o, t)
        elif key in GROUP_KEYS and isinstance(o, dict) and isinstance(t, dict):
            b_group = b if isinstance(b, dict) else {}
            value = {
                sub: _merge_list(b_group.get(sub), o.get(sub), t.get(sub))
                for sub in dict.fromkeys([*o, *t])
            }
        else:
            value = _merge_scalar(b, o, t)
            if value is _CONFLICT and key == "stale_reason":
                value = o if o is not None else t  # stale itself never conflicts
            elif value is _CONFLICT:
                if key == "status":
                    was = b if b is not _MISSING else "(added on both sides)"
                    problems.append(f"status conflict on {nid}: base {was}, ours {o}, theirs {t}")
                else:
                    problems.append(f"conflict on {nid}: both sides changed {key} differently")
                value = o
        if value is not _MISSING:
            merged[key] = value
    return merged


def _structure_errors(data: dict) -> set[str]:
    """Return the field-level errors of a graph (validate's checks that need no files)."""
    out = _Checker()
    _check_top(out, data)
    counters = data.get("id_counters") if isinstance(data.get("id_counters"), dict) else {}
    nodes = data.get("nodes") if isinstance(data.get("nodes"), list) else []
    for position, node in enumerate(nodes):
        _check_node(out, position, node, counters)
    return {finding.line() for finding in out.findings if finding.severity == "error"}


def merge_graphs(base: dict | None, ours: dict, theirs: dict) -> tuple[dict, list[str]]:
    """Merge three graphs by id; return (merged, problems). Any problem is a conflict.

    Nodes are never deleted: a node one side lacks is taken from the other. A node added on
    both sides with another pointer or content_sha256 is an id collision (renumber one).
    """
    problems = [
        f"{label}: the schema is not {SCHEMA}"
        for label, data in (("ours", ours), ("theirs", theirs))
        if data.get("schema") != SCHEMA
    ]
    b_index, o_index, t_index = node_map(base), node_map(ours), node_map(theirs)
    nodes = []
    for nid in dict.fromkeys([*o_index, *t_index, *b_index]):
        b, o, t = b_index.get(nid), o_index.get(nid), t_index.get(nid)
        if o is None or t is None or o == t:
            nodes.append(copy.deepcopy(o or t or b))
            continue
        same_body = o.get("content_sha256") == t.get("content_sha256")
        if b is None and (o.get("pointer") != t.get("pointer") or not same_body):
            problems.append(
                f"id collision: {nid} was added on both sides with another pointer or content "
                f"(ours {o.get('pointer')}, theirs {t.get('pointer')}); renumber one side's node "
                f"with `hyper_lore.py renumber {nid} <new id>`"
            )
            nodes.append(copy.deepcopy(o))
            continue
        nodes.append(_merge_node(nid, b, o, t, problems))
    counters = {}
    for prefix in PREFIX_TYPE:
        values = [
            data["id_counters"].get(prefix)
            for data in (base, ours, theirs)
            if isinstance(data, dict) and isinstance(data.get("id_counters"), dict)
        ]
        counters[prefix] = max(
            [v for v in values if isinstance(v, int) and not isinstance(v, bool)], default=0
        )
    merged = {"schema": SCHEMA, "id_counters": counters, "nodes": nodes}
    known = _structure_errors(ours) | _structure_errors(theirs)
    problems.extend(
        f"the merged graph would hold an error: {line}"
        for line in sorted(_structure_errors(merged) - known)
    )
    return merged, problems


def _read_side(path: str, label: str) -> dict | None:
    """Parse one merge-driver input; an empty file (no common ancestor) is None."""
    try:
        text = _read_text(Path(path))
    except OSError as exc:
        raise UsageError(f"{label} {path} is not readable ({exc})") from None
    return parse_graph(text, label) if text.strip() else None


def merge_head(top: Path) -> str | None:
    """Return the commit being merged in, or None for rebase, cherry-pick, octopus or no merge.

    `git merge` exports one GITHEAD_<sha> variable to merge drivers (MERGE_HEAD is written
    only after the drivers ran); MERGE_HEAD is the fallback.
    """
    heads = sorted({m.group(1) for key in os.environ if (m := GITHEAD_RE.match(key))})
    if len(heads) == 1:
        return heads[0]
    if heads:
        return None
    proc = _git(["rev-parse", "-q", "--verify", "MERGE_HEAD^{commit}"], top)
    sha = proc.stdout.strip()
    return sha if proc.returncode == 0 and sha else None


def merged_state(top: Path) -> tuple[dict, Callable[[str], str]] | None:
    """Return (merged graph, canon reader) of the merge in progress, or None.

    git (merge-ort) runs drivers before it writes the merged graph or the other side's new
    canon files to the work tree, so both come from git objects: the graph is merged from
    HEAD, the merge head and their single merge base with merge_graphs; a canon file is read
    from either side (the two must agree), else from the work tree.
    """
    theirs = merge_head(top)
    if theirs is None:
        return None
    bases = _git(["merge-base", "--all", "HEAD", theirs], top).stdout.split()
    if len(bases) > 1:
        return None  # a criss-cross merge: index rebuilds after it
    texts = [_git_blob(top, rev, GRAPH_REL) for rev in (*bases[:1], "HEAD", theirs)]
    base_text = texts[0] if bases else None
    ours_text, theirs_text = texts[-2], texts[-1]
    if ours_text is None and theirs_text is None:
        return None
    try:
        graphs = [
            parse_graph(text) if text is not None and text.strip() else None
            for text in (base_text, ours_text, theirs_text)
        ]
    except ValidationFailed:
        return None
    data, problems = merge_graphs(graphs[0], graphs[1] or empty_graph(), graphs[2] or empty_graph())
    if problems:
        return None

    def read(node_id: str) -> str:
        rel = _canon_rel(node_id)
        found = {_git_blob(top, rev, rel) for rev in ("HEAD", theirs)} - {None}
        if len(found) > 1:
            raise Conflict(f"{rel} differs between the two sides")
        if found:
            return found.pop()
        return _canon_reader(top)(node_id)

    return data, read


def _strip_region(text: str) -> str:
    """Return MAP.md text with its generated region emptied (markers kept), when it has one."""
    begin = f"<!-- BEGIN HACF GENERATED: {MAP_REGION} -->"
    if not any(line.rstrip("\r") == begin for line in text.split("\n")):
        return text
    try:
        return hyper_scope.set_generated_region(text, MAP_REGION, [])
    except hyper_spec.SpecError as exc:
        raise Conflict(f"{MAP_REL}: {exc}") from None


def merge_file(top: Path, base: str, ours: str, theirs: str) -> tuple[str, bool]:
    """Run `git merge-file -p` on three texts; return (result, clean)."""
    with tempfile.TemporaryDirectory(prefix="hacf-lore-merge-") as folder:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            path = Path(folder) / name
            _write_plain(path, text)
            paths.append(str(path))
        try:
            proc = subprocess.run(
                ["git", "merge-file", "-p", "-L", "ours", "-L", "base", "-L", "theirs", *paths],
                cwd=str(top),
                capture_output=True,
                timeout=GIT_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Refused(f"git merge-file failed: {exc}") from None
    if proc.returncode >= 128 or proc.returncode < 0:
        raise Refused(f"git merge-file failed: {proc.stderr.decode('utf-8', 'replace').strip()}")
    try:
        return proc.stdout.decode("utf-8"), proc.returncode == 0
    except UnicodeDecodeError:
        raise Refused("git merge-file printed text that is not UTF-8") from None


def _keep_ours(top: Path, rel: str, why: str) -> int:
    """The hacf-generated fallback: keep ours, touch needs-index, exit 0 (R8)."""
    _flag_needs_index(top)
    print(
        f"merge-generated: {rel}: kept ours ({why}); {NEEDS_INDEX_REL} is set, so validate "
        f"fails until `hyper_lore.py index` runs after the merge",
        file=sys.stderr,
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# renumber and install-drivers
# ---------------------------------------------------------------------------


def _renamed_rel(rel: str, old: str, new: str) -> str:
    """Return a pointer-like path with the leading old id of its file name replaced by new."""
    folder, _, name = rel.rpartition("/")
    if name == f"{old}.md" or name.startswith(f"{old}-"):
        return f"{folder}/{new}{name[len(old) :]}"
    return rel


def _mentions(text: str, node_id: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(node_id)}(?!\d)", text) is not None


def lore_ref_writes(top: Path, old: str, new: str) -> list[hyper_spec.Write]:
    """Plan the `lore_refs` rewrites of missions/**/SPEC.md (mission and slice frontmatter)."""
    with _spec_errors():
        mroot = hyper_spec.missions_root(top)
        writes = []
        for path in hyper_spec.spec_files(mroot):
            if path.is_symlink():
                continue
            text = _read_text(path)
            refs = (hyper_spec.parse_frontmatter(text).data or {}).get("lore_refs")
            if not isinstance(refs, list) or old not in refs:
                continue
            new_refs = list(dict.fromkeys(new if ref == old else ref for ref in refs))
            kind = hyper_spec.MISSION if path.parent.parent == mroot else hyper_spec.SLICE
            writes.append(
                hyper_spec.Write(
                    path, text, hyper_spec.splice_owned(text, kind, {"lore_refs": new_refs})
                )
            )
    return writes


def commit_mentions(top: Path, node_id: str) -> list[str]:
    """Return `<short sha> <subject>` for each commit on HEAD whose message names node_id."""
    proc = _git(["log", "-F", f"--grep={node_id}", "--format=%H%x1f%B%x1e"], top)
    found = []
    for record in proc.stdout.split("\x1e") if proc.returncode == 0 else []:
        sha, _, message = record.strip().partition("\x1f")
        if sha and _mentions(message, node_id):
            subject = message.strip().splitlines()[0] if message.strip() else ""
            found.append(f"{sha[:12]} {_summary(subject)}")
    return found


def do_renumber(top: Path, old: str, new: str) -> list[str]:
    """Rename one node and rewrite every in-repo reference to it; return the report lines."""
    _refuse_outbox("renumber")
    old_match, new_match = ID_RE.match(old), ID_RE.match(new)
    if old_match is None or new_match is None:
        raise UsageError("renumber takes two lore ids (ADR-NNNN, STORY-NNNN or CANON-NNNN)")
    if old_match.group(1) != new_match.group(1):
        raise UsageError(f"refused: {old} and {new} have different prefixes (types never change)")
    if old == new:
        raise UsageError("renumber: the old and the new id are the same")
    if os.path.lexists(_pending_dir(top) / f"{old}.json"):
        raise Refused(
            f"refused: an approval request is pending for {old}; cancel it first with "
            f"`hyper_lore.py approval-cancel {old}`"
        )
    report: list[str] = []

    def mutate(data: dict, txn: _Txn) -> str:
        index = node_map(data)
        if new in index:
            raise Conflict(f"refused: {new} already exists; nothing was written")
        node = index.get(old)
        if node is None:
            raise UsageError(f"no lore node {old}")
        pointer = node.get("pointer")
        rel = pointer.get("path") if isinstance(pointer, dict) else None
        if _pointer_problem(rel) is not None:
            raise Refused(f"{old}: pointer {rel!r} {_pointer_problem(rel)}")
        moves = [(rel, _renamed_rel(rel, old, new))]
        if rel != _canon_rel(old) and os.path.lexists(top / _canon_rel(old)):
            moves.append((_canon_rel(old), _canon_rel(new)))
        for src, dst in moves:
            if src == dst:
                raise Refused(f"{src} does not start with {old}; rename it by hand first")
            if _symlink_in(top, src) is not None or not (top / src).is_file():
                raise Refused(f"{src} is missing or a symlink; nothing was written")
            if os.path.lexists(top / dst):
                raise Conflict(f"refused: {dst} already exists; nothing was written")
        for src, dst in moves:
            os.rename(top / src, top / dst)  # byte-for-byte; canon bodies are never rewritten
            txn.undo.append(lambda s=top / src, d=top / dst: os.rename(d, s))
            report.append(f"renamed {src} -> {dst}")
        node["id"] = new
        node["pointer"] = {"path": moves[0][1]}
        _raise_counter(data, new)
        for other in nodes_of(data):
            for key in LIST_KEYS:
                items = other.get(key)
                if isinstance(items, list) and old in items:
                    other[key] = list(dict.fromkeys(new if item == old else item for item in items))
                    report.append(f"rewrote {key} of {other.get('id')}")
            if other.get("superseded_by") == old:
                other["superseded_by"] = new
                report.append(f"rewrote superseded_by of {other.get('id')}")
        writes = lore_ref_writes(top, old, new)
        with _spec_errors():
            hyper_spec.apply_writes(writes)
        for write in writes:
            txn.undo.append(_undo_write(write.path, write.text, write.original))
            report.append(f"rewrote lore_refs in {write.path.relative_to(top).as_posix()}")
        return f"renumber: {old} -> {new}"

    with _spec_errors(), hyper_spec.spec_lock(top):
        result = write_graph(top, mutate, renamed={old: new})
    if result is None:
        raise UsageError(NO_GRAPH)
    report.append(result.label)
    for line in commit_mentions(top, old):
        report.append(f"reported, not rewritten: commit {line} names {old}")
    lore_dir = top / "lore"
    for path in sorted(lore_dir.rglob("*.md")) if lore_dir.is_dir() else []:
        if path.is_file() and not path.is_symlink():
            with contextlib.suppress(LoreError, OSError):
                if _mentions(_read_text(path), old):
                    report.append(
                        f"reported, not rewritten: {path.relative_to(top).as_posix()} names {old} "
                        "(bodies are verbatim)"
                    )
    return report


def set_hash_block(text: str, block: str, rows: list[str]) -> str:
    """Return a hash-comment file's text with its HACF managed block set to rows (R26).

    Markers are exact `# BEGIN|END HACF MANAGED BLOCK: <id>` lines at column 0; duplicate,
    nested or unbalanced HACF markers are a Conflict (exit 5). A missing block is appended.
    EOL style, a UTF-8 BOM, the final-newline state and every byte outside the block are kept.
    """
    bom, rest = (text[:1], text[1:]) if text.startswith(hyper_scope.BOM) else ("", text)
    lines, cr = rest.split("\n"), "\r" if "\r\n" in rest else ""
    span, open_key, seen, start = None, None, set(), None
    for number, line in enumerate(lines):
        match = HASH_MARKER_RE.match(line.rstrip("\r"))
        if match is None:
            continue
        key = (match.group(2), match.group(3))
        name = f"HACF {key[0]}: {key[1]}"
        if match.group(1) == "BEGIN":
            if open_key is not None:
                raise Conflict(f"{name} is nested in HACF {open_key[0]}: {open_key[1]}")
            if key in seen:
                raise Conflict(f"duplicate {name} markers")
            seen.add(key)
            open_key, start = key, number
        elif open_key != key:
            raise Conflict(f"unbalanced {name} markers (END without its BEGIN)")
        else:
            if key == ("MANAGED BLOCK", block):
                span = (start, number)
            open_key = None
    if open_key is not None:
        raise Conflict(f"unbalanced HACF {open_key[0]}: {open_key[1]} markers (no END)")
    begin, end = f"# BEGIN HACF MANAGED BLOCK: {block}", f"# END HACF MANAGED BLOCK: {block}"
    # Each element carries its own cr, so "\n".join() gives cr + "\n" between lines.
    new = [line + cr for line in (begin, *rows, end)]
    if span is not None:
        tail = lines[span[1] + 1 :]
        if not tail:
            new[-1] = end  # the block ends a file that has no final newline
        return bom + "\n".join(lines[: span[0]] + new + tail)
    head = rest if not rest or rest.endswith("\n") else rest + cr + "\n"
    result = head + "\n".join(new) + "\n"
    if rest and not rest.endswith("\n"):
        result = result[: -len(cr + "\n")]
    return bom + result


def do_install_drivers(top: Path) -> list[str]:
    """Write the repo-local merge-driver config and the info/attributes block (R10)."""
    _refuse_outbox("install-drivers")
    report = []
    for key, value in DRIVER_CONFIG:
        current = _git(["config", "--local", "--get", key], top)
        if current.returncode == 0 and current.stdout.rstrip("\n") == value:
            continue
        proc = _git(["config", "--local", "--replace-all", key, value], top)
        if proc.returncode != 0:
            raise Refused(f"git config --local {key} failed: {proc.stderr.strip()}")
        report.append(f"set git config --local {key}")
    info = common_dir(top) / "info"
    attributes = info / "attributes"
    if info.is_symlink() or attributes.is_symlink():
        raise Refused(f"{attributes} is or passes through a symlink; nothing was written")
    old = _read_optional(attributes)
    new = set_hash_block(old or "", ATTRIBUTES_BLOCK, list(ATTRIBUTE_LINES))
    where = os.path.relpath(attributes, top) if attributes.is_relative_to(top) else str(attributes)
    if new != old:
        info.mkdir(parents=True, exist_ok=True)
        _cas_write(attributes, old, new)
        report.append(f"wrote the {ATTRIBUTES_BLOCK} block to {where}")
    if not report:
        report.append(f"install-drivers: no change ({where} and git config are current)")
    return report


# ---------------------------------------------------------------------------
# Read-only commands and their helpers
# ---------------------------------------------------------------------------


def canon_commits(top: Path, ids: list[str]) -> dict[str, str]:
    """Map each CANON id to the oldest commit whose lore_hypergraph.yml has it CANON (R23.5)."""
    proc = _git(["log", "--format=%H", "--", GRAPH_REL], top)
    if proc.returncode != 0:
        return {}
    remaining, found = set(ids), {}
    for sha in reversed(proc.stdout.split()):
        if not remaining:
            break
        shown = _git(["show", f"{sha}:{GRAPH_REL}"], top)
        if shown.returncode != 0:
            continue
        try:
            data = yaml.safe_load(shown.stdout)
        except yaml.YAMLError:
            continue
        for nid, node in node_map(data if isinstance(data, dict) else None).items():
            if nid in remaining and node.get("status") == "CANON":
                found[nid] = sha
                remaining.discard(nid)
    return found


def graph_edges(data: dict) -> list[dict]:
    """Return the edge list: the anchors hyperedge, relates_to, supersedes and superseded_by."""
    edges: list[dict] = []
    for node in nodes_of(data):
        nid = node.get("id")
        anchors = {key: _anchor_list(node, "anchors", key) for key in ANCHOR_KEYS}
        if any(anchors.values()):
            edges.append({"kind": "anchors", "from": nid, **anchors})
        for key in ("relates_to", "supersedes"):
            edges.extend({"kind": key, "from": nid, "to": t} for t in _id_list(node.get(key)))
        if isinstance(node.get("superseded_by"), str):
            edges.append({"kind": "superseded_by", "from": nid, "to": node["superseded_by"]})
    return edges


def _record_source(node: dict) -> str | None:
    """The approval's warrant source in the new vocabulary, or None when none is recorded.

    A bulk approval's history `review` record keeps the old words; they read as page_example
    (example) and own (typed), never as accepted_draft (the example is the non-reason).
    """
    approval = node.get("approval")
    if not isinstance(approval, dict):
        return None
    if approval.get("warrant_source") is not None:
        return approval["warrant_source"]
    if approval.get("method") != APPLY_METHOD:
        return None
    for entry in reversed(node.get("history") or []):
        review = entry.get("review") if isinstance(entry, dict) else None
        if isinstance(review, dict):
            return {"example": "page_example", "typed": OWN}.get(review.get("warrant_source"))
    return None


def _with_binding(node: dict) -> dict:
    row = {**node, "binding": binding(node)}
    if LORE_DRAFT_WARRANT and isinstance(node.get("approval"), dict):
        row["warrant_source"] = _record_source(node)
        if node["approval"].get("channel") is not None:
            row["channel"] = node["approval"]["channel"]
    return row


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
# consolidate plan / check: read-only helpers for drafting consolidated nodes
# ---------------------------------------------------------------------------


def _components_of(node: dict) -> set[str]:
    return set(_anchor_list(node, "anchors", "components"))


def _plan_apart(top: Path, live: list[dict]) -> dict[str, str]:
    """Return {id: why it is never grouped} for the live nodes."""
    taken: dict[str, str] = {}  # member -> the first live consolidated node that lists it
    for node in live:
        if node.get("context") == "consolidation":
            for member in _id_list(node.get("supersedes")):
                taken.setdefault(member, node["id"])
    apart = {}
    for node in live:
        if node.get("origin") == USER_DECISION:
            apart[node["id"]] = "listed apart: user decision"
        elif _has_pending(top, node["id"]):
            apart[node["id"]] = "busy"
        elif node["id"] in taken:
            apart[node["id"]] = f"already consolidated by {taken[node['id']]}"
    return apart


def _chains(free: dict[str, dict]) -> list[list[str]]:
    """Return the connected sets (2 or more) joined by `supersedes` between nodes of one type."""
    links: dict[str, set[str]] = {nid: set() for nid in free}
    for nid, node in free.items():
        for other in _id_list(node.get("supersedes")):
            if other != nid and other in free and free[other].get("type") == node.get("type"):
                links[nid].add(other)
                links[other].add(nid)
    seen: set[str] = set()
    found = []
    for nid in free:
        if nid in seen:
            continue
        chain, todo = set(), [nid]
        while todo:
            current = todo.pop()
            if current not in chain:
                chain.add(current)
                todo += links[current]
        seen |= chain
        if len(chain) > 1:
            found.append(sorted(chain, key=_id_key))
    return found


def _component_groups(free: dict[str, dict]) -> Iterator[tuple[str, list[str]]]:
    """Yield (component, ids): each time, the component most ungrouped nodes of a type share.

    Ties go to the component name, then the type. The ids taken are removed from `free`.
    """
    while True:
        shared: dict[tuple[str, str], list[str]] = {}
        for nid, node in free.items():
            for component in _components_of(node):
                shared.setdefault((component, str(node.get("type"))), []).append(nid)
        candidates = [(-len(found), key) for key, found in shared.items() if len(found) > 1]
        if not candidates:
            return
        key = min(candidates)[1]
        for nid in shared[key]:
            del free[nid]
        yield key[0], shared[key]


def _related_first(index: dict[str, dict], group: list[str]) -> list[str]:
    """Order a formed group: members with a `relates_to` link inside it first, then by id."""
    related: set[str] = set()
    for nid in group:
        for other in _id_list(index[nid].get("relates_to")):
            if other != nid and other in group:
                related |= {nid, other}
    return sorted(group, key=lambda nid: (nid not in related, _id_key(nid)))


def consolidation_plan(top: Path, data: dict, size: int | None = None) -> dict:
    """Return the candidate groups: every live node is grouped, ungrouped or apart, once.

    `size` splits a larger group into consecutive chunks; without it no group is split.
    """
    index = node_map(data)
    live = _by_id([node for node in index.values() if node.get("status") in LIVE])
    apart = _plan_apart(top, live)
    free = {node["id"]: node for node in live if node["id"] not in apart}
    formed: list[tuple[str, str | None, list[str]]] = []
    for chain in _chains(free):
        for nid in chain:
            del free[nid]
        formed.append(("chain", None, chain))
    formed += [("component", name, found) for name, found in _component_groups(free)]
    groups = []
    for kind, component, found in formed:
        ordered = _related_first(index, found)
        step = size or len(ordered)
        groups += [
            {
                "kind": kind,
                "component": component,
                "type": str(index[ordered[0]].get("type")),
                "members": ordered[start : start + step],
            }
            for start in range(0, len(ordered), step)
        ]
    anchored = sum(1 for node in live if _components_of(node))
    return {
        "groups": groups,
        "ungrouped": list(free),
        "apart": [{"id": nid, "reason": reason} for nid, reason in apart.items()],
        "coverage": {"anchored": anchored, "live": len(live), "unanchored": len(live) - anchored},
    }


def _plan_lines(plan: dict) -> list[str]:
    lines = []
    for number, group in enumerate(plan["groups"], 1):
        by = "chain" if group["kind"] == "chain" else f"component {group['component']}"
        lines.append(
            f"group {number} ({group['type']}, {len(group['members'])} nodes, by {by}): "
            f"{' '.join(group['members'])}"
        )
    lines.append(" ".join(["ungrouped:", *plan["ungrouped"]]))
    lines.append("apart:")
    lines += [f"  {entry['id']} ({entry['reason']})" for entry in plan["apart"]]
    coverage = plan["coverage"]
    lines.append(
        f"coverage: {coverage['anchored']} of {coverage['live']} live nodes anchor a component; "
        f"{coverage['unanchored']} have none"
    )
    return [_printable(line) for line in lines]


def consolidation_check(top: Path, data: dict, ids: list[str]) -> list[str]:
    """Return one line per problem of the named consolidated nodes.

    With no ids it checks the PROPOSED ones: an approved node's members are no longer live (P227).
    """
    index = node_map(data)
    if not ids:
        ids = [
            node["id"]
            for node in _by_id(list(index.values()))
            if node.get("status") == "PROPOSED" and node.get("context") == "consolidation"
        ]
    out: list[str] = []
    for nid in dict.fromkeys(ids):
        node = index.get(nid)
        if node is None:
            out.append(f"{nid}: no such lore node")
        elif node.get("context") != "consolidation":
            out.append(
                f"{nid}: not a consolidated node (context is {node.get('context')}, "
                "not consolidation)"
            )
        else:
            # E1 also reports a member that a second live consolidated node lists, naming both
            out += consolidated_problems(data, node, top)
            out += [
                f"{nid}: member {member} has a pending approval request"
                for member in dict.fromkeys(_id_list(node.get("supersedes")))
                if member in index and _has_pending(top, member)
            ]
    return [_printable(line) for line in out]


# ---------------------------------------------------------------------------


def canon_supersede_notices(data: dict | None) -> list[str]:
    """Return a notice line per CANON node that a CANON node supersedes without a back-link (B30).

    Read-only: the lines are not findings, so `ok`, the exit code and the --strict result never
    depend on them, and --origin-gate does not print them.
    """
    index = node_map(data)
    pairs = set()
    for newer in nodes_of(data):
        if newer.get("status") != "CANON" or not isinstance(newer.get("id"), str):
            continue
        for old_id in _id_list(newer.get("supersedes")):
            old = index.get(old_id)
            if old is not None and old.get("status") == "CANON" and not old.get("superseded_by"):
                pairs.add((old_id, newer["id"]))
    return [
        _printable(
            f"notice: {old} is CANON while CANON {new} supersedes it, "
            f"and {old} has no superseded_by link (read-only report)"
        )
        for old, new in sorted(pairs)
    ]


def cmd_validate(ns: argparse.Namespace) -> int:
    """Validate the graph (read-only); exit 1 on an error (on any warning with --strict).

    The text report is one line per finding, one per CANON node for the gated stale review and
    a fixed status line, with no counts or absolute paths: v060_gate.py finish compares these
    lines between this script's scope-base copy and the working tree. The index findings
    (MAP.md, CANON.md, needs-index) are checked here, not in validate_graph, so a graph write
    is never refused for a MAP.md that only the write itself makes stale.

    --origin-gate adds the gate's errors; when git cannot tell, it exits 3.

    Without --origin-gate, a `notice:` line (a `notices` key in JSON) follows the stale-review lines
    for each CANON node a CANON node supersedes without a back-link (B30). It is not a finding.
    """
    if not ns.origin_gate and (ns.against is not None or ns.graph is not None):
        raise UsageError("--against and --graph go with --origin-gate")
    try:
        top = repo_top()
    except UsageError as exc:
        if not ns.origin_gate:
            raise
        print(f"origin gate: unknown ({_printable(str(exc))})")
        return EXIT_UNKNOWN
    try:
        if ns.graph is None:
            _, data = read_graph(top)
        else:
            try:
                text = _read_text(Path(ns.graph))
            except OSError as exc:
                raise UsageError(f"--graph {ns.graph} is not readable ({exc})") from None
            data = parse_graph(text, ns.graph)
    except ValidationFailed as exc:
        if ns.json:
            print(json.dumps({"ok": False, "parse_error": str(exc)}, indent=2))
        else:
            print(f"error: {exc} [parse_error]")
            print("validate: failed")
        return EXIT_VALIDATION
    if data is None:
        if ns.json:
            print(json.dumps({"ok": True, "notice": NO_GRAPH, "errors": [], "warnings": []}))
        else:
            print(NO_GRAPH)
        return EXIT_OK
    report = validate_graph(data, top)
    found = report.findings + index_findings(top, data)
    unknown = None
    if ns.origin_gate:
        try:
            found += origin_gate_findings(top, data, "HEAD" if ns.against is None else ns.against)
        except _GateUnknown as exc:
            unknown = f"origin gate: unknown ({_printable(str(exc))})"
    report = Report(_sorted_findings(found), report.review)
    batches = applied_batches(data)
    errors = _errors(report)
    warnings = [f for f in report.findings if f.severity == "warning"]
    failed = bool(errors) or (ns.strict and bool(warnings))
    notices = [] if ns.origin_gate else canon_supersede_notices(data)  # output only (R417)
    if unknown is not None:
        print(unknown, file=sys.stderr if ns.json else sys.stdout)
    if ns.json:
        print(
            json.dumps(
                {
                    "ok": not failed and unknown is None,
                    "strict": ns.strict,
                    "errors": [f.as_json() for f in errors],
                    "warnings": [f.as_json() for f in warnings],
                    "stale_review": [{"id": i, "reasons": r} for i, r in report.review],
                    **({"apply_review_batches": batches} if batches else {}),
                    **({"notices": notices} if notices else {}),
                },
                indent=2,
            )
        )
        if unknown is not None:
            return EXIT_UNKNOWN
        return EXIT_VALIDATION if failed else EXIT_OK
    for finding in report.findings:
        print(finding.line())
    for nid, reasons in report.review:
        print(f"stale review (gated): {nid}: {'; '.join(reasons)}")
    for line in notices:
        print(line)
    for batch in batches:  # info: the person's after-the-fact review of every bulk apply
        print(
            _printable(
                f"apply-review batch {batch['batch_id']}: {batch['nodes']} nodes on "
                f"{batch['date']} by {batch['by']}"
            )
        )
    if unknown is not None:
        return EXIT_UNKNOWN
    print(f"validate{' --strict' if ns.strict else ''}: {'failed' if failed else 'ok'}")
    return EXIT_VALIDATION if failed else EXIT_OK


def cmd_show(ns: argparse.Namespace) -> int:
    """Print one node, with its binding flag."""
    top = repo_top()
    _, data = read_graph(top)
    if data is None:
        print(NO_GRAPH)
        return EXIT_OK
    node = node_map(data).get(ns.id)
    if node is None:
        raise UsageError(f"no lore node {ns.id}")
    row = _with_binding(node)
    if (waiting := waiting_lore(top, data)) is not None:
        row["pending_stale"] = waiting.touched.get(str(node.get("id")), [])
    print(dump_graph(row), end="")
    if LORE_CONSOLIDATE and node.get("context") == "consolidation":
        index = node_map(data)
        listed = [
            f"{m} ({index[m].get('status') if m in index else 'missing'})"
            for m in _id_list(node.get("supersedes"))
        ]
        print(f"members: {', '.join(listed)}")
    return EXIT_OK


def cmd_list(ns: argparse.Namespace) -> int:
    """List nodes (optionally by status or stale), with binding and the CANON commit."""
    if ns.superseded_by is not None and not LORE_CONSOLIDATE:
        raise UsageError(CONSOLIDATE_OFF)
    top = repo_top()
    _, data = read_graph(top)
    waiting = waiting_lore(top, data)
    touched = {} if waiting is None else waiting.touched
    proposals = None
    if waiting is not None:
        proposals = f"{len(waiting.proposals)} proposal(s) get their ids when they land"
    if data is None:
        if ns.json:
            print("[]")
            print(NO_GRAPH, file=sys.stderr)
        else:
            print(NO_GRAPH)
        if proposals:
            print(proposals, file=sys.stderr if ns.json else sys.stdout)
        return EXIT_OK
    nodes = [
        node
        for node in nodes_of(data)
        if (ns.status is None or node.get("status") == ns.status)
        and (not ns.stale or node.get("stale") is True or str(node.get("id")) in touched)
        and (ns.superseded_by is None or node.get("superseded_by") == ns.superseded_by)
    ]
    commits: dict[str, str] = {}
    if ns.with_commit:
        canon = [str(n.get("id")) for n in nodes if n.get("status") == "CANON"]
        commits = canon_commits(top, canon)
    if ns.json:
        rows = []
        for node in nodes:
            row = _with_binding(node)
            if (batch := _node_batch(node)) is not None:
                row["apply_review_batch"] = batch
            if ns.with_commit:
                row["canon_commit"] = commits.get(str(node.get("id")))
            if waiting is not None:
                row["pending_stale"] = touched.get(str(node.get("id")), [])
            rows.append(row)
        print(json.dumps(rows, indent=2))
        if proposals:
            print(proposals, file=sys.stderr)
        return EXIT_OK
    for node in nodes:
        nid = str(node.get("id"))
        columns = [
            f"{nid:<11}",
            f"{str(node.get('status')):<10}",
            f"{str(node.get('type')):<8}",
            f"{'binding' if binding(node) else '-':<7}",
            f"{'stale' if node.get('stale') is True else '-':<5}",
        ]
        if ns.with_commit:
            columns.append(commits.get(nid, "-") if node.get("status") == "CANON" else "-")
        print(" ".join(columns + [str(node.get("title"))]))
    for node in nodes:
        if marks := touched.get(str(node.get("id"))):
            nid = hyper_changes._printable(str(node.get("id")))
            print(f"pending stale: {nid} ({', '.join(marks)})")
    if proposals:
        print(proposals)
    return EXIT_OK


def cmd_consolidate_plan(ns: argparse.Namespace) -> int:
    """Print the candidate groups for consolidated nodes (writes nothing)."""
    top = repo_top()
    _, data = read_graph(top)
    if data is None:
        print(NO_GRAPH, file=sys.stderr)
    plan = consolidation_plan(top, data or empty_graph(), ns.max)
    print(json.dumps(plan, indent=2) if ns.json else "\n".join(_plan_lines(plan)))
    return EXIT_OK


def cmd_consolidate_check(ns: argparse.Namespace) -> int:
    """Check consolidated nodes: exit 0 when clean, else 1 with one line per problem."""
    top = repo_top()
    _, data = read_graph(top)
    if data is None:
        print(NO_GRAPH, file=sys.stderr)
    problems = consolidation_check(top, data or empty_graph(), ns.ids)
    for line in problems:
        print(line)
    return EXIT_VALIDATION if problems else EXIT_OK


def cmd_graph(ns: argparse.Namespace) -> int:
    """Print the nodes and the derived edge list as JSON."""
    _, data = read_graph(repo_top())
    if data is None:
        print(json.dumps({"schema": SCHEMA, "nodes": [], "edges": []}))
        print(NO_GRAPH, file=sys.stderr)
        return EXIT_OK
    nodes = [
        {
            "id": node.get("id"),
            "type": node.get("type"),
            "status": node.get("status"),
            "title": node.get("title"),
            "binding": binding(node),
            "stale": node.get("stale") is True,
        }
        for node in nodes_of(data)
    ]
    print(json.dumps({"schema": SCHEMA, "nodes": nodes, "edges": graph_edges(data)}, indent=2))
    return EXIT_OK


def _print_result(result: WriteResult | None, command: str) -> None:
    print(f"{command}: {NO_GRAPH}" if result is None else result.label)


def _recorded(op: str, entry: Path) -> None:
    print(f"{op}: recorded as outbox entry {entry} ({OUTBOX_ENV} is set; lore not written)")


def cmd_propose(ns: argparse.Namespace) -> int:
    """Propose one decision, story or canon node."""
    try:
        body = _read_text(Path(ns.body_file))
    except OSError as exc:
        raise UsageError(f"--body-file {ns.body_file} is not readable ({exc})") from None
    links = {"relates_to": _split(ns.relates_to), "supersedes": _split(ns.supersedes)}
    changes = []  # change:<producer>/<name>: a link to a proposal, only with change files on
    if outbox_dir() is None and _has_change_links(links):
        changes = [i for items in links.values() for i in items if i.startswith("change:")]
    args = normalize_propose(
        {
            "type": ns.type,
            "title": ns.title,
            "body": body,
            "anchors_components": _split(ns.anchors_components),
            "anchors_files": _split(ns.anchors_files),
            "anchors_symbols": _split(ns.anchors_symbols),
            "planned_components": _split(ns.planned_components),
            "planned_files": _split(ns.planned_files),
            "relates_to": [i for i in links["relates_to"] if i not in changes],
            "supersedes": [i for i in links["supersedes"] if i not in changes],
            "source": ns.source,
            "context": ns.context,
            "created_at": _runtime.utc_now_iso(),
            "run_id": os.environ.get(RUN_ID_ENV) or None,
        }
    )
    outbox = outbox_dir()
    if outbox is not None:
        _recorded("propose", write_outbox_entry(outbox, "propose", args))
        return EXIT_OK
    top = repo_top()
    if changes:
        for key, items in links.items():
            for item in items:
                if item in changes and not hyper_changes.is_proposal(top, item):
                    raise UsageError(f"{key}: {item!r} is not a proposal in this checkout")
            args[key] = items
    path = _record_change(top, "propose", args, args["created_at"])
    if path is not None:
        name = path.relative_to(hyper_changes.CHANGES_DIR).with_suffix("").as_posix()
        print(
            f"propose: recorded as change file {path.as_posix()}; it gets its id when the "
            f"branch lands. Until then name it change:{name}"
        )
        return EXIT_OK
    if changes:  # turned off since the links were read
        raise Conflict("propose: change files were turned off meanwhile; run it again")
    print(do_propose(top, args).label)
    return EXIT_OK


def _has_change_links(links: dict[str, list[str]]) -> bool:
    """Return True when a link names a proposal and change files are on here."""
    if not any(item.startswith("change:") for items in links.values() for item in items):
        return False
    try:
        top = repo_top()
    except UsageError:
        return False  # the normalizer refuses the link, as it always did
    return _changes_on(top)


def cmd_note(ns: argparse.Namespace) -> int:
    """Append one note to a mission NOTES.md or to activeContext's legacy section."""
    top = repo_top()
    mission = None
    if ns.mission is not None:
        folder = Path(os.path.abspath(ns.mission))
        try:
            mission = folder.resolve().relative_to(top).as_posix()
        except ValueError:
            raise UsageError(f"--mission {ns.mission} is outside the repository") from None
    args = normalize_note(
        {
            "legacy": ns.legacy,
            "mission": mission,
            "source": ns.source,
            "text": ns.text,
            "kind": ns.kind,
            "agent": ns.agent,
            "slice": ns.slice or os.environ.get(SLICE_ENV) or None,
            "anchors": _split(ns.anchors),
            "date": _runtime.utc_now_iso()[:10],
        }
    )
    _note_target(top, args)  # refuse spec/process and a missing dir before recording anything
    outbox = outbox_dir()
    if outbox is not None:
        _recorded("note", write_outbox_entry(outbox, "note", args))
        return EXIT_OK
    print(do_note(top, args))
    return EXIT_OK


def cmd_stale(ns: argparse.Namespace) -> int:
    """Mark the nodes whose anchors intersect the given components or files stale."""
    args = normalize_stale(
        {"nodes": _split(ns.nodes), "files": _split(ns.files), "reason": ns.reason}
    )
    outbox = outbox_dir()
    if outbox is not None:
        _recorded("stale", write_outbox_entry(outbox, "stale", args))
        return EXIT_OK
    top = repo_top()
    if _changes_on(top):
        kept = [item for item in args["files"] if not _own_change_path(item)]
        if not args["nodes"] and not kept:
            print("stale: nothing to record (the files named are change files)")
            return EXIT_OK
        mark = {**args, "files": kept}
        path = _record_change(top, "stale", mark, _runtime.utc_now_iso())
        if path is not None:
            line = f"stale: recorded as change file {path.as_posix()}"
            try:
                if marked := _preview_stale(top, mark):
                    names = ", ".join(map(hyper_changes._printable, marked))
                    line += f" (would mark stale: {names})"
            except Exception as exc:  # the mark is recorded; only the names are missing
                print(f"warning: stale: no record is named: {exc}", file=sys.stderr)
            print(line)
            return EXIT_OK
    _, result = do_stale(top, args)
    _print_result(result, "stale")
    return EXIT_OK


def cmd_resolve_anchors(ns: argparse.Namespace) -> int:
    """Move planned anchors that now exist into anchors."""
    _refuse_outbox("resolve-anchors")
    _print_result(do_resolve_anchors(repo_top()), "resolve-anchors")
    return EXIT_OK


def cmd_sync(ns: argparse.Namespace) -> int:
    """Recompute PROPOSED shas and mark changed or orphaned CANON nodes stale."""
    _refuse_outbox("sync")
    _print_result(do_sync(repo_top()), "sync")
    return EXIT_OK


def cmd_approval_request(ns: argparse.Namespace) -> int:
    """Print the hashed body, its sha, the nonce and the affected ids; write the pending record."""
    record, rel, body = do_approval_request(repo_top(), ns.id, ns.draft_file, ns.supersede_by)
    affected = record["affects"]
    print(f"approval-request {record['id']}: {_printable(str(record['title']))}")
    print(f"pointer: {rel}")
    print(f"content_sha256: {record['content_sha256']}")
    print(f"nonce: {record['nonce']}")
    if "draft" in record:
        print(f"draft: {_printable(record['draft'])}")
        print(f"draft_sha256: {record['draft_sha256']}")
    print(f"expires_at: {record['expires_at']}")
    for key in ("supersedes", "retires", "reanchors"):
        print(f"{key}: {', '.join(affected[key]) or 'none'}")
    if affected.get("superseded_by_canon"):
        print(f"already superseded by: {', '.join(affected['superseded_by_canon'])}")
    if "supersede_by" in record:
        print(f"supersede by: {record['supersede_by']} (this request serves supersede only)")
    print(f"pending record: {PENDING_REL}/{record['id']}.json")
    print(BODY_BEGIN)
    sys.stdout.write(body)
    if not body.endswith("\n"):
        sys.stdout.write("\n(no newline at the end of the body)\n")
    print(BODY_END)
    return EXIT_OK


def cmd_approval_cancel(ns: argparse.Namespace) -> int:
    """Delete one pending approval request."""
    if do_approval_cancel(repo_top(), ns.id):
        print(f"approval-cancel: the pending request for {ns.id} is deleted")
    else:
        print(f"approval-cancel: no pending request for {ns.id}")
    return EXIT_OK


def cmd_gated(ns: argparse.Namespace) -> int:
    """Run approve, reject, retire, reopen, review --still-valid or supersede on one node."""
    by = getattr(ns, "by", None)
    print(do_gated(repo_top(), ns.verb, ns.ids, ns.nonce, ns.warrant_file, by))
    return EXIT_OK


def cmd_apply_review(ns: argparse.Namespace) -> int:
    """Apply a lore review export at the person's own terminal, or a remote batch."""
    if ns.channel == "remote-batch":
        return do_apply_review_remote(ns.batch, ns.decisions)
    return do_apply_review(ns.export)


def cmd_review_check(ns: argparse.Namespace) -> int:
    """Check an export without writing anything, and print the apply-review line."""
    if ns.channel == "remote-batch":
        return do_review_check_remote(ns.batch, ns.decisions)
    return do_review_check(ns.export)


def cmd_review_page(ns: argparse.Namespace) -> int:
    """Write the offline review page and its batch records (no node changes)."""
    if ns.remote:
        return _cmd_review_page_remote(ns)
    if ns.max is not None or ns.scanner is not None:
        raise UsageError("--max and --scanner need --remote")
    if ns.verdicts is not None or ns.only:
        raise UsageError("--verdicts and --only need --remote")
    page, nodes, projects = do_review_page(
        ns.all_projects, ns.out, ns.ttl_hours, tuple(ns.exclude), ns.drafts
    )
    print(f"review page: {page}")
    print(f"{nodes} nodes to decide in {projects} projects; open the file in a browser")
    print("then press Copy chosen decisions and paste into your agent session")
    print(
        "your agent saves it under .agents/state/lore/review-exports/ and runs review-check; "
        "then run the line it prints in your own terminal"
    )
    if not LORE_GATE_V2:
        print(f"note: apply-review refuses for now: {GATE_OFF}")
    return EXIT_OK


def _cmd_review_page_remote(ns: argparse.Namespace) -> int:
    """Write the remote page and its local manifest for the one listed project."""
    if not LORE_REMOTE_BATCH:
        raise UsageError(REMOTE_OFF)
    if ns.all_projects:
        raise UsageError(REMOTE_ONE)
    if ns.only and ns.exclude:
        raise UsageError("--only cannot be used with --exclude")
    if ns.verdicts is not None and ns.drafts is not None:
        raise UsageError("--verdicts cannot be used with --drafts: the verdicts hold the drafts")
    page, manifest, nodes, left, terminal = do_review_page_remote(
        ns.out, ns.ttl_hours, ns.drafts, ns.max, ns.scanner, ns.exclude, ns.verdicts, ns.only
    )
    print(f"remote review page: {page}")
    print(f"manifest: {manifest} (stays on this machine; never publish it)")
    print(
        f"{nodes} nodes offered; {left} more not shown (--max); "
        f"{terminal} to decide in your terminal"
    )
    print(
        "publish the page byte for byte, then paste the decisions into the project's lore session"
    )
    return EXIT_OK


def cmd_apply_outbox(ns: argparse.Namespace) -> int:
    """Replay an outbox's propose, note and stale entries; refuse any other hyper_lore entry."""
    if outbox_dir() is not None:
        raise UsageError(f"apply-outbox writes lore; unset {OUTBOX_ENV} to run it")
    top = repo_top()
    try:
        entries = hyper_ledger.read_outbox(Path(ns.dir))
    except hyper_ledger.LedgerError as exc:
        raise UsageError(str(exc)) from None
    plan, refused, report = [], [], []
    for name, entry in entries:
        if entry.get("tool") != OUTBOX_TOOL:
            report.append(f"skipped {name}: an entry of tool {entry.get('tool')!r}")
            continue
        op, args = entry.get("op"), entry.get("args")
        if op not in OUTBOX_OPS:
            refused.append(f"{name}: op {op!r} is not replayable (approvals are never replayed)")
            continue
        if not isinstance(args, dict):
            raise UsageError(f"outbox entry {name}: args is not an object")
        try:
            plan.append((name, op, NORMALIZE[op](args)))
        except UsageError as exc:
            raise UsageError(f"outbox entry {name}: {exc}") from None
    if refused:
        raise Refused(
            "refused: the outbox holds entries that are not replayable; nothing applied", refused
        )
    for line in report:
        print(line)
    for name, op, args in plan:
        if op == "propose":
            label = do_propose(top, args).label
        elif op == "note":
            label = do_note(top, args)
        else:
            _, result = do_stale(top, args)
            label = result.label if result is not None else f"stale: {NO_GRAPH}"
        print(f"applied {name}: {label}")
    print(f"apply-outbox: {len(plan)} entr{'y' if len(plan) == 1 else 'ies'} applied")
    return EXIT_OK


def cmd_index(ns: argparse.Namespace) -> int:
    """Regenerate MAP.md's region and CANON.md, then resolve planned anchors."""
    _refuse_outbox("index")
    print(do_index(repo_top()))
    return EXIT_OK


def cmd_init(ns: argparse.Namespace) -> int:
    """Create an empty lore graph with lore/MAP.md and lore/CANON.md (never overwrites)."""
    _refuse_outbox("init")
    print(do_init(repo_top()))
    return EXIT_OK


def cmd_import(ns: argparse.Namespace) -> int:
    """Import lore drafts in place, or the docs/adr directories given."""
    _refuse_outbox("import")
    top = repo_top()
    if ns.adr_dirs is not None:
        folders = [_repo_rel(top, value, "--adr-dirs") for value in ns.adr_dirs]
        lines = do_import_adr_dirs(top, folders, ns.context)
    else:
        if ns.context is not None:
            raise UsageError("--context goes with --adr-dirs")
        rels = [_repo_rel(top, value, "--drafts") for value in ns.drafts] or find_drafts(top)
        if not rels:
            print("import --drafts: no drafts under lore/ADRs/ or lore/STORIES/")
            return EXIT_OK
        lines = do_import_drafts(top, rels)
    for line in lines:
        print(line)
    return EXIT_OK


def _arriving_user_decisions(ours: dict, merged: dict) -> list[str]:
    """Return the merged user-decision ids that ours lacks or holds with another origin or body."""
    mine = node_map(ours)
    found = []
    for node in nodes_of(merged):
        if node.get("origin") != USER_DECISION:
            continue
        old = mine.get(str(node.get("id")))
        if old is None or any(old.get(k) != node.get(k) for k in ("origin", "content_sha256")):
            found.append(str(node.get("id")))
    return found


def cmd_merge_driver(ns: argparse.Namespace) -> int:
    """Run git's hacf-lore driver: merge lore_hypergraph.yml by id into <ours> (1: conflict)."""
    try:
        base = _read_side(ns.base, "base (%O)")
        ours = _read_side(ns.ours, "ours (%A)")
        theirs = _read_side(ns.theirs, "theirs (%B)")
    except ValidationFailed as exc:
        _report(exc)
        print(f"  {MERGE_HINT}", file=sys.stderr)
        return EXIT_VALIDATION
    merged, problems = merge_graphs(base, ours or empty_graph(), theirs or empty_graph())
    if problems:
        print(
            f"hyper_lore.py merge-driver: {ns.path}: {len(problems)} conflict(s); ours is kept",
            file=sys.stderr,
        )
        for line in problems:
            print(f"  {line}", file=sys.stderr)
        print(f"  {MERGE_HINT}", file=sys.stderr)
        return EXIT_VALIDATION
    for nid in _arriving_user_decisions(ours or empty_graph(), merged):
        print(
            f"user-decision node {_printable(nid)} arrives from the other side; "
            "validate --origin-gate will refuse it",
            file=sys.stderr,
        )
    _write_plain(Path(ns.ours), dump_graph(merged))
    return EXIT_OK


def cmd_merge_generated(ns: argparse.Namespace) -> int:
    """Run git's hacf-generated driver: rebuild CANON.md or MAP.md's region from the merge."""
    top = repo_top()
    rel = ns.path
    if rel not in (MAP_REL, CANON_MD_REL):
        print(
            f"hyper_lore.py merge-generated: {rel} is not {MAP_REL} or {CANON_MD_REL}; "
            "left as a conflict",
            file=sys.stderr,
        )
        return EXIT_VALIDATION
    state = merged_state(top)
    if state is None:
        return _keep_ours(top, rel, "the merged lore graph is not available to the driver")
    data, read = state
    clean = True
    try:
        if rel == CANON_MD_REL:
            text = canon_md_text(data, read)
        else:
            sides = [_strip_region(_read_text(Path(p))) for p in (ns.base, ns.ours, ns.theirs)]
            merged_text, clean = merge_file(top, *sides)
            try:
                text = render_map(merged_text, data)
            except Conflict:
                if clean:
                    raise
                text = merged_text  # the hand-written conflict hid the markers; index later
                _flag_needs_index(top)
    except (LoreError, OSError) as exc:
        return _keep_ours(top, rel, str(exc))
    _write_plain(Path(ns.ours), text)
    if not clean:
        print(
            f"hyper_lore.py merge-generated: {rel}: the hand-written parts conflict; resolve "
            "them, then run `hyper_lore.py index`",
            file=sys.stderr,
        )
        return EXIT_VALIDATION
    return EXIT_OK


def cmd_renumber(ns: argparse.Namespace) -> int:
    """Renumber one node and rewrite its in-repo references; report the others."""
    for line in do_renumber(repo_top(), ns.old, ns.new):
        print(line)
    return EXIT_OK


def cmd_install_drivers(ns: argparse.Namespace) -> int:
    """Install the repo-local merge drivers and their info/attributes block."""
    for line in do_install_drivers(repo_top()):
        print(line)
    return EXIT_OK


def cmd_preflight(ns: argparse.Namespace) -> int:
    """Print one line and write nothing: only the gate hook knows the permission mode."""
    print(PREFLIGHT_LINE)
    return EXIT_OK


def _group_size(value: str) -> int:
    size = int(value)
    if size < 2:
        raise argparse.ArgumentTypeError("a group size is 2 or more")
    return size


def _add_channel(p: argparse.ArgumentParser) -> None:
    """The terminal form takes an export file; the remote batch takes --batch and --decisions."""
    p.set_defaults(subparser=p)
    text = "the hacf.lore-review/v1 file the review page exported"
    p.add_argument("export", nargs="?", help=text)
    p.add_argument(
        "--channel",
        choices=("terminal", "remote-batch"),
        default="terminal",
        help="remote-batch: a remote page's decisions",
    )
    p.add_argument("--batch", metavar="ID", help="remote-batch: the batch id")
    p.add_argument("--decisions", metavar="F", help="remote-batch: the saved decisions file")


def _check_channel(ns: argparse.Namespace) -> None:
    """Exit 2, as argparse does, on a mix of the two forms or a missing argument."""
    parser = getattr(ns, "subparser", None)
    if parser is None:
        return
    remote = (ns.batch, ns.decisions)
    if ns.channel == "remote-batch":
        if ns.export is not None or not all(remote):
            parser.error("--channel remote-batch takes --batch and --decisions, and no export")
    elif ns.export is None:
        parser.error("the following arguments are required: export")
    elif any(value is not None for value in remote):
        parser.error("--batch and --decisions belong to --channel remote-batch")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse a command line; SystemExit on --help or a usage error."""
    ns = build_parser().parse_args(argv)
    _check_channel(ns)
    return ns


def build_parser() -> argparse.ArgumentParser:
    """Return the argparse parser (no abbreviated flags)."""
    parser = argparse.ArgumentParser(
        prog="hyper_lore.py",
        description="Validated, locked writer of lore_hypergraph.yml and the CANON gate.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    def command(name: str, handler: Callable[[argparse.Namespace], int], text: str) -> Any:
        p = sub.add_parser(name, help=text, description=text, allow_abbrev=False)
        p.set_defaults(handler=handler)
        return p

    p = command("validate", cmd_validate, "validate the lore graph (read-only)")
    p.add_argument("--strict", action="store_true", help="fail on warnings too")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument(
        "--origin-gate",
        action="store_true",
        help="also refuse a user-decision node that is new or changed since --against "
        "(exit 3: git cannot tell)",
    )
    p.add_argument("--against", metavar="REV", help="the rev the origin gate compares (HEAD)")
    p.add_argument("--graph", metavar="FILE", help="the graph the origin gate run checks")

    p = command("show", cmd_show, "print one node")
    p.add_argument("id", help="node id")

    p = command("list", cmd_list, "list nodes")
    p.add_argument("--status", choices=STATUSES, help="only nodes with this status")
    p.add_argument("--stale", action="store_true", help="only stale nodes")
    p.add_argument("--json", action="store_true", help="print JSON")
    p.add_argument("--with-commit", action="store_true", help="the commit that made each CANON")
    p.add_argument("--superseded-by", metavar="ID", help="only nodes this node superseded")

    p = sub.add_parser(
        "consolidate",
        help="plan or check consolidated nodes (read-only)",
        description="plan or check consolidated nodes (read-only)",
        allow_abbrev=False,
    )
    verbs = p.add_subparsers(dest="consolidate_command", metavar="<plan|check>", required=True)
    for name, handler, text in (
        ("plan", cmd_consolidate_plan, "list candidate groups of live nodes"),
        ("check", cmd_consolidate_check, "check consolidated nodes (exit 1 on a problem)"),
    ):
        p = verbs.add_parser(name, help=text, description=text, allow_abbrev=False)
        p.set_defaults(handler=handler)
        if name == "plan":
            p.add_argument("--json", action="store_true", help="print JSON")
            p.add_argument(
                "--max", type=_group_size, metavar="N", help="split a group larger than N"
            )
        else:
            p.add_argument("ids", nargs="*", metavar="ID", help="default: the PROPOSED ones")

    p = command("graph", cmd_graph, "print nodes and edges as JSON")
    p.add_argument("--json", action="store_true", help="print JSON (the only format)")

    p = command("propose", cmd_propose, "propose a decision, story or canon node")
    p.add_argument("--type", required=True, choices=tuple(TYPE_PREFIX), help="node type")
    p.add_argument("--title", required=True, help="one-line title")
    p.add_argument("--body-file", required=True, metavar="F", help="body, written verbatim")
    for flag in (
        "--anchors-components",
        "--anchors-files",
        "--anchors-symbols",
        "--planned-components",
        "--planned-files",
        "--relates-to",
        "--supersedes",
    ):
        p.add_argument(flag, metavar="a,b", help="comma-separated list")
    p.add_argument("--source", metavar="S", help="slice id or legacy path that proposes it")
    p.add_argument("--context", metavar="C", help="bounded context name")

    p = command("note", cmd_note, "append a field note")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--mission", metavar="<dir>", help="mission directory holding NOTES.md")
    group.add_argument("--legacy", action="store_true", help="activeContext Field Notes (legacy)")
    p.add_argument("--source", metavar="<path>", help="the MiniPRD path (with --legacy)")
    p.add_argument("--text", required=True, help="one-line note")
    p.add_argument("--kind", help="note kind (default field-note)")
    p.add_argument("--agent", help="the skill writing it (default unknown)")
    p.add_argument("--slice", help=f"slice id (default ${SLICE_ENV}, else unknown)")
    p.add_argument("--anchors", metavar="a,b", help="what the note is about")

    p = command("stale", cmd_stale, "mark nodes anchored to components or files stale")
    p.add_argument("--nodes", metavar="a,b", help="component ids")
    p.add_argument("--files", metavar="g1,g2", help="paths or globs")
    p.add_argument("--reason", required=True, metavar="R", help="why")

    command("resolve-anchors", cmd_resolve_anchors, "move planned anchors that now exist")
    command("sync", cmd_sync, "recompute PROPOSED shas; mark changed CANON nodes stale")

    p = command("approval-request", cmd_approval_request, "start the gate for one node")
    p.add_argument("id", help="node id")
    p.add_argument(
        "--draft-file",
        metavar="F",
        help="freeze this one-sentence draft warrant into the request",
    )
    p.add_argument(
        "--supersede-by",
        metavar="NEW",
        help="request supersede: NEW is CANON and lists this node in supersedes",
    )
    p = command("approval-cancel", cmd_approval_cancel, "delete a pending approval request")
    p.add_argument("id", help="node id")

    command("preflight", cmd_preflight, "let the gate hook refuse the permission mode (read-only)")

    for verb, text in (
        ("approve", "PROPOSED -> CANON (gated)"),
        ("reject", "PROPOSED -> REJECTED (gated; node and file kept)"),
        ("retire", "CANON -> RETIRED (gated)"),
        ("reopen", "REJECTED -> PROPOSED (gated)"),
        ("review", "clear stale on a CANON node (gated; needs --still-valid)"),
        (
            "supersede",
            "CANON|RETIRED -> SUPERSEDED under a CANON successor that lists it "
            "(gated; terminal only)",
        ),
    ):
        p = command(verb, cmd_gated, text)
        p.set_defaults(verb=verb)
        p.add_argument("ids", nargs="+", metavar="ID", help="exactly one node id")
        if verb == "review":
            p.add_argument("--still-valid", required=True, action="store_true", help="required")
        if verb == "supersede":
            p.add_argument(
                "--by",
                required=True,
                metavar="NEW",
                help="the CANON successor, as in approval-request --supersede-by",
            )
        p.add_argument("--nonce", required=True, help="nonce printed by approval-request")
        p.add_argument("--warrant-file", required=True, metavar="F", help="the user's warrant")

    p = command(
        "apply-review",
        cmd_apply_review,
        f"apply a lore review export in your own terminal ({PROCEDURAL})",
    )
    _add_channel(p)

    p = command(
        "review-page",
        cmd_review_page,
        "write the offline lore review page for apply-review (changes no node)",
    )
    p.add_argument(
        "--all-projects", action="store_true", help="every rig in host.yml's lore_review list"
    )
    p.add_argument("--out", metavar="F", help="the page file to create (never overwritten)")
    p.add_argument(
        "--ttl-hours", type=int, default=24, metavar="N", help="hours until the batch expires (24)"
    )
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="ID",
        help="leave this node off the page (repeatable; works with --remote)",
    )
    p.add_argument(
        "--remote",
        action="store_true",
        help="the remote page for the one project in host.yml lore_review_remote",
    )
    p.add_argument("--drafts", metavar="F", help="JSON {id: one-sentence drafted warrant}")
    p.add_argument("--max", type=int, metavar="N", help="--remote: offer only the first N nodes")
    p.add_argument("--scanner", metavar="F", help="--remote: the payload scanner to run")
    p.add_argument(
        "--verdicts",
        metavar="F",
        help="--remote: show only the lore librarian's recommendations (hacf.lore-verdicts/v1)",
    )
    p.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="ID",
        help="--remote: leave every PROPOSED node not named off the page (repeatable)",
    )

    p = command("review-check", cmd_review_check, "check a lore review export (writes nothing)")
    _add_channel(p)

    p = command("apply-outbox", cmd_apply_outbox, "replay an outbox's propose/note/stale entries")
    p.add_argument("dir", help="outbox directory")

    command("index", cmd_index, "regenerate lore/MAP.md's region and lore/CANON.md")
    command("init", cmd_init, "create an empty lore graph, lore/MAP.md and lore/CANON.md")

    p = command("import", cmd_import, "import lore drafts, or docs/adr directories")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--drafts", nargs="*", metavar="PATH", help="draft files (default: every lore draft)"
    )
    group.add_argument("--adr-dirs", nargs="+", metavar="DIR", help="docs/adr directories")
    p.add_argument("--context", metavar="C", help="bounded context of the imported ADRs")

    for name, handler, text in (
        ("merge-driver", cmd_merge_driver, "git hacf-lore driver for lore_hypergraph.yml"),
        ("merge-generated", cmd_merge_generated, "git hacf-generated driver (MAP.md, CANON.md)"),
    ):
        p = command(name, handler, text)
        p.add_argument("base", help="%%O: the common ancestor's version")
        p.add_argument("ours", help="%%A: our version; the result is written here")
        p.add_argument("theirs", help="%%B: their version")
        p.add_argument("path", help="%%P: the path being merged")

    p = command("renumber", cmd_renumber, "renumber a node and rewrite its in-repo references")
    p.add_argument("old", help="the node id to renumber")
    p.add_argument("new", help="the new id (must not exist)")

    command("install-drivers", cmd_install_drivers, "install the repo-local lore merge drivers")
    return parser


def _report(exc: LoreError) -> None:
    print(f"hyper_lore.py: {exc}", file=sys.stderr)
    for line in exc.details:
        print(f"  {line}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return its exit code (0 ok, 1 validation, 2-5 failures)."""
    _runtime.require_runtime()
    try:
        ns = parse_args(argv)
    except SystemExit as exc:  # argparse: --help (0) or a usage error (2)
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    try:
        _wait_until_landed(ns.command)
        return ns.handler(ns)
    except LoreError as exc:
        _report(exc)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
