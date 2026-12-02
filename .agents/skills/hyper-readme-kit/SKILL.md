---
name: hyper-readme-kit
description: Takes a project from a template README and roadmap file to an icon and a banner, using the two prompter skills shipped with it (icon first, then the banner with the chosen icon attached), the person's pick points, the size script and the README check. Use for a new project's README, icon or banner.
trigger: /hyper-readme-kit
---

# Hyper-Readme-Kit (README, Icon and Banner)

This skill sets up a project's README standard, writes the image prompt files with two prompter
skills, stops for the person to make and pick each image, then makes the sizes and checks the
README. The step-by-step guide for the person is [walkthrough.md](walkthrough.md).

The two prompters ship with this skill and are followed as written:

- [prompters/repo-icon-prompter/SKILL.md](prompters/repo-icon-prompter/SKILL.md)
- [prompters/repo-banner-prompter/SKILL.md](prompters/repo-banner-prompter/SKILL.md)

## When to use this skill

- When a project needs its README, icon or banner, for example right after `/hyper-init`.
- When the user explicitly runs `/hyper-readme-kit`.

## Rules

- Run every command from the project root.
- Keep any file that already exists, and say that you kept it. Never rewrite an existing README.
- Do not edit either prompter file.
- Never call an image API and never generate an image. The person makes the images in their image
  generator.
- Never pick a prompt or a master image for the person.

## The contract

Each step consumes what the one before it made, so a later automation can run the same chain:

1. a **prompt file** (`prompts/<kind>/<NN>.md`, where `<kind>` is `icon` or `banner`);
2. the **master image** the person makes from it (`assets/brand/<kind>-master.png`);
3. the size script (`hyper_media.py`);
4. the **size set** (`assets/brand/icon-<px>.webp`, `assets/brand/banner-<w>x<h>.webp`);
5. the README, which embeds `icon-256.webp` and `banner-1280x720.webp`.

## Step 1 — README

If `README.md` is absent, write it from `.agents/schemas/project-templates/README.md`, replacing
every placeholder with this project's values (the `/hyper-init` skill lists what each one means).
Ask the person for a value you cannot read from the project. If `README.md` exists, keep it.

## Step 2 — Roadmap file

If `docs/ROADMAP.md` is absent, write it from `.agents/schemas/project-templates/ROADMAP.md`, with
its placeholder replaced. A project that configures `readme.roadmap_path` uses that path instead.

## Step 3 — Folders

Create `assets/brand/` (master images and sizes) and `prompts/icon/` and `prompts/banner/` (prompt
files).

## Step 4 — Icon prompts

Follow `prompters/repo-icon-prompter/SKILL.md` exactly, with the project's `README.md` as its
input. Save what it produces:

- its Brand & Visual DNA summary to `prompts/icon/00-brand-dna.md`;
- each of its 10 prompts, verbatim, to `prompts/icon/01.md` through `prompts/icon/10.md`, in the
  order it gives them.

Each of the 10 prompt files starts with this front matter, followed by the prompt:

```yaml
---
kind: icon
aspect: "1:1"
archetype: "<the prompt's archetype title>"
output: assets/brand/icon-master.png
---
```

## Step 5 — No placeholder left

Before a pick point, search the prompt files just written for a blank that was never filled:

```bash
grep -HnE '\[[A-Z0-9_]+\\?\]' prompts/icon/[0-9][0-9].md
grep -HnE '\[[A-Z0-9_]+\\?\]' prompts/banner/[0-9][0-9].md
```

Run the line for the kind you wrote. Exit 1 with no output means none is left. For every hit, fill
the blank from the README and search again. If the README cannot fill it, ask the person with a
queue row, and invent nothing.

## Step 6 — Pick the icon (pick point)

This is the icon pick point. Stop, and ask the person with a queue row. Never use AskUserQuestion.

Write the question to a file, then:

```bash
rig queue create --destination <the person's queue address> --human-intent decision \
  --summary "readme kit: make and pick the icon" \
  --body-file <question file> --evidence-ref prompts/icon/01.md --verify
```

The question asks the person to paste prompts from `prompts/icon/` into their image generator, save
the picture they choose as `assets/brand/icon-master.png`, and answer which prompt they used.

End your turn there. Continue only when the row is answered and `assets/brand/icon-master.png`
exists. If the `rig` command is not available, stop here, say that the pick point is waiting, and do
not continue on your own.

## Step 7 — Icon sizes

```bash
python3 .agents/scripts/hyper_media.py icon assets/brand/icon-master.png
```

Exit 0 is success. Exit 3 means no image backend is installed: report the install hint the script
prints, and install nothing without the person's word. Exit 1 is a write or backend error and 2 a
usage error. Existing sizes are kept; after the person replaces a master, run again with `--force`.

## Step 8 — Banner prompts

Follow `prompters/repo-banner-prompter/SKILL.md` exactly. As its input, attach
`assets/brand/icon-master.png` as the reference icon and give it `README.md` as context. Save what
it produces:

- its Brand & Context summary to `prompts/banner/00-brand-dna.md`;
- each of its 10 prompts, verbatim, to `prompts/banner/01.md` through `prompts/banner/10.md`, in
  the order it gives them.

Each of the 10 prompt files starts with this front matter, followed by the prompt:

```yaml
---
kind: banner
aspect: "16:9"
archetype: "<the prompt's archetype title>"
output: assets/brand/banner-master.png
reference: assets/brand/icon-master.png
---
```

Then search again, as in step 5.

## Step 9 — Pick the banner (pick point)

This is the banner pick point. Stop, and ask the person with a queue row. Never use
AskUserQuestion.

```bash
rig queue create --destination <the person's queue address> --human-intent decision \
  --summary "readme kit: make and pick the banner" \
  --body-file <question file> --evidence-ref prompts/banner/01.md --verify
```

The question asks the person to paste prompts from `prompts/banner/` into their image generator
with the icon attached (`assets/brand/icon-master.png`), save the picture they choose as
`assets/brand/banner-master.png`, and answer which prompt they used.

End your turn there. Continue only when the row is answered and `assets/brand/banner-master.png`
exists. Without the `rig` command, stop as in step 6.

## Step 10 — Banner sizes

```bash
python3 .agents/scripts/hyper_media.py banner assets/brand/banner-master.png --sizes 1280x720,2560x1440
```

Keep `--sizes`: the banner prompts are 16:9, and the script's default banner sizes would cut the
top and bottom off the picture. The exit codes are those of step 7.

## Step 11 — Embed and check

Show the images in the README: `assets/brand/icon-256.webp` and
`assets/brand/banner-1280x720.webp`. The template README holds the two image lines inside HTML
comments: remove the `<!--` and `-->` around each. If the README has no such lines, show the person
the lines from the walkthrough and add them only on their word.

```bash
python3 .agents/scripts/hyper_readme.py check
```

Exit 0 passes (a README that has not adopted the standard only warns). Exit 1 names the first
difference: fix it or report it. Exit 3 means there is no released version to compare with yet,
which is normal for a new project. Exit 2 is a usage or config error. Report the output as printed.
