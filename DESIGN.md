# Bordercore design

Start here for any UI work: creating, restyling or reviewing a page or component, in Django templates, React, SCSS or CSS. This file gives the principles and sends you to the spec you need. Read the specs it names before writing code.

## Where to go next

| You need to | Read |
|---|---|
| Follow the steps for building, restyling or reviewing UI, and verify the result | `design/WORKFLOW.md` (always) |
| Pick a color, font, type size, radius, shadow or duration | `design/TOKENS.md` |
| Find a button, input, modal, menu, badge or other existing piece | `design/COMPONENTS.md` |
| Lay out a page: shell, rail, header, cards, labels, tables, charts | `design/PATTERNS.md` |
| Understand a deliberate deviation, or ask for one | `design/EXCEPTIONS.md` |

## Principles

1. **Dense and quiet.** This is a personal tool used at a desk. Most text is 10–14px. Pages show a lot at once and avoid big empty cards.
2. **Every color comes from a theme token.** The site has six themes: `dark`, `light`, `purple`, `cyberpunk`, `nebula`, `cobalt-abyss`. Each is selected by the `color-mode` attribute on `<html>`. A hard-coded color looks wrong in the other five.
3. **Three typefaces, each with one job.** The interface font (`--font-ui`) for interface text. It names Inter first, but Inter is not loaded site-wide, so pages render in the system fallback. That is the intended look. JetBrains Mono (`--font-mono`) for data, numbers, units, hints and meta lines. Space Grotesk (`--font-display`) for page titles and large values.
4. **Small uppercase labels organize the page.** Section and card headings are 10–11px, weight 500–600, uppercase, letter-spaced 0.1–0.18em, in a muted color. Hierarchy comes from these labels and from spacing, not from large headings.
5. **Depth comes from surfaces and lines.** Layer the `--bg-0` to `--bg-4` ramp and separate with `--line`, `--line-soft` and `--hairline`. Shadows are subtle.
6. **Accent is scarce.** Use it for the active state, focus, the primary action and the one value that matters. Glows appear on interaction or on a single hero element, never everywhere.
7. **Everything stays visible.** Metadata sits in an always-visible left rail, never behind a click.
8. **Motion is short.** Use 120–180ms with `--ease-out` for interactions, and honor `prefers-reduced-motion`.
9. **Reuse before inventing.** Use a shared component or primitive if one exists. Promote a new one only when a second page needs it.

## The four reference pages

These pages define the target. When this documentation is silent, do what they do.

| Page | Root class | Styles | Why it is the standard |
|---|---|---|---|
| `/` | `.homepage-magazine` | `bordercore/static/scss/pages/_homepage.scss` | Editorial composition: a full-bleed hero with a Space Grotesk masthead, then sections with a colored kicker strip. Each section gets its accent from one local variable. |
| `/fitness/<uuid>/` | `.exercise-detail-app` | `bordercore/static/scss/pages/_exercise-detail-refined.scss` | The model for detail pages: gradient hero title, a 300px left column beside a fluid main column, `refined-card` cards with uppercase headings, and a compact stat strip. Its buttons are the shared `.refined-btn`. |
| `/drill/` | `.drill-app` | `bordercore/static/scss/pages/_drill-refined.scss` | The model for dashboards: a 240px rail with `--rail-head` labels, a hero action card with a two-corner glow, and a progress ring. |
| `/quantified-self/` | `.qs-page` | `bordercore/front-end/react/quantified-self/quantified-self.css` | The model for data density: gauges, range controls, mono status lines, compact tables and hand-built SVG charts. |

Copy their structure, density and proportions, then express the values with shared tokens:

- **They predate the shared tokens.** They still contain private aliases (`--ex-*`, `--bc-*`, `--qs-*`) and some off-scale sizes, all tracked in the baseline. Write `var(--ease-out)`, not `var(--ex-ease-out)`.
- **Never copy color from quantified-self.** Its private palette is being replaced. Charts use `--series-*`, as described in `design/PATTERNS.md`.
- **Other pages are not references.** Many predate this system. Copy conventions from a neighbor if you must, but take visual decisions only from these four pages and the specs.

## Hard rules

Checks enforce the first group. The rest depend on you.

Enforced by `bin/check_design.py`:

- No literal colors: hex, `rgb()`, `hsl()`, `oklch()` and the like, including Tailwind arbitrary values such as `bg-[#fff]`.
- No literal `font-family`.
- No private custom property that renames a shared font, easing, duration or radius.
- No `font-size` or `border-radius` off the scale.

Enforced by `bordercore/tests/test_general.py::test_html`:

- No inline `style={...}` in React and no `style` attribute in templates. See `design/PATTERNS.md` for the one allowed escape.

Not enforced, still required:

- Scope every page selector under a page root class.
- Bootstrap CSS is not bundled. Never rely on a Bootstrap class without finding its rule in `bordercore/static/scss/`.
- Metadata goes in the left rail.
- Do not restyle a page as a side effect of unrelated work.
- Check the result in more than one theme.

## Scope

The system codifies the existing look. It is not a redesign. Lumen lessons, the login page and the constellation viewer have their own palettes on purpose, as listed in `design/EXCEPTIONS.md`.
