# Design tokens

Every shared token, what it means, when to use it, and its Tailwind utility. `bin/check_design.py` compares this file to `bordercore/static/scss/themes/*.scss`. A token declared there and missing here fails the check, and so does a token listed here and not declared there.

## How to use tokens

- In SCSS and CSS, write `var(--token)`.
- In React, use the Tailwind utility when one exists, as in `bg-surface-2`, `text-ink-1` or `border-line-soft`. Color utilities work with any Tailwind color prefix: `bg-`, `text-`, `border-`, `fill-`, `stroke-`.
- Tailwind font-size utilities carry a `ds-` prefix, as in `text-ds-sm`. Plain `text-sm` is Tailwind's default size, not a Bordercore step, so don't use it for new work.
- Theme colors live in `themes/_theme-<id>.scss`. Theme-independent tokens live at `:root` in `themes/_tokens.scss`. Colors derived for every theme live at `:root` in `themes/_index.scss`.
- To tint a token, use `color-mix(in oklch, var(--accent), transparent 80%)`. To lighten or darken one, mix with `white` or `black`. These keywords are for mixing only. Never use a literal color, and don't build `rgb()` shadows or overlays.
- A new color-like token needs a value under all six themes, either in each theme file or as a `:root` fallback. Add it to this file and to `bordercore/tailwind.config.js`.

## Color

### Surfaces

| Token | Use it for | Tailwind |
|---|---|---|
| `--bg-0` | Page background, the deepest layer | `surface-0` |
| `--bg-1` | Rails, section panels, quiet containers | `surface-1` |
| `--bg-2` | Cards, inputs | `surface-2` |
| `--bg-3` | Raised controls, active segment, track of a progress ring | `surface-3` |
| `--bg-4` | Hover on raised controls | `surface-4` |

### Text

| Token | Use it for | Tailwind |
|---|---|---|
| `--fg-0` | Titles and the most important values | `ink-0` |
| `--fg-1` | Default body text | `ink-1` |
| `--fg-2` | Secondary text, field labels, subtitles | `ink-2` |
| `--fg-3` | Uppercase card labels, muted text, placeholders | `ink-3` |
| `--fg-4` | Faintest text: hints, units, empty states | `ink-4` |

### Lines

| Token | Use it for | Tailwind |
|---|---|---|
| `--line` | Control borders and strong dividers | `line` |
| `--line-soft` | Card borders and table rows | `line-soft` |
| `--hairline` | Barely visible separators inside a card | `hairline` |

### Accent

| Token | Use it for | Tailwind |
|---|---|---|
| `--accent` | Active state, focus, primary action, highlighted value | `accent` |
| `--accent-h` | The accent hue as a number. Use only inside `oklch()` in theme files | none |
| `--accent-soft` | Translucent accent fill behind active items | `accent-soft` |
| `--accent-glow` | Focus rings and glows | `accent-glow` |
| `--accent-fg` | Text on a solid accent fill | `accent-fg` |
| `--accent-2` | Middle stop of the hero title gradient. Equals `--accent` in most themes, so never use it to tell two things apart | `accent-2` |
| `--accent-3` | Decorative secondary accent. Same caution as `--accent-2` | `accent-3` |
| `--accent-4` | Third stop of the hero title gradient and corner glow | `accent-4` |
| `--accent-bookmark` | Per-theme blue behind rail labels. Prefer `--rail-head` | `accent-bookmark` |
| `--accent-cyan` | Cool secondary glow, as on the drill hero card | `accent-cyan` |
| `--rail-head` | Uppercase labels inside a left rail | `rail-head` |

### State

| Token | Use it for | Tailwind |
|---|---|---|
| `--ok` | Success, on track | `ok` |
| `--warn` | Warning, due soon | `warn` |
| `--danger` | Errors, destructive actions, overdue | `danger` |
| `--favorite-color` | Favorite markers | `favorite` |
| `--text-notice` | Notice text. A color, despite the prefix | `notice` |

### Chart series

Six distinct hues, tuned per theme. Use them for every chart except sleep stages. Assign in order, starting at `--series-1`, which follows the theme accent. Never use `--accent-2` or `--accent-3` to tell series apart.

| Token | Tailwind |
|---|---|
| `--series-1` | `series-1` |
| `--series-2` | `series-2` |
| `--series-3` | `series-3` |
| `--series-4` | `series-4` |
| `--series-5` | `series-5` |
| `--series-6` | `series-6` |
| `--series-fg` | `series-fg` |

`--series-fg` is not a series. It is the text or glyph color for anything drawn on a series fill, such as a call-to-action button or a checked box. It is `--bg-0`, so it is dark on the dark themes' bright fills and light on the light theme's darker fills.

### Domain palettes

Each has one meaning. Don't use them for anything else. See `EXCEPTIONS.md`.

**Sleep stages.** Sleep charts only.

| Token | Tailwind |
|---|---|
| `--stage-awake` | `stage-awake` |
| `--stage-rem` | `stage-rem` |
| `--stage-light` | `stage-light` |
| `--stage-deep` | `stage-deep` |
| `--stage-asleep` | `stage-asleep` |
| `--stage-restless` | `stage-restless` |
| `--stage-in-bed` | `stage-in-bed` |

**Muscle groups.** One identity color per group, for fitness UI.

| Token | Tailwind |
|---|---|
| `--muscle-chest` | `muscle-chest` |
| `--muscle-back` | `muscle-back` |
| `--muscle-legs` | `muscle-legs` |
| `--muscle-arms` | `muscle-arms` |
| `--muscle-shoulders` | `muscle-shoulders` |
| `--muscle-abs` | `muscle-abs` |
| `--muscle-other` | `muscle-other` |

**Node cards.** The user-chosen node colors, consumed by `pages/_node.scss`. Each has a lighter `-tinted` partner. No Tailwind utility.

`--node-color-1`, `--node-color-1-tinted`, `--node-color-2`, `--node-color-2-tinted`, `--node-color-3`, `--node-color-3-tinted`, `--node-color-4`, `--node-color-4-tinted`

## Typography

### Families

| Token | Value | Use it for | Tailwind |
|---|---|---|---|
| `--font-ui` | Inter, then the system sans-serif | All interface text, the default | `font-sans` |
| `--font-mono` | JetBrains Mono | Data, numbers, units, hints, meta lines, breadcrumbs, legends | `font-mono` |
| `--font-display` | Space Grotesk | Page titles, masthead, large stat values | `font-display` |

Inter is named first in `--font-ui` but is not loaded anywhere except the login page. Pages render in the system fallback (`-apple-system`, `system-ui`, `sans-serif`), and that is the intended look. Do not add an Inter font import.

### Type scale

Whole pixels only. Never use half-pixel sizes such as 10.5px or 13.5px, and never write a literal size. If the size you want is not listed, pick the nearest step.

| Token | Value | Use it for | Tailwind |
|---|---|---|---|
| `--text-2xs` | 10px | Stat labels, card hints, table headers, chart axes | `text-ds-2xs` |
| `--text-xs` | 11px | Uppercase labels, mono meta lines, chart legends | `text-ds-xs` |
| `--text-sm` | 12px | Buttons, mono values, table cells | `text-ds-sm` |
| `--text-base` | 13px | Inputs, dense row text, secondary body | `text-ds-base` |
| `--text-md` | 14px | Default page body | `text-ds-md` |
| `--text-lg` | 16px | Sub-section headings | `text-ds-lg` |
| `--text-xl` | 20px | Stat values, compact page titles | `text-ds-xl` |
| `--text-2xl` | 26px | Large stat and gauge values | `text-ds-2xl` |
| `--text-display-sm` | 36px | Large display numerals | `text-ds-display-sm` |
| `--text-display-md` | 44px | Page title | `text-ds-display-md` |
| `--text-display` | 64px | Homepage masthead | `text-ds-display` |

The standard hero title uses `--text-display-md` through `%bc-page-title` in `abstracts/_mixins.scss`, described in `COMPONENTS.md`. Extend the placeholder. Don't set that size yourself.

## Radius

Write radii as tokens. Literal values off the scale fail the check.

| Token | Value | Use it for | Tailwind |
|---|---|---|---|
| `--radius-2xs` | 2px | Swatches, thin markers | `rounded-2xs` |
| `--radius-xs` | 4px | Keyboard hints, small range buttons | `rounded-xs` |
| `--radius-sm` | 6px | Icon buttons, tabs | `rounded-sm` |
| `--radius-md` | 8px | Buttons, inputs, selects, homepage sections | `rounded-md` |
| `--radius` | 10px | Stat strips, segmented toggles | `rounded` |
| `--radius-lg` | 14px | Cards | `rounded-lg` |
| `--radius-xl` | 18px | Large section panels | `rounded-xl` |
| `--radius-pill` | 999px | Tags, badges, status chips, count badges | `rounded-pill` |

## Shadow

Values differ per theme. Use these instead of writing a shadow.

| Token | Use it for | Tailwind |
|---|---|---|
| `--shadow-sm` | Active segment of a toggle, list rows | `shadow-sm` |
| `--shadow-md` | Section panels, row hover | `shadow-md` |
| `--shadow-lg` | Menus, dropdown panels, toasts | `shadow-lg` |

## Motion

No Tailwind utilities. Write transitions in the stylesheet, as in `transition: color var(--t-fast) var(--ease-out)`.

| Token | Value | Use it for |
|---|---|---|
| `--ease-out` | `cubic-bezier(0.22, 1, 0.36, 1)` | Every transition |
| `--t-fast` | 120ms | Hover, press, color changes |
| `--t-base` | 180ms | Borders, shadows, small movement |
| `--t-slow` | 280ms | Progress and larger reveals |

## Spacing

There are no spacing tokens. See the spacing values in `PATTERNS.md`.

## Legacy tokens

Do not use these in new work. They exist for older code and are removed as it migrates.

| Tokens | Meaning | Use instead |
|---|---|---|
| `--body-bg` | Older body background | `--bg-0` |
| `--text5` | Older link-hover color | `--ok` |
| `--border-color`, `--hr-border-color` | Older generic borders | `--line-soft` |
| `--drill-progress-circle-full`, `--drill-progress-circle-partial` | Older drill progress colors | `--bg-3`, `--ok` |
| `--sidebar-color`, `--sidebar-active-color`, `--sidebar-hover-color`, `--sidebar-gradient-start`, `--sidebar-gradient-end` | Site sidebar only. The first three map to Tailwind `sidebar`, `sidebar-active`, `sidebar-hover` | Not for page content |

Two other legacy groups are not listed as tokens because they don't live in the theme files:

- The `--bc-*` bridge at `:root` in `components/_refined-topbar.scss` aliases shared tokens. Use the shared token.
- Tailwind's `form-bg`, `form-bg-focus` and `form-border` colors point at variables that no theme defines. Don't use them. Use the `.refined-input` primitive.
