# Components

Paths are under `bordercore/`. Templates and React share these CSS primitives, because the site compiles one global stylesheet from `static/scss/bordercore.scss`.

## Which one to use

Work down this list and stop at the first match:

1. A React component in `front-end/react/common/`.
2. A `.refined-*` class, a `.bc-*` class, or a mixin in `static/scss/components/_refined-*.scss`.
3. A rule in `PATTERNS.md`, written as page-private SCSS using tokens.

## Rules

- **The `.refined-*` primitives and `front-end/react/common/` are canonical.** Don't rename them.
- **Reference pages win.** When a reference page's control differs from a shared primitive, the reference page is the target and the shared primitive is what changes. Do not fork a private copy to get the reference look. Use the primitive as it is, and report the difference. Retuning a primitive changes many pages, so it needs the project owner's review.
- **When reference pages disagree with each other,** propose one version and ask. Don't pick silently.
- **Promote to shared only at two consumers.** Build a one-off as page-private SCSS. When a second page needs it, move it to a shared file and switch both pages.
- **Don't copy page-private controls** such as `.qs-review-btn`, `.drill-btn-huge` or `.mag-*` into new pages.

### Known differences

The shared button, inputs, selects, badges and tags were retuned to the exercise detail page. Pages still differ from the primitives in a few places, which stay page-private on purpose:

| Control | Where | Why it stays |
|---|---|---|
| `.drill-btn-huge` | Drill home | Oversized call to action, a variant of the button. The Resume link and New question button use `.refined-btn` |
| `.qs-review-btn` | Quantified self | Compact ledger-row action: 10px mono text, 4px 7px padding. Smaller than `.refined-btn`, so it stays a size variant (like `.ex-btn-sm`) rather than moving to the shared button |
| `.ex-btn-sm` | Exercise detail | Compact size on top of `.refined-btn`. The size is not shared yet |

Primary and ghost buttons follow the exercise detail page: primary is an accent-to-darker gradient with a soft glow and a brightness hover, ghost keeps the `--line-soft` border and default text with a `--bg-2` hover. Every button variant shows the same outline on keyboard focus.

Badges are 11px uppercase pills that keep their leading dot, which `.is-pulse` and `.is-pulse-urgent` animate, and the `.is-*` color modifiers. Tags are small pills with no gradient, including on hover.

## CSS primitives

### Buttons

Source: `components/_refined-components.scss`, and `components/_refined-page.scss` for the icon button.

```html
<button class="refined-btn primary">Save</button>
<button class="refined-btn ghost">Cancel</button>
```

| Class | Use |
|---|---|
| `.refined-btn` | Default button. Use for any new button |
| `.primary` | The one main action in a region |
| `.ghost` | Quiet action: transparent fill, soft border |
| `.danger`, `.success`, `.warning` | Outlined state actions |
| `.refined-btn-icon` | Small icon inside a button |
| `.kbd` | Keyboard hint inside a button |
| `.refined-icon-btn` | 32px square icon-only button. Give it an `aria-label` |

### Form controls

Sources: `components/_refined-components.scss`, `components/_refined-modal.scss`.

| Class or mixin | Use |
|---|---|
| `.refined-input` | Text input |
| `@mixin refined-input-surface` | Input surface for a custom input. Owns border, background, focus ring and placeholder |
| `@mixin refined-search-input($width: 240px)` | Page-header search: wrapper with icon and input |
| `.refined-select-wrap` containing `.refined-select` | Select. The wrapper draws the chevron |
| `@mixin refined-select-chevron($inset: 14px, $room: 36px)` | Chevron for a select styled outside `.refined-select`. Removes the browser's arrow, draws the chevron `$inset` from the right edge and reserves `$room` of right padding |
| `.refined-seg` containing `button` and `button.active` | Segmented toggle |
| `.refined-field` containing `label` and a control | Label and control stack, on pages and in modals. Use `.optional` inside the label |
| `.refined-row-2` | Two fields side by side |
| `.refined-input-group` | Input with an attached button |
| `.refined-toggle-row`, `.refined-toggle` | Row of labeled switches |
| `.refined-file` | File-picker row |

### Tags, badges, chips

| Class or mixin | Use |
|---|---|
| `.refined-tag`, `@mixin refined-tag-chip` | Tag chip |
| `.refined-badge` plus one of `.is-danger`, `.is-warn`, `.is-accent`, `.is-cyan`, `.is-muted`, optionally `.is-pulse` or `.is-pulse-urgent` | Uppercase pill with a dot for priority or status |
| `.refined-status-chip` plus `.ok`, `.warn`, `.broken` or `.never` | Small mono status pill |
| `.refined-count-badge` | Mono count, usually in a side nav item |

### Cards and surfaces

| Class or mixin | Use |
|---|---|
| `@mixin refined-card` | The standard card. Include it on a page-private class. You own the inner layout |
| `@mixin refined-card-hover` | Add for interactive cards: accent border, halo, 1px lift |
| `@mixin refined-card-glow(...)` | Two-corner radial glow for one hero card. Include after `refined-card` |
| `@mixin refined-row-card` | Card-style list row, with hover |
| `.refined-section` | Large padded section panel |

### Page shell and headings

Source: `components/_refined-page.scss`. See `PATTERNS.md` for the left-inset rule, which `.refined-page-shell` needs an override to meet.

| Class or mixin | Use |
|---|---|
| `.refined-page-shell` | Outer page wrapper with radial wash |
| `.refined-page-header` | Title block |
| `.refined-page-grid`, `.refined-page-sidebar`, `.refined-page-main` | 280px sidebar and main column. Main is capped at 640px, for form pages |
| `.refined-page-actions` | Page-level button row |
| `.refined-section-title` | Uppercase panel heading |
| `.refined-meta-strip` containing `.meta-item`, `.meta-label`, `.meta-value` | Mono metadata row under a title |
| `%bc-page-title`, `.bc-page-title` | Standard 44px gradient hero title, from `abstracts/_mixins.scss`. Wrap only the title text |
| `%bc-page-title-typography` | The same type without the gradient, when a title colors its own segments |
| `.refined-breadcrumb-h1` containing `.dim`, `.sep`, `.current` | Segmented 36px breadcrumb title |
| `@mixin refined-page-head-bordered` | Hairline rule and spacing under the page head |
| `@mixin refined-page-sub($margin: 0 0 24px)` | Muted line under a title. Use `<span class="count">` for numbers |

### Side navigation

Prefer the `SideItem` React component. In markup: `.refined-side-nav`, `.refined-side-group` (with an `h3`), and `.refined-side-item` with `.active`, `.label`, `.text`, `.swatch`. `.swatch` reads its color from `--swatch-color`, which `SideItem` sets from its `swatchColor` prop.

### Modals

Source: `components/_refined-modal.scss`. Render with `createPortal(..., document.body)`, so the selectors live at root scope. Don't nest them under a page class.

Structure: `.refined-modal-scrim`, then `.refined-modal` containing `.refined-modal-close`, `.refined-modal-title`, `.refined-modal-lead`, fields, and `.refined-modal-actions`.

- Add `.compact` to `.refined-modal-actions` for a right-aligned cancel-and-confirm pair.
- Width variants: `.refined-modal--wide`, `.refined-modal--tag-manage`, `.refined-modal--viewer`.

### Menus

Source: `components/_refined-menu.scss`. For new code use `.bc-menu`, `.bc-menu-item` (add `.danger` for destructive items), `.bc-menu-icon`, `.bc-menu-sep`.

### Not for reuse

- `.refined-tb*` in `_refined-topbar.scss` is the site's top bar.
- `.fitness-summary*`, `.fitness-card*` and `.fitness-chip` in `_refined-fitness-summary.scss` belong to the fitness page, despite the file name.

## React components

All in `front-end/react/common/`.

| Component | Use |
|---|---|
| `SideItem` | Side navigation row, with optional count, swatch and icon |
| `ToggleSwitch` | On/off switch that also submits a hidden form value |
| `RefinedDatePicker` | Date picker |
| `TagsInput` | Tag entry with suggestions |
| `SelectValue` | Searchable select with suggestions |
| `ObjectSelectModal` | Modal for searching for an object and selecting it |
| `DropDownMenu` | Action menu with links or a custom dropdown |
| `Popover` | Floating panel anchored to a trigger |
| `Toast` | Transient notifications |
| `Spinner` | Accent-colored loading indicator, `sm` or `md` |
| `Card` | Renders the older `.card` markup. Existing pages use it. On new refined pages use `@mixin refined-card` instead |
| `ImageLightbox` | Full-screen image view |
| `BackReferences` | Back-references list |
| `RelatedTags` | Related tags list |
| `relatedObjects/RelatedObjects` | Complete related-objects card, including data and add modal |
| `relatedObjects/RelatedObjectsCard` | The presentational list inside it |
| `relatedObjects/useRelatedObjects` | Data hook for related objects |
| `hooks/useFocusOnCtrlK` | Focus an input on Ctrl-K or Cmd-K |
| `hooks/useLiveChannel` | Django Channels WebSocket with reconnect |
| `SidebarMenu`, `Weather` | Site chrome. Not for page content |
| `SqlEditor`, `PythonConsole` | Specialized editors |

Pass extra classes through a component's `className` prop. Don't wrap a shared component in order to restyle it.

## Legacy: not for new work

These rules remain for older templates and are deleted as their last consumers migrate. Never start something new with them.

| File | Contains | Use instead |
|---|---|---|
| `components/_buttons.scss` | `.btn`, `.btn-primary`. Used by the 403/404/500 pages and `music/index.html` | `.refined-btn` |
| `components/_cards.scss` | `.card.dashboard-card`. Used by the metrics and reminder detail pages | `@mixin refined-card` |
| `components/_forms.scss` | `.form-control`, `.form-error` and the global `.tag` pill | `.refined-input`, `.refined-select`, `.refined-field` |
| `components/_tables.scss` | `.table`, `.table-responsive`, `.data-table`, `.data-grid` family | A page-scoped table, as described in `PATTERNS.md`. There is no shared refined table yet |

One rule in `_forms.scss` stays in use: `.toggle-switch` styles the canonical `ToggleSwitch` component. Use the component, not the class.
