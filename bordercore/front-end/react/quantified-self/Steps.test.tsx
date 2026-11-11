import React from "react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Steps from "./Steps";
import ReadingForm from "./ReadingForm";
import { api } from "./api";
import { StepsData } from "./types";

vi.mock("./api", async importOriginal => ({
  ...(await importOriginal<typeof import("./api")>()),
  api: vi.fn(),
  today: () => "2025-01-10",
}));
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
const days = [
  { date: "2025-01-08", steps: 1200, trend: 1200, source: "Watch", samples: 2 },
  { date: "2025-01-09", steps: null, trend: 1200, source: null, samples: 0 },
  { date: "2025-01-10", steps: 0, trend: 600, source: "Watch", samples: 1 },
];
const data: StepsData = {
  days,
  sources: [
    { id: 1, name: "Watch" },
    { id: 2, name: "Phone" },
  ],
  source: "",
  timezone: "America/New_York",
  summary: { days: 2, total: 1200, mean: 600, latest: days[2] },
};
function setup() {
  const props = {
    root: "/qs/",
    start: "2025-01-08",
    end: "2025-01-10",
    revision: 0,
    onRange: vi.fn(),
    onAdd: vi.fn(),
    onEdit: vi.fn(),
    onChanged: vi.fn(),
    onImport: vi.fn(),
  };
  const view = render(<Steps {...props} />);
  return { ...props, view };
}
it("shows daily totals, preserves zero and gaps, and fetches the selected source", async () => {
  vi.mocked(api)
    .mockResolvedValueOnce(data)
    .mockResolvedValue({ ...data, source: "2" });
  setup();
  expect(
    await screen.findByRole("button", { name: "2025-01-10: 0 steps; show samples" })
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /2025-01-09:.*show samples/ })
  ).not.toBeInTheDocument();
  expect(screen.getByText("daily average").parentElement).toHaveTextContent("600steps");
  expect(screen.getByText(/Each day uses its highest source total/)).toBeInTheDocument();
  await userEvent.setup().selectOptions(screen.getByRole("combobox", { name: "Step source" }), "2");
  expect(api).toHaveBeenLastCalledWith(
    "/qs/steps/summary/?start=2025-01-08&end=2025-01-10&source=2"
  );
  expect(await screen.findByText(/Showing only the selected source/)).toBeInTheDocument();
});
it("loads samples only for a selected day and exposes corrections", async () => {
  const row = {
    uuid: "one",
    date: "2025-01-08",
    time: "08:00:00",
    end: "2025-01-08T13:10:00+00:00",
    value: "1200",
    source: "Watch",
    external_id: "",
    excluded: false,
    note: "",
  };
  vi.mocked(api).mockImplementation(async url =>
    url.includes("summary") ? data : { count: 1, results: [row] }
  );
  const props = setup();
  const bar = await screen.findByRole("button", { name: "2025-01-08: 1,200 steps; show samples" });
  bar.focus();
  await userEvent.setup().keyboard("{Enter}");
  const table = await screen.findByRole("table", {
    name: "Step samples · 2025-01-08 · all sources",
  });
  expect(api).toHaveBeenCalledWith(
    "/qs/steps/records/?start=2025-01-08&end=2025-01-08&limit=20000"
  );
  await userEvent.setup().click(within(table).getByRole("button", { name: /edit/i }));
  expect(props.onEdit).toHaveBeenCalledWith(row);
});
it("offers retry after an error and an import action when empty", async () => {
  vi.mocked(api)
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue({
      ...data,
      days: [],
      summary: { days: 0, total: 0, mean: null, latest: null },
    });
  const props = setup();
  expect(await screen.findByRole("alert")).toHaveTextContent("offline");
  await userEvent.setup().click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No step readings in this range")).toBeInTheDocument();
  await userEvent.setup().click(screen.getByRole("button", { name: "Import step history" }));
  expect(props.onImport).toHaveBeenCalled();
});
it("saves a zero-step manual entry with count units", async () => {
  vi.mocked(api).mockResolvedValue({});
  render(<ReadingForm kind="steps" root="/qs/" unit="lb" onSaved={vi.fn()} onClose={vi.fn()} />);
  const user = userEvent.setup();
  const input = screen.getByRole("spinbutton", { name: "Steps" });
  expect(input).toHaveAttribute("step", "1");
  expect(input).toHaveAttribute("min", "0");
  await user.type(input, "0");
  await user.click(screen.getByRole("button", { name: "Save reading" }));
  expect(api).toHaveBeenCalledWith(
    "/qs/steps/records/",
    "POST",
    expect.objectContaining({ value: "0", unit: "count" })
  );
});

it("keeps the existing results and page rows in place while a new range loads", async () => {
  let resolve!: (value: StepsData) => void;
  vi.mocked(api)
    .mockResolvedValueOnce(data)
    .mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
  const { view, ...props } = setup();
  const bar = await screen.findByRole("button", { name: "2025-01-08: 1,200 steps; show samples" });
  const card = screen.getByText("daily average").parentElement!;
  const rowCount = view.container.children.length;
  view.rerender(<Steps {...props} start="2024-12-01" />);
  expect(card).toHaveTextContent("600steps");
  expect(bar).toBeInTheDocument();
  expect(card.parentElement).toHaveAttribute("aria-busy", "true");
  expect(view.container.children).toHaveLength(rowCount);
  expect(screen.getByRole("status", { name: "Loading" }).closest(".qs-panel-head")).not.toBeNull();
  const updated = {
    ...data,
    days: [{ ...days[0], steps: 2400 }],
    summary: { ...data.summary, mean: 2400 },
  };
  await act(async () => resolve(updated));
  expect(card).toHaveTextContent("2,400steps");
  expect(card.parentElement).toHaveAttribute("aria-busy", "false");
  expect(view.container.children).toHaveLength(rowCount);
  expect(screen.queryByRole("status", { name: "Loading" })).not.toBeInTheDocument();
});

it("ignores an older range response while the latest request is pending", async () => {
  let resolveOld!: (value: StepsData) => void;
  let resolveNew!: (value: StepsData) => void;
  vi.mocked(api)
    .mockResolvedValueOnce(data)
    .mockImplementationOnce(
      () =>
        new Promise(done => {
          resolveOld = done;
        })
    )
    .mockImplementationOnce(
      () =>
        new Promise(done => {
          resolveNew = done;
        })
    );
  const { view, ...props } = setup();
  await screen.findByRole("button", { name: "2025-01-08: 1,200 steps; show samples" });
  view.rerender(<Steps {...props} start="2024-12-01" />);
  view.rerender(<Steps {...props} start="2024-11-01" />);
  await act(async () => resolveOld({ ...data, summary: { ...data.summary, mean: 999 } }));
  expect(screen.getByText("daily average").parentElement).toHaveTextContent("600steps");
  expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
  await act(async () => resolveNew({ ...data, summary: { ...data.summary, mean: 3000 } }));
  expect(screen.getByText("daily average").parentElement).toHaveTextContent("3,000steps");
  expect(screen.queryByRole("status", { name: "Loading" })).not.toBeInTheDocument();
});

it("clears stale results and ends loading when a range refresh fails", async () => {
  vi.mocked(api).mockResolvedValueOnce(data).mockRejectedValueOnce(new Error("offline"));
  const { view, ...props } = setup();
  await screen.findByRole("button", { name: "2025-01-08: 1,200 steps; show samples" });
  view.rerender(<Steps {...props} start="2024-12-01" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("offline");
  expect(screen.getByText("daily average").parentElement).toHaveTextContent("—");
  expect(screen.queryByRole("status", { name: "Loading" })).not.toBeInTheDocument();
});
