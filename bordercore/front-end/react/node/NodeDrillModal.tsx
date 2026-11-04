import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import AsyncSelect from "react-select/async";
import axios from "axios";
import { drillError, postDrillAction } from "./drillApi";
import type { DrillLayoutItem } from "./types";

interface Props {
  open: boolean;
  item: DrillLayoutItem | null;
  nodeUuid: string;
  searchUrl: string;
  saveUrl: string;
  onClose: () => void;
  onSaved: (layout: string) => void;
}

export default function NodeDrillModal({
  open,
  item,
  nodeUuid,
  searchUrl,
  saveUrl,
  onClose,
  onSaved,
}: Props) {
  const [tag, setTag] = useState<{ id: number; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (!open) return;
    setTag(item?.drill ? { id: item.tag_id, name: item.drill.name } : null);
    setError("");
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => form.current?.querySelector("input")?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      previous?.focus();
    };
  }, [open, item]);
  useEffect(() => {
    if (!open || busy) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) onClose();
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open, busy, onClose]);
  if (!open) return null;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!tag || busy) return;
    setBusy(true);
    setError("");
    try {
      const values: Record<string, string> = { node_uuid: nodeUuid, tag_id: String(tag.id) };
      if (item) values.uuid = item.uuid;
      const result = await postDrillAction(saveUrl, values);
      onSaved(result.layout);
      onClose();
    } catch (err) {
      setError(drillError(err));
    } finally {
      setBusy(false);
    }
  };

  return createPortal(
    <>
      <div className="refined-modal-scrim" onClick={() => !busy && onClose()} />
      <form
        ref={form}
        className="refined-modal"
        role="dialog"
        aria-modal="true"
        aria-label={item ? "Change drill tag" : "Add drill"}
        onSubmit={submit}
        onKeyDown={event => {
          if (event.key !== "Tab") return;
          const controls = Array.from(
            form.current?.querySelectorAll<HTMLElement>("button, input, [tabindex]") || []
          ).filter(
            el => !el.matches(":disabled") && el.tabIndex >= 0 && el.getClientRects().length
          );
          const first = controls[0];
          const last = controls[controls.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
      >
        <button
          type="button"
          className="refined-modal-close"
          aria-label="Close"
          disabled={busy}
          onClick={onClose}
        >
          ×
        </button>
        <h2 className="refined-modal-title">{item ? "Change drill tag" : "Add drill"}</h2>
        <p className="refined-modal-lead">Choose a tag to show its cards and review progress.</p>
        <fieldset className="node-drill-fields" disabled={busy}>
          <div className="refined-field">
            <label htmlFor="node-drill-tag">Tag</label>
            <AsyncSelect<{ id: number; name: string }>
              inputId="node-drill-tag"
              className="react-select-container"
              classNamePrefix="react-select"
              classNames={{ menuPortal: () => "react-select-container" }}
              menuPortalTarget={document.body}
              styles={{ menuPortal: base => ({ ...base, zIndex: 80 }) }}
              menuPlacement="auto"
              placeholder="Search your tags"
              isDisabled={busy}
              isClearable
              value={tag}
              getOptionLabel={option => option.name}
              getOptionValue={option => String(option.id)}
              loadOptions={async query => {
                if (!query.trim()) return [];
                try {
                  const response = await axios.get<{ id: number; name: string }[]>(
                    `${searchUrl}${encodeURIComponent(query)}`
                  );
                  return response.data;
                } catch {
                  setError("Could not load tags. Please try again.");
                  return [];
                }
              }}
              noOptionsMessage={({ inputValue }) =>
                inputValue.trim() ? "No tags found" : "Type to search your tags"
              }
              onChange={setTag}
              onInputChange={(_, action) => {
                if (action.action === "input-change") {
                  setTag(null);
                  setError("");
                }
              }}
            />
          </div>
        </fieldset>
        {error && <p role="alert">{error}</p>}
        <div className="refined-modal-actions compact">
          <button type="button" className="refined-btn ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="refined-btn primary" disabled={busy || !tag}>
            {busy ? "Saving…" : item ? "Save changes" : "Add drill"}
          </button>
        </div>
      </form>
    </>,
    document.body
  );
}
