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

- **Their private properties are page-local.** Names such as `--qs-tone` or `--ex-elev-2` hold page-specific values built from shared tokens. Don't copy them. Write `var(--ease-out)` and the other shared tokens directly.
- **Some literal colors remain in these pages,** recorded in `design/violations-baseline.json`. Don't copy them. Charts use `--series-*`, as described in `design/PATTERNS.md`.
- **Other pages are not references.** Many predate this system. Copy conventions from a neighbor if you must, but take visual decisions only from these four pages and the specs.

## Hard rules

Checks enforce the first group. The rest depend on you.

Enforced by `bin/check_design.py`, across SCSS, CSS, `.tsx`, `.ts`, `.jsx` and `<style>` blocks in Django templates. `design/WORKFLOW.md` lists exactly what it scans:

- No literal colors: hex, `rgb()`, `hsl()`, `oklch()` and the like, including in `var()` fallbacks, SCSS `$` variables, mixin arguments, SVG color attributes, JavaScript strings, Tailwind arbitrary values such as `bg-[#fff]` or `[color:red]`, and Tailwind default-palette utilities such as `bg-red-500`.
- `font-family` may only be `--font-ui`, `--font-mono`, `--font-display` or a CSS-wide keyword. Font names are also rejected in custom properties, `$` variables, mixin arguments and Tailwind arbitrary values.
- No private custom property that renames a shared font, easing, duration or radius.
- No `font-size` or `border-radius` off the scale, in `px`, `rem` or `em` at 16px per rem. `calc()`, `clamp()`, `min()` and `max()` must contain a token.
- No inline `style={...}` and no `<style>` element in React. See `design/PATTERNS.md` for the one escape, which covers `style={...}` only.
- No restyled `select` that keeps the browser's arrow. A rule that gives a select a border or background must also remove the arrow and draw the shared chevron.

Enforced by `bordercore/tests/test_general.py::test_html`:

- No `style` attribute in templates.

The checks can't see everything. Named colors in SCSS and CSS (`color: red`), a size held in a page-private variable, and misuse of a token still depend on you.

Not enforced, still required:

- Scope every page selector under a page root class.
- Bootstrap CSS is not bundled. Never rely on a Bootstrap class without finding its rule in `bordercore/static/scss/`.
- Metadata goes in the left rail.
- Do not restyle a page as a side effect of unrelated work.
- Check the result in more than one theme.

## Scope

The system codifies the existing look. It is not a redesign. Lumen lessons, the login page and the constellation viewer have their own palettes on purpose, as listed in `design/EXCEPTIONS.md`.
