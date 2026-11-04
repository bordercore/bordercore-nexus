import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axios from "axios";
import NodeDrill from "./NodeDrill";
import { postDrillAction } from "./drillApi";
import type { DrillLayoutItem } from "./types";

vi.mock("./drillApi", async importOriginal => ({
  ...(await importOriginal<typeof import("./drillApi")>()),
  postDrillAction: vi.fn(),
}));

const item: DrillLayoutItem = {
  type: "drill",
  uuid: "component",
  tag_id: 12,
  drill: {
    name: "6502 opcodes",
    total: 56,
    due: 12,
    retained: 78,
    intervals: [1, 3, 7, 14],
    study_url: "/drill/start_study_session?study_method=tag&tags=6502+opcodes",
    study_setup_url: "/drill/?study_tag=6502+opcodes",
  },
};

function props() {
  return {
    item,
    nodeUuid: "node",
    infoUrl: "/drill-info",
    removeUrl: "/remove",
    onEdit: vi.fn(),
    onLayout: vi.fn(),
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.mocked(postDrillAction).mockReset();
});

describe("NodeDrill", () => {
  it("renders the card's tag, due count, retained meter and card count", () => {
    render(<NodeDrill {...props()} />);
    expect(screen.getByRole("link", { name: "6502 opcodes" })).toHaveAttribute(
      "href",
      item.drill!.study_url
    );
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText(/due today/)).toBeInTheDocument();
    expect(screen.getByText("78% retained")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "78");
    expect(screen.getByText("56 cards")).toBeInTheDocument();
  });

  it("uses an empty state for tags without questions", () => {
    render(
      <NodeDrill
        {...props()}
        item={{ ...item, drill: { ...item.drill!, total: 0, due: 0, retained: 0 } }}
      />
    );
    expect(screen.getByText("No cards yet")).toBeInTheDocument();
    expect(screen.getByText("0 cards")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "0");
  });

  it("refreshes current statistics on window focus without starting a study session", async () => {
    const get = vi
      .spyOn(axios, "get")
      .mockResolvedValue({ data: { drill: { ...item.drill!, due: 0, retained: 100 } } });
    render(<NodeDrill {...props()} />);
    expect(get).not.toHaveBeenCalled();
    fireEvent(window, new Event("focus"));
    expect(await screen.findByText("100% retained")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith(
      "/drill-info",
      expect.objectContaining({ params: { node_uuid: "node", uuid: "component" } })
    );
  });

  it("keeps the previous statistics visible on a failed refresh", async () => {
    vi.spyOn(axios, "get").mockRejectedValue(new Error("offline"));
    render(<NodeDrill {...props()} />);
    fireEvent(window, new Event("focus"));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("78% retained")).toBeInTheDocument();
  });

  it("opens the tag editor and removes only the node component", async () => {
    const p = props();
    vi.mocked(postDrillAction).mockResolvedValue({ layout: "updated" });
    render(<NodeDrill {...p} />);
    await userEvent.click(screen.getByLabelText("Drill actions"));
    await userEvent.click(screen.getByRole("button", { name: "Change tag" }));
    expect(p.onEdit).toHaveBeenCalledOnce();
    await userEvent.click(screen.getByLabelText("Drill actions"));
    await userEvent.click(screen.getByRole("button", { name: "Remove from node" }));
    expect(postDrillAction).toHaveBeenCalledWith("/remove", {
      node_uuid: "node",
      uuid: "component",
    });
    await waitFor(() => expect(p.onLayout).toHaveBeenCalledWith("updated"));
  });

  it("offers the study dialog in a new tab without starting a session", async () => {
    render(<NodeDrill {...props()} />);
    await userEvent.click(screen.getByLabelText("Drill actions"));
    const link = screen.getByRole("link", { name: "Study this tag" });
    expect(link).toHaveAttribute("href", item.drill!.study_setup_url);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(postDrillAction).not.toHaveBeenCalled();
  });

  it("handles a deleted tag and offers a replacement", async () => {
    render(<NodeDrill {...props()} item={{ ...item, drill: null }} />);
    expect(screen.getByText(/tag is no longer available/)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Drill actions"));
    expect(screen.getByRole("button", { name: "Change tag" })).toBeEnabled();
    expect(screen.queryByRole("link", { name: "Study this tag" })).not.toBeInTheDocument();
  });
});
