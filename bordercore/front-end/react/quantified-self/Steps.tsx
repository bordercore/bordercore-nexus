import React, { useEffect, useState } from "react";
import { api, errorText } from "./api";
import { dateTicks, scale, useWidth } from "./chart";
import { Kpi, ReadingsTable, StatusLine, useRecords } from "./Ledger";
import { Reading, StepsData } from "./types";
import Spinner from "../common/Spinner";

const number = (value: number | null | undefined) =>
  value == null ? "—" : Math.round(value).toLocaleString();

type Props = {
  root: string;
  start: string;
  end: string;
  revision: number;
  onRange: (start: string, end: string) => void;
  onAdd: () => void;
  onEdit: (row: Reading) => void;
  onChanged: () => void;
  onImport: () => void;
};

function Samples({
  date,
  root,
  revision,
  onEdit,
  onChanged,
}: Pick<Props, "root" | "revision" | "onEdit" | "onChanged"> & { date: string }) {
  const [showExcluded, setShowExcluded] = useState(false);
  const query = new URLSearchParams({ start: date, end: date }).toString();
  const { rows, error, remove, restore } = useRecords(root, "steps", query, revision, onChanged);
  return (
    <>
      {error && (
        <p className="qs-error" role="alert">
          {error}
        </p>
      )}
      <ReadingsTable
        kind="steps"
        title={`Step samples · ${date} · all sources`}
        loading={rows === null}
        rows={rows ?? []}
        root={root}
        exportQuery={query}
        metrics={[
          {
            key: "value",
            label: "Steps",
            sort: r => Number(r.value),
            render: r => number(Number(r.value)),
          },
          {
            key: "end",
            label: "Interval end (UTC)",
            sort: r => (r.end ? Date.parse(r.end) : 0),
            render: r => r.end || "—",
          },
        ]}
        flag={() => null}
        showExcluded={showExcluded}
        onShowExcluded={setShowExcluded}
        selectedDay={null}
        onClearDay={() => {}}
        onEdit={onEdit}
        onDelete={remove}
        onRestore={restore}
      />
    </>
  );
}

export default function Steps(props: Props) {
  const { root, start, end, revision, onRange, onAdd, onImport } = props;
  const [source, setSource] = useState("");
  const [data, setData] = useState<StepsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [sources, setSources] = useState<StepsData["sources"]>([]);
  const [page, setPage] = useState(0);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [ref, width] = useWidth(1060);
  const query = new URLSearchParams({ start, end, source }).toString();
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    api<StepsData>(`${root}steps/summary/?${query}`)
      .then(result => {
        if (active) {
          setData(result);
          setSources(result.sources);
        }
      })
      .catch(err => {
        if (active) {
          setError(errorText(err));
          setData(null);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [root, query, revision, retry]);
  useEffect(() => {
    setSelected(null);
    setPage(0);
  }, [start, end, source]);
  const days = data?.days ?? [];
  const recorded = [...days].reverse().filter(d => d.steps != null);
  const currentPage = Math.min(page, Math.max(0, Math.ceil(recorded.length / 30) - 1));
  const summary = data?.summary;
  const latest = summary?.latest;
  const [left, right, top, bottom, height] = [56, 16, 20, 220, 250];
  const x = (i: number) => left + ((width - left - right) * (i + 0.5)) / Math.max(1, days.length);
  const maximum = Math.max(1000, ...days.map(d => Math.max(d.steps ?? 0, d.trend ?? 0)));
  const y = scale([0, maximum * 1.1], [bottom, top]);
  const ticks = Array.from({ length: 5 }, (_, i) => (maximum * i) / 4);
  const barWidth = Math.max(
    1,
    Math.min(28, ((width - left - right) / Math.max(1, days.length)) * 0.7)
  );
  return (
    <>
      <StatusLine
        start={start}
        end={end}
        loaded={data !== null}
        summary={
          <div>
            range{" "}
            <b>
              {days[0]?.date ?? start} → {days[days.length - 1]?.date ?? end}
            </b>{" "}
            · {summary?.days ?? "…"} recorded days · daily step totals
          </div>
        }
        onRange={onRange}
        onAdd={onAdd}
        addLabel="steps"
      />
      <div className="qs-toolbar">
        <label>
          Step source
          <span className="refined-select-wrap">
            <select
              className="refined-select"
              value={source}
              onChange={e => setSource(e.target.value)}
            >
              <option value="">Highest source per day</option>
              {sources.map(s => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </span>
        </label>
        <button className="refined-btn ghost" onClick={onImport}>
          Import step history
        </button>
        <a
          className="refined-btn ghost"
          href={`${root}steps/export/?${new URLSearchParams({ start, end })}`}
        >
          Export samples
        </a>
      </div>
      {error && (
        <p className="qs-error" role="alert">
          {error}{" "}
          <button className="refined-btn ghost" onClick={() => setRetry(n => n + 1)}>
            Retry
          </button>
        </p>
      )}
      <div className="qs-kpis qs-kpis-4" aria-busy={loading}>
        <Kpi
          lead
          label="latest day"
          value={number(latest?.steps)}
          unit="steps"
          meta={latest?.date ?? (loading ? "Loading…" : "no readings in this range")}
        />
        <Kpi
          label="daily average"
          value={number(summary?.mean)}
          unit="steps"
          meta="recorded days only"
        />
        <Kpi
          label="7-day trend"
          value={number(latest?.trend)}
          unit="steps"
          meta={latest ? `as of ${latest.date}` : "—"}
        />
        <Kpi
          label="range total"
          value={summary?.days ? number(summary.total) : "—"}
          unit="steps"
          meta={`${summary?.days ?? 0} recorded days`}
        />
      </div>
      <section className="qs-panel qs-bp-chart" aria-busy={loading}>
        <div className="qs-panel-head qs-ruled">
          <h2 className="qs-panel-title">Daily steps</h2>
          <div className="qs-muted">
            bars · daily total / line · 7-day trend
            <div className="qs-steps-loading-slot">{loading && <Spinner size="sm" />}</div>
          </div>
        </div>
        <div ref={ref}>
          <svg
            viewBox={`0 0 ${width} ${height}`}
            height={height}
            role="img"
            aria-label="Daily steps and seven-day trend"
          >
            <g className="qs-grid">
              {ticks.map(t => (
                <line key={t} x1={left} x2={width - right} y1={y(t)} y2={y(t)} />
              ))}
            </g>
            <g className="qs-axis-text">
              {ticks.map(t => (
                <text key={t} x="0" y={y(t) + 4}>
                  {number(t)}
                </text>
              ))}
              {dateTicks(days.map(d => d.date)).map(i => (
                <text key={i} x={x(i)} y={height - 6} textAnchor="middle">
                  {days[i].date.slice(5)}
                </text>
              ))}
              {!summary?.days && (
                <text x={width / 2} y="110" textAnchor="middle">
                  {data
                    ? "No step readings in this range"
                    : error
                      ? "Unable to load steps"
                      : "Loading…"}
                </text>
              )}
            </g>
            {days.map((d, i) =>
              d.steps == null ? null : (
                <rect
                  key={d.date}
                  className="qs-steps-bar"
                  x={x(i) - barWidth / 2}
                  y={y(d.steps)}
                  width={barWidth}
                  height={Math.max(2, bottom - y(d.steps))}
                  role="button"
                  tabIndex={0}
                  aria-label={`${d.date}: ${number(d.steps)} steps; show samples`}
                  aria-pressed={selected === d.date}
                  onClick={() => setSelected(d.date)}
                  onKeyDown={e => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelected(d.date);
                    }
                  }}
                >
                  <title>
                    {d.date}: {number(d.steps)} steps · {d.source}
                  </title>
                </rect>
              )
            )}
            <path
              className="qs-steps-trend"
              d={days
                .map((d, i) =>
                  d.trend == null
                    ? ""
                    : `${i > 0 && days[i - 1].trend != null ? "L" : "M"}${x(i)},${y(d.trend)}`
                )
                .join(" ")}
            />
          </svg>
        </div>
        <div className="qs-panel-foot">
          Samples are summed within each source.{" "}
          {(data?.source ?? source)
            ? "Showing only the selected source."
            : "Each day uses its highest source total; devices are never added together."}{" "}
          This may differ from Apple Health’s source priorities. Each sample belongs to its start
          date in its recorded timezone (New York when absent). The trend averages recorded days in
          the preceding seven calendar days, including the displayed day. Missing days stay missing.
        </div>
      </section>
      {selected && <Samples key={selected} {...props} date={selected} />}
      <section className="qs-panel qs-steps-totals">
        <div className="qs-panel-head">
          <h2 className="qs-panel-title">Daily totals</h2>
        </div>
        <div className="qs-table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Steps</th>
                <th>7-day trend</th>
                <th>Source used</th>
                <th>Samples</th>
              </tr>
            </thead>
            <tbody>
              {recorded.slice(currentPage * 30, (currentPage + 1) * 30).map(d => (
                <tr key={d.date}>
                  <td>
                    <button className="qs-text-btn" onClick={() => setSelected(d.date)}>
                      {d.date}
                    </button>
                  </td>
                  <td>{number(d.steps)}</td>
                  <td>{number(d.trend)}</td>
                  <td>{d.source}</td>
                  <td>{d.samples}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {recorded.length > 30 && (
          <div className="qs-panel-foot qs-actions">
            <button
              className="refined-btn ghost"
              disabled={currentPage === 0}
              onClick={() => setPage(currentPage - 1)}
            >
              Newer days
            </button>
            <span>
              Page {currentPage + 1} of {Math.ceil(recorded.length / 30)}
            </span>
            <button
              className="refined-btn ghost"
              disabled={(currentPage + 1) * 30 >= recorded.length}
              onClick={() => setPage(currentPage + 1)}
            >
              Older days
            </button>
          </div>
        )}
      </section>
    </>
  );
}
