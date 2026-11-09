# Page patterns

How a page on this site is put together. Paths are under `bordercore/`. Numbers come from the four reference pages listed in `DESIGN.md`.

## Wiring a new page

1. A Django template extends `base.html`, renders `<div id="react-root">` in `content`, and loads the bundle with `{% vite_asset "dist/js/<name>" %}` in `javascript_bundles`. See `templates/quantified_self/index.html`.
2. Add an entry in `front-end/entries/<name>.tsx` and register it in `input` in `vite.config.js`.
3. Put styles in `static/scss/pages/_<name>.scss` and add an `@import` in `static/scss/bordercore.scss`. The site compiles one global stylesheet, so **every selector must nest under the page root class**. Pick a short prefix that no other page uses. Search `static/scss/` first.

## Page skeleton

The base layout gives you the fixed sidebar and the top bar. Your page root does the rest. This is the shape of a typical refined page:

```scss
.widgets-app {
  position: relative;
  min-height: 100vh;
  padding: 16px 40px 80px 24px; // 24px left: see "Left content edge"
  margin: -1rem -0.75rem 0 0;   // escapes the base layout's content padding
  color: var(--fg-1);
  font-family: var(--font-ui);
  font-size: var(--text-md);
  line-height: 1.55;

  .wg-head { @include refined-page-head-bordered; }
  .wg-title { @extend %bc-page-title; }

  .wg-grid {
    display: grid;
    align-items: start;
    gap: 20px;
    grid-template-columns: 300px minmax(0, 1fr);
  }

  @media (width <= 1100px) {
    .wg-grid { grid-template-columns: minmax(0, 1fr); }
  }

  .wg-card {
    @include refined-card;

    h3 {
      margin: 0 0 14px;
      color: var(--fg-3);
      font: 600 var(--text-xs) / 1 var(--font-ui);
      letter-spacing: 0.12em;
      text-transform: uppercase;
    }
  }
}
```

## Left content edge

A refined page's left content edge aligns with the topbar breadcrumb, which is 24px past the sidebar. Use `padding-left: 24px` on the page root.

- The 40px left padding from `.refined-page-shell` pushes content 16px right of the breadcrumb. If you use that class, override the left padding to 24px.
- `.todo-app` is the worked example: `padding: 16px 40px 80px 24px`.
- Some existing pages use other insets. They aren't the model for new work.

## Page head

- **Default hero title:** `@extend %bc-page-title` on an element wrapping only the title text. Used by fitness and drill.
- **Compact title for data-heavy pages:** `--font-display`, `--text-xl`, weight 600, following quantified-self's `h1`.
- **Masthead:** only the homepage uses `--text-display`.
- Put meta beside or under the title in mono, `--text-xs`, `--fg-3` or `--fg-4`. Use `.refined-meta-strip` or `@include refined-page-sub`.
- Close the head with `@include refined-page-head-bordered`.

## Rail and main column

- Two columns: a fixed rail and `minmax(0, 1fr)`. Rails are 240px (drill), 280px (`.refined-page-grid`) or 300px (fitness, quantified-self).
- Collapse to one column with a width media query at 900–1100px, using range syntax: `@media (width <= 1100px)`.
- Rail labels: `--text-xs`, weight 600, letter-spacing 0.1em, uppercase, color `--rail-head`.

**Metadata goes in the always-visible left rail, never in a click-to-open drawer.** Properties, dates, URLs and related items are listed in the rail. Most records don't have enough metadata to justify a hidden panel and an extra click. Don't design a drawer, modal or popover to hold it. If a section can be empty, sink it with a modifier class: `.bd-rail-section.is-empty { order: 1; }` in `pages/_blob-detail-refined.scss` shows how.

## Cards and sections

- Use `@include refined-card` for cards. Add `refined-card-hover` if the card is interactive.
- Card padding is about `20px 22px`. Internal gaps are 8–16px. Gaps between cards are 16–20px.
- At most one hero card per page gets `refined-card-glow`.
- Separate regions inside a card with a 1px `--hairline` rule that bleeds to the card's edge.
- For several sections with their own accents, set one local custom property on a modifier and read it throughout, as `.mag-section` does with `--mag-accent`.

## Labels and text roles

| Role | Treatment |
|---|---|
| Card or section heading | `--font-ui`, `--text-xs`, weight 600, uppercase, letter-spacing 0.12em, `--fg-3` |
| Field label | `--font-ui`, `--text-xs`, weight 600, uppercase, letter-spacing 0.1em, `--fg-2`. Comes with `.refined-field` |
| Stat key | `--font-ui`, `--text-2xs`, weight 500, uppercase, letter-spacing 0.1em, `--fg-3` |
| Hint at the right of a card heading | `--font-mono`, `--text-2xs`, no uppercase, `--fg-4` |
| Mono data, status lines, breadcrumbs | `--font-mono`, `--text-xs` or `--text-sm`, `--fg-2` |
| Body | `--font-ui`, `--text-md`, `--fg-1` |

## Stat strips and gauges

Follow `.ex-stats` on the fitness page. A strip is one bordered container on `--bg-1` with `--radius`, split into equal cells by `--hairline`. Each cell has padding `12px 14px`, a key (see above), a value in `--font-display` at `--text-xl` weight 600, and a unit in `--font-mono` at `--text-xs` in `--fg-4`.

For numbers that change or line up in columns, add `font-variant-numeric: tabular-nums`.

## Tables

There is no shared refined table. Scope one to your page and follow quantified-self:

- Headers: `--text-2xs`, uppercase, `--fg-3`, weight 500.
- Cells: `--text-sm`, padding `12px 10px`, `border-bottom: 1px solid var(--line-soft)`.
- Wrap in `overflow-x: auto`.

## Spacing

There is no spacing scale. Use the values the reference pages use most: gaps of 2, 4, 6, 8, 10, 12, 16 and 20px. Compact controls have padding around `6px 10px` to `9px 14px`. Don't add large padding, since density is part of the look.

## Charts

- **General charts use `--series-1` to `--series-6`**, assigned in order. Never use `--accent-2` or `--accent-3`, which equal `--accent` in most themes.
- **`--stage-*` is for sleep charts only.** Nothing else may use those colors.
- `--muscle-*` is for coloring by muscle group.
- Charts are hand-built SVG. `front-end/react/quantified-self/chart.ts` has `useWidth`, `scale`, `line` and `dateTicks`. Reuse this approach so axis text stays at its real size.
- Set colors with classes in the stylesheet (`stroke: var(--series-1)`) or Tailwind (`stroke-series-1`), never with SVG color attributes.
- Canvas code can't read `var()`. Read the token with `getComputedStyle`, as `front-end/react/visualizers` does.
- Axis text: `--font-mono`, `--text-2xs`, `--fg-3`. Legends: `--font-mono`, `--text-xs`, `--fg-2`, with 8px swatches.
- Tooltips: surface from `--bg-1` mixed toward transparent, a tinted border, title in mono at `--text-2xs`.
- Glows on a series derive from the series token: `color-mix(in oklch, var(--series-1), transparent 30%)`.
- Quantified-self's layout, tooltips and density are good models.

## Interaction states

| State | Treatment |
|---|---|
| Hover | Border to `--line` or a tinted accent, or background up one `--bg-*` step |
| Focus | Inputs and selects: `border-color: var(--accent)` with `box-shadow: 0 0 0 2px var(--accent-glow)`. Buttons: `:focus-visible` with `outline: 2px solid var(--accent)` and `outline-offset: 2px`. Never remove a focus style without replacing it |
| Active press | `transform: translateY(1px)` |
| Disabled | `cursor: not-allowed` with `opacity: 0.6` on buttons, inputs and selects, `opacity: 0.4` on `.refined-icon-btn` |
| Empty | Centered `--fg-4` text |
| Loading | The `Spinner` component |

Wrap movement and looping animation so it stops under `@media (prefers-reduced-motion: reduce)`.

## Traps specific to this codebase

**No inline styles.** `bin/check_design.py` rejects `style={...}` in React and `tests/test_general.py::test_html` also rejects it and `style` attributes in templates, including custom properties. Use a modifier class such as `is-empty`, and put the rule in SCSS. The one escape is for a value computed at runtime that CSS can't express, such as a hashed tag hue. Add the comment `// must remain inline` on that line or the line above. Don't use it for anything a class can do.

**Bootstrap CSS is not bundled.** `static/scss/bordercore.scss` imports no Bootstrap stylesheet, so its class names do nothing unless a partial happens to define them. `.form-check` and `d-lg-none` have no effect, and `.dropdown-menu` has no positioning. Before using any Bootstrap-style class, run `grep -rn "\.classname" bordercore/static/scss`. For responsive show and hide, write an explicit `@media` rule.

**Global `.nl-*` rules bleed into `.node-app`.** `/blob/notes/` (`pages/_notes-landing.scss`) and `/node/` (`pages/_node-refined.scss`) share the `.nl-` prefix, and the notes rules include unscoped ones such as `.nl-main`. In `.node-app`, set every layout property you depend on (padding, display, gap), or a notes rule may supply it. This is also why a new page must nest its selectors and use its own prefix.

**Tailwind's Preflight is off.** Tailwind's element reset is disabled, and `static/scss/base/_reset.scss` owns resets. Don't assume Preflight defaults on headings, buttons or lists.

**Grid children can overflow.** Use `minmax(0, 1fr)`, not `1fr`, for a column holding wide content, and `min-width: 0` on flex children that must shrink.
