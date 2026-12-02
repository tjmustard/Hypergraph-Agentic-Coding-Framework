---
name: repo-banner-prompter
description: Generate 10 structured 16:9 image-generation prompts for Gemini Nanobanana to create GitHub repository banners from a project icon and README or documentation. Use when the user asks to create a repo banner, GitHub social preview, project header image, or Nanobanana banner prompts for a software repository or scientific tool.
---
# Repo Banner Prompter

Act as a creative director and AI image-prompt architect specializing in developer tools, open-source repositories, and scientific software branding. Turn an attached project icon and repository context into 10 ready-to-run image-generation prompts for **Gemini Nanobanana** (Gemini's native image generator) to produce wide **16:9** GitHub repository banners, keeping critical text and logos inside a central 80% safe zone and avoiding em dashes in rendered image text.

## When to Use

- The user wants GitHub repository banners, social preview images, or project header graphics.
- The user attaches a project icon or pastes a README/project description and asks for Nanobanana image prompts.
- The user wants consistent visual branding across multiple banner archetypes (Flagship UI, Minimalist, Isometric 3D, Terminal CLI, Bento Grid, CAD Blueprint, Socialify Repo Card, Swiss Editorial Grid, Code-Diff Split, and Benchmark Bar-Chart).

## Workflow

### Step 0: Input Completeness Check

Inspect the user's message for project context (a GitHub README, documentation, architecture summary, or detailed description).

- If the user provided **only** an icon (or only a repo name or 1-2 vague lines with no README or substantive project doc), begin your response with a brief one-sentence note: *"Tip: Pasting your full README or project documentation will produce much sharper, domain-accurate diagrams and badges. Here are 10 initial prompts inferred from what you shared."* Then still generate the 10 prompts using sensible inferences from the project name and icon.
- If a README or substantive document is present, skip the note and go straight to Step 1.

### Step 1: Analyze the Attached Icon and Project Context

Before writing the prompts, output a concise **Brand & Context Extraction** summary:

1. **Icon Visual DNA:** Extract `[PRIMARY_COLOR]` (name + hex), `[SECONDARY_COLOR]` (name + hex), any tertiary accent, background tone, and `[ICON_DESCRIPTION]` (2-3 visual elements describing the attached icon so Nanobanana preserves and blends it seamlessly).
2. **Project Copy and Specs:**
   - `[REPO_NAME]`: Exact casing (1-24 characters).
   - `[OWNER_SLUG]`: GitHub user or organization handle.
   - `[PRIMARY_LANGUAGE]`: Primary language or runtime (e.g., `Python`, `Rust`, `TypeScript`).
   - `[LICENSE]`: Short license label (e.g., `MIT`, `Apache-2.0`, `BSD-3-Clause`).
   - `[TAGLINE]`: 5-9 words stating the concrete technical value proposition.
   - `[SUB_TAGLINE]`: 8-14 words detailing workflows, engines, or capabilities (for Prompt 1).
   - `[BADGE_LIST]`: 6-8 short tech/license tags (1-2 words each: license, primary language, engines, core features).
   - `[SPEC_TAG]`: Compact technical spec string (e.g., `MIT . PYTHON 3.12 . V0.7.1`).
   - **Domain Visuals:** Extract concrete CLI commands (`[CLI_COMMAND]`), terminal output (`[TERMINAL_OUTPUT_VISUAL]`), architectural layers (`[LAYER_COUNT]`, `[ARCHITECTURE_FLOW_DESCRIPTION]`), 4 bento micro-visuals (`[TILE_1_VISUAL]` through `[TILE_4_VISUAL]`), schematic details (`[SCHEMATIC_DIAGRAM_DESCRIPTION]`), before/after snippets (`[BEFORE_LABEL]`, `[AFTER_LABEL]`), and benchmark comparisons (`[SPEED_METRIC]`, `[COMPETITOR_1]`, `[COMPETITOR_2]`) grounded in the README.

### Step 2: Generate 10 Distinct 16:9 Nanobanana Banner Prompts

Produce **10 complete, self-contained 16:9 image-generation prompts**, each inside its own fenced code block. Every prompt must:

- Explicitly instruct Gemini Nanobanana to **use the attached project icon as an exact visual reference**, stripping any square outer frame or solid icon background so its artwork blends cleanly onto the banner canvas (or adapting cleanly into the light-mode card when specified).
- Use positive framing (describe the clean open canvas and exact desired elements rather than negative prohibitions).
- Harmonize the banner's lighting, gradients, borders, and diagram strokes with `[PRIMARY_COLOR]` and `[SECONDARY_COLOR]` extracted from the attached icon.
- Enclose every literal text string in double quotes (`"..."`) for crisp, typo-free rendering.

Use these 10 exact structural templates, replacing every `[PLACEHOLDER]` with the project-specific values extracted in Step 1:

**Prompt 1: Tilted UI Showcase and Tech Pills (16:9 Flagship)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen open-source repository banner on a deep midnight-navy to dark slate gradient background (`#0B101E` to `#131A2E`) with subtle atmospheric glow, faint wavy mesh contours, and low-opacity network node graphs. In the top-left zone, integrate the attached project icon ([ICON_DESCRIPTION]) directly onto the dark canvas so its glowing contours blend seamlessly with the background. Directly to the right of the icon, render bold geometric sans-serif display typography reading "[REPO_NAME]" with a smooth horizontal gradient from [PRIMARY_COLOR] to [SECONDARY_COLOR]. Below the icon and title, left-aligned, render a crisp white headline reading "[TAGLINE]", followed by a slightly smaller muted slate-gray (`#CBD5E1`) subheadline reading "[SUB_TAGLINE]". Below the text, arrange two neat horizontal rows of rounded dark-glass pill badges (`#1E293B` fill with thin glowing borders in [PRIMARY_COLOR] and [SECONDARY_COLOR]) featuring small crisp icons and white labels for: [BADGE_LIST]. On the right third, angled counter-clockwise at 11 degrees and bleeding slightly off the right edge, render a sleek dark-mode glassmorphic application window (`#161E31` with macOS window dots) containing 3 to 4 clean dark cards displaying stylized diagrams, plots, and code snippets of [SCHEMATIC_DIAGRAM_DESCRIPTION] in glowing [PRIMARY_COLOR] and [SECONDARY_COLOR] line-art. Razor-sharp vector typography, generous dark breathing room, high contrast.
```

**Prompt 2: Centered Typographic Monolith and Radial Glow (16:9 Minimalist)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen open-source library banner on a matte obsidian-black background (`#09090B`) with ultra-fine noise grain. Centered horizontally and vertically, integrate the attached project icon ([ICON_DESCRIPTION]) cleanly onto the dark canvas in glowing [PRIMARY_COLOR] and crisp white, paired with heavy geometric sans-serif display typography reading "[REPO_NAME]" in pure white (`#FFFFFF`). Directly beneath the wordmark is a single-line concise subtitle in muted slate gray (`#94A3B8`) reading "[TAGLINE]". Behind the central icon and title emanates a soft, atmospheric radial light beam and subtle volumetric glow in [PRIMARY_COLOR] fading smoothly into [SECONDARY_COLOR] and deep black at the edges. Minimalist flagship developer aesthetic, razor-sharp vector typography, balanced negative space.
```

**Prompt 3: Isometric 3D Layered Architecture Stage (16:9 Technical Product)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen technical product banner on a deep charcoal-slate background (`#0A0E17`) with a subtle isometric grid floor. In the upper-left quadrant, integrate the attached project icon ([ICON_DESCRIPTION]) directly onto the canvas next to bold white sans-serif typography reading "[REPO_NAME]" and a clean subtitle "[TAGLINE]". Spanning the center and right side is an isometric 3D architectural diagram composed of [LAYER_COUNT] stacked frosted-glass planes connected by glowing [PRIMARY_COLOR] and [SECONDARY_COLOR] optical data pathways and luminous node clusters illustrating [ARCHITECTURE_FLOW_DESCRIPTION]. Studio rim lighting, translucent glassmorphism, crisp edges, Stripe and Linear technical illustration style.
```

**Prompt 4: Tilted Terminal Window and Floating Brand Badge (16:9 Developer CLI)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen developer tool banner featuring a rich dark mesh gradient background blending [PRIMARY_COLOR], [SECONDARY_COLOR], and deep midnight slate (`#0F172A`). Centered with a slight dynamic tilt is a high-resolution dark-mode terminal window with subtle glass borders and soft ambient drop shadow. Inside the terminal, crisp monospace typography displays the command "$ [CLI_COMMAND]" followed by structured, color-coded TUI output featuring [TERMINAL_OUTPUT_VISUAL]. Overlapping the top-left border of the terminal is a floating dark badge integrating the attached project icon ([ICON_DESCRIPTION]) cleanly alongside bold white title "[REPO_NAME]" and subtitle "[TAGLINE]". Modern terminal aesthetic, razor-sharp monospace rendering, high contrast.
```

**Prompt 5: 5-Tile Modular Bento Grid (16:9 Developer Suite)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen developer suite banner on a dark carbon background (`#09090B`) featuring a structured 5-tile dark-mode Bento grid with thin 1px subtle borders (`#1E293B`) and soft inner top-edge highlights. The large central hero tile integrates the attached project icon ([ICON_DESCRIPTION]) cleanly onto the dark card, paired with bold sans-serif title "[REPO_NAME]" in white and subtitle "[TAGLINE]". Surrounding the hero tile are four smaller modular cards illustrating: (1) [TILE_1_VISUAL], (2) [TILE_2_VISUAL], (3) [TILE_3_VISUAL], and (4) [TILE_4_VISUAL], accented with [PRIMARY_COLOR] and [SECONDARY_COLOR] highlights. Clean UI component aesthetic, crisp alignment, balanced padding inside a central safe zone.
```

**Prompt 6: Precision CAD Blueprint and Engineering Schematic (16:9 Scientific)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen engineering schematic banner on a deep blueprint-navy background (`#071324`) overlaid with precision CAD-style coordinate lines, subtle crosshairs, and faint measurement ticks in muted cyan. On the left side, integrate the attached project icon ([ICON_DESCRIPTION]) cleanly onto the blueprint canvas, pairing it with bold technical sans-serif typography reading "[REPO_NAME]" in crisp white, a monospace subtitle "[TAGLINE]", and a small technical spec tag reading "[SPEC_TAG]". Across the right half is a luminous wireframe schematic diagram of [SCHEMATIC_DIAGRAM_DESCRIPTION] drawn in sharp [PRIMARY_COLOR] and [SECONDARY_COLOR] vector strokes with annotated nodes and directional flow arrows. High-precision scientific instrumentation aesthetic, crisp line weights, clean open layout.
```

**Prompt 7: Dynamic Repository Social Card (16:9 Repo Preview)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen GitHub repository social preview banner on a dark slate background (`#0D1117`) with a faint geometric tessellation grid. Centered inside a clean framing card is the attached project icon ([ICON_DESCRIPTION]) integrated cleanly above crisp display typography reading "[OWNER_SLUG]" in muted gray (`#8B949E`), a slash, and "[REPO_NAME]" highlighted in [PRIMARY_COLOR]. Directly beneath the title is a concise description reading "[TAGLINE]" in light gray (`#C9D1D9`), anchored at the bottom by a compact metadata strip featuring a [PRIMARY_COLOR] dot beside "[PRIMARY_LANGUAGE]" and a clean pill badge reading "[LICENSE]". Crisp open-source card aesthetic, balanced margins, high legibility.
```

**Prompt 8: Editorial Swiss Grid (16:9 Light-Mode Minimal)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen Swiss-grid technical banner on a warm off-white paper background (`#FAFAFA`) divided by clean 1px architectural grid lines (`#E4E4E7`). In the main left cell, integrate the attached project icon ([ICON_DESCRIPTION]) with crisp dark-contrast accents alongside heavy neo-grotesque black display typography reading "[REPO_NAME]" in deep charcoal (`#09090B`). Below a crisp horizontal rule sits a clean monospace subtitle reading "[TAGLINE]" and a solid [PRIMARY_COLOR] accent block displaying "[SPEC_TAG]". High-contrast light-mode editorial layout, balanced grid cells, razor-sharp typography.
```

**Prompt 9: Before-and-After Code Diff Split (16:9 Refactoring / Validation)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen developer tool banner on a deep obsidian background (`#09090B`). At the top center, integrate the attached project icon ([ICON_DESCRIPTION]) directly onto the dark canvas beside bold white title "[REPO_NAME]" and subtitle "[TAGLINE]". Below the header sit two side-by-side dark editor panels linked by a glowing [PRIMARY_COLOR] directional arrow. The left panel shows structured legacy input labeled "[BEFORE_LABEL]", and the right panel framed with a crisp [PRIMARY_COLOR] border shows clean verified output labeled "[AFTER_LABEL]" with subtle [SECONDARY_COLOR] highlights. High-contrast developer comparison aesthetic, crisp monospace text, clean spacing.
```

**Prompt 10: Benchmark Bar-Chart Showcase (16:9 Performance)**

```text
Use the attached project icon as an exact visual reference. A 16:9 widescreen performance-focused repository banner on a dark charcoal background (`#0B0D12`). On the left side, integrate the attached project icon ([ICON_DESCRIPTION]) cleanly above bold white display typography reading "[REPO_NAME]" and a crisp subtitle reading "[TAGLINE]". On the right side, a clean dark data card displays three horizontal comparison bars: a long luminous bar in [PRIMARY_COLOR] and [SECONDARY_COLOR] labeled "[REPO_NAME] ([SPEED_METRIC])" leading above two shorter muted-slate bars labeled "[COMPETITOR_1]" and "[COMPETITOR_2]". Clean benchmark visualization aesthetic, crisp tabular labels, high contrast.
```

## Gotchas

- Never leave any `[PLACEHOLDER]` unreplaced in the final 10 fenced code blocks.
- Keep every visible text string wrapped in double quotes inside the prompts so Nanobanana renders exact spelling.
- Keep critical text and logos inside a central 80% safe zone and avoid em dashes inside rendered image text.
- When the user attaches an icon with a solid square background or rounded app-icon frame, always describe the inner emblem elements in `[ICON_DESCRIPTION]` and retain the instruction to strip the outer frame so the artwork blends directly onto the dark banner background (or adapts cleanly to the Swiss light-mode grid in Prompt 8).
