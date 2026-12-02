import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import BlobCardGrid from "../BlobCardGrid";
import type { DashboardBlob } from "../types";

const pdf: DashboardBlob = {
  uuid: "09731014-25ac-4ae9-971d-c5cf0ac6d460",
  name: "HDMI converter manual",
  url: "/blob/09731014-25ac-4ae9-971d-c5cf0ac6d460/",
  external_url: "",
  doctype: "blob",
  tags: [],
  bucket: "today",
  created_rel: "just now",
  importance: 1,
  is_starred: false,
  is_pinned: false,
  cover_url: "https://example.com/cover.jpg",
  content: "",
  back_refs: 0,
  size: "900 kB",
  num_pages: 2,
  duration: "",
  content_type: "application/pdf",
};

describe("PDF cards in Recent Blobs", () => {
  it("displays a cover for a PDF classified as a blob", () => {
    render(<BlobCardGrid blobs={[pdf]} onTagClick={vi.fn()} />);

    const card = screen.getByRole("link", { name: /HDMI converter manual/ });
    expect(card.querySelector("img")).toHaveAttribute("src", pdf.cover_url);
    expect(screen.getByText("PDF")).toBeInTheDocument();
  });

  it("keeps the placeholder for files without a cover", () => {
    const { container } = render(
      <BlobCardGrid blobs={[{ ...pdf, cover_url: "" }]} onTagClick={vi.fn()} />
    );

    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("2 pages")).toBeInTheDocument();
  });

  it("falls back on image failure and tries a replacement cover", () => {
    const { container, rerender } = render(<BlobCardGrid blobs={[pdf]} onTagClick={vi.fn()} />);
    fireEvent.error(container.querySelector("img")!);

    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("2 pages")).toBeInTheDocument();

    const updated = { ...pdf, cover_url: `${pdf.cover_url}?v=2` };
    rerender(<BlobCardGrid blobs={[updated]} onTagClick={vi.fn()} />);
    expect(container.querySelector("img")).toHaveAttribute("src", updated.cover_url);
  });
});
