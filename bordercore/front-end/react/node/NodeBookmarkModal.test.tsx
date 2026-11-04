import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NodeBookmarkModal from "./NodeBookmarkModal";
import { postBookmarkAction } from "./bookmarkApi";

vi.mock("./bookmarkApi", async importOriginal => ({
  ...(await importOriginal<typeof import("./bookmarkApi")>()),
  postBookmarkAction: vi.fn(),
}));
vi.mock("../common/SelectValue", () => ({
  SelectValue: ({
    onSelect,
    onSearchChange,
  }: {
    onSelect: (value: unknown) => void;
    onSearchChange: () => void;
  }) => (
    <>
      <button
        type="button"
        onClick={() => onSelect({ uuid: "existing-id", name: "Existing bookmark" })}
      >
        Choose result
      </button>
      <button type="button" onClick={onSearchChange}>
        Change search
      </button>
    </>
  ),
}));

function props() {
  return {
    open: true,
    item: null,
    nodeUuid: "node-id",
    saveUrl: "/save",
    searchUrl: "/search?query=",
    onClose: vi.fn(),
    onSaved: vi.fn(),
  };
}

beforeEach(() => {
  vi.mocked(postBookmarkAction).mockReset();
});

describe("NodeBookmarkModal", () => {
  it("saves a pasted URL and closes only after success", async () => {
    const p = props();
    vi.mocked(postBookmarkAction).mockResolvedValue({
      layout: "saved",
      warning: "No page metadata",
    });
    render(<NodeBookmarkModal {...p} />);
    await userEvent.type(screen.getByLabelText("Page URL"), "https://example.com/article");
    await userEvent.type(screen.getByLabelText(/Why I saved this/), "Useful later");
    await userEvent.click(screen.getByRole("button", { name: "Add bookmark" }));
    expect(postBookmarkAction).toHaveBeenCalledWith(
      "/save",
      expect.objectContaining({
        url: "https://example.com/article",
        node_uuid: "node-id",
        note: "Useful later",
      })
    );
    await waitFor(() => expect(p.onSaved).toHaveBeenCalledWith("saved", "No page metadata"));
    expect(p.onClose).toHaveBeenCalledOnce();
  });

  it("preserves form input and stays open on an API error", async () => {
    const p = props();
    vi.mocked(postBookmarkAction).mockRejectedValue(new Error("offline"));
    render(<NodeBookmarkModal {...p} />);
    await userEvent.type(screen.getByLabelText("Page URL"), "https://example.com/article");
    await userEvent.click(screen.getByRole("button", { name: "Add bookmark" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByLabelText("Page URL")).toHaveValue("https://example.com/article");
    expect(p.onClose).not.toHaveBeenCalled();
    expect(p.onSaved).not.toHaveBeenCalled();
  });

  it("attaches an existing bookmark, and clears stale selections when searching again", async () => {
    const p = props();
    vi.mocked(postBookmarkAction).mockResolvedValue({ layout: "attached" });
    render(<NodeBookmarkModal {...p} />);
    await userEvent.selectOptions(screen.getByLabelText("Source"), "existing");
    expect(screen.getByRole("button", { name: "Add bookmark" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Choose result" }));
    expect(screen.getByRole("button", { name: "Add bookmark" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Change search" }));
    expect(screen.getByRole("button", { name: "Add bookmark" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Choose result" }));
    await userEvent.click(screen.getByRole("button", { name: "Add bookmark" }));
    expect(postBookmarkAction).toHaveBeenCalledWith(
      "/save",
      expect.objectContaining({ bookmark_uuid: "existing-id" })
    );
    expect(vi.mocked(postBookmarkAction).mock.calls[0][1]).not.toHaveProperty("url");
  });
});
