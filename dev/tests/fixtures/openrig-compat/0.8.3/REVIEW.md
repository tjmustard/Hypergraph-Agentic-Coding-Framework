# REVIEW: @openrig/cli 0.8.3 against the 0.8.0 baseline (one watched change, accepted by the person)

Runs of `dev/openrig_compat.sh 0.8.3`:

1. The watcher's run (`--accept --harness agy`), which the person's answer is on:
   `<private evidence dir>/openrig-compat-0.8.3-20261222T142704Z/`, `openrig-compat 0.8.3: REVIEW`, exit 3.
2. A full run (`--harness agy`, no `--accept`) from a clean clone at `9b1f7d3`, whose `baseline-candidate/` this directory is:
   `<private evidence dir>/openrig-compat-0.8.3-20261222T192214Z/`, `openrig-compat 0.8.3: REVIEW`, exit 3, all 16 steps ok,
   `watched_diff` `{"missionManifest": {"0.8.0": "differs"}}`.
3. The full consistency run (`--harness agy`) on a clean clone at `9b1f7d3` holding the slice's files,
   against this baseline: `<private evidence dir>/openrig-compat-0.8.3-20261222T193618Z/`
   (`verdict.json`, `steps.tsv`), `openrig-compat 0.8.3: PASS`, exit 0, all 16 steps ok, newest and
   person-accepted baselines both 0.8.3.

Match: `diff -r` of run 2's `baseline-candidate/` against run 1's (41 files) differs only in
`meta.json`, and there only in `date` and `hacf_tree`.

Help diff against 0.8.0: none. Harness agy: identical.
Captures differ only in 01-rig-version.json and 02-npm-view-integrity.json (version and integrity).
Besides those two captures, `diff -r` against `../0.8.0/` differs only in `meta.json`, in `watched/missionManifest.tmpl` and in this file.

Watched diff against 0.8.0: missionManifest only.

```
--- baseline 0.8.0/missionManifest
+++ candidate/missionManifest
@@ -5,6 +5,7 @@
 # until you change this to active (or release-candidate).
 metadata:
   name: ${JSON.stringify(name)}
+  id: ${JSON.stringify(id)}
   status: planned
 composition:
   mission_markdown:
```

HACF's own files are unchanged: HACF writes mission.yaml itself (rig 0.7.16's missionManifest(name), no id line), never through rig's mission create, and reads only metadata.status from it; a mission.yaml that rig 0.8.3 writes keeps its id line through HACF's status and composition edits (test_a_0_8_3_mission_yaml_differs_only_by_its_id_line).

The next 0.8.x patch is compared against this baseline (newest and person-accepted), so the id line is not raised again; any other change is.

The watcher's run was REVIEW for this one watched change only; MR 4's full run against this baseline: PASS.

- Integrity: `sha512-PWbluPoO1pTxR9anZi58gJsCoBIOJ2lssFGtQ9ZTM+m9ihnyFYkzF2jPTMoOCmOqkcAN0i9DgOhNclA4VG4RZg==`,
  equal to `npm view @openrig/cli@0.8.3 dist.integrity`.
- Licence: `@openrig/cli` 0.8.3 is Apache-2.0 (`npm view @openrig/cli@0.8.3 license`; its `package/LICENSE`
  from `npm pack`, read alone, is contained verbatim in `../NOTICE`).

Accepted by the person: TJ's answer "2. accept" (advisor row 2718cb40, 2026-12-22), on the watcher run openrig-compat-0.8.3-20261222T142704Z (verdict REVIEW, watched missionManifest only).

reviewed_by: build-execute@hacf (OPR.99.0.36.1 execute; the audit re-reads it)
date: 2026-12-22
