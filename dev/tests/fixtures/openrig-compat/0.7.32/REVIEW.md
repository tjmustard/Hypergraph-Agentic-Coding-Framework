# REVIEW: @openrig/cli 0.7.32 against the 0.7.31 baseline

Two runs of `dev/openrig_compat.sh 0.7.32 --harness agy`, both `openrig-compat 0.7.32: PASS`
(exit 0), all 16 steps ok:

1. The watcher's acceptance run, which the person's answer is on:
   `<private evidence dir>/openrig-compat-0.7.32-20261212T142505Z/`.
2. A run from a clean clone at `1bef70b`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.7.32-20261213T145143Z/` (`verdict.json`, `steps.tsv`).

Match: `diff -r` of this directory's captures, help, watched, harness and `meta.json` (41 files)
against the watcher run's `baseline-candidate/` differs only in `meta.json`, and there only in
`date` and `hacf_tree`.

- Baselines: both runs, newest and person-accepted both 0.7.31.
- Harness agy: `ok`.
- Watched diff: none. JSON paths added: none. Spec validate: exit 0.
- Help diff: none (`"help_diff": {"0.7.31": {}}` in both runs). No flag HACF uses is missing.
- Integrity: `sha512-qUicrSHZTrJ1b3eMnJpfbPu8f4u995y4E/+PJOBSNwDsFaeBlZoltlGAn/cZy65/8rrXjhcSAR3lY1ab8BjgBg==`,
  equal to `npm view @openrig/cli@0.7.32 dist.integrity`.

Accepted by the person: TJ's answer "Accept in v0.6.16 (Rec)" (advisor row 23b1a236, 2026-12-12), on the acceptance run openrig-compat-0.7.32-20261212T142505Z (watcher verdict PASS, accepted).

reviewed_by: build-execute@hacf (OPR.99.0.31.12 execute; the audit re-reads it)
date: 2026-12-13
