import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import axios from "axios";
import userEvent from "@testing-library/user-event";
import NodeDrillModal from "./NodeDrillModal";
import { postDrillAction } from "./drillApi";
import type { DrillLayoutItem } from "./types";

vi.mock("./drillApi", async importOriginal => ({
  ...(await importOriginal<typeof import("./drillApi")>()),
  postDrillAction: vi.fn(),
}));
async function chooseTag() {
  await userEvent.type(screen.getByRole("combobox", { name: "Tag" }), "6502");
  await userEvent.click(await screen.findByRole("option", { name: "6502 opcodes" }));
}

function props(item: DrillLayoutItem | null = null) {
  return {
    open: true,
    item,
    nodeUuid: "node",
    saveUrl: "/save",
    searchUrl: "/search?query=",
    onClose: vi.fn(),
    onSaved: vi.fn(),
  };
}
beforeEach(() => {
  vi.restoreAllMocks();
  vi.mocked(postDrillAction).mockReset();
  vi.spyOn(axios, "get").mockResolvedValue({ data: [{ id: 12, name: "6502 opcodes" }] });
});

describe("NodeDrillModal", () => {
  it("requires a selected tag and saves it before closing", async () => {
    const p = props();
    vi.mocked(postDrillAction).mockResolvedValue({ layout: "saved" });
    render(<NodeDrillModal {...p} />);
    expect(screen.getByRole("button", { name: "Add drill" })).toBeDisabled();
    await chooseTag();
    await userEvent.click(screen.getByRole("button", { name: "Add drill" }));
    expect(postDrillAction).toHaveBeenCalledWith("/save", { node_uuid: "node", tag_id: "12" });
    await waitFor(() => expect(p.onSaved).toHaveBeenCalledWith("saved"));
    expect(p.onClose).toHaveBeenCalledOnce();
  });

  it("invalidates a selection when the user searches again", async () => {
    render(<NodeDrillModal {...props()} />);
    await chooseTag();
    expect(screen.getByRole("button", { name: "Add drill" })).toBeEnabled();
    await userEvent.type(screen.getByRole("combobox", { name: "Tag" }), "new");
    expect(screen.getByRole("button", { name: "Add drill" })).toBeDisabled();
  });

  it("keeps the editor open if saving fails", async () => {
    const p = props();
    vi.mocked(postDrillAction).mockRejectedValue(new Error("offline"));
    render(<NodeDrillModal {...p} />);
    await chooseTag();
    await userEvent.click(screen.getByRole("button", { name: "Add drill" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(p.onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Add drill" })).toBeEnabled();
  });

  it("uses keyboard selection and keeps the dialog open when Escape dismisses results", async () => {
    const p = props();
    render(<NodeDrillModal {...p} />);
    await userEvent.type(screen.getByRole("combobox", { name: "Tag" }), "6502");
    await screen.findByRole("option", { name: "6502 opcodes" });
    await userEvent.keyboard("{Escape}");
    expect(p.onClose).not.toHaveBeenCalled();
    await userEvent.type(screen.getByRole("combobox", { name: "Tag" }), "6502");
    await screen.findByRole("option", { name: "6502 opcodes" });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByRole("button", { name: "Add drill" })).toBeEnabled();
  });

  it("encodes search text and reports failed searches", async () => {
    vi.mocked(axios.get).mockRejectedValue(new Error("offline"));
    render(<NodeDrillModal {...props()} />);
    await userEvent.type(screen.getByRole("combobox", { name: "Tag" }), "c & cpu");
    expect(axios.get).toHaveBeenLastCalledWith("/search?query=c%20%26%20cpu");
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load tags");
    expect(screen.getByRole("button", { name: "Add drill" })).toBeDisabled();
  });

  it("includes the component ID when changing an existing tag", async () => {
    const p = props({
      type: "drill",
      uuid: "component",
      tag_id: 9,
      drill: {
        name: "old tag",
        total: 0,
        due: 0,
        retained: 0,
        intervals: [],
        study_url: "/drill/",
        study_setup_url: "/drill/?study_tag=old+tag",
      },
    });
    vi.mocked(postDrillAction).mockResolvedValue({ layout: "edited" });
    render(<NodeDrillModal {...p} />);
    await chooseTag();
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(postDrillAction).toHaveBeenCalledWith("/save", {
      node_uuid: "node",
      uuid: "component",
      tag_id: "12",
    });
  });
});
