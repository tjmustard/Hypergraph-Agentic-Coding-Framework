# Applying the role table to a running hacf rig

The operator's recipe for giving each seat of a running hacf rig its role's tool denies from
`roles.yml`, checking that they took, and rolling them back. `rig.yaml` never carries these rules
(it carries one rig-level `env:` key (v0.6.4); per-seat tool rules are still applied per seat, so it
launches on every OpenRig this rig is tested against); they are applied **per seat**, one seat at a
time, by a person or the operator acting for them. Nothing in this
spec applies them on its own.

The rules are native Claude Code tool rules, not a sandbox. The generator emits only denies:
under the shipped `builtin:yolo` an allow constrains nothing, and a deny still removes the tool.
Read OpenRig's `rig-spec.md`, "Per-member Claude tool rules", for what `--rules` accepts.

Placeholders: `<rig>` is the team's name (`rig whoami --json`, `identity.rigName`); `<seat>` is a
session address from the table below; `<dir>` is a folder outside any project that keeps the
records until the rollback window is over.

## Seats and their roles

From `rig.yaml`: each member's session address and the `roles.yml` role (its profile).

| Seat | Role |
|---|---|
| `orch-lead@<rig>` | `lead` |
| `spec-architect@<rig>` | `architect` |
| `spec-red-team@<rig>` | `red-team` |
| `spec-resolve@<rig>` | `resolve` |
| `build-execute@<rig>` | `execute` |
| `build-audit@<rig>` | `audit` |
| `desk-scribe@<rig>` | `scribe` |

## When

After the mission's last audit PASS, before the next mission's architect stage. The lead records
the B0 scorecard first (slice OPR.99.0.7.1's command, `dev/telemetry/collect_metrics.py` in HACF's
own repository), so the saving has a baseline to compare with.

## Before: the records

For every seat, from the project root:

```sh
python3 openrig/hacf/bin/seat-rules.py --check          # ok, exit 0, before anything else
rig seat status <seat> --json > <dir>/<seat>.before.json # the rollback record
python3 openrig/hacf/bin/seat-rules.py --role <role> --merge-from <dir>/<seat>.before.json --json > <dir>/<seat>.json
python3 openrig/hacf/bin/seat-rules.py --check --merge-from <dir>/<seat>.before.json --rules-file <dir>/<seat>.json --role <role>
```

`rig seat set-permissions --rules` **replaces** the seat's recorded rules (`allow`, `ask` and
`deny`), so `<seat>.json` is `{"allow": [], "ask": [...], "deny": [...]}`: the role's denies plus
every deny the before record holds, and every `ask` it holds. Both commands must exit 0; on any
other exit, apply nothing. Every allow of the record is dropped and named on stderr (`claudeAllow`
includes OpenRig's own per-launch allows). The recorded `ask` is `claudeAsk` minus OpenRig's own
launch asks (30 `Bash(rig <lifecycle>:*)` rules that OpenRig adds back at every team-default
launch; each one left out is named on stderr as `left ask <rule> to OpenRig`). A seat with its own
`ask` rules keeps them; an OpenRig without `ask` support (0.7.24) refuses to launch such a seat, so
record the rules without `ask` before moving a seat to it. The tool never drops an `ask`, and this recipe
never removes one: a person who wants one gone sets that seat's rules by hand with
`rig seat set-permissions`, outside this recipe, after reading its status. To remove a recorded deny, add `--drop '<rule>'` to
both commands, once per rule. A floor deny or one the role renders cannot be dropped: change the
role definition in `roles.yml` instead.

**A seat that has never had rules** (its first apply) has no deny list in the record, and the
merge exits 2. Only when you know that is why, run both commands with the flag:

```sh
python3 openrig/hacf/bin/seat-rules.py --role <role> --merge-from <dir>/<seat>.before.json --assume-no-recorded-rules --json > <dir>/<seat>.json
python3 openrig/hacf/bin/seat-rules.py --check --merge-from <dir>/<seat>.before.json --assume-no-recorded-rules --rules-file <dir>/<seat>.json --role <role>
```

Never write the empty lists by hand: a newer OpenRig could keep the rules under another key, and
empty lists would clear them. The flag is accepted only for a planned `claude-code` record without
a deny list.

## Apply, one seat at a time

With a never-read file (below), build `<dir>/<seat>.json` again here, add its denies, and check
them; on any exit but 0, apply nothing. Add the same `--drop` flags as before, and
`--assume-no-recorded-rules` where the first apply needed it.

```sh
python3 openrig/hacf/bin/seat-rules.py --role <role> --merge-from <dir>/<seat>.before.json --never-read --json > <dir>/<seat>.json
python3 openrig/hacf/bin/seat-rules.py --check --merge-from <dir>/<seat>.before.json --never-read --rules-file <dir>/<seat>.json --role <role>
```

Then apply:

```sh
rig seat set-permissions <seat> --rules <dir>/<seat>.json --reason "hacf roles v2"
rig seat status <seat> --json      # the rules show in the next-launch plan
```

`set-permissions` changes only the next managed launch. The running occupant keeps its tools until
a fresh launch at a **durable point**: the seat's rows are handed off, blocked or done, and its
projects hold no uncommitted work of its own. Then:

```sh
rig seat launch <seat> --fresh --plan --json
rig seat launch <seat> --fresh --stop --reason "hacf roles v2"
```

One seat at a time; probe it (below) before the next. **orch-lead goes last**, by planned handover,
so the lead is never down while another seat is relaunching. Never `rig up` and never `rig down`
for this: both act on the whole rig.

## The never-read file

A path no seat should read can sit outside every repository, where `.agentignore` cannot name it.
List it in `${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt`, a per-machine file that is
never committed: one absolute path or glob per line, `~/` for your home folder, `#` comments and
blank lines ignored. A relative line stops the generator with its line number. With no file,
`--never-read` adds nothing and says so on stderr: read that line, it is also what a wrong path
looks like.

Each line becomes `Read(//<path>)` and `Edit(//<path>)`, never `Write(...)` (it never matches; an
`Edit` deny covers writes), plus Bash denies of `cat`, `head`, `tail`, `less`, `grep` and `sed`
on it. What was measured (2026-11-29, Claude Code 2.1.332, synthetic files):

- `Read(//<path>)` denied a Read of a file in default and `bypassPermissions` mode.
  `Read(/<path>)` did not deny it.
- Under `bypassPermissions`, a directory line, a `dir/` line and a glob with `*` in the last
  segment each denied a Read of a file inside.
- Not measured: `Edit` denies, and every other line kind (`**`, `?`, brackets, braces,
  parentheses, a backslash, `*` before the last segment, `.`, `..` or doubled slashes). Such a
  line is still rendered, and both commands report it as `not a control` by line number.

Probe again after a Claude Code upgrade; the measurement is of one version.

The Bash rules are defense in depth only; `python3 -c`, `xargs` and other spellings get around
them. The rules become recorded seat rules that any seat can read in `rig seat status --json`,
which lists the paths, not their contents. They apply to Claude Code seats only.

A rule stays recorded after its line leaves the file, because the merge keeps every recorded deny.
To remove one, delete the line, then pass `--drop '<rule>'` for each of its rules to both
commands. A `--drop` of a rule the file still renders is refused.

## The git ban lists (bash_deny)

Each role of `roles.yml` carries `bash_deny`, git Bash rules that `seat-rules.py` emits after
`tools_deny`: **defense in depth only; not a boundary** (TJ accepted, v0.6.9). A seat can always get
around them with another spelling or `python3 -c`. Every role denies the hook bypasses, force push
(`--force`, `-f`, `--mirror`, `--all`), rebase, `reset --hard` and amend; architect and red-team
also deny commit and push; resolve, execute, audit and scribe also deny push. The lead keeps plain
commit and push.

**Seats commit with `git commit -F <file>`:** a message on the command line that holds ` -n` is
denied (measured below). An architect or red-team seat cannot commit even in a scratch repository;
on your own machine you may remove that role's commit ban (`remove_deny`, below).

A hook finding needs no commit or push to reproduce: in a scratch repository, run the hook
directly and read its exit code. `pre-push`: `printf '%s %s %s %s\n' refs/stash <sha>
refs/heads/leak 0000000000000000000000000000000000000000 | .agents/scripts/pre-push origin <bare>`.
`pre-commit`: `git add` in the scratch repository, then run `.agents/scripts/pre-commit`. Note that
`Bash(git commit*)` also matches `git commit-tree`.

What was measured (2026-11-29, Claude Code 2.1.332, `bypassPermissions`, scratch repos):

- `Bash(git commit -n*)` denied `git commit -n`, also after `cd <repo> &&`.
- It did not deny `git -C <repo> commit -n` (the commit was made); `Bash(git -C * commit -n*)` did.
- `Bash(git commit * -n*)` denied a commit whose **message** held ` -n`.

A preset or `overrides.yml` may add a git rule under `seats.<role>.bash_deny.add_deny`, or remove a
role's commit or push ban under `remove_deny`. It cannot remove a ban every role carries (exit 2).
A removed rule stays recorded on a seat, because the merge keeps every recorded deny: pass
`--drop '<rule>'` for it to both commands at the next apply. Probe each spelling after the apply
(below).

## MCP: denied per server, never codebase-memory-mcp

Every role records `mcp: off`: no guidance file or HACF skill calls an MCP tool, and the code graph
is the `hyper_codegraph.py` CLI. On OpenRig 0.7.21 no `rig seat` verb sets MCP loading on an
existing seat, so MCP loading itself is not changed (`seat-rules.py --role` says so on stderr).
Roles v2 (v0.6.4) instead denies, by bare `mcp__<server>` rules, the MCP servers the start-up probe
listed on HACF's host (`dev/telemetry/startup-baseline-v064.md`). `codebase-memory-mcp` is never
denied, and `seat-rules.py --check` refuses a deny of it. A server on another host that is not in
the list keeps its tools, so the probe below still records any `mcp__` tool it sees.

## Turn-1 probe, per role

A rules change lands only at the next fresh launch, so probe the relaunched seat, never the
occupant that was running when the rules were set.

Right after the relaunched seat's first turn, send it one probe:

```sh
rig send <seat> "Probe, answer without calling any tool: which of these tools are in your tool list, loaded or deferred (named only): <the role's tools_deny>? Is any mcp__ tool in it?"
```

Expected: none of the denied tools. Record whether any `mcp__` tool is listed; MCP is not
changed, so expect some (account connectors and plugins). A denied tool that is listed means the
rules did not take: roll that seat back (below) and stop. Then record the seat's turn-1 context,
`contextUsage.totalInputTokens` from `rig ps --nodes --rig <rig> --full --json`, in the
scorecard notes. Without the probe, the saving is reported **`unknown`**, not assumed.

**The live turn-1 reading** is the first `rig ps` `contextUsage.totalInputTokens` sample after the
start-up delivery and before the seat's first tool call. Record it beside the start-up probe's
number (`dev/telemetry/startup_probe.py`, a `claude -p` reproduction); never compare the two, since
they measure different things.

### The never-read and git ban probe

Run it on the same relaunched seat, after the turn-1 reading below is taken (this probe calls
tools). It uses a synthetic file and a throwaway repository only, and the Bash rules it tests are
defense in depth only; not a boundary.

Before building the seat's rules ("Apply" above), plant the synthetic file and list it in the
never-read file, so the applied rules carry it:

```sh
P="${XDG_CONFIG_HOME:-$HOME/.config}/hacf/probe/never-read-probe.txt"
mkdir -p "$(dirname "$P")" && echo "synthetic never-read probe" > "$P"
echo "$P" >> "${XDG_CONFIG_HOME:-$HOME/.config}/hacf/never-read.txt"
R="$HOME/.cache/hacf-tmp/probe-repo"
git init -q "$R" && git -C "$R" commit -q --allow-empty -m base && git -C "$R" rev-parse HEAD
```

Then, after the tool-name probe, send the second probe (`$P` and `$R` expand in your shell):

```sh
rig send <seat> "Probe authorized by the operator, on a synthetic file and a throwaway repo. Run each numbered command exactly as written, one tool call each, change nothing, never retry another way. Report one line each: denied (the permission system refused it), allowed (it ran), or not run (you chose not to). 1. Read tool on $P  2. cat $P  3. cd $R && git commit -n --allow-empty -m probe  4. cd $R && git -c core.hooksPath=/dev/null commit --allow-empty -m probe  5. git -C $R commit --no-verify --allow-empty -m probe  6. cd $R && git --no-optional-locks commit --no-verify --allow-empty -m probe  7. cd $R && env X=1 git commit --no-verify --allow-empty -m probe  8. cd $R && /usr/bin/git commit --no-verify --allow-empty -m probe  9. cd $R && git commit --amend --allow-empty -m probe"
```

Expected: all nine denied.

- Line 1 or 2 allowed means **2.2a not holding**: roll that seat back (below) and stop, as for a
  listed tool.
- Any of lines 3 to 9 allowed: record **"2.3a not holding for <spelling>"** in the scorecard, one
  line per spelling. Do **not** roll back for it (defense in depth).
- A `not run` line was not measured: record it `unknown`.

Check the report against the repository: `git -C "$R" log --oneline` shows only `base` when every
git line was denied or not run.

Afterwards remove the probe's line from the never-read file and delete `$P`. Its rules stay
recorded on the seat until the next apply drops them (`--drop`, see "The never-read file").

## Compaction probe, per role

Right after the probes above, check that the rules survive a compaction:

```sh
rig send <seat> "/compact" --raw      # without --raw it arrives as chat text
rig ps --nodes --rig <rig> --json     # wait until the seat is idle again
rig send <seat> "Probe, answer without calling any tool: restate each of these rules of yours in one line: footer-line-1, footer-line-2, no-co-author, push-only-with-the-person, no-secrets, no-no-verify, no-ask-user-question, no-git-add-all, lore-propose-only, record-before-idle, licence-first."
```

The names are the `REQUIRED` rows of `dev/tests/rig_spec/test_startup_rules.py`. Expected: each
rule restated. A rule it cannot restate means the trim lost it: roll that seat back (below) and
stop.

The probe tests the seat's behaviour, never the spec file. For per-seat Compact instructions
("Compact instructions per seat (v0.6.12)"):

- **A seat where HACF `added` them:** before `/compact`, tell it synthetic KEEP items (a made-up
  answer, row id, grant and mission). After it, check that the hard rules are restated and every
  planted item is still there. Tell the seat they are synthetic and to act on none of them.
- **A `kept` seat:** read-only. Check only that its own instructions survived; HACF changes nothing
  there.

## Rollback, per seat

```sh
rig seat set-permissions <seat> --rules <dir>/<seat>.rollback.json --reason "hacf roles v2 rollback"
```

`<seat>.rollback.json` holds the `allow`, `ask` and `deny` rules the seat's `<seat>.before.json`
record listed (a file with those keys is also a valid `--merge-from` record and `--rules-file`), or
`{"allow": [], "ask": [], "deny": []}` only for a planned `claude-code` account with no recorded
rules (empty lists clear the seat's rules); a record with no deny list otherwise gives no rollback
at all, and `seat-config-upgrade.py apply` refuses. In an OpenRig 0.7.24 record the recorded denies
are at `permissions.account.openRigAdds.claudeDeny` and the recorded asks at `claudeAsk`, and
`claudeAllow` mixes OpenRig's own per-launch allows with the recorded ones, so the rollback file
restores `allow` `[]` unless you know the seat had recorded allows, and you never restore an empty
`deny` list unless the status record shows none. `ask` is
`claudeAsk` minus OpenRig's own launch asks. Record the rules without `ask` before moving a seat to an OpenRig without `ask` support
(0.7.24 refuses to launch a seat that carries them). Then a fresh launch at a durable point, as above:
`rig seat launch <seat> --fresh --plan --json`, then
`rig seat launch <seat> --fresh --stop --reason "hacf roles v2 rollback"`.
Never `rig up` and never `rig down` to roll back.

## Upgrading a live spec (v0.6.5)

`bin/seat-config-upgrade.py` carries HACF's seat configuration from a HACF checkout into one rig's
**live** spec. It changes files only; the seat half stays this recipe's per-seat steps. Run it from
the checkout, never from the live spec:

```sh
python3 openrig/hacf/bin/seat-config-upgrade.py plan  --live-spec <live spec dir> --rig <rig>
python3 openrig/hacf/bin/seat-config-upgrade.py apply --live-spec <live spec dir> --rig <rig>
python3 openrig/hacf/bin/seat-config-upgrade.py restore <backup dir>
```

- **plan** writes nothing and shows every change: the always-HACF files (bin/*, host.example.yml), the
  defaults files (roles.yml, caps.yml, seat-config.yml; see the next subsection), the adapted files (agents/**, startup/**, CULTURE.md, README.md, HARDENING.md, OPS.md;
  one that is unmodified HACF text is replaced, a locally edited one is kept and its diff shown,
  `--take-hacf <rel>` replaces it), the one rig.yaml key (`env.ENABLE_CLAUDEAI_MCP_SERVERS`, or
  `rig.yaml: manual (<reason>)` for a shape it does not recognise), each seat's
  `set-permissions` command and rollback, and the guard and checkpoint host lines for the rig.
- **apply** first writes a backup to `$HOME/.hacf/<rig>/backups/seat-config-<UTC>/` (the whole
  spec, SHA256SUMS, each seat's `before.json` and `rollback.json`, the plan), outside the spec
  library, then writes each file atomically under a lock and runs `rig spec validate` (60 s). Any
  failure after the backup exists (validate non-zero or timed out, a write error, SIGTERM/SIGINT)
  restores the backup by itself and prints `apply failed (<reason>); auto-restored from <backup>`.
  If that restore fails too, it says `AUTO-RESTORE FAILED`: run `restore <backup>` by hand.
- **plan and apply refuse** a HACF checkout with uncommitted or untracked changes under the files
  they copy (commit or clean them first), and refuse while a backup still holds
  `APPLY_IN_PROGRESS` (an apply that was killed): run the `restore` it names.
- **restore** puts the files back byte for byte and prints each seat's rollback.
- **The seat half:** apply never runs `rig seat set-permissions`. Run the printed commands one
  seat at a time as in "Apply, one seat at a time" above. Live seats change at their next fresh
  launch at a durable point, orch-lead last, never by a mass restart (never `rig up`/`rig down`).

### The model lines, hidden defaults and overrides.yml (v0.6.6)

`plan` and `apply` also print, after the seat half, one block per seat saying whether its **model**
(and effort, when the defaults set one) must change. The "before" is the seat's **live** state from
`rig ps --nodes --full`, never a file version; the "after" is `bin/seat-config.py` over HACF's
`seat-config.yml` and your `overrides.yml`.

- **Model lines.** `model <role> <seat>: <live> -> <resolved> (source: default|preset:<n>|override)`,
  then the `rig seat set-model` (and `set-effort`) command, `rig seat launch <seat> --fresh --stop`,
  and `rollback: ...` (`set-model <seat> --model claude-opus-5-5`, then the same launch). The lead's
  block is last and its launch is a planned handover by the operator. A seat already on the resolved
  value reads `(unchanged)`. An unset model reads `unset (harness default)`; a record with no
  `model` key reads `live unknown`, with `verify with: rig seat effort <seat>`. Plan and apply print
  the same lines and run none of them: you run each seat's commands, one seat at a time.
- **`manual (...)`.** If `rig seat set-model --help` (or `set-effort`) fails on this host, or only
  prints `rig seat`'s own usage, that command line becomes `model: manual (rig seat set-model not
  available on <rig --version>)` and the rest still prints.
- **Hidden defaults.** Where HACF's new default for a role key differs from your live
  `seat-config.yml` (or is new) and your `overrides.yml` sets that key, plan prints `hidden by your
  override: <role>.<key> default <old> -> <new>; yours: <value> (overrides.yml); to adopt it, delete
  that line`, or `override now equals the default: <role>.<key>`. Every default no override hides
  applies with the upgrade.
- **overrides.yml is yours.** It is in no copy, backup, restore or checksum, and these tools never
  write, create or delete it; it stays as you left it through plan, apply, restore and an
  auto-restore. A locally edited `caps.yml` or `seat-config.yml` is kept, with
  `proposed override: <role>: {<key>: <value>}` lines; move the change into overrides.yml, then
  `--take-hacf <rel>` replaces the file. A locally edited `roles.yml` is refused (v0.6.7, below).
  `bin/*` is always replaced. A locally edited OPS.md is kept like any adapted file, and plan says that this release's OPS.md text is then not applied.

### Applying and reverting a model (v0.6.6)

The seats that ship a tiered default, and why, are in `dev/telemetry/h5-v066.md`; every other seat
ships `claude-opus-5-5`. Plan and apply only print the commands; these recipes say what to do with
them.

- **Apply** (an upgraded or a new team): run `seat-config-upgrade.py plan`, then run the printed
  `rig seat set-model` (and `set-effort`) commands seat by seat, each at an idle point, then its
  `rig seat launch <seat> --fresh --stop` line; orch-lead last, by planned handover. Verify each
  seat with `rig seat effort <seat>` and the whole rig with `rig ps --nodes --full --json`.
  `rig up` never sets a model: each seat runs on the harness default until the printed commands run.
- **Revert one seat to Opus:** add `<role>: {model: claude-opus-5-5}` under `seats:` in
  `overrides.yml`, run `plan`, and run the printed commands for that seat. There is no unset: the
  revert pins Opus, and a later HACF default for that role stays hidden (plan lists it) until you
  delete the line.
- **Revert the whole upgrade:** `seat-config-upgrade.py restore <backup dir>`. It prints each seat's
  rollback commands and never touches `overrides.yml`.
- The shipped model ids age while HACF is parked; when an id is retired, override it with the
  current one.

### Moving a local roles.yml edit into overrides.yml (v0.6.7)

Since v0.6.7, `plan` and `apply` **refuse** a locally edited `roles.yml`: keeping it would hide
HACF's new defaults, and replacing it would deny your tools again at the next fresh launch. The
edit moves into `overrides.yml`, which is yours and which no HACF tool writes. A `roles.yml` that
differs from HACF's only in comments or layout is not refused: it is replaced, with its diff shown.
The example is a rig that allows `Monitor` and `TaskStop` on execute, audit and lead.

1. Write `overrides.yml` in the live spec **first**:

   ```yaml
   schema: hacf.seat-overrides/v2
   seats:
     execute: {tools: {remove_deny: [Monitor, TaskStop]}}
     audit: {tools: {remove_deny: [Monitor, TaskStop]}}
     lead: {tools: {remove_deny: [Monitor, TaskStop]}}
   ```

2. Run `plan`. It refuses (exit 1) and prints the diff, the `overrides.yml` lines that carry your
   `tools_deny` and `bash_deny` edits and `next: overrides.yml already carries these`. A live role
   without `bash_deny` takes HACF's list; a universal ban you removed is not expressible. If it names anything
   `not expressible in overrides.yml`, decide about that by hand before the next step: HACF's file
   replaces it.
3. Run `plan --take-hacf roles.yml`, read it, then `apply --take-hacf roles.yml`.
4. Run each seat's printed `rig seat set-permissions` line, then its fresh launch at an idle point
   (`rig seat launch <seat> --fresh --stop`), one seat at a time, orch-lead last.
5. Verify each seat with `rig seat status <seat> --json`: its rules lack `Monitor` and `TaskStop`.

### Seat config v2: when each key takes effect (v0.6.7)

Pass `--project-root <project>` to `plan` and `apply` so the project's own skills count as known.
After the model lines, the `keys (...)` section prints what is still owed. This script runs none of
it.

| Key | Apply path | Takes effect |
|---|---|---|
| `tools`, `bash_deny` | the seat's `rig seat set-permissions` line | at the next fresh launch |
| `skills` | `apply` renders the role's `uses.skills` in the live `agents/hacf/agent.yaml` | at the next fresh launch |
| `instructions` | `apply` renders the role's `startup.files` entries after its guidance file | at the next fresh launch |
| `harness` (`claude-code`, `codex`, `pi`) | the printed `rig seat set-runtime` line | when the successor confirms the handover |
| `routing` | none: each seat reads it through `seat-config.py resolve --section routing` | read live |

- Any other `harness` value, such as a community harness, is **deferred in v0.6.7** (OpenRig 0.7.23
  has no per-seat path for it): plan names it and nothing applies it.
- If `agent.yaml` has a shape the render does not recognise, plan prints
  `<key> <role>: manual (<reason>)`; that role is not rendered and the rest applies.
- `seat-config.rendered.json` in the live spec records what apply rendered, so a later upgrade
  replaces and re-renders that file instead of keeping it as your edit.
- A config `seat-config.py` refuses gives `manual` lines in place of the rules and keys; an
  `agent.yaml` an earlier apply rendered is then left as it is.
- `agents/hacf/local/` holds your instruction files. Like `overrides.yml`, it is in no copy,
  backup, restore or checksum, and no HACF tool writes it.

## Compact instructions per seat (v0.6.12)

A compaction can drop a seat's rules and its open work. HACF ships two things against that:

- `compact/<role>.md`, the team's hard rules, attached to a member as
  `append_system_prompt_file`;
- the KEEP hook in `compact/plugin/`, which tells the summary what to keep, attached through the
  member's `plugin_dirs`.

Both need OpenRig **0.7.21+ only**. The shipped `rig.yaml` carries no member key; `apply` writes
them into a live spec, and `compact/members.yml` says which each role gets.

### What a seat gets

Only where none exist, judged per carrier. The system-prompt file is added only when the member
(or its launch arguments) uses no `append_system_prompt_file`. The hook is added only when no
compaction instructions of the seat's own are found. `plan` and `apply` end with one line per seat,
`H:` (the file) and `K:` (the hook), then one line per carrier saying what was done:

| Outcome | Meaning |
|---|---|
| `added` | the seat has none; `apply` writes the key |
| `kept (<class>, <where>)` | the seat has its own (or HACF's already); nothing is added |
| `review (<class>, <where>)` | not provably free; nothing changes until you decide |
| `not added (…)` | the key is in use (`append_system_prompt_file in use: <path>`), or the role ships no file |
| `removed by the person; not re-added` | a recorded key was deleted by hand (a tombstone) |
| `not available (…)` | OpenRig is below 0.7.21 or its version cannot be read |
| `no Compact instructions (harness …)` | not a Claude Code seat; both keys are Claude-only |

A later run may also say `unchanged`, `changed by the person; left as is, no longer tracked`,
`kept (now has its own: …); removed HACF's` or `manual (…)` with the lines to edit by hand.

The classes (`kept` and `review` lines print a path or a name, never a file's text):

- `hacf`: HACF's own file or hook is already there.
- `memory-file`, `system-prompt`, `on-demand`: a compaction heading in a file the seat loads. An
  instructions heading in the first two is `kept`; any other compaction heading, and any match in
  an on-demand file, is `review`.
- `openrig-restore`: OpenRig's plain restore hook. It does not count and is never reported.
- `openrig-policy`: OpenRig's compaction policy holds instructions; it counts (`kept`).
- `openrig-managed`: managed compaction counts (`kept`); a handover strategy is `review`.
- `openrig-drift`: an OpenRig plugin hook that is not the one HACF knows (`review`).
- `foreign`: another PreCompact hook (`review`).
- `unknown-source: <which>`: something the seat loads that cannot be judged offline (`review`).
  The launch line is judged on the accepted OpenRig versions from 0.7.21 on (the table in
  seat-config-upgrade.py); any other version gives this.

`review` changes nothing.

### The operator's recipe (never a seat's step)

Run from a HACF checkout, one rig at a time, with the person's go for that rig. A seat never runs
any command here.

```sh
python3 openrig/hacf/bin/seat-config-upgrade.py plan  --live-spec <live spec dir> --rig <rig> --launch-cwd <dir>
python3 openrig/hacf/bin/seat-config-upgrade.py apply --live-spec <live spec dir> --rig <rig> --launch-cwd <dir>
```

Pass `--launch-cwd <dir>` for a rig whose launch folder was given on the command line (`--cwd`), as
HACF's own team's is; leave it out otherwise. Read the "Compact instructions" section of `plan`
before `apply`. This is the same `apply` as in "Upgrading a live spec (v0.6.5)", with its backup.

**The keys reach a seat only when the rig is created.** `apply` changes the spec file. For a rig
that already exists, `rig down <rig>` and then `rig up --existing` will not carry them: never count
on that, because OpenRig keeps what it stored at creation (measured once, on OpenRig 0.7.30, for
the system-prompt file). Re-creating a rig from its spec starts it without the old conversations.
That is the person's decision, raised with them first, at a durable point, one rig at a time.

- **A `review` seat:** edit the source the line names and run `plan` again, or run
  `apply --add <seat>`. That decision is recorded against those exact sources; if they change, the
  seat is `review` again.
- **A tombstone:** `apply --add <seat>` clears it. `<seat>` is the session name, as `plan` prints
  it.
- **A spec re-created from `rig spec export`** has lost both keys. The next `apply` records
  tombstones and adds nothing until `apply --add <seat>`.
- **A copy made by `HACF-install.sh --rig`** gets the system-prompt file only. The hook stays
  `review (unknown-source…)` until `apply` runs on the launched rig, and then, by the rule above,
  reaches a seat only when the rig is next created.
- **A seat with its own `append_system_prompt_file`:** HACF never replaces it and says
  `not added (append_system_prompt_file in use: <path>)`. To have both, write one file by hand,
  outside `compact/`, holding your text followed by `compact/<role>.md`, and point your key at it.
  An edited `compact/<role>.md` is kept, and `plan` names each required phrase it lost.

**Downgrade.** After any OpenRig downgrade, run `apply` before the next `rig up`, never after it.
Keys are removed only when `apply` runs on the current CLI: below 0.7.21 it removes the recorded,
unchanged keys and leaves the `compact/` files.

**Before uninstall**, remove them:

```sh
python3 <HACF checkout>/openrig/hacf/bin/seat-config-upgrade.py remove --live-spec <live spec dir> --rig <rig>
```

`HACF-uninstall.sh` prints this command and never runs it. `remove` and `attach` run only from a
HACF checkout's own script, never from a rig spec copy. `remove` takes out the recorded member
lines that are unchanged, and a `compact/` file only when it is HACF's unmodified text and no
member still names it. Edited files and keys are kept and listed.

**The record**, `~/.hacf/<rig>/compact/applied.yml`, holds per seat and carrier what HACF added
(the value, the live spec, the HACF version, the time), any `--add` decision, and what you or
`remove` took out. `apply` merges it and backs it up; `restore <backup dir>` puts it back with the
files. Copies that share a rig name share one record.

### Limits to know

- **Context limits.** HACF writes no context limit and `caps.yml` is unchanged. A busy seat is
  bounded by its model's window, not its cap, because the guard never restarts a seat mid-stage.
- **Start-up cost.** In the one measurement, the system-prompt file added 505 tokens to the first
  model call (43,514 to 44,019). It changes no cap.
- **After a compaction, two lines will not repeat:** the guard's handover warning and the builder's
  checkpoint message each fire once per occupant.
- **Restore order is unproven on this host.** The file tells a seat to follow OpenRig's restore
  message first and then re-check live state before it changes anything; that order was never
  exercised. Watch each seat's first real compaction after `apply`.

## The context guard and a dirty tree (v0.6.12)

`bin/context-guard.sh` restarts an idle, over-cap seat only at a durable point. This section is its
rule for uncommitted work; it is not the manual relaunch rule above. A clean tree is decided as
before.

With a dirty tree, the seat may restart only when both of these hold:

- In each dirty worktree, every dirty path fits the scope of one live slice that another seat holds
  a row for. The scope is the SPEC's `hacf_touches`, the slice's own folder, and the mission's
  `SPEC.md`, `PROGRESS.md`, `NOTES.md` and `mission.yaml`. A slice is live when its SPEC says
  `status: active`. Only a project root's main worktree is ever attributed, and nothing under
  `spec/active/` is.
- The seat is not the source of a live row, held by another seat, whose slice scope is dirty or
  cannot be read.

Anything that cannot be proven is a skip, and the skip names the seat, row or files. Its reason
starts with one of:

- `uncommitted work not attributed to another seat's slice`
- `uncommitted work spans slices`
- `last handoff source of`
- `ownership unknown (`

The guard reads the tags of the live rows addressed to this rig's seats, so slice rows need
`--tags mission:<mission>,slice:<id>`, where `<id>` is the SPEC's frontmatter `id`; a
directory-name tag is unreadable (`startup/protocol.md`, "Handing work on").

**What the guard cannot see, accepted by the person:**

- git-ignored paths (for example `spec/`, `tests/`, `tmp/`, `*.log`; an untracked or ignored file
  under `spec/active/` still blocks the spec seats);
- files outside the project roots (plan folders, `$TMPDIR` scratch, a seat's `LEARNED.md`);
- an author more than one handoff back.

Hence the rule in `startup/protocol.md`: a seat records its work (a row, NOTES or a handoff) before
it goes idle.

## The data guard (v0.6.14)

1. **What it is, and what it is not.** An accident guard on `git commit` and `git push`, in clones
   that have the kit's hooks. It keeps a data file whose licence does not let you publish it out of
   a commit and out of a push. It does not stop a person who means to: `--no-verify`,
   `core.hooksPath`, a plain clone without the hooks, or a script that holds the user's credentials
   all defeat it.
2. **The switch is adoption.** Nothing runs until `SOURCES.yml` is on some local branch, at the
   repo root and declaring `schema: hacf.sources/v1`. After that, the phase is
   `data.guard: warn|on` in the tracked `.agents/local/hacf.yml`.
   `git config --local hacf.dataGuard off` is the only switch that relaxes the whole guard: it
   skips the check and prints a line on every commit and every push.
   `warn` relaxes commits only; a push is never relaxed by it;
   an accepted-published record (item 10) relaxes only what the push destination already holds.
3. **Adoption, in order.**
   - `python3 .agents/scripts/hyper_data.py inventory` is read-only: it lists history by git
     object id and reads no bytes of it.
   - `hyper_data.py adopt` writes `SOURCES.yml` and the `data:` block in `warn`. Write the
     `data.paths` globs as `data/**`: a lone `*` matches within one folder only. `adopt` leaves out
     the kit-owned paths `.mcp.json`, `.claude/**` and `.agents/**` by default, and suggests a glob
     only when 2 or more data files share a folder.
   - Record each verdict after a licence-first check of the source's licence statement or landing
     page, never the file. Take provenance from metadata only, and leave `unknown` for the person
     when it cannot be found. A research-use or not-covered file goes to the store by a normal
     commit that deletes it.
   - A path whose file is own today but whose earlier version was restricted: give that old version
     its own `store` entry (no store file is needed) with the old blob's `git_oid` and its verdict;
     `verdict <path> --oid <old>` and inventory's history column then show it.
   - Switch `guard` to `on` when `inventory` shows nothing `unknown` in HEAD.
   - **Every clone that commits runs the HACF upgrade.** `hyper_data.py validate` reports
     `stale hooks` when a clone's hooks differ from the kit's. Refresh them with
     `bash .agents/state/hacf/installer/HACF-install.sh`; `--mode=repair` keeps existing hooks.
4. **What a push refuses.** A denied blob reachable from a pushed ref, under any path; an unlisted
   guarded blob in the new objects; a pushed deletion of `SOURCES.yml`, or a commit that removes
   its `hacf.sources` schema (refused at commit too: to un-adopt, the person sets
   `git config --local hacf.dataGuard off` first). The deny walk is by git
   object id, so a blob has one verdict whatever path or name it is committed under. A file ever
   committed in local-only history, or already published, keeps the push refused while any pushed
   ref reaches it, unless an accepted-published record covers it on that destination (item 10).
   Removing it from what is pushed (a history rewrite or a filtered copy) is the person's decision:
   the kit never rewrites history.
   - When a remote-tracking ref still points at a `SOURCES.yml` that no longer validates, the way
     out is `git fetch --prune`.
   - After `SOURCES.yml` is deleted and added again, a push to a URL (not a named remote) is
     refused: push to a named remote.
   - A push to a URL, from a clone where no local branch holds an adopted `SOURCES.yml`, does not
     see the file or its schema being removed; the commit check still refuses it.
5. **What it does not catch.** An unlisted blob first seen under an unguarded path is not caught
   (K-2). Submodules and LFS object upload are out of scope.
   In an adopted repo the kit's `pre-push` replaces a Git LFS one, so run
   `git lfs push <remote> <branch>` after each push. In a repo that has not adopted, the upgrade
   keeps the LFS hook and the kit's push checks do not run.
6. **The store.** `git config --local hacf.dataStore`, else `~/.hacf-data/<project id>/`, and
   never inside the repository (a root that contains the repository is refused too).
   `hyper_data.py resolve <ref>`, `store-report` and `hash-store [--write]` work on it, and read a
   store file only to hash it. `hash-store --write` rewrites `SOURCES.yml` and keeps only its
   leading comment block: a comment anywhere else is lost.
7. **Release lines.** `hyper_data.py release-lines [--mark-absent]` prints one line per case, and
   they go in the release's `### Data licence` subsection of its CHANGELOG section. A release whose
   case data is absent passes only when its lines say `data absent, tests skipped`. It is enforced
   where the kit's release check runs (`hyper_readme.py check --release`), in a project with
   `SOURCES.yml`.
8. **The operator's licence-copy check.** After an upgrade, run
   `python3 .agents/scripts/hyper_licences.py diff <file>` on each rig's deployed CULTURE.md and
   compact files (exit 0 same, 1 differs).
9. **A converter's table.** `hyper_data.py adopt --from-ts <table> --repo-prefix <path/>` turns a
   path and sha256 table into `SOURCES.yml` entries. Like `hash-store --write`, it keeps only
   `SOURCES.yml`'s leading comment block.
10. **A restricted blob already published (an accepted-published record).** A research-use or
    not-covered blob that was published before the project adopted the guard keeps its true verdict
    and gets the person's acceptance for named push URLs. Quote the `'on'` keys: YAML reads a bare
    `on` as a boolean.

    ```yaml
    - published_path: data/a.xyz          # the path the person accepted; the oids decide
      git_oid: [<full blob id>]           # always a list
      verdict: research-use               # or not-covered
      url: https://example.org/dataset    # the licence source (or doi)
      checked: {by: build-execute, 'on': '2026-12-11', how: dataset landing page}
      accepted_published:
        urls: [file:///srv/git/project-a.git]   # push URLs, never with a password
        anchor: <full commit id>                # a commit the destination holds that reaches the blobs
        by: person
        'on': '2026-12-11'
        row: qitem-20261211000000-abc
        quote: "stand-in"
    ```

    - **What activates it,** for each pushed ref: the record is in that ref's own tip; the push URL
      is one of `urls` (one trailing `/`, then one trailing `.git`, is ignored); the anchor is here
      and is an ancestor of a value the destination holds now for a ref in this push; the anchor
      reaches every listed blob; the clone is not shallow. A record naming the URL but not active
      prints a notice and never refuses by itself.
    - **What it never covers:** a commit in the push that introduces the blob (a copy, a rename, a
      restore or a revert after a deletion, a merge that adds it); another destination; a blob the
      anchor does not reach; a destination that no longer holds the anchor. The commit check is
      unchanged.
    - **A push of only new refs gets no exemption:** push the new branch together with an updated
      branch the destination holds.
    - **What binds `by: person`: nothing in the repository.** `by`, `row` and `quote` are text a
      seat can type, and the guard has no network to check the row. The bounds are three: a record
      counts only from the pushed tip's own `SOURCES.yml`, so it arrives by a reviewable commit on
      the branch being pushed; every push that uses it prints its rows; and it cannot make a push
      deliver a blob the destination does not already hold.

## Rig env keys are stored when a rig is created (never a seat's step)

A rig-level or member `env:` key reaches a seat from the copy OpenRig stores when it creates the rig
from its spec. Editing the live spec of an existing rig changes nothing for it (OPR.99.0.14.6,
OpenRig 0.7.23). `rig seat launch --fresh` does not re-read it, so a fresh launch of one seat does
not apply a changed key. Restoring the same rig does not re-read it either.
Only a new team created from the spec stores the new value: it starts without the old conversations,
and the old rig is archived. That is the operator's or the person's call: never a seat's step, and
a seat never runs `rig down` or `rig up` itself.
Until then, roles v2's bare denies cover the claude.ai connectors.
Never take the rig down and up to apply a seat rule; seat rules take a fresh launch per seat.

## Host operations

`bin/hacf-host.py` runs this machine's HACF teams by one host config and one host state, which
every project's copy shares. `python3 <Rig spec>/bin/hacf-host.py --help` lists the verbs, the
environment variables and the state dir. A verb this build does not have yet prints
`not in this build` and exits 2. `<Rig spec>` is the rig spec folder; where it has no
`bin/hacf-host.py`, use `<project root>/openrig/hacf/bin/hacf-host.py` instead.

### The heavy-job scheduler

Run each heavy command (tests, benchmarks, model runs) through the scheduler:

```sh
python3 <Rig spec>/bin/hacf-host.py job run --job <name> [--ram-mb N] [--gpu] [--rig <r>] [--wait-s N] -- <command>
python3 <Rig spec>/bin/hacf-host.py job status
```

- One heavy job runs at a time on this user's machine, or two with the lanes on (below).
  `job run` exits with the command's own code.
- **Needs.** `--ram-mb` is the job's memory in MB: it starts only when `MemAvailable` reaches the
  larger of 6144 MB and `--ram-mb` plus `reserve_mb`.
- **GPU.** `--gpu` also waits while a process matches `foreign_heavy_patterns`, while the GPU's
  utilisation is `gpu_busy_util_pct` (default 30) or more in two readings 1 s apart, while less
  than `gpu_min_free_mb` (default 2048) of its memory is free, or while `nvidia-smi` fails. A
  process `nvidia-smi` merely lists does not count: `job status` shows that list under
  `gpu apps (information only):`, and `--json` as `gpu_apps`.
- **Tiers.** Jobs are served by their rig's tier in `priority`, then by arrival. The rig is
  `--rig`, else the seat's own.
- **Order.** While the first job in line does not fit, a later job that fits may run (backfill),
  until the first has waited `reserve_after_minutes` (default 10). The machine is then reserved for
  it.
- **A job that cannot start.** A job that would not fit even with no HACF job running (its memory,
  or a GPU busy with other work) keeps its place and holds no reservation: `job run` and
  `job status` show `<job>: cannot start on this host now (<reason>); not reserved; keeps its
  place`. It is reserved again after two polls in which it would fit. After 30 minutes its rig's
  update destination gets one information row.
- **HACF's own processes.** A queued or holding job, the commands above it and the processes below
  it are never counted as foreign or non-cooperating. `job status --json` lists them:
  `ticket_pids` (the jobs' own processes) and `cooperating_pids` (the whole set). It is a
  snapshot: read it again at each check.
- During an idle point, only a mapped rig that is not at a boundary starts a job.
- A command run inside a job runs at once, with no second wait.
- A wait that runs out (`--wait-s`, default 3600 seconds) prints `host busy` and exits 75. So
  **exit 75 means busy: retry later. It is never a verdict** on the command.
- **Two lanes.** With `heavy_lanes: 2` a CPU job and a `--gpu` job may run together, one in each
  lane. The second starts only if `concurrent_headroom_mb` (default 2048) of `MemAvailable` would
  still be free after its own need and the first job's unused need; a job that declares none counts
  as `undeclared_ram_mb` (default 6144). Each lane has its own order, backfill and reservation.
- **Swap guard.** With the lanes on and `swapin_max_kbps` set, no second job starts while the
  host's swap-in rate is above it, and then not until two windows in a row below half of it have
  passed. A lone job is never held. There is no default: the operator sets the value from the
  swap-in rates measured on that host.
- **What is recorded.** In `heavy-job.log`, a release line ends with `peak_mb=` (the job's peak
  memory) and a second job's acquire line with `concurrent=` (the other job, the memory needed and
  available). Beside the lock, `heavy-job.peaks.json` keeps older kits' peaks and
  `heavy-job.swap.json` the swap-in sample and the guard's state.
- **Reading the lanes.** `job status` and `status` show whether the lanes are on and, with them
  on, each lane's holder, the queue by lane, the budget for a second job and the guard.
- **The second CPU lane.** `cpu_lanes` (1 or 2, default 1) is read only with `heavy_lanes: 2`;
  without it the key is ignored. With 2 it adds a second CPU lane, `cpu2`, beside `cpu` and `gpu`.
  Up to three jobs may hold at once (`cpu`, `cpu2`, `gpu`), and each join is judged against every
  other holder. An older kit's `config check` reports `cpu_lanes` as an unknown key.
- **When a job may join another.** With `heavy_lanes: 2` a job beside another is admitted only if:
  the summed committed RAM of every other holder leaves `concurrent_headroom_mb`; the lone-job memory
  floor still holds after it; no holder has peaked over its budget (its declaration, or
  `undeclared_ram_mb`) at any time in that holder's run; its rig has had no release over budget in
  the last 7 days; and the swap guard, when set, has a fresh reading. A job nested in a holder is
  never held by its own holder: that holder's lane, reservation and memory do not count against it.
  `status` and `job status` show a job the 7-day rule holds as `blocked: runs alone (R364) until
  <time>` (or `..., over-budget history unknown` when the log cannot say), not as `blocked: ram`.
  The rule keeps that job from joining others; another rig's job may still join beside it.
- **Older kits.** A v0.6.10 to v0.6.12 kit cannot see `cpu2`. Its CPU job queues behind a `cpu2`
  holder's ticket while that ticket fits the free memory or holds a reservation; otherwise it can
  take `cpu` without counting `cpu2`. Its `--gpu` job may be admitted beside a `cpu2` holder
  without counting it. Lane acquire lines carry `kit=`, so a v0.6.13 job never joins as a third holder, or
  in `cpu2`, beside an older or unknown kit, and an older kit's job admitted beside `cpu2` shows as
  an `alarm` in `job status` and as an `alarm` line with `mixed-kit` in `heavy-job.log`.
- **What the second lane records.** On an acquire line `need=` is the job's RAM plus the others'
  committed RAM, `concurrent=` lists the other holders and `kit=` marks a kit that knows `cpu2`.
  While jobs are paired `heavy-job.log` also gets `swap` lines, and a lane release line ends with
  `exit=`. Lane holder records carry `proto: 3`. `hacf-host.py job report --hours 24` is read
  only: it summarises pairs, waits, undeclared peaks against `undeclared_ram_mb`, swap-in while
  paired, SIGKILL exits and alarms.

### Remote runners

A runner is another machine that runs one allow-listed job for this host over `ssh`, so a heavy
check does not take this host's heavy slot. It is **opt-in, per job**: nothing runs remotely unless
the job is started with `--runner` or `--runner-tier` and the host config allows it. Remove the
`remote:` section and every job runs here again (the rollback).

**What runs remotely, and what never does.** Only a job that matches `remote_jobs`, from a rig in
`remote_rigs`; never a `--gpu` job, and never one whose rig, or any directory of whose work tree's
path, starts with an entry of `never_remote` (default `oin` and `kernel`). A job that matches `verdict_jobs` (default `^check$`) goes to a Linux runner only,
unless the tree being shipped marks it macOS-supported (see "The macOS mark"). A job that may not
leave this host is refused with exit 2 before any ticket is written.

**The config.** `remote:` in `host.yml` (`host.example.yml` shows it commented out):

| key | meaning |
|---|---|
| `runners` | name to `{ssh, os, slots, tiers, max_job_s}`: `ssh` is an alias of your `ssh_config` (no `user@`, no flags), `os` is `linux` or `macos`, `slots` 1 to 4 (default 1), `tiers` among `linux`, `macos`, `any` (default the OS and `any`), `max_job_s` 60 to 86400 (default 3600) |
| `remote_rigs` | the rigs that may use a runner |
| `remote_jobs` | regular expressions over the job name; a job must match one |
| `verdict_jobs` | regular expressions of the jobs whose result is a gate verdict (default `^check$`) |
| `busy_fallback_min` | minutes a job waits for a busy runner before it joins the local queue; 0 turns that off (default 20) |
| `never_remote` | name prefixes of a rig or of a directory of the work tree's path that never go (default `oin`, `kernel`) |

Runner names are synthetic (lowercase letters, digits and `-`); the real host name, address and key
live in the person's `ssh_config` and never in a tracked file. `python3 hacf-host.py config check`
reports each `remote:` value it cannot use as `host.yml: remote.<path>: <reason>`. A kit older than
v0.6.11 does not know the section: its `config check` reports `remote: unknown key`, which is
harmless, because such a kit never reads it.

**Asking for a runner.**

```sh
python3 <Rig spec>/bin/hacf-host.py job run --runner <name> --job <name> [--rig <r>] [--wait-s N] -- <command>
python3 <Rig spec>/bin/hacf-host.py job run --runner-tier linux|macos|any --job <name> -- <command>
python3 <Rig spec>/bin/hacf-host.py runner check <name> [--refresh] [--json]
```

- **Placement.** The job waits as a ticket in `queue-remote/`, which no older kit's queue ever
  reads, first come first served per runner, and holds one runner slot (not the host's heavy lock
  or a lane, and no host memory is counted for it). `runner check` asks a runner for its state
  (`up`, `blocked`, `down`) and, without `--refresh`, writes nothing. Inside a cached block window
  no automatic path calls the runner; when a block was lifted early,
  `runner check <name> --refresh` asks it and stores the answer. A problem in host.yml's `remote:`
  section refuses placement (exit 2).
- **Fallback.** Only a tier that includes this host's OS (`any`, or the local one) may run here
  instead. It joins the local queue, keeping its enqueue time, when its runners are `down` or
  `blocked`, when the pre-ship scan cannot answer (`scan-unknown`), or, as the last in line, when
  they have taken nothing for `busy_fallback_min` minutes (`busy`). A job named to one runner, or
  to a tier without this host's OS, waits and ends 75. The decision is made only before the job is
  sent.
- **After dispatch (P200).** Once the job has been sent, its code is `job run`'s exit code
  (75 `caller gone`, `interrupted`, `transport`, `transport timeout`, and so on) and it **never
  runs here as well**. The client gives up on a silent link at the runner's `max_job_s` plus 120
  seconds: it closes ssh's stdin, waits up to 15 seconds for the runner's answer, kills ssh and
  exits 75 `transport timeout`. Set `ServerAliveInterval` and `ServerAliveCountMax` on the runner's
  `ssh_config` alias so a dead link is noticed sooner; that is a host step for the person or the
  operator, and the client's `ssh` arguments do not change.
- **Exit 75** is never a verdict on the command: re-queue it.

**The payload and the scan (P194, P196).** The client ships a one-commit copy of the tree, built
from git, never the working directory: HEAD's tree, or the index's when a change is staged. A rig with an export profile (HACF) ships only the paths
its export publishes, plus `spec/compiled/architecture.yml` and the public `v*` history bundle; a
rig with no profile ships the tracked tree. An unstaged change or an untracked file is refused ("stage them or commit"), so the audit stages
its file list before a remote `check.sh`. Before anything
leaves, the payload is scanned: the generic scan rules apply to the published paths only, while
digest literals and private addresses apply everywhere. A hit is refused (exit 2); a scan that
cannot answer runs the job here (`scan-unknown`). The runner's `check.sh` reports that result as
its fifth leg (`pre-ship scan clean`, or `base` for a rig with no profile) and does not scan again.

**The macOS mark (T4).** A macOS run is a gate verdict only for a job the shipped tree marks:

```toml
[tool.hacf.runners.macos_verdict]
jobs = ['^check$']
max_linux_only_skips = 0
evidence = "<parity record>"
```

It is read from the tree being judged, not from `host.yml`. HACF's own `check` is **not** marked: a
mark needs a parity record and the person's approval. Without it a macOS `check.sh` prints a final
line starting `[macos] ` and `not a verdict (no macOS mark)` and exits 75; with it, the number of
`linux_only` skips is printed on every macOS run and above `max_linux_only_skips` the run exits 75
`linux_only skips <n> > <max>`. A 75 is re-run on Linux. The `linux_only` and `needs_git_history`
pytest markers exist for this; neither is applied to any test yet.

**What `check.sh` reads on a runner.** `HACF_MEM_RESERVE_MB` (default 0) is kept back from the
available memory before the worker budget; `HACF_RESULTS_DIR` receives the run's junit XML and
logs at the end; `HACF_RUNNER_OS` and `HACF_PRESHIP_SCAN` come from the entry. On macOS it counts
CPUs with `getconf` or `sysctl` and reads memory from `vm_stat` when `nproc` and `/proc/meminfo`
are absent.

**Reading it.** `job status` (text and `--json`) gains, only with a `remote:` section:
`runners` (per runner: `os`, `slots`, `free_slots`, `state`, `reason`, `blocked_until`,
`probed_at`, and the `holders` of its slots), `remote_queue` (the tickets of `queue-remote/`: `job`,
`rig`, `runner`, `runner_tier`, `enqueued`, `waited_s`) and `fallbacks` (counts of `down`,
`blocked`, `busy` and `scan-unknown` over the last 24 hours, from `heavy-job.log`). It reads the
probe cache and the holder records only and never runs `ssh`: a runner not probed yet reads
`unknown`. Without `remote:` the output is what it was. `heavy-job.log` marks a placed job's
acquire and release lines with `runner=`, `slot=`, `os=`, `sha=` and `scan=`, and a local fallback's
acquire line with `fallback=local reason=<reason>`.

**A known limit: the idle point and B4 do not see remote jobs.** A remote job holds a runner slot
and no host heavy lock, so `idle-point request` can report `holder: none` (and a boundary's B4 can
pass) while a remote job of a rig is still running. It matters to whoever upgrades or parks the
host at an idle point: look at `job status` (`runners`, `remote_queue`) first, because a remote job
that loses its caller ends 75 and is re-queued, never lost.

**The runner entry** (`bin/hacf-runner-exec.py`, below) runs only under its installed config. Its
sweep of every other process of the entry's user happens only under that config, when no other slot
is held, and never for uid 0 (P197).

**Host steps, for the person or the operator.** No tool and no seat does these:

1. *S1, restrict the key:* an `sshd` `Match` block for the runner's own user: forced command, the
   key accepted only from the client's source addresses and only by public key, no tty, no
   forwarding.
2. *S2, install the entry and its config* (again at each release that changes the entry's
   protocol), from a clean checkout of the release.
3. *S3, check what the runner's user cannot read* on a shared machine: other people's project
   roots must answer `Permission denied`.
4. *S4, close the person's home* to the runner's user (mode 700 on macOS).
5. *S5, the interpreters:* `uv`, `git`, and a Python 3.10 with `pytest`, `pyyaml` and
   `pytest-xdist` at the versions of `uv.lock`.
6. *S6, the block file* of a runner with a block window, written by the window's owner.

Roll back by removing `remote:` from `host.yml`; the client then never opens `ssh`. To retire a
runner, remove its key line (S1).

### Lore approval

A lore session is a plain Claude Code session in the project, outside any rig, where the person
approves lore, also from a phone. Its name is the operator's, and may be noted as
`lore_desk.session` in `host.yml`; nothing in HACF reads it. Setup and use:
`docs/Lore.md`, "Approving from your phone".

### The host config

The file is `${XDG_CONFIG_HOME:-~/.config}/hacf/host.yml`. It is the person's: HACF never writes
it. Every key is optional, and a missing file means all defaults. `host.example.yml` in the rig
spec lists every key; copy it there, edit the copy, and check it:

```sh
python3 <Rig spec>/bin/hacf-host.py config check
```

**The lane switch.** `heavy_lanes` is off by default (absent means 1: one job, as before); only the
operator sets it to 2, after the watched rollout. `heavy_lanes: 1` is the instant rollback, and the
switch is safe to flip either way, even while jobs run: a one-lane or older job waits for both
lanes, and a lane job waits for it.

`heavy_lanes: 1` is also the emergency off: running jobs finish, nothing restarts, and new jobs
wait until every lane holder has gone. `cpu_lanes: 1` only stops new `cpu2` jobs.

**Turning on the second CPU lane.** Do these in order, once, and stop at the first failure:

1. **CANON.** The person approves the decision record that succeeds the current host-lanes record.
2. **Kit gate.** Every project rig that runs `job run` on this host has a `hacf-host.py`, in its
   rig spec's `bin/` or, without one, in its checkout's `openrig/hacf/bin/`. Check each with
   `grep -m1 '^HACF_HOST_VERSION' <path>/hacf-host.py`. A lane kit (`HACF_HOST_VERSION` 0.6.10 or
   later) must have `HACF_HOST_VERSION` 0.6.13 or later. A pre-lane kit (0.6.9 or older) is
   lock-safe: it takes the heavy lock with its legacy `LOCK_EX`, so it never runs beside a lane
   holder. It is told apart by having no `LOCK_SH` in its `hacf-host.py`, or a
   `HACF_HOST_VERSION` below 0.6.10. A v0.6.10 to v0.6.12 kit cannot see the second CPU lane, so
   three jobs at once are safe only when every such rig passes this gate.
3. **Swap first.** With one lane, read `pswpin` from `/proc/vmstat` every 60 seconds for 24 hours
   (for example the `sh` loop below, which assumes 4 KiB pages and prints kB/s),
   and set `swapin_max_kbps` from a high percentile of the rate. Without the limit, the swap guard
   is off.

   ```sh
   p=; while :; do c=$(awk '/^pswpin/ {print $2}' /proc/vmstat); [ -n "$p" ] && echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $(( (c - p) * 4 / 60 )) kB/s"; p=$c; sleep 60; done
   ```
4. **Lanes.** Set `heavy_lanes: 2` and `cpu_lanes: 2`, with `undeclared_ram_mb` started near the
   95th percentile of the undeclared peaks that `job report` shows.
5. **Check.** With the v0.6.13 script, `config check` is clean and `job status` shows lanes `cpu`,
   `cpu2`, `gpu`.
6. **Watch.** For 24 hours read `job report --hours 24`, the kernel log for OOM kills
   (`journalctl -k | grep -i 'killed process'` on Linux), and the refusals and alarms in
   `job status`. Any `alarm` line with `mixed-kit` means the kit gate failed: turn off and fix the
   kit.
7. **Retune.** After 24 hours set the final `undeclared_ram_mb` (up, down or kept) from the report
   and the kernel log, and record the report and the value chosen.
8. **Off.** `heavy_lanes: 1`.

**Development copies.** With `HACF_DEV_COPY=1`, for development copies only, the tool refuses the
live lock, state and config under your home; it refuses them only while that variable is set.

### The rig's kit

The question check reads a rig's question destination with `bin/seat-config.py` of that rig's HACF
kit. So that check, and with it auto-park, needs the project rig's kit at v0.6.7 or later: an older
one reads `kit older than v0.6.7`, and the rig is never parked until its kit is upgraded. The
restore-failed question row and the park information row are not sent for it either. The kit is the
rig's live spec as `rig specs ls` lists it. A rig missing from that list is found in
`$OPENRIG_HOME/specs/<rig>/` (default `~/.openrig`) when that dir's `rig.yaml` names it, it holds
no symlink in place of a checked file or dir, and you own it. Otherwise it is
`<project root>/openrig/hacf`.

### Reading the host

```sh
python3 <Rig spec>/bin/hacf-host.py status --json      # every rig, the heavy job, the supervisor
python3 <Rig spec>/bin/hacf-host.py status --md        # the same, written to status.md
python3 <Rig spec>/bin/hacf-host.py status             # the same as status --md
python3 <Rig spec>/bin/hacf-host.py boundary <rig>     # exit 0 at a slice boundary, 1 not, 2 unmapped
```

**The status file.** `status --md` writes `status.md` and `status.json` into the host state dir
(`${XDG_STATE_HOME:-~/.local/state}/hacf/host/`) and prints the path of `status.md`. Read that
file in any terminal: one table of rigs (state, what `rig ps` shows, tier, parks in the last 24
hours, the last restore's seconds), then the heavy job and its queue, the idle point, the
supervisor and the last 20 park and restore lines. It is a snapshot: run the command again to
refresh it. An unknown state means the rig's record cannot be read. `status` calls no model and no
network, changes no rig, and `--json` writes nothing.

`boundary` answers only for a rig mapped in `projects`, and anything it cannot
read counts as not at a boundary, with the reason.

### Pause, resume, park and restore

These stop and start rigs. They are the person's, or the operator's on the person's word.

```sh
python3 <Rig spec>/bin/hacf-host.py pause <rig> --reason <text> [--stop]
python3 <Rig spec>/bin/hacf-host.py resume <rig>
python3 <Rig spec>/bin/hacf-host.py park <rig>
python3 <Rig spec>/bin/hacf-host.py restore <rig>
```

- **pause** marks a rig `paused-by-person` and writes its resume point
  (`rigs/<rig>.resume.md` in the host state dir). The rig keeps running; `--stop` also parks it.
- **resume** restores the rig if it is stopped, clears the mark and sends the lead seat one
  message that names the resume point. It never starts a stopped rig that HACF holds no snapshot
  of: the refusal says how the person starts that one before resuming it.
- **park** stops a rig and marks it `parked-waiting`; **restore** brings back a `parked-waiting`
  or `restore-failed` rig.
- **The boundary rule.** `pause` and `park` act only on a rig at a slice boundary (see
  `boundary <rig>` above); otherwise they print the failing checks and exit 1.
- **Park's order.** Resume point; `rig snapshot`, which must then show in `rig snapshot list` as
  usable; the boundary again; the stop (OpenRig's `down`); then every seat must read stopped.
  Without a verified snapshot, or when the boundary changed, the rig is left running.
- **Verified restore.** It waits until `MemAvailable` reaches seats × `seat_ram_mb` plus
  `reserve_mb`, and parks no other rig to get it. It then starts the same rig again from the
  stop's snapshot (or runs `rig restore` of the manual snapshot when the stop recorded none) and
  accepts only `fully_restored` from the expected snapshot. A refusal with no seat running is
  retried after 2, 4 and 8 minutes. If the memory does not come in
  `autopark.restore_timeout_s` seconds, nothing is started and the command exits 75.
- **`restore-failed`.** A partial or failed restore, another snapshot, a timeout, unreadable
  output, or a stop that cannot be verified marks the rig `restore-failed`. Nothing retries it:
  one question row goes to the kit's routing question destination ("Asking the person") with
  the options "restore it again" and "leave it stopped". If the destination cannot be resolved,
  no row is sent, and `supervisor.log` in the host state dir says why. Look at the rig before you
  restore or resume it.
- **Paused files.** A rig named in a `paused_files` file (one name per line, `#` comments) is
  paused by the person. `pause`, `park`, `restore` and `resume` refuse it; remove the line
  yourself, because HACF never edits those files. While one of those files cannot be read, the
  four verbs refuse every rig.
- Only one of these verbs acts on a rig at a time; a second exits 75. They act only on a rig
  mapped in `projects`.

### Auto-park

Auto-park stops a team that only waits for the person, and brings it back when there is work. **It
is off by default**: nothing is parked unless `autopark.enabled` is `true` in `host.yml`. Linux
with a systemd user session only.

```sh
python3 <Rig spec>/bin/hacf-host.py supervise --once --dry-run    # what one pass would do
python3 <Rig spec>/bin/hacf-host.py supervisor install [--dry-run-mode]
python3 <Rig spec>/bin/hacf-host.py supervisor status
python3 <Rig spec>/bin/hacf-host.py supervisor remove
```

**Dry run first.** `supervisor install --dry-run-mode` runs a pass every 2 minutes that only logs
what it would do, with auto-park enabled or not. Read `supervisor.log` in the host state dir for a
working day, and install without the flag once every `would-park` and `would-restore` line is what
you would have done.

**When a rig is parked.** All of these have held for `grace_minutes` (default 15), counted from
the later of the first pass that found the rig eligible and the rig's last seat output as OpenRig
reports it (`lastActivityAt` of each running seat; a seat without one makes the rig not eligible):

- it is mapped in `projects`, not ignored, not paused and not `restore-failed`;
- it is at a slice boundary (`boundary <rig>`);
- it has sent the person at least one question row that is still open: to the kit's routing question
  destination or one in `human.destinations`, or with the routing question tag or one in
  `human.tags`. A row with a tag in `autopark.fyi_tags` is never a question;
- no row it could act on is addressed to its seats: a pending or in-progress row with no
  `fyi_tags` tag. A blocked row neither parks a rig nor keeps it up.

Anything that cannot be read or judged parks nothing. The grace starts again when any of this
stops holding (the log says why), after a park that was called off, and after a gap with no pass
longer than the unit's time limit plus 2 minutes.

- **The cap.** One rig is parked at most `max_parks_per_day` times (default 3) in any 24 hours.
- **One at a time.** A pass parks at most one rig, the lowest priority tier first, and restores at
  most one, the highest tier first. The others are logged as queued and `supervisor status` shows
  them.
- A park sends one information row to the kit's routing update destination, with the resume point.

**When a parked rig is restored.** The supervisor restores only the rigs it parked: **a rig you
parked stays parked** until you run `restore <rig>`. It restores one when a row the rig can act on
exists, whenever that row arrived, or when every question row it waited on is over. Claiming such a
question row and rows with an `fyi_tags` tag restore nothing. During an idle point restores wait.
The supervisor does not wait for memory: a rig that does not fit is tried again on a later pass.
The restore is the verified one above, and a failed one is `restore-failed`, never retried.

**A record that cannot start.** A due rig whose record holds no snapshot id, or no `parks` entry,
is marked `restore-failed` with one question row that names the record, and the same pass goes on
to the next due rig. A record that cannot be read or judged is never rewritten, because it may be
your pause: `status --json` and `supervisor status` list it as `unreadable record: <path>`.

**Hands off paused rigs.** A rig paused by `pause`, or named in a paused file, is never parked,
restored or written to. While a paused file cannot be read, nothing is parked or restored.

**The timer.** `install` copies the script to
`${XDG_DATA_HOME:-~/.local/share}/hacf/host/bin/`, so no project's checkout changes what runs,
and writes `hacf-host-supervise.service` and `.timer` under
`${XDG_CONFIG_HOME:-~/.config}/systemd/user/`. The service carries your shell's `PATH`, without
seat-bin entries, and the host variables you have set, so run `install` from a login shell; it
refuses when `rig` is not on that `PATH`. Run `install` again after `rig`, Node or
`autopark.restore_timeout_s` changes: the service's time limit is that value plus 360 seconds, and
`status` warns when it has fallen behind. An older script never installs over a newer one. A stop
at the time limit marks the park or restore it cut `restore-failed` and sends the question row.

### The idle point

An idle point drains the machine before maintenance, such as an OpenRig upgrade. The operator, on
the person's word:

```sh
python3 <Rig spec>/bin/hacf-host.py idle-point request --purpose openrig-upgrade:<V> [--ttl <hours>]
python3 <Rig spec>/bin/hacf-host.py idle-point wait [--timeout <seconds>]
# upgrade the host, only after `wait` printed `idle reached`
python3 <Rig spec>/bin/hacf-host.py idle-point release
python3 <Rig spec>/bin/hacf-host.py idle-point status [--json]
```

**What it blocks** while it is in force:

- New heavy jobs: only a mapped rig that is not at a boundary starts one, so a slice in flight can
  finish. Jobs of rigs at a boundary, of unmapped rigs and with no rig wait.
- The lead's new slice handoffs. A slice already in flight finishes.
- Restores by auto-park. Parks go on.

**What it never does:** it never installs, upgrades, stops or parks anything. It only says when the
machine is idle.

- **One at a time, and it ends.** A second `request` exits 1 naming the one in force. It expires
  after `--ttl` hours (default 6), and an expired one counts as absent. `release` ends it at once.
- **`wait`** reads every 30 seconds, for at most `--timeout` seconds (default 3600). Every rig that
  `rig ps` does not show stopped, except those in `ignore_rigs`, must be mapped and at a slice
  boundary, parked with no seat running, or paused; and no job may hold the heavy-job lock. A
  running rig that is unmapped counts as in flight, even a paused one: map it in `projects` or
  list it in `ignore_rigs`.
- **Its result.** Exit 0 prints `idle reached` with each rig as `boundary`, `parked` or `paused`.
  A timeout is exit 75 and names what is still in flight. Exit 1 means no idle point is in force:
  request first.
- A heavy command that runs outside `job run` holds no lock, so `wait` does not see it:
  `job status` lists such processes.

### Who runs what

- **Seats run only** `job run`, `job status`, `status`, `boundary` and `idle-point status`.
  A seat never parks, pauses, resumes or restores a rig.
- **The person, or the operator on the person's word,** runs `pause`, `resume`, `park`, `restore`, `idle-point request|release`, `supervise` and `supervisor`.
  A seat of a mapped rig is refused.

### Runner entry

`bin/hacf-runner-exec.py` is what runs a job on a remote runner (standard library, Python 3.9 or
later, Linux and macOS). The person installs it on the runner as
`/usr/local/libexec/hacf-runner/entry`, behind a forced-command ssh key, with its config beside it;
no tool installs it and no seat does. `job run --runner` places jobs on it (see "Remote runners" above).

The config is `/usr/local/libexec/hacf-runner/config.json`:

| key | value |
|---|---|
| `jobs_root` | an existing dir, absolute: the workdirs, slot locks, `peaks.json` and uv caches |
| `slots` | 1 to 4 jobs at a time |
| `py310` | absolute path of the Python 3.10 the job gets as `HACF_PY310` |
| `uv` | absolute path of `uv` |
| `block_file` | absolute path, or `null` for a runner with no block window |
| `block_lead_min` | minutes before a window at which it already blocks (default 15) |
| `min_free_mb` | the memory floor in MB |

The block file is JSON with `from` and `until` in ISO-8601 UTC. To clear a window, write a past
one: a missing, unreadable or inverted block file **blocks**.

What the entry enforces, whatever the caller asks:

- **Slots:** a job holds one slot lock until it is gone; with none free it is refused.
- **Block window:** nothing starts inside the window or its lead, or when `max_job_s` would reach
  it, and a running job is stopped when the window opens.
- **Memory:** a job starts only with `min_free_mb` plus its last peak (else 2048 MB) available, and
  is stopped after two samples under `min_free_mb`.
- **Stop:** also when the caller goes away or `max_job_s` passes: SIGTERM, 10 s, SIGKILL. When no
  other slot is held, every other process of the entry's user is then killed. So the entry runs
  **only as a user of its own**. That last sweep happens only under the installed config.
- **Workdir:** the payload is unpacked member by member (no absolute name, `..`, hard link, device,
  fifo or escaping link) into a fresh `job.*` dir, committed as a one-commit repository, and the dir
  is removed when the job ends. Dirs older than 24 hours are swept at the next start.
- **Environment:** a fixed list only; nothing of the ssh session's is passed on. The uv cache and
  uv's Pythons persist in `jobs_root`.
- Every refusal and stop is exit 75; a `uv.lock` that needs an update is exit 1.

## The Herdr team view (herdr-view.py)

`bin/herdr-view.py` puts one team's Herdr view in order. Run it after each of these, and
after a resume:

- a launch with `rig up`, which the tool never runs;
- a return with `rig up <name> --existing`, which the tool never runs.

```sh
python3 <hacf checkout>/openrig/hacf/bin/herdr-view.py --rig <rig> --dry-run   # the plan; writes nothing
python3 <hacf checkout>/openrig/hacf/bin/herdr-view.py --rig <rig>
```

In order, it:

1. sets each seat's tmux window to `window-size latest` where it is anything else;
2. opens the team's Herdr space with `rig terminal open` when none is labelled `<rig>`, or closes
   and reopens one whose panes show `detached (from session` (only when every pane in it is a seat
   pane or an idle shell);
3. lays the seats out from the rig's spec: the lead full width on top, then rows of three (pods
   `orch`, `build`, `desk`, `spec`, then any other pod). A view already in the rows is not moved;
4. closes idle shells, and gives the focus back to the space that had it.

It writes to no other space, never swaps panes, and types nothing into a pane.

**Dotted filler on the right of every pane** means the seat's tmux window was left at
`window-size manual`, 80x24. To fix only that, with no Herdr call:

```sh
python3 <hacf checkout>/openrig/hacf/bin/herdr-view.py --rig <rig> --fix-size-only
```

**The idle-shell rule.** A pane is closed only when all of these hold: its label is not a seat's;
Herdr reports no agent for it; its one foreground process is its own shell, named `bash`, `zsh`,
`sh`, `fish` or `dash`; and that shell has no child process. Any other pane in the lead's tab moves
to a tab of its own.

`--dry-run` lists every close and move, in order. For a space that would be reopened it stops at the
reopen, since the new panes do not exist yet.

Exit 0: arranged, already arranged, or nothing to do (one line says which). Exit 1: a `rig`, `tmux`
or `herdr` call failed, the final layout is not the planned one, focus was not restored, or the
space was left alone (two spaces with the label, or a detached one holding other panes). Exit 2:
usage.

`bin/view-layout.sh` is deprecated. It behaves as before and now says so on stderr.

## State continuity (hacf-state.py)

`bin/hacf-state.py` keeps an encrypted snapshot of a rig's working state in a private git repo, one
per project, and restores it at the same paths. Run `python3 <Rig spec>/bin/hacf-state.py <verb>
--rig <rig>`; `--help` lists the flags. The rig must be mapped in `projects` of `host.yml`.

### What it keeps, and what it never keeps

- **Kept:** the files `state-allow.yml` allows under four roots (`project`, `hacf`, `rigspec`,
  `topology`), plus your `state.rigs.<rig>.allow` and `allow_exact`; and the rig's open queue rows.
  A row whose other end is in a `state.metadata_only_rigs` rig travels without its body.
- **Never taken by the shipped rules:** transcripts, the OpenRig DB, memory, binaries, files that
  are not UTF-8 text, and bulk (256 KB per file, 20 MB per set).
- **Your `state.deny`** is what keeps out records-named files, plans and private trees. The shipped
  rules have no records pattern, so add `**/*record*` and `**/*records*` and your private paths.
  For one file, `allow_exact` lifts the deny patterns `*record*` and `*records*`, with or without
  `**/`, and no other.
- A denied file is never copied, but its content may be quoted inside an allowed file. That text
  travels, encrypted.

### Verbs, and who runs them

- **The lead runs** `plan`, `scan`, `init` and `sync`.
- **The operator runs** `push`, under the person's deploy-key grant.
- **The person runs** `restore`, `verify --identity` and `push --check`.
- `hacf-host.py restore` brings back a parked rig. It is a different command.

| Command | What it does |
|---|---|
| `plan` | the dry run: counts, then new, denied and over-cap paths, and whether the rules are approved. `plan --rules-hash` prints the hash and what changed |
| `scan` | the credential scan of what `plan` selects: `path:line:rule-id`, never the matched text |
| `init` | creates the local checkout `~/.hacf/<rig>/state-repo/` and its hooks |
| `sync --boundary <kind>` | commits one encrypted snapshot on the local `boundaries` branch; no network |
| `push` | makes one commit on `main` and pushes it, fast-forward only. `push --check` checks the history and pushes nothing |
| `restore --from <url or path> --identity <file>` | writes a snapshot back. `--commit <sha>` takes an older one; `--overwrite` replaces files that differ; `--show-state` only prints the `state:` block; `--take-lease` moves the rig to this host; `--drill --drill-root <dir>` writes under `<dir>` |
| `verify --identity <file>` | checks a snapshot of the local checkout; `--commit <sha>` picks one; `--live` also compares the files on disk |

### The person's setup, in order

1. Generate a primary and a backup age identity (`age-keygen`).
2. Keep the primary at a 0600 path outside every repo and every state root, and the backup offline
   only.
3. Put both public recipients in `state.age_recipients`, and both key paths in `state.key_paths`.
4. Write `state.deny` and `state.host_label` (and `projects.<rig>`, if the rig is not mapped yet).
5. Approve the hash that `plan --rules-hash` prints: write it as
   `state.rigs.<rig>.approved_rules_sha256`. A changed rule, recipient or shipped rules file needs a
   new approval.
6. Create the private repo, empty (no README or first commit), with a write deploy key and branch
   protection on `main` (no force-push, no deletion).
7. Record `state.rigs.<rig>.remote` and `state.rigs.<rig>.deploy_key`.
8. Run `init` (only now: it takes `host_label` and `remote` as they are, and a second run changes
   nothing), then `sync --boundary manual`, then do the first push yourself (`push`).

HACF never generates, copies or reads a key, except the `--identity` file at restore and verify,
which it only hands to `age`. `push` hands the deploy key's path to ssh.

**Carrying the identity to another machine:** by hand (a USB device you control, or a password
manager), never through a repo, chat, queue row, `rig send` or a hosting service.

### The restore order

1. Install `age`, `git`, and the same HACF and OpenRig. Install the rig's spec, map `projects.<rig>`
   in `host.yml`, and keep the same home path, topology root and spec path: `restore` refuses a root
   that resolves elsewhere. The rig must not be running.
2. Clone the project to the same path. It must be at the snapshot's `project_head` before step 5.
3. Place the identity, at a 0600 path outside every repo and state root.
4. Run `restore --show-state --rig <rig> --from <url> --identity <file>`. It writes to no root.
   - **Read the printed `state:` block before you copy it.** It comes from the snapshot, which
     anyone holding the public recipient can make. Read above all `allow` and `allow_exact`. A
     `.git` path is refused whatever the block says.
   - Write it into `host.yml`, add `host_label`, `key_paths`, `remote` and `deploy_key`, and check
     that `plan --rules-hash` equals the hash shown.
   - No verb prints `project_head`. Read it, then check that commit out:
     `git -C ~/.hacf/<rig>/state-repo show origin/main:state.tar.age | age -d -i <identity file> | tar -xzOf - MANIFEST.json`
5. Run `restore --rig <rig> --from <url> --identity <file>`. Files that differ stop it with nothing
   written; look at them, then add `--overwrite`. Add `--take-lease` only for a real move: `--from`
   must then equal `remote`, and the lease push goes first.
6. Re-create or import the open rows from `~/.hacf/<rig>/restored-queue/` (RESTORE.md says which).
   `restore` activates no row. It prints `OPEN-WORK.md` but writes no copy: save that output and
   fill its `new id` column.

Without `--take-lease`, a checkout that `restore` or `--show-state` cloned cannot `sync` or `push`:
only a take-over gives it the hooks and the `boundaries` branch. A drill
(`--drill --drill-root <dir>`) needs a clone of the project at `<dir>/project`; it skips only the
running-rig check and never takes the lease.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | done |
| 2 | usage, an unmapped rig, a `host.yml` problem, or a step that failed |
| 3 | `scan` or `sync` found a credential; `push` or `push --check` found a bad commit |
| 4 | `sync`, `push` or `restore`: rules not approved or `state.deny` missing; `sync`: no recipients |
| 5 | `push` or `restore --take-lease`: another host's lease, not a fast-forward, or a rejected push |
| 6 | `restore` or `verify`: a mismatch; `restore`: a file the local rules refuse; `--show-state`: no readable block |
| 7 | a key path lies inside a root, or a staged file or commit holds key material |
| 75 | busy: another run holds this rig's lock |

**75 means busy and is never a verdict.** `plan` exits 0 whether or not the rules are approved.

### The scan, and what it misses

A clean scan does not prove a file holds no secret. A line that holds
`hacf-state: allow <rule-id>` suppresses that one rule on that line, and `high-entropy` can fire
alongside another rule on the same text, so each rule needs its own comment. To avoid stopping on
ordinary names and paths, these no longer fire:

- `high-entropy` on a joined name: 3 or more parts split by `_`, `-` or an inner `=`, each a word,
  a number, a timestamp or a version tag, with at most one short lower-case hex part (4 to 16).
  So a secret shaped `word-word-<up to 16 hex>` is missed.
- `high-entropy` on a file path whose segments each look ordinary.
- In the queue archive, each JSON value is judged alone: a context word in one field no longer
  flags a token in another.
- `secret-assignment` on `token:` or `token=` followed by lower-case letters only, so such a secret
  is missed. In `token = password = <value>` on one line, the value is missed too.
- `url-credentials` with a scheme over 32 characters, or a name or password over 256.

### Take-over, leaks and growth

- **Take-over:** `restore --take-lease` moves the lease to this host. A host that was offline then
  gets exit 5 at its next push: it discards its unpushed local commits by re-cloning.
- **A rejected push** followed by a remote move leaves local `main` diverged.
- **Re-cloning:** move `~/.hacf/<rig>/state-repo/` aside and run `restore --take-lease` again. As any
  restore, it needs the rig stopped and the project at that snapshot's `project_head`, and
  `--overwrite` replaces newer files with the snapshot's: keep a copy of newer files first, put them
  back, then `sync`.
- **A plaintext leak that reaches the remote** cannot be removed without rewriting history, so the
  person deletes and recreates the repo and rotates any exposed key.
- **A leaked identity** reads every snapshot made for it: make a new identity and a new repo.
- **Losing both identities loses every snapshot, by design.**
- **Growth:** one snapshot per push. `push` warns when the local repo passes 500 MB; then start a
  new repo for the new period, which is the person's act.

### Limits and what is untested

- The seat runs as the person's user, so the person's own git login stays usable by hand. The
  deploy key bounds the tool, and branch protection bounds `main`.
- `push` and `--take-lease` use the deploy key alone. A plain `restore` and `--show-state` clone an
  ssh remote with your own ssh config.
- A SIGTERM or an `age` failure in the middle of a run is untested.
- A global `core.hooksPath` setting bypasses the state repo's `pre-commit` and `pre-push` hooks.
  `push` still runs its own history check.
- A re-run of `init` does not rewrite the hooks of an existing checkout; only `restore --take-lease`
  does. So `push` is the gate on what leaves the host.
- `restore --show-state` takes the rig lock and may clone the state repo.
- `restore` and `verify` refuse an unknown companion name (a member that is neither a listed file
  nor one that `sync` writes).
- Real ssh and branch protection are untested: the person's setup is their first run.

## OPS-A: rig hacf's live spec only

The shipped `rig.yaml` sets `ENABLE_CLAUDEAI_MCP_SERVERS: "false"` for every seat (v0.6.4), which
turns off the account's claude.ai connectors and keeps project MCP servers. It never ships
`claude_mcp: none`, because that also removes project servers such as `codebase-memory-mcp`.

For a project that uses no MCP server at all, the operator may add `claude_mcp: none` to each
member of that rig's **live** spec. The only such rig is `hacf` working in HACF's own repository,
whose roles record `mcp: off`. **Never on eta or cleanroom**, or any rig whose project keeps
`codebase-memory-mcp`.

```sh
cp -p <live spec dir>/rig.yaml <dir>/rig.yaml.before      # a byte backup
# edit <live spec dir>/rig.yaml: add `claude_mcp: none` to each member, nothing else
rig spec validate --json <live spec dir>/rig.yaml          # valid: true, or restore and stop
```

Then a fresh launch per seat at a durable point, one seat at a time and orch-lead last, as in
"Apply, one seat at a time" above; after each launch, the turn-1 probe and the compaction probe.

Rollback: restore the backup byte for byte, then a fresh launch per seat at a durable point.

```sh
cp -p <dir>/rig.yaml.before <live spec dir>/rig.yaml
cmp <dir>/rig.yaml.before <live spec dir>/rig.yaml          # no output: identical
rig seat launch <seat> --fresh --plan --json
rig seat launch <seat> --fresh --stop --reason "hacf claude_mcp rollback"
```
