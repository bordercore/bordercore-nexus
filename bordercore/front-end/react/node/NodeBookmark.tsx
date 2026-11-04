import React, { useEffect, useState } from "react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faBookmark, faExternalLinkAlt } from "@fortawesome/free-solid-svg-icons";
import { Card } from "../common/Card";
import { DropDownMenu } from "../common/DropDownMenu";
import { bookmarkError, postBookmarkAction, safeLink } from "./bookmarkApi";
import type { BookmarkLayoutItem } from "./types";

interface Props {
  item: BookmarkLayoutItem;
  nodeUuid: string;
  saveUrl: string;
  refreshUrl: string;
  removeUrl: string;
  onEdit: () => void;
  onLayout: (layout: string) => void;
  onExpand: (image: string) => void;
}

function PreviewImage({
  sources,
  snapshotUrl,
  requestedAt,
  title,
  onExpand,
}: {
  sources: string[];
  snapshotUrl: string;
  requestedAt: string;
  title: string;
  onExpand: (image: string) => void;
}) {
  const [index, setIndex] = useState(0);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const recent = Date.now() - Date.parse(requestedAt) < 90_000;
  useEffect(() => {
    if (!recent) return;
    // Screenshots arrive asynchronously. Retry briefly, then leave a stable fallback.
    const interval = window.setInterval(() => {
      if (Date.now() - Date.parse(requestedAt) >= 90_000) {
        window.clearInterval(interval);
        setRevision(value => value + 1);
        return;
      }
      setRevision(value => value + 1);
      setIndex(0);
    }, 10_000);
    return () => window.clearInterval(interval);
  }, [requestedAt, recent]);
  const source = sources[index];
  const isSnapshot = source === snapshotUrl;
  const image =
    source && isSnapshot && requestedAt
      ? `${source}${source.includes("?") ? "&" : "?"}preview=${encodeURIComponent(requestedAt)}-${revision}`
      : source;

  if (!source)
    return (
      <div className="node-bookmark-placeholder">
        <FontAwesomeIcon icon={faBookmark} />
        <span>{recent ? "Preparing page preview…" : "Preview unavailable"}</span>
        <small>
          {recent
            ? "You can open the link while it loads."
            : "Try refreshing the preview or choose a cover image."}
        </small>
      </div>
    );

  return (
    <button
      type="button"
      className={`node-bookmark-preview ${isSnapshot ? "snapshot" : "cover"}`}
      onClick={() => onExpand(image)}
      aria-label={`Expand preview of ${title}`}
    >
      {loading && <span className="node-bookmark-loading">Loading preview…</span>}
      <img
        src={image}
        alt={title}
        loading="lazy"
        referrerPolicy="no-referrer"
        onLoad={() => setLoading(false)}
        onError={() => {
          setIndex(value => value + 1);
          setLoading(true);
        }}
      />
      <span className="node-bookmark-preview-label">
        {isSnapshot ? "Page snapshot" : "Cover image"} · expand
      </span>
    </button>
  );
}

export default function NodeBookmark({
  item,
  nodeUuid,
  saveUrl,
  refreshUrl,
  removeUrl,
  onEdit,
  onLayout,
  onExpand,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const bookmark = item.bookmark;
  const options = item.options;
  const title = options?.title || bookmark?.name || "Bookmark unavailable";
  const url = safeLink(bookmark?.url);
  const domain = url ? new URL(url).hostname.replace(/^www\./, "") : "";
  const description = options?.description || bookmark?.description;
  const mode = options?.display || "cover";
  const cover = safeLink(options?.image_url) || safeLink(bookmark?.image_url);
  const snapshot = safeLink(bookmark?.snapshot_url);
  const thumbnail = safeLink(bookmark?.thumbnail_url);
  const candidates =
    mode === "cover"
      ? [cover, thumbnail?.endsWith(".jpg") ? thumbnail : "", snapshot, thumbnail]
      : [snapshot, cover, thumbnail];
  const sources = [...new Set(candidates.filter(Boolean))];

  const action = async (endpoint: string, extra: Record<string, string> = {}, success = "") => {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await postBookmarkAction(endpoint, {
        node_uuid: nodeUuid,
        uuid: item.uuid,
        ...extra,
      });
      onLayout(result.layout);
      setMessage(result.warning || success);
    } catch (err) {
      setError(bookmarkError(err));
    } finally {
      setBusy(false);
    }
  };

  const menu = (
    <ul className="dropdown-menu-list">
      {bookmark && (
        <>
          <li>
            <button type="button" className="dropdown-menu-item" disabled={busy} onClick={onEdit}>
              Edit bookmark card
            </button>
          </li>
          <li>
            <button
              type="button"
              className="dropdown-menu-item"
              disabled={busy}
              onClick={() =>
                action(
                  refreshUrl,
                  {},
                  "Preview refresh requested. The snapshot may take a minute to appear."
                )
              }
            >
              Refresh preview
            </button>
          </li>
        </>
      )}
      <li>
        <button
          type="button"
          className="dropdown-menu-item"
          disabled={busy}
          onClick={() => action(removeUrl)}
        >
          Remove from node
        </button>
      </li>
    </ul>
  );

  return (
    <Card
      cardClassName="node-bookmark node-color-1"
      titleSlot={
        <div className="node-bookmark-header">
          <span>
            <FontAwesomeIcon icon={faBookmark} /> Bookmark
          </span>
          <DropDownMenu dropdownSlot={menu} />
        </div>
      }
    >
      {bookmark ? (
        <>
          <PreviewImage
            key={`${sources.join("|")}|${bookmark.snapshot_requested_at}`}
            sources={sources}
            snapshotUrl={snapshot}
            requestedAt={bookmark.snapshot_requested_at}
            title={title}
            onExpand={onExpand}
          />
          <h3 className="node-bookmark-title">
            <a href={url || undefined} target="_blank" rel="noopener noreferrer">
              {title}
              {"\u00a0"}
              <FontAwesomeIcon icon={faExternalLinkAlt} />
            </a>
          </h3>
          {description && <p className="node-bookmark-description">{description}</p>}
          <div className="node-bookmark-source">
            {safeLink(bookmark.favicon_url) && (
              <img
                src={bookmark.favicon_url!}
                alt=""
                width={16}
                height={16}
                onError={event => {
                  event.currentTarget.hidden = true;
                }}
              />
            )}
            <span>{domain}</span>
          </div>
          <div className="node-bookmark-modes" role="group" aria-label="Bookmark preview style">
            {(["cover", "snapshot"] as const).map(display => (
              <button
                key={display}
                type="button"
                aria-pressed={mode === display}
                disabled={busy}
                onClick={() => action(saveUrl, { ...options, display })}
              >
                {display === "cover" ? "Cover image" : "Page snapshot"}
              </button>
            ))}
          </div>
          {options?.note && (
            <p className="node-bookmark-note">
              <span>Why I saved this</span>
              {options.note}
            </p>
          )}
        </>
      ) : (
        <p>This bookmark was removed or is no longer available.</p>
      )}
      {busy && <p role="status">Updating bookmark…</p>}
      {message && (
        <p className="node-bookmark-status" role="status">
          {message}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </Card>
  );
}
