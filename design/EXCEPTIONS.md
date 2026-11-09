# Design exceptions

`bin/check_design.py` skips the paths listed under "Excluded paths". Everything else is measured against `design/violations-baseline.json`, which may only shrink. Each entry says what it covers, why it is allowed, and how to recognize it.

## Excluded paths

- `bordercore/front-end/react/accounts/login-tokens.css`
  - Covers: the login page's fixed Nebula palette (dual-node mirror cubes, gradient bar, cosmic backdrop).
  - Why: login renders before the server knows the user's theme, and the page is a deliberate brand moment. The file's header comment says it does not consume theme tokens on purpose.
  - Recognize it: a header comment describing a fixed brand showcase.
- `bordercore/front-end/react/accounts/LoginPage.tsx`
  - Covers: the login page's use of its own `--bc-font-*` tokens from `login-tokens.css`.
  - Why: it is the markup for the same fixed brand showcase, so it follows that file's tokens rather than the theme's.
  - Recognize it: `--bc-font-*` references that resolve through `login-tokens.css`.
- `bordercore/front-end/react/visualize/ForceGraph.tsx`
  - Covers: the graph's edge and community color constants, which are passed to canvas drawing code.
  - Why: they are the constellation viewer's fixed cosmic palette and must match `_visualize.scss`.
  - Recognize it: `DIRECT_EDGE_COLOR`, `TAG_EDGE_COLOR`, `COLLECTION_EDGE_COLOR` and `COMMUNITY_PALETTE`.
- `bordercore/static/scss/pages/_visualize.scss`
  - Covers: the constellation viewer's fixed cosmic palette, including the layer dots and the `.constellation-cluster-dot-*` colors.
  - Why: a constellation only reads against a dark cosmic background. The file's header says the page is intentionally fixed-palette, and its colors mirror `DIRECT_EDGE_COLOR`, `TAG_EDGE_COLOR`, `COLLECTION_EDGE_COLOR` and `COMMUNITY_PALETTE` in `front-end/react/visualize/ForceGraph.tsx`. Change both files together.
  - Recognize it: hex values that match the constants in `ForceGraph.tsx`.

## Exceptions not enforced by path

These are not excluded from scanning because the checker does not flag them, or because they live outside the scanned directories.

- **Lumen lessons.** AI-generated documents in a sandboxed iframe with their own four themes and editorial serif type (`lumen/themes.py`, `lumen/lesson-theme.css`, `lumen/cyberpunk.css`). They are outside the scanned directories and stay as they are. The Lumen page around the lesson (`front-end/react/lumen/lumen.css`, `LumenPage.tsx`) is in scope like any other page.
- **`--muscle-*` tokens.** A domain palette: one identity color per muscle group, defined per theme in `themes/_theme-*.scss` and consumed through `var(--muscle-*)` (for example `--card-accent` in `components/_refined-fitness-summary.scss`). Confirmed: the pages use only `var()`, so no scanned file contains the literals.
- **`--stage-*` tokens.** A domain palette used only for sleep-stage charts. Confirmed as an exception by the project owner. `themes/_tokens.scss` defines the values at `:root` and charts consume them with `var()`.
- **`--node-color-*` tokens.** Confirmed as a domain palette: the user-chosen node card colors, defined per theme (`themes/_theme-*.scss`) and consumed with `var()` in `pages/_node.scss`. The values live in theme files, which are not scanned.
- **Tag hues.** Confirmed as data-driven. `utils/tagColors.ts` hashes a tag name to a hue and passes it as `--tag-hue`; stylesheets then build `oklch(72% 0.15 var(--tag-h) / 12%)`. The hue is not a design choice, but the fixed lightness and chroma are still counted as `color-literal` in the baseline until they move to a shared token.

- **SVG text sizes.** Text inside an SVG is sized in viewBox units, which scale with the drawing and are not CSS pixels, so they are not on the type scale. Quantified-self charts set them as `fontSize` attributes on the `<text>` elements (`quantified-self/Overview.tsx`, `BloodPressure.tsx`, `Weight.tsx`). Keep them as attributes, never as CSS `font-size`.

## Rejected candidates

- **`front-end/react/visualizers`.** Not an exception. The wireframe visualizers read the active theme's accent through `getComputedStyle` on `var(--accent)` and contain no color literals.
- **`vendors/`.** The checker skips `static/scss/vendors/` and `static/scss/themes/`, so no exception is needed.
