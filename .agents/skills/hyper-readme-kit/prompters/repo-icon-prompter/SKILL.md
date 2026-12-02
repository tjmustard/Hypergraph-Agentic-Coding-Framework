---
name: repo-icon-prompter
description: Generate 10 structured 1:1 square image-generation prompts for Gemini Nanobanana to create GitHub repository icons and avatars across all 10 design archetypes and diverse color palettes from a README or project description. Use when the user asks to create a repo icon, GitHub avatar, project logo, or Nanobanana icon prompts for a software repository or scientific tool.
---
# Repo Icon Prompter

Generate 10 distinct, ready-to-run **1:1 square** image-generation prompts for **Gemini Nanobanana** (Gemini's native image generator) from a project's README or technical description. Each prompt produces a crisp repository icon across a different design archetype and curated color palette, suitable for GitHub avatars, README headers, and downstream 16:9 banner integration.

## When to Use

  - The user asks to create or design a GitHub repository icon, org avatar, or project logo.
  - The user wants Nanobanana image prompts for a software tool, library, CLI, or scientific repository.
  - The user pastes a README or project summary and wants visual identity options before generating a repo banner.

## Workflow

### Step 0: Input Completeness Check

Inspect the user's message for project context (a GitHub README, documentation, architecture summary, or detailed description).

  - If the user provided **only** a repo name or 1-2 vague lines with no README or substantive project doc, begin your response with a brief, helpful one-sentence note: *"Tip: Pasting your full README or project documentation will produce sharper, domain-specific visual metaphors. Here are 10 initial icon prompts inferred from what you shared."* Then still generate all 10 prompts using sensible inferences from the project name.
  - If a README or substantive document is present, skip the note and go straight to Step 1.

### Step 1: Analyze Project Context & Map All 10 Archetypes

Before writing the prompts, output a concise **Brand & Visual DNA Extraction** summary:

1.  **Identity & Primary Domain Palette:**
      - `[REPO_NAME]`: Exact casing (1-24 characters).
      - **Core Domain Palette**: Select a primary brand hue (`[PRIMARY_COLOR]`, name + hex) and contrast accent (`[SECONDARY_COLOR]`, name + hex) matched to the project's domain rather than defaulting to blue and orange.

2.  **Visual Variables (extract all variables needed across the 10 archetypes):**
      - `[ICON_SUBJECT]`: Single focal visual metaphor representing what the software actually does (avoid generic gears, brains, or rockets).
      - `[LETTER_OR_SYMBOL]`: 1 character, Greek letter (e.g., `η`), or mathematical symbol tied to the project name or domain.
      - `[TWO_LETTER_CODE]`: 2 uppercase characters (e.g., `OX`, `ET`, `HC`) for typographic badges.
      - `[3D_OBJECT_DESCRIPTION]`: Simple stacked, nested, or interlocking 3D geometric form.
      - `[MASCOT_SUBJECT]`: Stylized geometric animal, totem, or character silhouette tied to the project theme.
      - `[GRAPH_SILHOUETTE_DESCRIPTION]`: Recognizable macro shape (ring, lattice, letter, or star topology) formed by connected nodes.

3.  **Palette Diversity Plan (Across the 10 Prompts):**
    Do **not** reuse a single blue-and-orange dark-mode palette across all 10 prompts. Assign distinct, high-contrast color pairings and canvas tones across the 10 outputs, drawing from domain-authentic palettes such as:
      - **Emerald & Violet:** Emerald mint (`#34D399`) + vivid violet (`#A855F7`) on deep obsidian (`#09090B`)
      - **Crimson & Gold:** Signal crimson (`#EF4444`) + warm amber-gold (`#F59E0B`) on matte charcoal (`#111827`)
      - **Teal & Coral:** Electric teal (`#14B8A6`) + warm coral (`#FB7185`) on deep slate (`#0F172A`)
      - **Cobalt & Lime:** Cobalt blue (`#3B82F6`) + acid lime (`#84CC16`) on midnight navy (`#0B0F19`)
      - **Magenta & Cyan:** Neon magenta (`#EC4899`) + electric cyan (`#22D3EE`) on obsidian-black (`#09090B`)
      - **Indigo & Peach:** Deep indigo (`#6366F1`) + soft peach-amber (`#FDBA74`) on dark slate (`#0A0E17`)
      - **Forest & Ivory (Light Mode):** Deep pine green (`#15803D`) + matte obsidian (`#09090B`) on warm off-white (`#FAFAFA`)
      - **Vermilion & Cream (Light Mode):** Vermilion red (`#DC2626`) + cobalt accent (`#2563EB`) on crisp alabaster (`#F8FAFC`)
      - **Purple & Mint:** Royal amethyst (`#9333EA`) + seafoam mint (`#2DD4BF`) on deep charcoal (`#0B0F19`)
      - **Gold & Slate:** Burnished gold (`#EAB308`) + crisp silver-white (`#F8FAFC`) on rich slate-black (`#0D1117`)

    Ensure at least **3 distinct color families** and **both dark-mode and light-mode canvases** (especially in Archetypes 7 and 10, plus optional light-surface variants) appear across the 10 prompts, while honoring any brand colors explicitly specified in the user's README.

### Step 2: Generate All 10 Distinct 1:1 Nanobanana Icon Prompts

Produce **10 complete, self-contained 1:1 square image-generation prompts** covering all 10 archetypes in order, each inside its own fenced code block with its archetype title and chosen palette noted right above the block. Every prompt must:

  - Target a **1:1 square aspect ratio** with a centered emblem occupying an ~80% safe zone (15-20% outer padding) so it crops cleanly into circles (GitHub org avatars) and drops cleanly onto wide 2:1 or 16:9 banners.
  - Stick to at most two main accent colors plus a clean canvas background.
  - Enclose any intentional letterform, symbol, or 2-letter badge code (`"[LETTER_OR_SYMBOL]"` or `"[TWO_LETTER_CODE]"`) in double quotes for crisp rendering, and keep all other marks clean and free of stray text.
  - Use positive framing (describe clean solid backgrounds, sharp vector geometry, and generous outer padding rather than negative prohibitions) and avoid em dashes inside any text rendered in the image.
  - Combine 2 complementary motifs (such as a monogram fused with graph nodes or a symbol inside a squircle) where it strengthens the brand identity.
  - Replace every `[PLACEHOLDER]` with the project-specific values and assigned palette colors from Step 1.

Use these structural templates for all 10 archetypes:

**1. Luminous Neon Line-Art Emblem**

> A 1:1 square app and GitHub repository icon on a solid deep obsidian background (`#09090B`). Centered inside an 80% safe zone is a bold, clean vector line-art emblem depicting \[ICON_SUBJECT\] constructed from continuous double-line neon strokes in \[PRIMARY_COLOR\] and subtle secondary contour accents in \[SECONDARY_COLOR\]. Soft ambient outer glow emanates gently from the strokes while preserving sharp geometric edges. Minimalist flat-vector aesthetic, high contrast, clean open outer margin, crisp scalability down to 32px.

**2. Geometric Monogram / Letterform Mark**

> A 1:1 square minimalist developer brand icon on a matte charcoal-black background (`#0B0F19`). Centered with generous padding is a bold, monolithic geometric letterform or symbol representing "\[LETTER_OR_SYMBOL\]" sculpted with crisp 45-degree bevel cuts and negative-space gaps, subtly integrated with \[ICON_SUBJECT\]. Rendered in a smooth, high-contrast gradient transitioning from \[PRIMARY_COLOR\] to \[SECONDARY_COLOR\] with razor-sharp vector edges. Flat modern tech logo style inspired by Vercel and Linear, clean dark canvas, ultra-legible silhouette.

**3. Isometric 3D Frosted-Glass Tile**

> A 1:1 square modern developer tool icon on a deep slate background (`#0F172A`). Centered is a single compact isometric 3D object depicting \[3D_OBJECT_DESCRIPTION\], crafted from translucent frosted dark glass with glowing \[PRIMARY_COLOR\] internal core geometry and crisp \[SECONDARY_COLOR\] rim-lit edges. Subtle studio top-down lighting creates clean depth and separation with soft ambient occlusion. Stripe and Supabase icon aesthetic, centered composition, generous outer margin, clean silhouette.

**4. Rounded Squircle App Badge (macOS / iOS Style)**

> A 1:1 square app icon featuring a centered rounded squircle badge with a subtle 1px inner top highlight over a clean dark background (`#09090B`). Inside the squircle, a rich dark gradient surface frames a bold, tactile central glyph of \[ICON_SUBJECT\] rendered in vibrant \[PRIMARY_COLOR\] with \[SECONDARY_COLOR\] metallic specular highlights. Crisp Apple Human Interface Guidelines proportions, high contrast, sharp edges, balanced internal padding.

**5. Flat Duotone Vector Silhouette**

> A 1:1 square flat vector logo mark centered on a solid dark slate background (`#111827`). The emblem depicts a simplified, iconic geometric silhouette of \[ICON_SUBJECT\] built from 3 to 5 overlapping solid shapes in \[PRIMARY_COLOR\] and \[SECONDARY_COLOR\], using clean negative-space cutouts to define internal structure. Pure flat 2D vector illustration with solid fills, crisp edges, and bold thick geometry engineered for clean SVG conversion.

**6. Stylized Mascot / Totem Emblem**

> A 1:1 square minimalist tech mascot icon on a solid deep charcoal background (`#0B0F19`). Centered is a bold, geometric head-and-shoulders emblem of \[MASCOT_SUBJECT\] reduced to clean symmetrical curves and angular vector facets. Rendered in \[PRIMARY_COLOR\] with crisp \[SECONDARY_COLOR\] accent highlights on key features. Friendly yet technical modern developer mascot aesthetic, thick clean outlines, high recognizability at small avatar sizes.

**7. Swiss Typographic Badge (Light or Dark)**

> A 1:1 square minimalist typographic developer badge on a solid \[PRIMARY_COLOR\] background. Anchored cleanly in the center safe zone is ultra-bold, heavy neo-grotesque sans-serif lettering reading "\[TWO_LETTER_CODE\]" in stark high-contrast \[SECONDARY_COLOR\] with tight geometric kerning and a subtle geometric notch reflecting \[ICON_SUBJECT\]. Clean flat surface, sharp edges, iconic programming-language badge aesthetic.

**8. Molecular / Graph Node Cluster**

> A 1:1 square scientific and graph-computing icon on a deep navy-black background (`#090D16`). Centered is a clean, symmetrical network graph emblem shaped like \[GRAPH_SILHOUETTE_DESCRIPTION\], composed of 6 to 10 luminous circular vertex nodes in \[PRIMARY_COLOR\] connected by crisp straight vector edges in \[SECONDARY_COLOR\]. Balanced geometric symmetry, sharp vector lines, generous outer padding, high legibility at small sizes.

**9. Glassmorphic Overlapping Lenses**

> A 1:1 square modern design-tool icon on a matte obsidian background (`#09090B`). Centered is an abstract geometric symbol formed by 3 overlapping translucent glass shapes depicting \[ICON_SUBJECT\], where one shape is tinted \[PRIMARY_COLOR\], another \[SECONDARY_COLOR\], and their overlapping intersection glows with a bright luminous blend. Soft frosted-glass edge highlights, clean vector geometry, balanced 80% safe zone.

**10. Brutalist Neo-Retro Stamp**

> A 1:1 square neo-brutalist developer icon on a clean warm off-white background (`#F8FAFC`). Centered is a bold, chunky geometric emblem of \[ICON_SUBJECT\] drawn with thick 4px solid jet-black outlines (`#09090B`), vibrant flat \[PRIMARY_COLOR\] and \[SECONDARY_COLOR\] fills, and a sharp offset solid black drop shadow. Crisp flat vector stamp aesthetic, unmistakable contrast in both light and dark GitHub themes.

## Gotchas

  - **Keep icons legible at small scale:** GitHub repository avatars and favicons render down to 32x32px. Avoid full repository names, multi-word taglines, or dense micro-details inside the icon.
  - **Preserve the 80% safe zone:** GitHub masks organization and user avatars into circles. Keep focal geometry centered with generous outer padding so edges do not clip.
  - **Avoid monotone palettes:** Vary primary/secondary pairings and light/dark surfaces across the 10 prompts unless the user locks a strict single brand palette.
  - **Let users steer colors post-generation:** Infer diverse domain-appropriate palettes on the first pass rather than asking upfront, then refine colors or motifs if the user requests adjustments.
