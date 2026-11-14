import React from "react";

export interface CurrentDocument {
  revision: number;
  content_format?: "markdown" | "org";
  content: string;
  name: string;
  date: string;
  note: string;
  tags: string[];
  importance: number;
  is_note: boolean;
  math_support: boolean;
  metadata: Record<string, string>[];
  file: string;
}

export function RevisionConflictPanel({
  current,
  loading,
  onReload,
  onReconciled,
}: {
  current: CurrentDocument | null;
  loading: boolean;
  onReload: () => void;
  onReconciled: () => void;
}) {
  return (
    <section className="be-conflict" aria-label="Document conflict" aria-live="polite">
      <h2 className="refined-section-title">This document changed</h2>
      <p>
        Your draft is preserved below. Compare it with the current version and merge the changes
        into your draft before saving.
      </p>
      {current && (
        <>
          <label className="refined-field">
            <span>Current content · revision {current.revision}</span>
            <textarea
              className="refined-input"
              aria-label="Current server content"
              value={current.content}
              readOnly
              rows={8}
            />
          </label>
          <dl className="be-conflict-fields">
            {[
              ["Format", current.content_format || "markdown"],
              ["Title", current.name],
              ["Date", current.date],
              ["Tags", current.tags.join(", ")],
              ["Note", current.note],
              ["Importance", String(current.importance)],
              ["Type", current.is_note ? "Note" : "File"],
              ["Math", current.math_support ? "On" : "Off"],
              ["File", current.file],
              ...current.metadata.flatMap(item => Object.entries(item)),
            ].map(([label, value], index) => (
              <React.Fragment key={`${label}-${index}`}>
                <dt>{label}</dt>
                <dd>{value || "—"}</dd>
              </React.Fragment>
            ))}
          </dl>
        </>
      )}
      {!current && !loading && (
        <p>The current version could not be loaded. Your draft is still available.</p>
      )}
      <div className="be-conflict-actions">
        <button type="button" className="refined-btn ghost" disabled={loading} onClick={onReload}>
          {loading ? "Loading current version…" : "Refresh comparison"}
        </button>
        <button
          type="button"
          className="refined-btn"
          disabled={!current || loading}
          onClick={onReconciled}
        >
          I have merged these changes
        </button>
      </div>
    </section>
  );
}
