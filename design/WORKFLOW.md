# UI workflow

Steps for building, restyling or reviewing UI. Run commands from the repository root unless a step says otherwise.

## Building or restyling

1. **Read.** `DESIGN.md`, then `TOKENS.md`, `COMPONENTS.md` and `PATTERNS.md`.
2. **Open the closest reference page's styles.** Use a detail page for detail work, a dashboard for overviews, quantified-self for data density. `DESIGN.md` lists them.
3. **Inventory what exists.** List the controls you need and match each one to `COMPONENTS.md`. Only write page-private SCSS for what's left.
4. **Build with tokens.** Every color, font, type size, radius, shadow and duration comes from `TOKENS.md`. Nest every selector under the page root class.
5. **Handle every state.** Hover, focus, disabled, empty and loading, as in `PATTERNS.md`.
6. **Verify,** as below.

Keep restyling out of unrelated changes. When touching an old page for another reason, leave its look alone.

## Migrating an existing page

Pages move to the system in batches, each lowering the baseline. Replace private aliases with shared tokens:

| Private | Shared |
|---|---|
| `--ex-ease-out`, `--bc-ease-out`, `--qs-ease` | `--ease-out` |
| `--ex-t-fast`, `--bc-t-fast` | `--t-fast` |
| `--ex-t-base`, `--bc-t-base` | `--t-base` |
| `--bc-t-slow` | `--t-slow` |
| `--ex-font-display`, `--bc-font-display`, `--qs-display` | `--font-display` |
| `--qs-mono`, `--bc-font-mono` | `--font-mono` |
| `--bc-font-sans` | `--font-ui` |
| `--ex-radius-sm`, `--bc-radius-sm` | `--radius-sm` |
| `--bc-radius-xs` | `--radius-xs` |
| `--bc-radius-pill` | `--radius-pill` |
| `--qs-purple`, `--qs-cyan`, `--qs-pink` in charts | `--series-1`, `--series-2`, `--series-3` |

Check that the values match before swapping, and leave an alias alone if they differ. A change that was meant to be invisible must stay invisible.

## Verifying

Do all of these, and report anything you could not verify.

1. **Design checks.** `.venv/bin/python3 bin/check_design.py` exits 0.
2. **Inline styles.** `BORDERCORE_HOME=<repo>/bordercore .venv/bin/python3 -m pytest bordercore/tests/test_general.py::test_html`. Without `BORDERCORE_HOME` this test skips, and CI excludes it.
3. **From `bordercore/`:** `npx stylelint <changed scss files>`, `npm run lint:react`, `npm run typecheck`, and `npm test` when React changed.
4. **Build.** From `bordercore/`, `npm run vite:build` compiles the SCSS and catches errors the checks can't.
5. **Look at it.** Run `.venv/bin/python3 manage.py runserver` and, from `bordercore/`, `npm run vite:dev`, then open the page.
   - Check `dark`, `light` and `cyberpunk`. Check all six themes if you changed colors or tokens.
   - To preview a theme without saving it, run `document.documentElement.setAttribute("color-mode", "light")` in the browser console. Don't change the saved preference.
   - Compare the page side by side with a reference page.
   - Resize below the collapse width.
6. **For changes meant to be invisible,** take before and after screenshots under `dark`, `light` and `cyberpunk`. They should match.
7. **For visible changes to existing pages,** get the project owner's review before rolling out.

**The local database and S3 buckets are production.** Looking at a page is fine. Never submit a form, click save or delete, upload a real file, or run a write to see whether something works. Use mocks and tests for write paths.

## When the design check fails

`bin/check_design.py` scans:

- `.scss`, `.css`, `.tsx`, `.ts` and `.jsx` under `bordercore/front-end/`, except `*.test.ts` and `*.test.tsx`.
- `.scss` and `.css` under `bordercore/static/scss/`, except `themes/` and `vendors/`. A new directory there is covered automatically.
- `<style>` blocks in `.html` files under `bordercore/templates/` and any app-level `templates/` folder.

`design/violations-baseline.json` records how many violations each existing file may have. A new file gets none.

The commit hook runs `bin/check_design.py --staged`, which checks the staged contents of those files, the staged baseline and the staged token files, so unstaged work can't block a commit. CI and a plain run check the working tree.

| Rule | Means | Fix |
|---|---|---|
| `color-literal` | Hex, `rgb()`, `hsl()`, `oklch()` or similar, including in a `var()` fallback, a `$` variable or mixin argument, an SVG color attribute, a JavaScript string, or Tailwind such as `bg-[#fff]`, `[color:red]` or `bg-red-500` | Use a token. Tint with `color-mix`. In React use a themed Tailwind utility |
| `font-literal` | A `font-family` or `font` value other than the three shared fonts, or a font name in a custom property, `$` variable, mixin argument or `font-[...]` | Use `--font-ui`, `--font-mono` or `--font-display` |
| `private-alias` | A custom property that renames a shared font, easing, duration or radius, such as `--xy-font-display`, `--my-card-radius` or `--xy-ease` | Delete it and use the shared token. Page-private properties for genuinely page-specific values are fine |
| `off-scale-font-size` | A `px`, `rem` or `em` size not in the type scale at 16px per rem, or a `calc()`, `clamp()`, `min()` or `max()` with no token | Use the nearest `--text-*` step |
| `off-scale-radius` | A `px`, `rem` or `em` radius not in the scale, or a size function with no token | Use a `--radius*` token |
| `inline-style` | `style={...}` in React | Use a class. See `PATTERNS.md` for the `// must remain inline` escape |
| `style-tag` | A `<style>` element in React | Move the rules to a stylesheet |
| `native-select-arrow` | A rule gives a `select` a border or background but keeps the browser's arrow, which hugs the right border and ignores padding | Use `.refined-select`, or `@include refined-select-chevron` in the same rule. In plain CSS, set `appearance: none` and draw the chevron there |

Other messages:

- `... baseline allows N`: you added a violation. Fix it. **Never raise the baseline, and never edit it by hand to get past a failure.** Moving a violation to another file counts as adding one there.
- `... dropped from N to M; run --update-baseline`: you removed violations, which is good. Run `.venv/bin/python3 bin/check_design.py --update-baseline` and commit the baseline in the same change, so the count can't creep back. The flag only lowers counts.
- `... not defined in theme(s) ...`: a token is missing from a theme. Add it there or give it a `:root` fallback.
- `... differ by only N degrees`: two `--series-*` hues in a theme are too close.
- `... missing from TOKENS.md` or `... not declared in themes/*.scss`: update `TOKENS.md` or the theme files so they match.
- `... rose from ...`, `... was added to the baseline` or `... added to Excluded paths ...`, each `relative to <ref>`: `--compare-to <ref>` found that the baseline or excluded list was loosened since that commit. Undo the change and fix the violation.

Never bypass the hook with `--no-verify`.

CI runs `bin/check_design.py --compare-to HEAD~1`, which fails if any baseline count rises, any entry is added, or the excluded list grows relative to the previous commit. A deliberate re-baseline, for example after widening the checker, needs `[design-baseline-override]` in the HEAD commit message. **Only the project owner may authorize that marker. Agents must not add it on their own.**

Passing the check doesn't prove the design is right. It can't see spacing, layout, misuse of a token, named colors in SCSS or CSS (such as `color: red`), or a size held in a page-private variable. The rules still apply to those.

## Reviewing UI

Check for each of these:

- Uses shared components instead of a private copy.
- Colors, type, radii, shadows and motion come from tokens.
- Selectors are nested under a page root, with a prefix no other page uses.
- Left edge aligns with the breadcrumb, metadata is in the rail, and labels follow `PATTERNS.md`.
- Charts use `--series-*`, and `--stage-*` only for sleep.
- Hover, focus, disabled, empty and loading states exist.
- It holds up in light and dark themes, and reads as belonging next to a reference page.
- The baseline went down or stayed the same, and no exception was added without approval.

## Requesting an exception

Exceptions are for genuinely intentional deviations, such as a fixed brand palette. Convenience doesn't qualify.

1. Stop and ask the project owner. Don't add an exception on your own.
2. Say what it covers, why the system can't serve it, and how a reader can recognize it in the code.
3. Once approved, add it to `design/EXCEPTIONS.md` with those three points:
   - To exclude a file from scanning, add a bullet with its backticked repository-relative path under `## Excluded paths`. The checker reads that section and matches exact file paths, so one bullet excludes one file. A directory bullet excludes nothing.
   - Otherwise, add it under `## Exceptions not enforced by path`.
