---
name: hyper-init
description: Scaffolds a new project by conducting an interview to collect metadata and generating standard repository documentation files from the framework templates. Use when setting up a new repository.
trigger: /hyper-init
---

# Hyper-Init (Repository Scaffolding Agent)

This skill initializes a standard repository structure for a new project within the Hypergraph framework. It interviews the user to collect key variables and then templates out standard repository files (README, CHANGELOG, CONTRIBUTING, etc.).

---

## When to use this skill

- When the user starts a new project and needs to scaffold standard documentation.
- When the user explicitly runs `/hyper-init`.

---

## Step 1 — Interview the User

Use the `AskUserQuestion` tool to collect the following metadata variables. Ask the questions sequentially or in one batch, but do not proceed until you have all of them:

- `{{PROJECT_NAME}}`: The human-readable name of the project (e.g., "Google Docs Annotator").
- `{{REPO_NAME}}`: The machine-readable repository name (e.g., "mcp-gdoc-annotated").
- `{{GITHUB_USERNAME}}`: The GitHub username or organization name.
- `{{AUTHOR_NAME}}`: The author's full name.
- `{{AUTHOR_EMAIL}}`: The author's email address.
- `{{PROJECT_DESCRIPTION}}`: A short, 1-2 sentence summary of what the project does.

The README pitch block, Features section and roadmap file also need these. None of the pitch answers may name a version.

- `{{ONE_LINE_WHAT_IT_IS}}`: What the project is, completing "<name> is …" (no final period).
- `{{HOW_IT_WORKS}}`: One or two full sentences on how it works.
- `{{THE_PATH_OR_SCOPE}}`: What it covers, completing "It covers …" (no final period; the template adds the colon).
- `{{FIRST_RELEASE_TITLE}}`: A short title for the first release, v0.1.0.
- `{{SHORT_CLAUSE}}`: A short clause saying what v0.1.0 delivers (no final period).
- `{{SHORT_TITLE}}`: A short title for the v0.1.0 Features subsection.
- `{{FEATURE_NAME}}`: The name of the main v0.1.0 feature.
- `{{FEATURE_DESCRIPTION}}`: What that feature does (no final period).
- `{{CITATION, carried from Planned, if it had one}}`: Whether v0.1.0 builds on a published paper or dataset. If yes, its citation in the README's format (authors, *journal*, **year**, volume, pages, DOI link), written as the indented line under the v0.1.0 Built entry. If no, **remove that line**, so the Built example has no citation line.

Do not ask for `{{REPO_SLUG}}`: it is `{{GITHUB_USERNAME}}/{{REPO_NAME}}`.

---

## Step 2 — Read Templates

Once the variables are collected, read the generic templates from the `.agents/schemas/project-templates/` directory:

- `CHANGELOG.md`
- `CITATION.cff`
- `CODE_OF_CONDUCT.md`
- `CONTRIBUTING.md`
- `DEVELOPMENT.md`
- `README.md`
- `ROADMAP.md`
- `SECURITY.md`
- `pyproject.toml` (Python projects only, see Step 2b)

---

## Step 2b — Scaffold `pyproject.toml` (Python only)

Only when the project's language is `python` (the `language` key of `.agents/hacf-manifest.json`): otherwise do not offer or write `pyproject.toml`, and skip this step. If the language is `none` or not recorded and the user says this is a Python project, tell them to re-run the installer with `--lang=python` first.

Read `.agents/schemas/project-templates/pyproject.toml` and substitute:

- `{{REPO_NAME}}` → the machine-readable repository name from Step 1
- `{{PROJECT_DESCRIPTION}}` → the project description from Step 1
- `{{PACKAGE_NAME}}` → `{{REPO_NAME}}` with hyphens replaced by underscores (e.g., `my-project` → `my_project`)

Write the result to `pyproject.toml` in the project root.

Then run:

```bash
uv add --dev ruff
uv add --dev pytest
```

This installs the required dev tooling and generates `uv.lock`.

---

## Step 3 — Template Replacement and Output

For each of the 7 documentation files (not `pyproject.toml`, handled above for Python, and not `ROADMAP.md`, handled in Step 3b):
1. Replace all placeholder variables (e.g., `{{PROJECT_NAME}}`) with the user's provided answers.
2. Use the Write File tool to save the modified content directly to the project's root directory (e.g., `/README.md`, `/SECURITY.md`).

In `README.md`, never leave the citation line under the v0.1.0 Built entry as a raw placeholder: write the citation there, or remove the line when there is none.

In `CHANGELOG.md`, leave `## [0.1.0] - YYYY-MM-DD` exactly as it is. The date is written when v0.1.0 is released; a date added now counts as a release.

---

## Step 3b — Roadmap, Media and Prompts Folders

All paths are relative to the project root. Keep any file that already exists, and say that you kept it.

1. Write `ROADMAP.md`, with its placeholders replaced, to `docs/ROADMAP.md`.
2. Create `assets/brand/`. It holds the master images and the sizes made from them.
3. Create `prompts/`, with no prompt files in it, and write `prompts/README.md` with this content:

```markdown
# Prompts

Image prompt files for this project's icon and banner go here, one prompt per file. The images made
from them are saved in `assets/brand/`.
```

---

## Step 4 — Verify Output

Run `ls -la . docs prompts assets/brand` from the project root. Confirm `pyproject.toml` (Python projects), the 7 documentation files, `docs/ROADMAP.md`, `prompts/README.md` and the `assets/brand/` folder exist.

Then tell the user that scaffolding is complete:

- At the v0.1.0 release, the lead or the person dates the CHANGELOG's [0.1.0] section; the doc seat's release refresh then moves v0.1.0 from Planned to Built.
- `/hyper-document` handles any future documentation updates.
- `/hyper-readme-kit` is the walkthrough for the icon, the banner and the README standard. Run it next.
