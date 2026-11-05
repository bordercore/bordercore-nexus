import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NodeCard from "./NodeCard";
import type { NodeListItem } from "./types";

function makeNode(overrides: Partial<NodeListItem> = {}): NodeListItem {
  return {
    uuid: "uuid-1",
    name: "python",
    modified: "2026-04-15T12:00:00Z",
    collection_count: 2,
    todo_count: 1,
    pinned: false,
    content_counts: { images: 3, bookmarks: 0, notes: 2, drills: 0, todos: 1 },
    ...overrides,
  };
}

const DETAIL_URL = "/node/uuid-1/";

describe("NodeCard", () => {
  it("renders the node name inside the card heading", () => {
    render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    expect(screen.getByRole("heading", { name: "python" })).toBeInTheDocument();
  });

  it("links to the provided detail URL", () => {
    const { container } = render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    const link = container.querySelector<HTMLAnchorElement>("a.nl-card");
    expect(link).not.toBeNull();
    expect(link?.getAttribute("href")).toBe(DETAIL_URL);
  });

  it("shows the pinned indicator only when the node is pinned", () => {
    const { rerender } = render(
      <NodeCard node={makeNode({ pinned: false })} detailUrl={DETAIL_URL} />
    );
    expect(screen.queryByTitle("pinned")).not.toBeInTheDocument();

    rerender(<NodeCard node={makeNode({ pinned: true })} detailUrl={DETAIL_URL} />);
    expect(screen.getByTitle("pinned")).toBeInTheDocument();
  });

  it("draws one value ring per non-zero type, outermost first", () => {
    const { container } = render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    const values = [...container.querySelectorAll("circle.nl-ring-value")];
    expect(values.map(c => [c.getAttribute("data-type"), c.getAttribute("r")])).toEqual([
      ["images", "44"],
      ["notes", "36"],
      ["todos", "28"],
    ]);
    expect(container.querySelectorAll("circle.nl-ring-track")).toHaveLength(3);
    expect(container.querySelector(".nl-rings-total")?.textContent).toBe("6");
  });

  it("shows a legend entry with the count for each non-zero type", () => {
    const { container } = render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    const items = [...container.querySelectorAll(".nl-legend-item")];
    expect(items.map(li => li.getAttribute("title"))).toEqual(["images", "notes", "todos"]);
    expect(items.map(li => li.textContent)).toEqual(["3 images", "2 notes", "1 todos"]);
  });

  it("renders an empty node as a dashed ring with a zero total and no legend", () => {
    const { container } = render(
      <NodeCard node={makeNode({ content_counts: undefined })} detailUrl={DETAIL_URL} />
    );
    expect(container.querySelector("a.nl-card")?.className).toMatch(/\bempty\b/);
    expect(container.querySelector("circle.nl-ring-empty")).toBeInTheDocument();
    expect(container.querySelector("circle.nl-ring-value")).not.toBeInTheDocument();
    expect(container.querySelector(".nl-rings-total")?.textContent).toBe("0");
    expect(container.querySelector(".nl-legend")).not.toBeInTheDocument();
    expect(container.querySelector("a.nl-card")).not.toHaveAttribute("data-dominant");
  });

  it("tags the card with its dominant content type and shows the relative time", () => {
    const { container } = render(
      <NodeCard node={makeNode({ modified: "2022-04-15T12:00:00Z" })} detailUrl={DETAIL_URL} />
    );
    expect(container.querySelector("a.nl-card")).toHaveAttribute("data-dominant", "images");
    expect(container.querySelector(".nl-rel")?.textContent).toMatch(/^\d+y ago$/);
  });

  it("explains every content type, the total and the date in a hover tooltip", async () => {
    const user = userEvent.setup();
    render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

    await user.hover(screen.getByRole("link"));
    // The hover open delay is 1000ms, which equals findBy's default timeout.
    const tip = await screen.findByRole("tooltip", {}, { timeout: 2000 });
    const rows = [...tip.querySelectorAll(".nct-rows .nct-row")].map(r => [
      r.querySelector(".nct-label")?.textContent,
      r.querySelector(".nct-count")?.textContent,
      r.classList.contains("zero"),
    ]);
    expect(rows).toEqual([
      ["images", "3", false],
      ["bookmarks", "0", true],
      ["notes", "2", false],
      ["drills", "0", true],
      ["todos", "1", false],
    ]);
    expect(tip.querySelector(".nct-total .nct-count")?.textContent).toBe("6");
    expect(tip.querySelector(".nct-row.dominant .nct-label")?.textContent).toBe("images");
    expect(tip.querySelector(".nct-modified")?.textContent).toMatch(/· fresh$/);
    expect(screen.getByRole("link")).toHaveAttribute("aria-describedby", tip.id);

    await user.unhover(screen.getByRole("link"));
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("opens the tooltip on keyboard focus and closes it on Escape", async () => {
    const user = userEvent.setup();
    render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    await user.tab();
    expect(await screen.findByRole("tooltip")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("renders member images as lazy decorative backgrounds without changing the link", () => {
    const { container } = render(
      <NodeCard
        node={makeNode({ background_images: ["https://example.com/photo.jpg"] })}
        detailUrl={DETAIL_URL}
      />
    );
    const image = container.querySelector(".nl-card-background img");
    expect(image).toHaveAttribute("src", "https://example.com/photo.jpg");
    expect(image).toHaveAttribute("alt", "");
    expect(image).toHaveAttribute("loading", "lazy");
    expect(container.querySelector(".nl-card-background")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByRole("link")).toHaveAttribute("href", DETAIL_URL);
  });

  it("tries another member image on failure and drops the layer when all fail", () => {
    const { container } = render(
      <NodeCard
        node={makeNode({
          background_images: ["https://example.com/missing.jpg", "https://example.com/next.jpg"],
        })}
        detailUrl={DETAIL_URL}
      />
    );
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector("img")).toHaveAttribute("src", "https://example.com/next.jpg");
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector(".nl-card-background")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "python" })).toBeInTheDocument();
  });

  it("resets a failed background when the node's member images change", () => {
    const { container, rerender } = render(
      <NodeCard
        node={makeNode({ background_images: ["https://example.com/old.jpg"] })}
        detailUrl={DETAIL_URL}
      />
    );
    fireEvent.error(container.querySelector("img")!);
    rerender(
      <NodeCard
        node={makeNode({ background_images: ["https://example.com/new.jpg"] })}
        detailUrl={DETAIL_URL}
      />
    );
    expect(container.querySelector("img")).toHaveAttribute("src", "https://example.com/new.jpg");
  });

  it("keeps the plain card when no member image is available", () => {
    const { container } = render(<NodeCard node={makeNode()} detailUrl={DETAIL_URL} />);
    expect(container.querySelector(".nl-card-background")).not.toBeInTheDocument();
  });
});
