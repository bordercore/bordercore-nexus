import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NodeBookmark from "./NodeBookmark";
import { postBookmarkAction } from "./bookmarkApi";
import type { BookmarkLayoutItem } from "./types";

vi.mock("./bookmarkApi", async importOriginal => ({
  ...(await importOriginal<typeof import("./bookmarkApi")>()),
  postBookmarkAction: vi.fn(),
}));

const item: BookmarkLayoutItem = {
  type: "bookmark",
  uuid: "card-id",
  bookmark_uuid: "bookmark-id",
  options: {
    display: "cover",
    title: "",
    description: "",
    image_url: "",
    note: "Read for the project",
  },
  bookmark: {
    name: "A useful article",
    url: "https://example.com/article",
    description: "A short explanation.",
    image_url: "https://example.com/hero.jpg",
    snapshot_url: "https://images.example.com/snapshot.png",
    thumbnail_url: "https://images.example.com/small.png",
    favicon_url: null,
    fetched_at: "2020-01-01T00:00:00Z",
    snapshot_requested_at: "",
  },
};

function props() {
  return {
    item,
    nodeUuid: "node-id",
    saveUrl: "/save",
    refreshUrl: "/refresh",
    removeUrl: "/remove",
    onEdit: vi.fn(),
    onLayout: vi.fn(),
    onExpand: vi.fn(),
  };
}

beforeEach(() => {
  vi.mocked(postBookmarkAction).mockReset();
});

describe("NodeBookmark", () => {
  it("shows a rich cover, source, description and personal note", async () => {
    const p = props();
    render(<NodeBookmark {...p} />);
    expect(screen.getByRole("img", { name: item.bookmark!.name })).toHaveAttribute(
      "src",
      item.bookmark!.image_url
    );
    expect(screen.getByRole("link", { name: /a useful article/i })).toHaveAttribute(
      "href",
      item.bookmark!.url
    );
    expect(screen.getByText("example.com")).toBeInTheDocument();
    expect(screen.getByText("A short explanation.")).toBeInTheDocument();
    expect(screen.getByText(/Read for the project/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /expand preview/i }));
    expect(p.onExpand).toHaveBeenCalledWith(item.bookmark!.image_url);
  });

  it("falls back to a screenshot, then to a readable placeholder", () => {
    render(<NodeBookmark {...props()} />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByRole("img")).toHaveAttribute("src", item.bookmark!.snapshot_url);
    fireEvent.error(screen.getByRole("img"));
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByText("Preview unavailable")).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", item.bookmark!.url);
  });

  it("persists the preview mode without discarding the personal note", async () => {
    const p = props();
    vi.mocked(postBookmarkAction).mockResolvedValue({ layout: "updated" });
    render(<NodeBookmark {...p} />);
    await userEvent.click(screen.getByRole("button", { name: "Page snapshot" }));
    expect(postBookmarkAction).toHaveBeenCalledWith(
      "/save",
      expect.objectContaining({
        uuid: "card-id",
        display: "snapshot",
        note: "Read for the project",
      })
    );
    await waitFor(() => expect(p.onLayout).toHaveBeenCalledWith("updated"));
  });

  it("removes the component using the node endpoint", async () => {
    const p = props();
    vi.mocked(postBookmarkAction).mockResolvedValue({ layout: "removed" });
    const { container } = render(<NodeBookmark {...p} />);
    await userEvent.click(container.querySelector(".dropdown-trigger")!);
    await userEvent.click(screen.getByRole("button", { name: "Remove from node" }));
    expect(postBookmarkAction).toHaveBeenCalledWith("/remove", {
      node_uuid: "node-id",
      uuid: "card-id",
    });
    await waitFor(() => expect(p.onLayout).toHaveBeenCalledWith("removed"));
  });

  it("keeps the card and reports a failed refresh", async () => {
    vi.mocked(postBookmarkAction).mockRejectedValue(new Error("offline"));
    const p = props();
    const { container } = render(<NodeBookmark {...p} />);
    await userEvent.click(container.querySelector(".dropdown-trigger")!);
    await userEvent.click(screen.getByRole("button", { name: "Refresh preview" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("link")).toBeInTheDocument();
    expect(p.onLayout).not.toHaveBeenCalled();
  });

  it("shows a removable tombstone for a deleted bookmark", () => {
    render(<NodeBookmark {...props()} item={{ ...item, bookmark: null }} />);
    expect(screen.getByText(/no longer available/)).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("does not render executable URLs from layout data", () => {
    render(
      <NodeBookmark
        {...props()}
        item={{
          ...item,
          options: { ...item.options, image_url: "javascript:alert(1)" },
          bookmark: { ...item.bookmark!, url: "javascript:alert(1)" },
        }}
      />
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAttribute("src", item.bookmark!.image_url);
  });
});
