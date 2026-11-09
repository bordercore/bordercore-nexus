import React, { useEffect, useRef, useState } from "react";
import SideItem from "../common/SideItem";
import Spinner from "../common/Spinner";
import ToggleSwitch from "../common/ToggleSwitch";
import {
  classKey,
  colorGroups,
  easing,
  fontTokens,
  hueToken,
  motion,
  radii,
  shadows,
  typeScale,
  type ScaleToken,
  type Token,
} from "./tokens";

interface Theme {
  id: string;
  name: string;
}

interface DesignSystemPageProps {
  themes: Theme[];
  currentTheme: string;
}

const INTER_URL = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap";

const seriesTokens = colorGroups.find(group => group.id === "series")?.tokens ?? [];

interface MapRow {
  from: string;
  count: number;
  to: string;
  note?: string;
}

// Counts are declarations in static/scss (font-size, the size in a font
// shorthand, and border-radius lengths). React-side CSS files are not counted.
const fontMapping: MapRow[] = [
  { from: "9px", count: 13, to: "10px" },
  { from: "9.5px", count: 6, to: "10px" },
  { from: "10.5px", count: 17, to: "11px or 10px" },
  { from: "11.5px", count: 9, to: "12px or 11px" },
  { from: "12.5px", count: 20, to: "13px or 12px" },
  { from: "13.5px", count: 31, to: "14px or 13px", note: "Form controls use this" },
  { from: "14.5px", count: 3, to: "14px" },
  { from: "15px", count: 12, to: "16px or 14px" },
  { from: "17px", count: 4, to: "16px" },
  { from: "18px", count: 14, to: "16px or 20px" },
  { from: "19px", count: 0, to: "20px", note: "Unused in SCSS now" },
  { from: "22px", count: 15, to: "20px or 26px" },
  { from: "24px", count: 7, to: "26px or 20px" },
  { from: "28px", count: 3, to: "26px" },
  { from: "32px", count: 5, to: "36px or 26px" },
  { from: "34px", count: 2, to: "36px" },
  { from: "38px", count: 2, to: "36px" },
  { from: "44px", count: 3, to: "36px or 64px", note: "Includes the page title" },
];

const radiusMapping: MapRow[] = [
  { from: "3px", count: 21, to: "2px or 4px" },
  { from: "5px", count: 8, to: "4px or 6px" },
  { from: "7px", count: 1, to: "6px or 8px" },
  { from: "12px", count: 8, to: "10px or 14px" },
  { from: "20px", count: 2, to: "18px" },
  { from: "99px, 9999px", count: 7, to: "pill (999px)" },
];

const spacingCounts: { value: string; count: number }[] = [
  { value: "10px", count: 71 },
  { value: "8px", count: 57 },
  { value: "12px", count: 54 },
  { value: "6px", count: 53 },
  { value: "16px", count: 38 },
  { value: "14px", count: 37 },
  { value: "4px", count: 28 },
  { value: "24px", count: 23 },
  { value: "2px", count: 21 },
  { value: "20px", count: 19 },
  { value: "18px", count: 15 },
];

const aliasStacks: { name: string; where: string; value: string }[] = [
  {
    name: "--font-display",
    where: "Shared token",
    value: '"Space Grotesk", var(--font-ui)',
  },
  {
    name: "--ex-font-display",
    where: "Exercise detail",
    value: '"Space Grotesk", "Inter", -apple-system, "Segoe UI", sans-serif',
  },
  {
    name: "--bc-font-display",
    where: "Tag curator and login",
    value: '"Space Grotesk", "Inter", -apple-system, "Segoe UI", sans-serif',
  },
  {
    name: "--bc-font-display",
    where: "Topbar",
    value: '"Space Grotesk", -apple-system, "Segoe UI", sans-serif',
  },
  {
    name: "--bcc-font-display",
    where: "Bookshelf card catalog",
    value: '"Space Grotesk", "Inter", -apple-system, "Segoe UI", sans-serif',
  },
];

function MappingTable({ rows, unit }: { rows: MapRow[]; unit: string }) {
  return (
    <table className="ds-table">
      <thead>
        <tr>
          <th>Current {unit}</th>
          <th>Uses</th>
          <th>Proposed</th>
          <th>Note</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(row => (
          <tr key={row.from}>
            <td>{row.from}</td>
            <td>{row.count}</td>
            <td>{row.to}</td>
            <td>{row.note}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Compare({
  label,
  current,
  proposed,
}: {
  label: string;
  current: React.ReactNode;
  proposed: React.ReactNode;
}) {
  return (
    <div className="ds-compare">
      <span className="ds-compare__label">{label}</span>
      <div className="ds-compare__cell">{current}</div>
      <div className="ds-compare__cell">{proposed}</div>
    </div>
  );
}

function Section({
  title,
  note,
  children,
}: {
  title: string;
  note?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="ds-page__section">
      <h2 className="refined-section-title">{title}</h2>
      {note && <p className="ds-page__note">{note}</p>}
      {children}
    </section>
  );
}

function ScaleRow({ token, children }: { token: ScaleToken; children: React.ReactNode }) {
  return (
    <div className="ds-row">
      <span className="ds-row__name">{token.name}</span>
      <span className="ds-row__value">{token.value}</span>
      <div>{children}</div>
    </div>
  );
}

function TokenRow({ token, children }: { token: Token; children: React.ReactNode }) {
  return (
    <div className="ds-row">
      <span className="ds-row__name">{token.name}</span>
      <span className="ds-row__value" />
      <div>
        {children}
        <div className="ds-row__use">{token.use}</div>
      </div>
    </div>
  );
}

export function DesignSystemPage({ themes, currentTheme }: DesignSystemPageProps) {
  const [previewTheme, setPreviewTheme] = useState(currentTheme);
  const realTheme = useRef(currentTheme);
  const [toggled, setToggled] = useState(true);
  const [activeSeg, setActiveSeg] = useState("week");

  // Preview only: change the attribute the stylesheet reads. Nothing is saved.
  useEffect(() => {
    document.documentElement.setAttribute("color-mode", previewTheme);
  }, [previewTheme]);

  useEffect(() => {
    const original = realTheme.current;
    return () => document.documentElement.setAttribute("color-mode", original);
  }, []);

  // Inter is not loaded site-wide. Load it for the comparison only, and remove it on leaving.
  useEffect(() => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = INTER_URL;
    link.dataset.dsInter = "true";
    document.head.appendChild(link);
    return () => link.remove();
  }, []);

  return (
    <div className="ds-page">
      <header className="ds-page__header">
        <div>
          <h1 className="ds-page__title">Design system</h1>
          <p className="ds-page__lead">
            Every shared token and canonical component, in the active theme.
          </p>
        </div>
        <div className="ds-page__theme">
          <label htmlFor="ds-theme-select">Preview theme</label>
          <div className="refined-select-wrap">
            <select
              id="ds-theme-select"
              className="refined-select"
              value={previewTheme}
              onChange={event => setPreviewTheme(event.target.value)}
            >
              {themes.map(theme => (
                <option key={theme.id} value={theme.id}>
                  {theme.name}
                </option>
              ))}
            </select>
          </div>
          <span className="ds-page__theme-note">
            Preview only. Leaving this page restores your saved theme.
          </span>
        </div>
      </header>

      <Section title="Color">
        {colorGroups.map(group => (
          <div key={group.id} className="ds-group">
            <h3 className="ds-group__title">{group.title}</h3>
            {group.note && <p className="ds-page__note">{group.note}</p>}
            <div className="ds-token-grid">
              {group.tokens.map(token => (
                <div key={token.name} className="ds-token" data-token={token.name}>
                  <span className={`ds-token__swatch ds-swatch--${classKey(token)}`} />
                  <span className="ds-token__text">
                    <span className="ds-token__name">{token.name}</span>
                    <span className="ds-token__use">{token.use}</span>
                  </span>
                </div>
              ))}
            </div>
          </div>
        ))}
        <div className="ds-group">
          <h3 className="ds-group__title">Hue</h3>
          <div className="ds-token" data-token={hueToken.name}>
            <span className="ds-token__text">
              <span className="ds-token__name">{hueToken.name}</span>
              <span className="ds-token__use">{hueToken.use}</span>
            </span>
          </div>
        </div>
      </Section>

      <Section title="Type scale" note="Whole pixels only. Three typefaces, each with one job.">
        <div className="ds-group">
          <h3 className="ds-group__title">Families</h3>
          {fontTokens.map(token => (
            <TokenRow key={token.name} token={token}>
              <div className={`ds-type-sample ds-type--text-xl ds-font--${classKey(token)}`}>
                The quick brown fox 0123456789
              </div>
            </TokenRow>
          ))}
        </div>
        <div className="ds-group">
          <h3 className="ds-group__title">Sizes</h3>
          {typeScale.map(token => (
            <ScaleRow key={token.name} token={token}>
              <div className={`ds-type-sample ds-type--${classKey(token)}`}>{token.use}</div>
            </ScaleRow>
          ))}
        </div>
      </Section>

      <Section title="Radius">
        <div className="ds-group">
          {radii.map(token => (
            <ScaleRow key={token.name} token={token}>
              <span className={`ds-radius-sample ds-radius--${classKey(token)}`} />
              <div className="ds-row__use">{token.use}</div>
            </ScaleRow>
          ))}
        </div>
      </Section>

      <Section title="Shadow">
        <div className="ds-group">
          {shadows.map(token => (
            <TokenRow key={token.name} token={token}>
              <span className={`ds-shadow-sample ds-shadow--${classKey(token)}`} />
            </TokenRow>
          ))}
        </div>
      </Section>

      <Section title="Motion" note="Hover a track to run its transition.">
        <div className="ds-group">
          <div className="ds-row">
            <span className="ds-row__name">{easing.name}</span>
            <span className="ds-row__value" />
            <span className="ds-row__use">
              {easing.value}. {easing.use}
            </span>
          </div>
          {motion.map(token => (
            <ScaleRow key={token.name} token={token}>
              <div className="ds-motion-track">
                <div className={`ds-motion-bar ds-motion--${classKey(token)}`} />
              </div>
              <div className="ds-row__use">{token.use}</div>
            </ScaleRow>
          ))}
        </div>
      </Section>

      <Section
        title="Chart colors"
        note="Series in order. Sleep stages are reserved for sleep charts."
      >
        <div className="ds-group">
          <div className="ds-chart">
            {seriesTokens.map(token => (
              <div key={token.name} className={`ds-chart__col ds-chart-col--${classKey(token)}`} />
            ))}
          </div>
          <div className="ds-legend">
            {seriesTokens.map(token => (
              <span key={token.name} className="ds-legend__item">
                <span className={`ds-legend__dot ds-swatch--${classKey(token)}`} />
                {token.name}
              </span>
            ))}
          </div>
        </div>
      </Section>

      <Section
        title="Components"
        note="Canonical primitives and React components, with static sample data."
      >
        <div className="ds-components">
          <div className="ds-group">
            <h3 className="ds-group__title">Buttons</h3>
            <div className="ds-sample">
              <button type="button" className="refined-btn primary">
                Primary
              </button>
              <button type="button" className="refined-btn">
                Default
              </button>
              <button type="button" className="refined-btn ghost">
                Ghost
              </button>
              <button type="button" className="refined-btn danger">
                Danger
              </button>
              <button type="button" className="refined-btn success">
                Success
              </button>
              <button type="button" className="refined-btn warning">
                Warning
              </button>
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Form controls</h3>
            <div className="ds-sample ds-sample--stack">
              <div className="refined-field">
                <label htmlFor="ds-sample-input">Name</label>
                <input id="ds-sample-input" className="refined-input" placeholder="Placeholder" />
              </div>
              <div className="refined-field">
                <label htmlFor="ds-sample-select">Select</label>
                <div className="refined-select-wrap">
                  <select id="ds-sample-select" className="refined-select" defaultValue="one">
                    <option value="one">Option one</option>
                    <option value="two">Option two</option>
                  </select>
                </div>
              </div>
              <div className="refined-seg">
                {["day", "week", "month"].map(label => (
                  <button
                    key={label}
                    type="button"
                    className={activeSeg === label ? "active" : undefined}
                    onClick={() => setActiveSeg(label)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <ToggleSwitch name="ds-sample-toggle" checked={toggled} onChange={setToggled} />
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Tags, badges, chips</h3>
            <div className="ds-sample">
              <span className="refined-tag">tag</span>
              <span className="refined-badge is-accent">accent</span>
              <span className="refined-badge is-warn">warn</span>
              <span className="refined-badge is-danger">danger</span>
              <span className="refined-badge is-cyan">cyan</span>
              <span className="refined-badge is-muted">muted</span>
              <span className="refined-status-chip ok">ok</span>
              <span className="refined-status-chip warn">warn</span>
              <span className="refined-status-chip broken">broken</span>
              <span className="refined-status-chip never">never</span>
              <span className="refined-count-badge">42</span>
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Side navigation</h3>
            <div className="ds-sample ds-sample--stack ds-sample--side">
              <SideItem label="Overview" count={12} active />
              <SideItem label="Tags" count={340} />
              <SideItem label="With swatch" count={3} swatchColor="var(--accent)" />
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Menu</h3>
            <div className="bc-menu ds-menu-sample">
              <button type="button" className="bc-menu-item">
                Edit
              </button>
              <div className="bc-menu-sep" />
              <button type="button" className="bc-menu-item danger">
                Delete
              </button>
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Meta strip</h3>
            <div className="refined-meta-strip">
              <span className="meta-item">
                <span className="meta-label">Updated</span>
                <span className="meta-value">2 days ago</span>
              </span>
              <span className="meta-item">
                <span className="meta-label">Size</span>
                <span className="meta-value">14 KB</span>
              </span>
            </div>
          </div>

          <div className="ds-group">
            <h3 className="ds-group__title">Spinner</h3>
            <div className="ds-sample">
              <Spinner size="sm" />
              <Spinner />
            </div>
          </div>
        </div>
      </Section>

      <Section
        title="Proposed"
        note="Temporary. For review before anything rolls out. The left column is the live primitive, the right is the proposal."
      >
        <div className="ds-group">
          <h3 className="ds-group__title">Primitives</h3>
          <p className="ds-page__note">
            Tuned to the exercise detail, drill, home and quantified-self pages. Button: 12px, 600,
            medium radius, raised surface, soft border (exercise detail). Drill used 13px/500 with a
            10px radius, and quantified-self used 10px mono, so the exercise version is proposed as
            the one all three can adopt. Fields: the exercise page and quantified-self agree on a 6
            to 8px radius and disagree on surface and border, so the proposal keeps the card surface
            and full-weight border the token guide names for inputs. Badge and tag: home and drill
            agree on an 11px pill, so tags lose the gradient and badges drop from 10.5px to 11px.
          </p>
          <div className="ds-compare ds-compare--head">
            <span />
            <span>Current</span>
            <span>Proposed</span>
          </div>
          <Compare
            label="Button"
            current={
              <button type="button" className="refined-btn">
                Default
              </button>
            }
            proposed={
              <button type="button" className="ds-proposed-btn">
                Default
              </button>
            }
          />
          <Compare
            label="Input"
            current={
              <input
                className="refined-input"
                aria-label="Current input"
                placeholder="Placeholder"
              />
            }
            proposed={
              <input
                className="ds-proposed-input"
                aria-label="Proposed input"
                placeholder="Placeholder"
              />
            }
          />
          <Compare
            label="Select"
            current={
              <div className="refined-select-wrap">
                <select className="refined-select" aria-label="Current select" defaultValue="one">
                  <option value="one">Option one</option>
                  <option value="two">Option two</option>
                </select>
              </div>
            }
            proposed={
              <div className="ds-proposed-select-wrap">
                <select
                  className="ds-proposed-select"
                  aria-label="Proposed select"
                  defaultValue="one"
                >
                  <option value="one">Option one</option>
                  <option value="two">Option two</option>
                </select>
              </div>
            }
          />
          <Compare
            label="Badge"
            current={
              <>
                <span className="refined-badge is-accent">accent</span>
                <span className="refined-badge is-muted">muted</span>
              </>
            }
            proposed={
              <>
                <span className="ds-proposed-badge is-accent">accent</span>
                <span className="ds-proposed-badge is-muted">muted</span>
              </>
            }
          />
          <Compare
            label="Tag"
            current={<span className="refined-tag">tag</span>}
            proposed={<span className="ds-proposed-tag">tag</span>}
          />
        </div>

        <div className="ds-group">
          <h3 className="ds-group__title">Font sizes: where the off-scale values go</h3>
          <p className="ds-page__note">
            Scale: 10, 11, 12, 13, 14, 16, 20, 26, 36, 64. About 170 declarations are off it. Where
            two targets are listed, the first is the nearer one. Most shifts are 1 to 2px. The
            exceptions are the second option for 22px and 24px (4px), 32px (4px to 36px) and 44px
            (8px to 36px, or 20px to 64px).
          </p>
          <MappingTable rows={fontMapping} unit="size" />
        </div>

        <div className="ds-group">
          <h3 className="ds-group__title">Radii: where the off-step values go</h3>
          <p className="ds-page__note">
            Steps: 2, 4, 6, 8, pill, plus the per-theme 10, 14 and 18. Values already on a step need
            no change.
          </p>
          <MappingTable rows={radiusMapping} unit="radius" />
        </div>

        <div className="ds-group">
          <h3 className="ds-group__title">Inter against the current system font</h3>
          <p className="ds-page__note">
            The theme files name Inter first in the UI font, but only the login page loads it. Most
            visitors get the system fallback on the left. This page loads Inter for the comparison
            only, so the rest of it renders in Inter while you are here. The two columns below use
            explicit font stacks.
          </p>
          <div className="ds-compare ds-compare--head">
            <span />
            <span>System fallback (what most see)</span>
            <span>Inter</span>
          </div>
          <Compare
            label="Heading"
            current={
              <div className="ds-inter-sample ds-inter-sample--fallback ds-inter-sample--lg">
                Quantified self, week 42
              </div>
            }
            proposed={
              <div className="ds-inter-sample ds-inter-sample--inter ds-inter-sample--lg">
                Quantified self, week 42
              </div>
            }
          />
          <Compare
            label="Body"
            current={
              <div className="ds-inter-sample ds-inter-sample--fallback">
                Review the 12 cards due today, then log sleep: 7h 42m, resting heart rate 58.
              </div>
            }
            proposed={
              <div className="ds-inter-sample ds-inter-sample--inter">
                Review the 12 cards due today, then log sleep: 7h 42m, resting heart rate 58.
              </div>
            }
          />
          <Compare
            label="Small"
            current={
              <div className="ds-inter-sample ds-inter-sample--fallback ds-inter-sample--sm">
                Updated 2 days ago. Illicit 1l0O 0123456789
              </div>
            }
            proposed={
              <div className="ds-inter-sample ds-inter-sample--inter ds-inter-sample--sm">
                Updated 2 days ago. Illicit 1l0O 0123456789
              </div>
            }
          />
        </div>

        <div className="ds-group">
          <h3 className="ds-group__title">Spacing audit</h3>
          <p className="ds-page__note">
            Exercise detail, drill, home and quantified-self: 483 non-zero padding, margin and gap
            values. They sit on a 2px grid (91 percent are even) but on no coarser step. Only 49
            percent are multiples of 4, and 10, 6 and 14 are among the most common. Any scale would
            either leave nearly half of them unchanged or move them visibly. No --space tokens are
            being added.
          </p>
          <table className="ds-table">
            <thead>
              <tr>
                <th>Value</th>
                <th>Uses</th>
              </tr>
            </thead>
            <tbody>
              {spacingCounts.map(row => (
                <tr key={row.value}>
                  <td>{row.value}</td>
                  <td>{row.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="ds-group">
          <h3 className="ds-group__title">Open items</h3>
          <ol className="ds-open">
            <li>
              <strong>Undefined monospace token.</strong> The bookmarks page uses a token named
              --font-monospace, which is defined nowhere, so that text inherits the page font.
              Switching it to the real --font-mono would be correct but changes how those bookmark
              details look.
            </li>
            <li>
              <strong>Page title is 44px.</strong> The shared page-title style is off the proposed
              scale. Options: drop to 36px, raise to 64px, or add 44px as a step.
            </li>
            <li>
              <strong>Display-font and motion aliases.</strong> Several pages re-declare the display
              font, listed below. They match the shared token while Space Grotesk loads and differ
              only in the fallback, so converging them is a small shift that shows only if the web
              font fails. Separately, the bookshelf catalog sets its slow transition to 220ms where
              the shared one is 280ms, and the collection page keeps its own fast and base timings.
              Converging those changes how fast those animations feel.
            </li>
          </ol>
          <table className="ds-table">
            <thead>
              <tr>
                <th>Token</th>
                <th>Where</th>
                <th>Stack</th>
              </tr>
            </thead>
            <tbody>
              {aliasStacks.map(row => (
                <tr key={`${row.name}-${row.where}`}>
                  <td>{row.name}</td>
                  <td>{row.where}</td>
                  <td>{row.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}

export default DesignSystemPage;
