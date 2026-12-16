# Landing work by pull request

This page is for the person who owns the project's main branch. Read it once and you can land a
branch on a protected main.

## What it does

- HACF never pushes your main branch and never merges into it. You merge pull requests on your host.
- Ledger and lore writes made on a branch travel as small files in that branch, so they land with the code.
- `hyper_pr.py land` folds those files into your local ledger after the merge. It pushes nothing.
- Lore records get their ids in a second pull request, which you merge when you are ready.
- It is for one team that works from one main clone. Only you run `open`, `land` and `lore`; the seats may run `check` and `status`.

## Before you start

- Push over SSH, or with a token that has the `workflow` scope. Over HTTPS, a token without it cannot push a branch that adds or changes a file in `.github/workflows/`.
- Put the branch rule on `main` only. A rule on every branch also refuses the push of each `hacf/pr/` branch (GitHub calls it GH013).
- Merge code pull requests with a merge commit, and read "Settings on the host" below.

## Turn it on

From the base branch, in your own terminal:

```
python3 .agents/scripts/hyper_ledger.py change-files on
```

To go back to direct writes, run `python3 .agents/scripts/hyper_ledger.py change-files off` from
the base branch. It refuses while a change file is not applied yet (run `land`), a conflict is open (settle it), or lore from a landed pull request still waits for its own pull request (land that lore first).
`python3 .agents/scripts/hyper_ledger.py change-files status` says which mode you are in.

## The loop

1. The team builds on a branch. Its slices are commits on that branch.
2. `hyper_pr.py check --refresh` merges main into the branch, runs the checks your main's config names, and says `recommend`, `ask` or `stop`. It is advice only.
3. `hyper_pr.py open <branch>`: you type the branch name to confirm. You see the check, then `pushed: hacf/pr/<name> is on origin at <10 hex digits of the commit>`, then a title and body to paste.
4. On the host, open the pull request from `hacf/pr/<name>` and merge it.
5. `hyper_pr.py land`: it folds the change files and moves local main forward. You see `land: done`, or `land: done, but see above` when something needs you.
6. When `land` says `lore waits`, run `hyper_pr.py lore`. It makes `hacf/pr/lore-<8 hex digits>` with the new records, pushes it, and prints `provisional until this pull request is merged`.
7. Merge the lore pull request on the host, then run `hyper_pr.py land`. `hyper_pr.py lore` now says `lore: nothing to do`.

`hyper_pr.py status` lists every local `hacf/pr/` branch, with its source, its remote copy and whether it has landed. Run `hyper_pr.py abandon <branch>` to clean up one that has landed or that you gave up on.

## Decide about lore

1. `hyper_pr.py lore --decide` starts the lore branch and moves your checkout onto it. Nothing may be uncommitted, and you type the branch name to confirm that no seat is working in the clone.
2. Run `/hyper-lore-approve` in your terminal for each record you decide.
3. `hyper_pr.py lore` commits your decisions, pushes them, and switches your checkout back to main.

Ids are provisional until the lore pull request is merged. Nobody can approve a record before its code has landed, so a decision that a build needs first gets its own small branch.

## When something goes wrong

When unsure, run `land`, then `lore`. Both are safe to repeat.

| What you see | What you run |
|---|---|
| A pull request was refused or abandoned | nothing, or `hyper_pr.py abandon <branch>` |
| You merged, and did not run `land` | `hyper_pr.py land` |
| `land` says commits or edits are in the way of local main | the command `land` printed |
| `land` was killed | `hyper_pr.py land` |
| `land` names a conflict after main moved | on a new branch from main: `review-template`, `apply-review --settles <id>`, commit, then `hyper_pr.py open <branch>` and merge it |
| Between the two pull requests, a record is marked as waiting | `hyper_pr.py lore` |
| `lore` was killed, or its push failed | `hyper_pr.py lore`: it always compares with the remote |
| You decided on the lore branch and did not finish | `hyper_pr.py lore`: it commits and pushes the decision |
| Main moved after you started the lore branch | `hyper_pr.py lore --decide`, or nothing |
| A second code pull request landed while the lore one is open | `hyper_pr.py lore`: the new records join the branch; ids already given stay |
| The lore pull request needs a newer main | `hyper_pr.py lore`: it merges main in |
| The lore pull request was refused for good | `hyper_pr.py abandon <lore branch>`, then `hyper_pr.py lore` later. To drop a proposal for good, reject it in a lore pull request and merge that |
| `abandon` of a lore branch refuses and lists decisions | `hyper_pr.py abandon <lore branch> --drop-decisions` keeps the tip under `refs/hacf/kept/`; decide again |
| The code pull request was reverted while its lore waits | `hyper_pr.py abandon <lore branch>`, then `hyper_pr.py lore`; flag the nodes on a branch |
| The lore pull request was merged, squashed or rebased | `hyper_pr.py land` |
| A decision was added after the lore pull request was squashed | `hyper_pr.py lore` carries it if git can; after a stop: `hyper_pr.py abandon <lore branch> --drop-decisions`, `hyper_pr.py lore --decide`, decide again |
| Someone edited lore by hand on main | `hyper_pr.py lore` carries on if git can merge it; after a stop: `hyper_pr.py abandon <lore branch>`, then `hyper_pr.py lore` |
| Two clones each made a lore branch | `hyper_pr.py abandon <lore branch>` in the second clone, then `hyper_pr.py lore` |

`abandon` never deletes a remote branch that points at main's commit. After a fast-forward merge
it cleans your clone, exits 1, and tells you to delete that branch on the host.

## Settings on the host

- Protect main and require a pull request. On GitHub, also turn on "Do not allow bypassing the above settings", because administrators pass otherwise.
- Do not put a path filter on a required check: the lore pull request would wait for it for ever.
- A required review needs a second person for both pull requests. Decide about lore before you ask for the review.
- Merge a code pull request with a merge commit: squash and rebase leave its slice commits and their trailers off main. A lore pull request may be squashed.

## Limits

- One clone lands.
- A ledger that git tracks is not supported.
- A revert after `land` leaves the ledger as it was: flag the nodes on a branch.
- A project with an accepted-published data record creates each `hacf/pr/` branch on the host first.
- HACF does not delete a remote branch that points at main's commit (after a fast-forward merge, or a host-made branch with no commits). `abandon` cleans the clone, and you delete that branch on the host. To reuse its name, do that first, or pick a new name.
- Engine runs are refused.
- The person-only commands guard against accidents, not against a process that runs with your account: it could unset a variable, fake a terminal, or call `git push` or the host's tools itself.
- A fetch setting that maps a remote branch onto a local one is refused until you fix it.
- `check` runs only the commands your main's own config names under `oracle.default`.
