# hacf quickstart

**What it is.** A seven-seat OpenRig team that builds software by the
[Hypergraph Agentic Coding Framework](https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework)
(HACF). Each stage of HACF's pipeline has its own seat, with its own context: architect, red
team, resolve, execute and audit. A lead holds the sequence, and a scribe keeps the docs and
commits. You talk to the lead.

## Read this first: permissions are off

`rig.yaml` sets `permission_policy: builtin:yolo`. Every seat runs with its permission prompts
off, because seven background seats can't stop to wait for an approval nobody sees. On your
machine that means each seat can read and write anywhere your user account can, run any
command, and push to a remote if it decides to. The seats are instructed never to push, publish
or rebase without your word, but those are instructions, not a sandbox. Run it only as a user,
and on a machine, where that is acceptable. To get prompts back, change `permission_policy` in
`rig.yaml` before you launch.

## Before you start

- OpenRig installed, and Claude Code installed and signed in. Seats run Claude Code by default;
  the `codex` preset switches them to Codex, which must then be signed in instead (README, "Seat
  config").
- `git`, and `python3` 3.10 or newer with PyYAML 5.4 or newer.
- The project must have HACF installed first. The stage skills aren't in this bundle: HACF's
  installer puts them in the project's `.agents/skills/`. From the project's git top level:

  ```sh
  HACF="$(mktemp -d)/hacf"
  git clone --quiet https://github.com/tjmustard/Hypergraph-Agentic-Coding-Framework.git "$HACF"
  bash "$HACF/HACF-install.sh" --dry-run -y --ides=claude   # lists every write, writes nothing
  bash "$HACF/HACF-install.sh" -y --ides=claude
  ```

## Run it

Give the team a name, `<slug>-hacf`, and point it at the project root. `--plan` previews the
launch and changes nothing; run it first every time.

```sh
rig up <path to>/openrig/hacf/rig.yaml --name <slug>-hacf --cwd <project root> --plan
rig up <path to>/openrig/hacf/rig.yaml --name <slug>-hacf --cwd <project root>
```

Then tell `orch-lead@<slug>-hacf` what you want built. After a reboot, `rig up <slug>-hacf
--existing` brings the same seats back with their conversations. Running `rig up <spec>` again
under the same name replaces the team instead.

## What it writes

- **Your project:** specs, missions, lore, code and tests, and git commits on your local
  branches. It pushes nothing unless you say so for that push.
- **`~/.hacf/<slug>-hacf/`:** the team's run record and handoff notes.
- **Seat files in the project root:** OpenRig writes `CLAUDE.local.md` and Claude Code settings
  (`.claude/settings.local.json`). Keep them out of commits with `.git/info/exclude`.

## Stop it

```sh
rig down <slug>-hacf
```

This stops every seat, and any work in progress stops with it. `rig up <slug>-hacf --existing`
brings the team back. `rig down <slug>-hacf --delete` also removes OpenRig's record of the team.

## Clean up

Once no seat uses the project folder, `rig down` removes what OpenRig added there. It keeps and
lists any of those files you edited. What remains:

- **The team's notes:** delete `~/.hacf/<slug>-hacf/` when you no longer want them.
- **HACF in the project:** from the project root, run `bash "$HACF/HACF-uninstall.sh" --dry-run`
  to see what it would remove, then again without `--dry-run`.
- **Seat tool denies:** HACF's seat config writes per-seat tool denies into the project's
  `.claude/settings.local.json`. `rig down` takes back only OpenRig's own parts, and the
  uninstaller never touches that file: remove those entries, or delete the file if nothing else
  uses it.
- **The team record:** `rig down <slug>-hacf --delete`, if you didn't use it to stop the team.
- **Your commits and specs** stay; they're your project's history.

Everything else, including how stages hand off, the context guard, per-seat models and the
per-role tool denies, is in [README.md](README.md).
