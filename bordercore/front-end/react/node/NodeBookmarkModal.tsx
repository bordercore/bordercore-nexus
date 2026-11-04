import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { SelectValue } from "../common/SelectValue";
import { bookmarkError, postBookmarkAction } from "./bookmarkApi";
import type { BookmarkLayoutItem, BookmarkOptions } from "./types";

export const DEFAULT_BOOKMARK_OPTIONS: BookmarkOptions = {
  display: "cover",
  title: "",
  description: "",
  image_url: "",
  note: "",
};

interface Props {
  open: boolean;
  item: BookmarkLayoutItem | null;
  nodeUuid: string;
  saveUrl: string;
  searchUrl: string;
  onClose: () => void;
  onSaved: (layout: string, warning?: string) => void;
}

export default function NodeBookmarkModal({
  open,
  item,
  nodeUuid,
  saveUrl,
  searchUrl,
  onClose,
  onSaved,
}: Props) {
  const formRef = useRef<HTMLFormElement>(null);
  const [source, setSource] = useState("url");
  const [url, setUrl] = useState("");
  const [selected, setSelected] = useState<{ uuid: string; name: string } | null>(null);
  const [options, setOptions] = useState<BookmarkOptions>(DEFAULT_BOOKMARK_OPTIONS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setSource("url");
    setUrl("");
    setSelected(null);
    setOptions({ ...DEFAULT_BOOKMARK_OPTIONS, ...item?.options });
    setError("");
  }, [open, item]);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(
      () => formRef.current?.querySelector<HTMLElement>("input, select, textarea")?.focus(),
      0
    );
    return () => {
      window.clearTimeout(timer);
      previous?.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!open || busy) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, busy, onClose]);

  if (!open) return null;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const values: Record<string, string> = { node_uuid: nodeUuid, ...options };
      if (item) values.uuid = item.uuid;
      else if (source === "existing" && selected) values.bookmark_uuid = selected.uuid;
      else values.url = url.trim();
      const result = await postBookmarkAction(saveUrl, values);
      onSaved(result.layout, result.warning);
      onClose();
    } catch (err) {
      setError(bookmarkError(err));
    } finally {
      setBusy(false);
    }
  };

  return createPortal(
    <>
      <div className="refined-modal-scrim" onClick={() => !busy && onClose()} />
      <form
        className="refined-modal"
        ref={formRef}
        onKeyDown={event => {
          if (event.key !== "Tab") return;
          const controls = Array.from(
            formRef.current?.querySelectorAll<HTMLElement>(
              "button, input, select, textarea, summary, [tabindex]"
            ) || []
          ).filter(
            el => !el.matches(":disabled") && el.tabIndex >= 0 && el.getClientRects().length > 0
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
        role="dialog"
        aria-modal="true"
        aria-label={item ? "Edit bookmark card" : "Add bookmark"}
        onSubmit={submit}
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
        <h2 className="refined-modal-title">{item ? "Edit bookmark card" : "Add bookmark"}</h2>
        <fieldset className="node-bookmark-fields" disabled={busy}>
          {!item && (
            <>
              <div className="refined-field">
                <label htmlFor="bookmark-source">Source</label>
                <select
                  id="bookmark-source"
                  value={source}
                  onChange={e => setSource(e.target.value)}
                >
                  <option value="url">Paste a URL</option>
                  <option value="existing">Choose an existing bookmark</option>
                </select>
              </div>
              {source === "url" ? (
                <div className="refined-field">
                  <label htmlFor="bookmark-url">Page URL</label>
                  <input
                    id="bookmark-url"
                    type="url"
                    autoFocus
                    required
                    maxLength={1000}
                    placeholder="https://example.com/article"
                    value={url}
                    onChange={e => setUrl(e.target.value)}
                  />
                  <small>
                    The title, description, and image are filled in automatically when available.
                  </small>
                </div>
              ) : (
                <div className="refined-field">
                  <label htmlFor="bookmark-search">Bookmark</label>
                  <SelectValue
                    id="bookmark-search"
                    label="name"
                    searchUrl={searchUrl}
                    placeHolder="Search your bookmarks"
                    onSelect={setSelected}
                    onSearchChange={() => setSelected(null)}
                  />
                  {selected && <small>Selected: {selected.name}</small>}
                </div>
              )}
            </>
          )}
          <div className="refined-field">
            <label htmlFor="bookmark-display">Preview</label>
            <select
              id="bookmark-display"
              value={options.display}
              onChange={e =>
                setOptions({ ...options, display: e.target.value as BookmarkOptions["display"] })
              }
            >
              <option value="cover">Cover image</option>
              <option value="snapshot">Page snapshot</option>
            </select>
          </div>
          <details>
            <summary>Customize title, description, or image</summary>
            <div className="refined-field">
              <label htmlFor="bookmark-title">Title</label>
              <input
                id="bookmark-title"
                maxLength={1000}
                value={options.title}
                placeholder={item?.bookmark?.name || "Use the page title"}
                onChange={e => setOptions({ ...options, title: e.target.value })}
              />
            </div>
            <div className="refined-field">
              <label htmlFor="bookmark-description">Description</label>
              <textarea
                id="bookmark-description"
                maxLength={2000}
                rows={3}
                value={options.description}
                placeholder={item?.bookmark?.description || "Use the page description"}
                onChange={e => setOptions({ ...options, description: e.target.value })}
              />
            </div>
            <div className="refined-field">
              <label htmlFor="bookmark-image">Cover image URL</label>
              <input
                id="bookmark-image"
                type="url"
                maxLength={2000}
                value={options.image_url}
                placeholder="Use the page’s image"
                onChange={e => setOptions({ ...options, image_url: e.target.value })}
              />
            </div>
          </details>
          <div className="refined-field">
            <label htmlFor="bookmark-note">
              Why I saved this <span>(optional)</span>
            </label>
            <textarea
              id="bookmark-note"
              rows={3}
              maxLength={5000}
              value={options.note}
              onChange={e => setOptions({ ...options, note: e.target.value })}
            />
          </div>
        </fieldset>
        {error && <p role="alert">{error}</p>}
        <div className="refined-modal-actions compact">
          <button type="button" className="refined-btn ghost" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className="refined-btn primary"
            disabled={busy || (!item && source === "existing" && !selected)}
          >
            {busy ? "Saving bookmark…" : item ? "Save changes" : "Add bookmark"}
          </button>
        </div>
      </form>
    </>,
    document.body
  );
}
