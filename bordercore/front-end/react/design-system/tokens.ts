// The shared design tokens the reference page renders. Keep in step with
// design/TOKENS.md and static/scss/themes/*.scss: bin/check_design.py fails
// when a declared token is missing here. The swatch, type, radius, shadow and
// motion classes for these names are generated in static/scss/pages/_design-system.scss.

export interface Token {
  name: string;
  use: string;
}

export interface TokenGroup {
  id: string;
  title: string;
  note?: string;
  tokens: Token[];
}

export const colorGroups: TokenGroup[] = [
  {
    id: "surfaces",
    title: "Surfaces",
    tokens: [
      { name: "--bg-0", use: "Page background, the deepest layer" },
      { name: "--bg-1", use: "Rails, section panels, quiet containers" },
      { name: "--bg-2", use: "Cards, inputs" },
      { name: "--bg-3", use: "Raised controls, active segment" },
      { name: "--bg-4", use: "Hover on raised controls" },
    ],
  },
  {
    id: "text",
    title: "Text",
    tokens: [
      { name: "--fg-0", use: "Titles and the most important values" },
      { name: "--fg-1", use: "Default body text" },
      { name: "--fg-2", use: "Secondary text, field labels" },
      { name: "--fg-3", use: "Uppercase card labels, muted text" },
      { name: "--fg-4", use: "Faintest text: hints, units" },
    ],
  },
  {
    id: "lines",
    title: "Lines",
    tokens: [
      { name: "--line", use: "Control borders and strong dividers" },
      { name: "--line-soft", use: "Card borders and table rows" },
      { name: "--hairline", use: "Barely visible separators" },
    ],
  },
  {
    id: "accent",
    title: "Accent",
    tokens: [
      { name: "--accent", use: "Active state, focus, primary action" },
      { name: "--accent-soft", use: "Translucent fill behind active items" },
      { name: "--accent-glow", use: "Focus rings and glows" },
      { name: "--accent-fg", use: "Text on a solid accent fill" },
      { name: "--accent-2", use: "Middle stop of the hero title gradient" },
      { name: "--accent-3", use: "Decorative secondary accent" },
      { name: "--accent-4", use: "Third stop of the hero gradient" },
      { name: "--accent-bookmark", use: "Per-theme blue behind rail labels" },
      { name: "--accent-cyan", use: "Cool secondary glow" },
      { name: "--rail-head", use: "Uppercase labels inside a left rail" },
    ],
  },
  {
    id: "state",
    title: "State",
    tokens: [
      { name: "--ok", use: "Success, on track" },
      { name: "--warn", use: "Warning, due soon" },
      { name: "--danger", use: "Errors, destructive actions, overdue" },
      { name: "--favorite-color", use: "Favorite markers" },
      { name: "--text-notice", use: "Notice text" },
    ],
  },
  {
    id: "series",
    title: "Chart series",
    note: "Assign in order, starting at --series-1. Use for every chart except sleep stages.",
    tokens: [
      { name: "--series-1", use: "Follows the theme accent" },
      { name: "--series-2", use: "Second series" },
      { name: "--series-3", use: "Third series" },
      { name: "--series-4", use: "Fourth series" },
      { name: "--series-5", use: "Fifth series" },
      { name: "--series-6", use: "Sixth series" },
      { name: "--series-fg", use: "Text or glyph drawn on a series fill" },
    ],
  },
  {
    id: "stages",
    title: "Sleep stages",
    note: "Sleep charts only.",
    tokens: [
      { name: "--stage-awake", use: "Awake" },
      { name: "--stage-rem", use: "REM" },
      { name: "--stage-light", use: "Light sleep" },
      { name: "--stage-deep", use: "Deep sleep" },
      { name: "--stage-asleep", use: "Asleep, no stage detail" },
      { name: "--stage-restless", use: "Restless" },
      { name: "--stage-in-bed", use: "In bed" },
    ],
  },
  {
    id: "muscles",
    title: "Muscle groups",
    note: "One identity color per group, for fitness UI.",
    tokens: [
      { name: "--muscle-chest", use: "Chest" },
      { name: "--muscle-back", use: "Back" },
      { name: "--muscle-legs", use: "Legs" },
      { name: "--muscle-arms", use: "Arms" },
      { name: "--muscle-shoulders", use: "Shoulders" },
      { name: "--muscle-abs", use: "Abs" },
      { name: "--muscle-other", use: "Other" },
    ],
  },
  {
    id: "nodes",
    title: "Node cards",
    note: "User-chosen node colors, each with a lighter tinted partner.",
    tokens: [
      { name: "--node-color-1", use: "Node color 1" },
      { name: "--node-color-1-tinted", use: "Node color 1, tinted" },
      { name: "--node-color-2", use: "Node color 2" },
      { name: "--node-color-2-tinted", use: "Node color 2, tinted" },
      { name: "--node-color-3", use: "Node color 3" },
      { name: "--node-color-3-tinted", use: "Node color 3, tinted" },
      { name: "--node-color-4", use: "Node color 4" },
      { name: "--node-color-4-tinted", use: "Node color 4, tinted" },
    ],
  },
  {
    id: "legacy",
    title: "Legacy colors",
    note: "Not for new work. Shown so every declared token is visible.",
    tokens: [
      { name: "--body-bg", use: "Use --bg-0" },
      { name: "--text5", use: "Use --ok" },
      { name: "--border-color", use: "Use --line-soft" },
      { name: "--hr-border-color", use: "Use --line-soft" },
      { name: "--drill-progress-circle-full", use: "Use --bg-3" },
      { name: "--drill-progress-circle-partial", use: "Use --ok" },
      { name: "--sidebar-color", use: "Site sidebar only" },
      { name: "--sidebar-active-color", use: "Site sidebar only" },
      { name: "--sidebar-hover-color", use: "Site sidebar only" },
      { name: "--sidebar-gradient-start", use: "Site sidebar only" },
      { name: "--sidebar-gradient-end", use: "Site sidebar only" },
    ],
  },
];

export const colorTokens: Token[] = colorGroups.flatMap(group => group.tokens);

/** The accent hue is a bare number, so it has no swatch. */
export const hueToken: Token = {
  name: "--accent-h",
  use: "Accent hue in degrees. Use only inside oklch() in theme files",
};

export const fontTokens: Token[] = [
  { name: "--font-ui", use: "Inter. All interface text" },
  { name: "--font-mono", use: "JetBrains Mono. Data, numbers, units, hints" },
  { name: "--font-display", use: "Space Grotesk. Page titles, large values" },
];

export interface ScaleToken extends Token {
  value: string;
}

export const typeScale: ScaleToken[] = [
  { name: "--text-2xs", value: "10px", use: "Stat labels, table headers, chart axes" },
  { name: "--text-xs", value: "11px", use: "Uppercase labels, mono meta lines" },
  { name: "--text-sm", value: "12px", use: "Buttons, mono values, table cells" },
  { name: "--text-base", value: "13px", use: "Inputs, dense row text" },
  { name: "--text-md", value: "14px", use: "Default page body" },
  { name: "--text-lg", value: "16px", use: "Sub-section headings" },
  { name: "--text-xl", value: "20px", use: "Stat values, compact titles" },
  { name: "--text-2xl", value: "26px", use: "Large stat and gauge values" },
  { name: "--text-display-sm", value: "36px", use: "Large display numerals" },
  { name: "--text-display-md", value: "44px", use: "Page title" },
  { name: "--text-display", value: "64px", use: "Homepage masthead" },
];

export const radii: ScaleToken[] = [
  { name: "--radius-2xs", value: "2px", use: "Swatches, thin markers" },
  { name: "--radius-xs", value: "4px", use: "Keyboard hints, small range buttons" },
  { name: "--radius-sm", value: "6px", use: "Icon buttons, tabs" },
  { name: "--radius-md", value: "8px", use: "Buttons, inputs, selects, homepage sections" },
  { name: "--radius", value: "10px", use: "Stat strips, segmented toggles" },
  { name: "--radius-lg", value: "14px", use: "Cards" },
  { name: "--radius-xl", value: "18px", use: "Large section panels" },
  { name: "--radius-pill", value: "999px", use: "Tags, badges, status chips" },
];

export const shadows: Token[] = [
  { name: "--shadow-sm", use: "Active segment of a toggle, list rows" },
  { name: "--shadow-md", use: "Section panels, row hover" },
  { name: "--shadow-lg", use: "Menus, dropdown panels, toasts" },
];

export const motion: ScaleToken[] = [
  { name: "--t-fast", value: "120ms", use: "Hover, press, color changes" },
  { name: "--t-base", value: "180ms", use: "Borders, shadows, small movement" },
  { name: "--t-slow", value: "280ms", use: "Progress and larger reveals" },
];

export const easing: ScaleToken = {
  name: "--ease-out",
  value: "cubic-bezier(0.22, 1, 0.36, 1)",
  use: "Every transition",
};

/** Class suffix for a token: "--bg-0" becomes "bg-0". */
export const classKey = (token: Token): string => token.name.slice(2);
