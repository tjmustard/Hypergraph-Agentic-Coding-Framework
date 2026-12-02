# REVIEW: @openrig/cli 0.7.26 against the 0.7.24 baseline

Two runs of `dev/openrig_compat.sh 0.7.26 --harness agy`, both `openrig-compat 0.7.26: PASS`
(exit 0), all 16 steps ok:

1. The watcher's run, which it accepted on its own branch (commit `f37b66b`) and the person
   accepted: `<private evidence dir>/openrig-compat-0.7.26-20261129T142951Z/`.
2. A run from a clean clone at `005803f`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.7.26-20261202T134640Z/` (`verdict.json`, `REPORT.md`).

Match: `diff -r` of this directory's captures, help, watched, harness and `meta.json` (41 files)
against `f37b66b`'s differs only in `meta.json`, and there only in `date` and `hacf_tree`. Verdict,
baselines, watched diff, harness, help diff and integrity are those of the watcher's run.

- Baselines: newest 0.7.24, newest person-accepted 0.7.24 (the same dir).
- Harness agy: `ok`.
- Watched diff: none.

## Help difference: one added command

`verdict.json`, both runs:

```json
"help_diff": {"0.7.24": {"scope slice": {"added_commands": ["set"], "added_flags": [],
  "hacf_flags_missing": [], "ok": true, "removed_commands": [], "removed_flags": []}}}
```

The line `help/scope_slice.txt` gains:

```
  set [options] <slice>                          Set a slice's planned owners or build-order edges in its slice.yaml, keeping everything else in the file, then show what the execution view reads
```

HACF does not call `scope slice set`. Read by search, not run: no tracked file outside `missions/`
and the baselines holds the text `scope slice set` or the argument pair `"slice", "set"`; the
`rig scope slice` calls in `.agents/scripts/hyper_openrig.py` are `create`, `close` and
`ls --help`. No command or flag was removed, and `hacf_flags_missing` is empty.

The lead accepted this one additive difference (ruling P148), where the slice's SPEC expected none.

Accepted by the person: TJ's answer "Yes, promote 0.7.26 (Recommended)" (lead row 648090237a6e, 2026-11-30), on the watcher's acceptance f37b66b.

reviewed_by: build-execute@hacf (OPR.99.0.19.9 execute; the audit re-reads it)
date: 2026-12-02
