# README, icon and banner: the walkthrough

One small step at a time. Stop whenever you like: the list below shows where you were. The icon
comes first, because the banner is built around it.

Prefer an agent to do the typing? Run `/hyper-readme-kit`. It does these steps and stops for you at
steps 6 and 9.

## You are here

Copy this list somewhere and tick as you go.

- [ ] 1. I have a README
- [ ] 2. I have a roadmap file
- [ ] 3. I have the folders
- [ ] 4. I have ten icon prompts
- [ ] 5. No blank is left in them
- [ ] 6. I saved my icon
- [ ] 7. I made the icon sizes
- [ ] 8. I have ten banner prompts
- [ ] 9. I saved my banner
- [ ] 10. I made the banner sizes
- [ ] 11. My README shows both pictures and passes the check

## Words used here

- **README**: the front page of your project, the file `README.md`.
- **Roadmap file**: the list of what is built and what is planned, `docs/ROADMAP.md`.
- **Prompter**: a file of written instructions that tells an AI assistant how to write prompts.
- **Prompt**: the written request you give an image generator.
- **Image generator**: a tool that turns a written request into a picture.
- **Reference image**: a picture you attach so the new one matches it.
- **Placeholder**: a blank such as `[TAGLINE]` that must be replaced with real words.
- **Aspect**: width compared with height. `1:1` is a square; `16:9` is a wide screen.
- **Master image**: the one big original picture you keep.
- **Size set**: smaller and larger copies made from the master.
- **Project root**: the top folder of your project. Run every command there.

## Which image generator

The prompts are written for Gemini's image generator. Use any image generator that accepts a
reference image if you prefer. Nothing here talks to it for you: you paste, and you save.

## The contract

How the pieces connect. Each one feeds the next:

1. a **prompt file** (`prompts/icon/01.md` and friends);
2. your **master image** (`assets/brand/icon-master.png` or `banner-master.png`);
3. the size script, `hyper_media.py`;
4. the **size set** in `assets/brand/`;
5. your README, which shows `icon-256.webp` and `banner-1280x720.webp`.

## Step 1: README

No `README.md` yet? Copy `.agents/schemas/project-templates/README.md` to the project root and
replace its placeholders. Already have one? Keep it.

## Step 2: Roadmap file

No `docs/ROADMAP.md` yet? Copy `.agents/schemas/project-templates/ROADMAP.md` there and replace its
placeholder.

## Step 3: Folders

```bash
mkdir -p assets/brand prompts/icon prompts/banner
```

## Step 4: Icon prompts

Give your AI assistant two things and ask it to follow the first exactly: the icon prompter,
`prompters/repo-icon-prompter/SKILL.md` (in this skill's folder), and your `README.md`.

Save its summary as `prompts/icon/00-brand-dna.md` and its ten prompts as `prompts/icon/01.md` to
`10.md`.

## Step 5: Look for blanks

```bash
grep -HnE '\[[A-Z0-9_]+\\?\]' prompts/icon/[0-9][0-9].md
```

Nothing printed? Good. Otherwise fill each blank from your README and run it again.

## Step 6: Your icon (you pick here)

Paste a prompt into your image generator. Try as many as you like. Save the picture you choose as
`assets/brand/icon-master.png`, and note which prompt made it.

## Step 7: Icon sizes

```bash
python3 .agents/scripts/hyper_media.py icon assets/brand/icon-master.png
```

If it says `unavailable`, your computer is missing an image library. The message says what to
install. If you replaced a master picture, add `--force` so the old sizes are made again.

## Step 8: Banner prompts

Give your AI assistant the banner prompter, `prompters/repo-banner-prompter/SKILL.md`, with your
chosen icon attached and your `README.md`. Ask it to follow the prompter exactly.

Save its summary as `prompts/banner/00-brand-dna.md` and its ten prompts as `prompts/banner/01.md`
to `10.md`. Then look for blanks as in step 5, in `prompts/banner/`.

## Step 9: Your banner (you pick here too)

Paste a prompt into your image generator with your chosen icon attached. Save the picture you choose
as `assets/brand/banner-master.png`, and note which prompt made it. Read every word in the picture
letter by letter, and check that any number or command shown is true.

## Step 10: Banner sizes

```bash
python3 .agents/scripts/hyper_media.py banner assets/brand/banner-master.png --sizes 1280x720,2560x1440
```

Keep the `--sizes` part. Without it the script makes much flatter sizes and cuts your picture.

## Step 11: Show them and check

In the template README, find the two image lines and delete the `<!--` and `-->` around each. In any
other README, add these inside the top section, with your project's name:

```html
<img src="assets/brand/icon-256.webp" alt="My project icon" width="128"/>
<img src="assets/brand/banner-1280x720.webp" alt="My project banner" width="640"/>
```

Then run the check:

```bash
python3 .agents/scripts/hyper_readme.py check
```

- It passes: done.
- It names a problem: fix that line and run it again.
- It says there is no released version: normal for a new project. Run it again after your first
  release.
