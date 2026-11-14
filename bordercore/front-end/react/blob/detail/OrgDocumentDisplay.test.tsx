import React from "react";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { BlobDetailPage } from "./BlobDetailPage";
import type { BlobDetailPageProps } from "../types";
vi.mock("./Rail", () => ({ Rail: () => null }));
vi.mock("./Hero", () => ({
  Hero: ({ onEnterFullscreen }: { onEnterFullscreen: () => void }) => (
    <button onClick={onEnterFullscreen}>Read fullscreen</button>
  ),
}));
vi.mock("../../utils/reactUtils", () => ({
  doGet: vi.fn(),
  doPost: vi.fn(),
  EventBus: { $emit: vi.fn() },
}));
const props: BlobDetailPageProps = {
  blob: {
    uuid: "org-document",
    name: "Document",
    content: "* Original Org source",
    contentFormat: "org",
    renderedHtml:
      '<a name="section_1"></a><h1 id="overview">Rendered heading</h1><script>alert(1)</script>',
    tags: [],
    isNote: true,
    isVideo: false,
    isImage: false,
    isPdf: false,
    isAudio: false,
    mathSupport: false,
    hasBeenModified: false,
  },
  urls: {} as BlobDetailPageProps["urls"],
  blobUrls: [],
  initialCollectionList: [],
  initialElasticsearchInfo: {},
  backReferences: [],
  tree: { label: "Root", nodes: [] },
  metadataMisc: {},
  nodeList: [],
  isPinnedNote: false,
};
it("uses sanitized Org HTML and matching anchors in detail and fullscreen", () => {
  const { container } = render(<BlobDetailPage {...props} />);
  expect(screen.getByRole("heading", { name: "Rendered heading" })).toBeInTheDocument();
  expect(screen.queryByText("* Original Org source")).not.toBeInTheDocument();
  expect(container.querySelector('a[name="section_1"]')).toBeInTheDocument();
  expect(container.querySelector("script")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Read fullscreen" }));
  const reader = screen.getByRole("dialog", { name: "Fullscreen reader" });
  expect(within(reader).getByRole("heading", { name: "Rendered heading" })).toBeInTheDocument();
  expect(reader.querySelector("script")).toBeNull();
});
it("keeps the existing Markdown display path", () => {
  render(
    <BlobDetailPage
      {...props}
      blob={{
        ...props.blob,
        contentFormat: "markdown",
        content: "# Markdown heading\n\n**Bold text**",
      }}
    />
  );
  expect(screen.getByRole("heading", { name: "Markdown heading" })).toBeInTheDocument();
  expect(screen.getByText("Bold text").tagName).toBe("STRONG");
});
it("shows a rendering failure with escaped source", () => {
  render(
    <BlobDetailPage
      {...props}
      blob={{
        ...props.blob,
        renderError: "Renderer unavailable.",
        renderedHtml: "<pre>* Original Org source</pre>",
      }}
    />
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Renderer unavailable");
  expect(screen.getByText("* Original Org source")).toBeInTheDocument();
});
