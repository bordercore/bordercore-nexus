import React, { useMemo, useState } from "react";
import {
  FloatingPortal,
  autoUpdate,
  flip,
  offset,
  shift,
  useDismiss,
  useFloating,
  useFocus,
  useHover,
  useInteractions,
  useRole,
} from "@floating-ui/react";
import type { AgeTone, NodeListItem, NodeRingModel } from "./types";
import {
  CONTENT_TYPES,
  RING_FULL_COUNT,
  ageTone,
  fmtDate,
  ringModel,
  relDate,
} from "./nodeListUtils";

interface NodeCardProps {
  node: NodeListItem;
  detailUrl: string;
}

function NodeBackground({ images }: { images: string[] }) {
  const [index, setIndex] = useState(0);
  if (!images[index]) return null;
  return (
    <div className="nl-card-background" aria-hidden="true">
      <img
        key={images[index]}
        src={images[index]}
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => setIndex(value => value + 1)}
      />
    </div>
  );
}

interface ContentsTooltipProps {
  node: NodeListItem;
  model: NodeRingModel;
  tone: AgeTone;
}

// Explains the card's encodings: what each ring/legend number counts, what
// the center number is, and what the colored relative time means.
function ContentsTooltip({ node, model, tone }: ContentsTooltipProps) {
  const counts = new Map(model.mix.map(m => [m.type, m.count]));
  return (
    <>
      <div className="nct-head">contents</div>
      <ul className="nct-rows">
        {CONTENT_TYPES.map(type => {
          const count = counts.get(type) ?? 0;
          return (
            <li
              key={type}
              className={`nct-row${count === 0 ? " zero" : ""}${
                type === model.dominant ? " dominant" : ""
              }`}
            >
              <span className="nct-dot" data-type={type} aria-hidden="true" />
              <span className="nct-label">{type}</span>
              <span className="nct-count">{count}</span>
            </li>
          );
        })}
      </ul>
      <div className="nct-row nct-total">
        <span className="nct-label">total items</span>
        <span className="nct-count">{model.total}</span>
      </div>
      <p className="nct-note">
        Center number is the total. Card color is the most common type. A ring is full at{" "}
        {RING_FULL_COUNT}+ items. Collection contents count by kind.
      </p>
      <div className="nct-modified">
        modified {fmtDate(node.modified)} · {tone.label}
      </div>
    </>
  );
}

export function NodeCard({ node, detailUrl }: NodeCardProps) {
  const tone = ageTone(node.modified);
  const model = useMemo(() => ringModel(node.content_counts), [node.content_counts]);
  const [tipOpen, setTipOpen] = useState(false);
  const { refs, floatingStyles, context } = useFloating({
    open: tipOpen,
    onOpenChange: setTipOpen,
    placement: "right-start",
    middleware: [offset(10), flip({ padding: 8 }), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate,
  });
  const { getReferenceProps, getFloatingProps } = useInteractions([
    useHover(context, { delay: { open: 1000, close: 0 }, move: false }),
    useFocus(context),
    useDismiss(context),
    useRole(context, { role: "tooltip" }),
  ]);
  const backgrounds = node.background_images || [];
  const classes = ["nl-card"];
  if (backgrounds.length) classes.push("has-background");
  if (node.pinned) classes.push("pinned");
  if (model.empty) classes.push("empty");

  return (
    <a
      ref={refs.setReference}
      className={classes.join(" ")}
      data-dominant={model.dominant ?? undefined}
      href={detailUrl}
      {...getReferenceProps()}
    >
      {backgrounds.length > 0 && (
        <NodeBackground key={backgrounds.join("|")} images={backgrounds} />
      )}
      {node.pinned && (
        <span className="nl-pin" title="pinned">
          ◆
        </span>
      )}

      <div className="nl-rings">
        <svg viewBox="0 0 110 110" aria-hidden="true">
          {model.rings.map(r => (
            <g key={r.type}>
              <circle className="nl-ring-track" cx={55} cy={55} r={r.radius} />
              <circle
                className="nl-ring-value"
                data-type={r.type}
                cx={55}
                cy={55}
                r={r.radius}
                strokeDasharray={r.dasharray}
              />
            </g>
          ))}
          {model.empty && <circle className="nl-ring-empty" cx={55} cy={55} r={44} />}
        </svg>
        <div className="nl-rings-total" aria-label={`${model.total} items`}>
          {model.total}
        </div>
      </div>

      <h3 className="nl-card-title">{node.name}</h3>

      {!model.empty && (
        <ul className="nl-legend" aria-label="contents">
          {model.mix.map(m => (
            <li key={m.type} className="nl-legend-item" title={m.type}>
              <span className="nl-legend-dot" data-type={m.type} aria-hidden="true" />
              {m.count}
              <span className="nl-legend-label"> {m.type}</span>
            </li>
          ))}
        </ul>
      )}

      <span className="nl-rel">{relDate(node.modified)}</span>

      {tipOpen && (
        <FloatingPortal>
          <div
            ref={refs.setFloating}
            className="node-contents-tip"
            // Dynamic position from floating-ui - must remain inline
            style={floatingStyles}
            {...getFloatingProps()}
          >
            <ContentsTooltip node={node} model={model} tone={tone} />
          </div>
        </FloatingPortal>
      )}
    </a>
  );
}

export default NodeCard;
