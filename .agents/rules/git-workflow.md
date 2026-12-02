# Git & Workflow Standards

## Protected Branches (DO NOT PUSH)
- **Experimental Branches (`research/*`, `swimlane/*`)**: A `pre-push` hook physically prevents these branches from being uploaded to the remote.
- **Usage:** Agents MUST use these prefixes for isolated work, refactoring, or running experimental scripts. This guarantees that exploratory code never pollutes the remote repository.

## Protected Paths (DO NOT COMMIT)
- `spec/process/`
This internal path is blocked by a `pre-commit` hook. Do not attempt to version control it.

## Commits and pushes
Never `--no-verify`, `-n` or `-c core.hooksPath` a commit or push, and never `--amend`: a fix is a new commit. The commit-msg hook adds the `Agentic-Framework` footer line when an `Agentic-Assistant` line is present; it never refuses a commit.

An HACF OpenRig team also carries per-role Bash denies for these (the kit's `roles.yml`, `bash_deny`): defense in depth only; not a boundary. This rule holds with or without them.

## Handling Rejections
If your commit or push is blocked, read the stderr output carefully. Do not force-bypass it. Unstage the forbidden file or rename your branch when you are ready to publish.
