import React, { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faBrain } from "@fortawesome/free-solid-svg-icons";
import { DropDownMenu, type DropDownMenuHandle } from "../common/DropDownMenu";
import { drillError, postDrillAction } from "./drillApi";
import type { DrillInfo, DrillLayoutItem } from "./types";

interface Props {
  item: DrillLayoutItem;
  nodeUuid: string;
  infoUrl: string;
  removeUrl: string;
  onEdit: () => void;
  onLayout: (layout: string) => void;
}

export default function NodeDrill({ item, nodeUuid, infoUrl, removeUrl, onEdit, onLayout }: Props) {
  const [info, setInfo] = useState(item.drill);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const menu = useRef<DropDownMenuHandle>(null);

  useEffect(() => {
    setInfo(item.drill);
  }, [item.drill]);

  const refresh = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    try {
      const response = await axios.get<{ drill: DrillInfo | null }>(infoUrl, {
        params: { node_uuid: nodeUuid, uuid: item.uuid },
        signal: controller.signal,
      });
      if (!controller.signal.aborted) setInfo(response.data.drill);
    } catch (err) {
      if (!controller.signal.aborted) setError(drillError(err));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }, [infoUrl, nodeUuid, item.uuid, item.tag_id]);

  useEffect(() => {
    // Refresh after studying in another tab or navigating back to this page.
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) refresh();
    };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      request.current?.abort();
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [refresh]);

  const remove = async () => {
    setBusy(true);
    setError("");
    try {
      const result = await postDrillAction(removeUrl, { node_uuid: nodeUuid, uuid: item.uuid });
      onLayout(result.layout);
    } catch (err) {
      setError(drillError(err));
    } finally {
      setBusy(false);
    }
  };

  const progress = Math.max(0, Math.min(100, info?.retained || 0));

  return (
    <section
      className="card node-drill"
      aria-label={info ? `Drill: ${info.name}` : "Unavailable drill"}
    >
      <div className="node-drill-heading">
        <span className="node-drill-kind">
          <span className="node-drill-dot" aria-hidden="true" />
          drill
        </span>
        <DropDownMenu
          ref={menu}
          triggerLabel="Drill actions"
          dropdownSlot={
            <ul className="dropdown-menu-list">
              {info && (
                <li>
                  <a
                    className="dropdown-menu-item"
                    href={info.study_setup_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() => menu.current?.close()}
                  >
                    Study this tag
                  </a>
                </li>
              )}
              <li>
                <button
                  type="button"
                  className="dropdown-menu-item"
                  disabled={busy}
                  onClick={() => {
                    menu.current?.close();
                    onEdit();
                  }}
                >
                  Change tag
                </button>
              </li>
              <li>
                <button
                  type="button"
                  className="dropdown-menu-item"
                  disabled={busy}
                  onClick={() => {
                    menu.current?.close();
                    refresh();
                  }}
                >
                  Refresh statistics
                </button>
              </li>
              <li>
                <button
                  type="button"
                  className="dropdown-menu-item"
                  disabled={busy}
                  onClick={() => {
                    menu.current?.close();
                    remove();
                  }}
                >
                  Remove from node
                </button>
              </li>
            </ul>
          }
        />
      </div>
      {info ? (
        <>
          <h3 className="node-drill-title">
            <a
              href={info.study_url}
              title={
                info.due
                  ? `Study ${info.due} due cards`
                  : info.total
                    ? "Study all cards"
                    : "Open Drill"
              }
            >
              {info.name}
            </a>
          </h3>
          <div
            className="node-drill-progress"
            role="progressbar"
            aria-label="Cards not currently due"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
          >
            {/* must remain inline (dynamic progress width) */}
            <span style={{ width: `${progress}%` }} />
          </div>
          <div className="node-drill-stats">
            <span title="Cards due now, including overdue and unreviewed cards">
              <strong>{info.due}</strong> due today
            </span>
            <span title="Percentage of enabled cards that are not currently due for review">
              {info.total ? `${progress}% retained` : "No cards yet"}
            </span>
          </div>
          <div className="node-drill-footer">
            <FontAwesomeIcon icon={faBrain} aria-hidden="true" />
            <span>
              {info.total} {info.total === 1 ? "card" : "cards"}
            </span>
          </div>
        </>
      ) : (
        <p className="node-drill-unavailable">
          This tag is no longer available. Choose another tag to use this drill.
        </p>
      )}
      {busy && (
        <span className="node-drill-status" role="status">
          Updating…
        </span>
      )}
      {error && (
        <p className="node-drill-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
