# REVIEW: @openrig/cli 0.8.4 against the 0.8.3 baseline

Runs of `dev/openrig_compat.sh 0.8.4`:

1. The watcher's run (`--harness agy`), which the person's go is on:
   `<private evidence dir>/openrig-compat-0.8.4-20261227T142330Z/`, `openrig-compat 0.8.4: REVIEW`, exit 3, all 16 steps ok,
   compared against 0.8.0 (the watcher's newest released person baseline).
2. A full run (`--harness agy`, no `--accept`) from a clean clone at `4334c30`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.8.4-20261228T033333Z/`, `openrig-compat 0.8.4: PASS`, exit 0, all 16 steps ok.
3. The full consistency run (`--harness agy`) on a clean clone at `4334c30` holding the slice's files,
   against this baseline: `<private evidence dir>/openrig-compat-0.8.4-20261228T034723Z/`
   (`verdict.json`, `steps.tsv`), `openrig-compat 0.8.4: PASS`, exit 0, all 16 steps ok, newest and
   person-accepted baselines both 0.8.4.

Match: `diff -r` of run 2's `baseline-candidate/` against run 1's (41 files) differs only in
`meta.json`, and there only in `date` and `hacf_tree`.

Baselines: run 2 compared against 0.8.3 (newest and person-accepted both 0.8.3); run 3 against 0.8.4. The watcher's run compared against 0.8.0, the newest released person baseline, and was REVIEW for the missionManifest id line accepted with 0.8.3 only.

Help diff against 0.8.3: none. Harness agy: identical. Watched diff against 0.8.3: none.
Captures differ only in 01-rig-version.json and 02-npm-view-integrity.json (version and integrity).
Besides those two captures, `diff -r` against `../0.8.3/` differs only in `meta.json` and in this file.

- Integrity: `sha512-EFf1SEnwVFOoXX/X2s9U9jXcgn7Lgfa3U56QZCvGDl8zC2K3ICYnIJQQ+GoWueCJ5gG+7RxIAAx/cZenmDB9ew==`,
  equal to `npm view @openrig/cli@0.8.4 dist.integrity`.
- Licence: `@openrig/cli` 0.8.4 is Apache-2.0 (`npm view @openrig/cli@0.8.4 license`; its `package/LICENSE`
  from `npm pack`, read alone, is contained verbatim in `../NOTICE`).

Accepted by the person: TJ's go for the five v0.6.20 fixes (operator row 10d82e39, 2026-12-27; ruling P465), on the watcher run openrig-compat-0.8.4-20261227T142330Z.

reviewed_by: build-execute@hacf (OPR.99.0.38.3 execute; the audit re-reads it)
date: 2026-12-28
