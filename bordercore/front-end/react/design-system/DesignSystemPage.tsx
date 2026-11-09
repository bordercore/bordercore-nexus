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

const seriesTokens = colorGroups.find(group => group.id === "series")?.tokens ?? [];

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
    </div>
  );
}

export default DesignSystemPage;
