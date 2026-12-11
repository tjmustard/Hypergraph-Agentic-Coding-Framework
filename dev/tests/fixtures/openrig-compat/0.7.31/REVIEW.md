# REVIEW: @openrig/cli 0.7.31 against the 0.7.26 baseline

Two runs of `dev/openrig_compat.sh 0.7.31 --harness agy`, both `openrig-compat 0.7.31: PASS`
(exit 0), all 16 steps ok:

1. The watcher's acceptance run, which it could not accept on its own (`review-streak`: 3 watcher
   entries already follow the person entry) and the person accepted:
   `<private evidence dir>/openrig-compat-0.7.31-20261210T144718Z/`.
2. A run from a clean clone at `5a42949`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.7.31-20261210T171809Z/` (`verdict.json`, `steps.tsv`).

Match: `diff -r` of this directory's captures, help, watched, harness and `meta.json` (41 files)
against the watcher run's `baseline-candidate/` differs only in `meta.json`, and there only in
`date` and `hacf_tree`. Watched diff, harness, help diff against 0.7.26, JSON paths and integrity
are those of the watcher's run.

- Baselines: the watcher's run, newest 0.7.30 and newest person-accepted 0.7.26; the clean-clone
  run, newest and person-accepted both 0.7.26 (the watcher's 0.7.27-0.7.30 baselines are on its
  own branch only). Against 0.7.30 the watcher's run found no help difference.
- Harness agy: `ok`.
- Watched diff: none. JSON paths added: none. Spec validate: exit 0.
- Integrity: `sha512-QGQidUchvpmHMlojuKwgvUdeNxzSZXC8ki6STIOZfLcR5QoTc4TNGwyB1gSFyIJesJQ9pbQaXQPYXExkQauWRw==`,
  equal to `npm view @openrig/cli@0.7.31 dist.integrity`.

## Help difference: two added flags

`verdict.json`, both runs:

```json
"help_diff": {"0.7.26": {"scope slice ls": {"added_commands": [], "added_flags": ["--derived",
  "--with-queue"], "hacf_flags_missing": [], "ok": true, "removed_commands": [],
  "removed_flags": []}}}
```

`help/scope_slice_ls.txt` gains (lines 11 and 19-20, each the first lines of its entry):

```
  --with-queue       Add the queue-derived state beside the authored status,
  --derived <state>  Keep only slices with this queue-derived state (reads the
                     daemon like --with-queue): blocked | in-progress | pending
```

HACF does not use `--derived` or `--with-queue`. Read by search, not run: no tracked file outside
`missions/` and the baselines holds either text. The `rig scope slice` calls in
`.agents/scripts/hyper_openrig.py` are `create`, `close`, `progress`, `ls --help` and
`ls [--mission <m>] --state <s> --json`; none passes either flag. No command or flag was removed,
and `hacf_flags_missing` is empty.

Accepted by the person: TJ's answer "Accept, upgrade idle (Rec)" (advisor row bdde42dc, 2026-12-10), on the acceptance run openrig-compat-0.7.31-20261210T144718Z (watcher verdict PASS, review-streak).

reviewed_by: build-execute@hacf (OPR.99.0.28.1 execute; the audit re-reads it)
date: 2026-12-10
