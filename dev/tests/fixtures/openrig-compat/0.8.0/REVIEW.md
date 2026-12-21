# REVIEW: @openrig/cli 0.8.0 against the 0.7.32 baseline (a new minor, seeded)

Runs of `dev/openrig_compat.sh 0.8.0`:

1. The seed run (`--seed`), which the person's answer is on:
   `<private evidence dir>/openrig-compat-0.8.0-20261219T160810Z/`.
2. A seed run from a clean clone at `e85a731`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.8.0-20261219T173735Z/`.
3. The full consistency run (`--harness agy`) on a clean clone at `e85a731` holding the slice's files,
   against this baseline: `<private evidence dir>/openrig-compat-0.8.0-20261219T175657Z/`
   (`verdict.json`, `steps.tsv`), `openrig-compat 0.8.0: PASS`, exit 0, all 16 steps ok, newest and
   person-accepted baselines both 0.8.0.

Match: `diff -r` of run 2's `baseline-candidate/` against run 1's (41 files) differs only in
`meta.json`, and there only in `date` and `hacf_tree`.

Seeded: 0.8 is a new minor, so no baseline is compared by the run; resolve and this slice compared it with 0.7.32 by diff -r.

Help diff against 0.7.32: none. Watched diff against 0.7.32: none. Harness agy: identical.
Captures differ only in 01-rig-version.json and 02-npm-view-integrity.json (version and integrity).
Besides those two captures, `diff -r` differs only in `meta.json` and in this file.

The seed run's only failure was the two HACF tests that pinned "0.8 stops", which this slice moves to 0.9; MR 4's full run against this baseline: PASS.

- Seed runs: spec validate exit 0, every step ok but `delegate-oracle`, no baseline compared.
- Integrity: `sha512-cttGGzBGMxjn7fE4kkregYoXSZ3CUk3z3AZ0uxbFqtxG0gjJ/pQaRFfllZfdGQUkKgdUNV6ugutNm3ICZU66kw==`,
  equal to `npm view @openrig/cli@0.8.0 dist.integrity`.
- Licence: `@openrig/cli` 0.8.0 is Apache-2.0 (`npm view @openrig/cli@0.8.0 license`; its `package/LICENSE`
  from `npm pack`, read alone, is contained verbatim in `../NOTICE`).

Accepted by the person: TJ's answer "A" ("Accept 0.8.0: no help or file changes; one slice", advisor row 7c36c1ed, 2026-12-19), on the seed run openrig-compat-0.8.0-20261219T160810Z.

reviewed_by: build-execute@hacf (OPR.99.0.34.1 execute; the audit re-reads it)
date: 2026-12-19
