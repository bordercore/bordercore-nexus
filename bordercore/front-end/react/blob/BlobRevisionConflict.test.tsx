import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BlobUpdatePage } from "./BlobUpdatePage";

const post = vi.fn();
const get = vi.fn();
vi.mock("axios", () => ({
  default: Object.assign(vi.fn(), {
    post: (...args: unknown[]) => post(...args),
    get: (...args: unknown[]) => get(...args),
    defaults: {},
  }),
}));
vi.mock("../utils/reactUtils", () => ({
  EventBus: { $emit: vi.fn() },
  doGet: vi.fn(),
  doPost: vi.fn(),
}));

const props: React.ComponentProps<typeof BlobUpdatePage> = {
  initialRevision: 7,
  blobUuid: "document-uuid",
  initialName: "Draft title",
  initialDate: "2026-11-13",
  initialDateFormat: "standard",
  initialContent: "Local draft",
  initialTags: [],
  initialNote: "",
  initialImportance: false,
  initialIsNote: true,
  initialIsBook: false,
  initialMathSupport: false,
  initialFileName: "",
  initialMetadata: [],
  templateList: [],
  urls: {
    submit: "/save",
    document: "/document",
    tagSearch: "/tags",
    metadataNameSearch: "/metadata",
    getTemplate: "/template",
    updateCoverImage: "/cover",
    updatePageNumber: "/page",
    parseDate: "/date",
    blobDetail: "/detail",
    list: "/list",
    detail: "/detail",
  },
};
const remote = {
  revision: 8,
  content: "AI changes",
  name: "Updated title",
  tags: ["new-tag"],
  metadata: [],
};

beforeEach(() => {
  post.mockReset();
  get.mockReset();
  post.mockRejectedValue({
    response: { status: 409, data: { detail: "This document changed", revision: 8 } },
  });
  get.mockResolvedValue({ data: remote });
});

describe("revision conflicts", () => {
  it("keeps GhostText edits made while a successful save is in flight", async () => {
    let complete!: (response: { data: { revision: number; uuid: string } }) => void;
    post.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          complete = resolve;
        })
    );
    render(<BlobUpdatePage {...props} />);
    const editor = screen.getByRole("textbox", { name: "Document content" });
    const save = screen.getByRole("button", { name: /^save$/i });
    fireEvent.click(save);
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(
      editor,
      "Newer GhostText draft"
    );
    complete({ data: { revision: 8, uuid: "document-uuid" } });
    await waitFor(() => expect(save).toBeEnabled());
    expect(editor).toHaveValue("Newer GhostText draft");
    fireEvent.click(save);
    await screen.findByDisplayValue("AI changes");
    expect(post.mock.calls[1][1].get("expected_revision")).toBe("8");
    expect(post.mock.calls[1][1].get("content")).toBe("Newer GhostText draft");
  });

  it("keeps the draft, blocks retries, and only advances the base after explicit reconciliation", async () => {
    render(<BlobUpdatePage {...props} />);
    const editor = screen.getByRole("textbox", { name: "Document content" });
    fireEvent.change(editor, { target: { value: "My edited draft" } });
    const save = screen.getByRole("button", { name: /^save$/i });
    fireEvent.click(save);
    await screen.findByDisplayValue("AI changes");
    expect(post.mock.calls[0][1].get("expected_revision")).toBe("7");
    expect(post.mock.calls[0][1].get("content")).toBe("My edited draft");
    expect(editor).toHaveValue("My edited draft");
    expect(save).toBeDisabled();
    fireEvent.keyDown(window, { key: "s", ctrlKey: true });
    expect(post).toHaveBeenCalledTimes(1);
    fireEvent.change(editor, { target: { value: "Merged draft with AI changes" } });
    fireEvent.click(screen.getByRole("button", { name: "I have merged these changes" }));
    get.mockResolvedValue({ data: { ...remote, revision: 9, content: "Another AI change" } });
    fireEvent.click(save);
    await screen.findByDisplayValue("Another AI change");
    expect(post.mock.calls[1][1].get("expected_revision")).toBe("8");
    expect(post.mock.calls[1][1].get("content")).toBe("Merged draft with AI changes");
    expect(editor).toHaveValue("Merged draft with AI changes");
    expect(save).toBeDisabled();
  });

  it("preserves GhostText DOM edits across a conflict rerender", async () => {
    render(<BlobUpdatePage {...props} />);
    const editor = screen.getByRole("textbox", { name: "Document content" });
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(
      editor,
      "GhostText draft"
    );
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await screen.findByDisplayValue("AI changes");
    expect(post.mock.calls[0][1].get("content")).toBe("GhostText draft");
    expect(editor).toHaveValue("GhostText draft");
  });

  it("keeps saving blocked when comparison loading fails and allows retrying the read", async () => {
    get.mockRejectedValueOnce(new Error("offline"));
    render(<BlobUpdatePage {...props} />);
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await screen.findByText(/could not be loaded/);
    expect(screen.getByRole("button", { name: "I have merged these changes" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Refresh comparison" }));
    await screen.findByDisplayValue("AI changes");
    expect(screen.getByRole("button", { name: /^save$/i })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "Document content" })).toBeInTheDocument();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  });
});

it("edits Org without Markdown insertion controls and saves the selected format", async () => {
  render(<BlobUpdatePage {...props} initialContentFormat="org" initialContent={"* Heading\n\n"} />);
  expect(screen.queryByRole("button", { name: "Bold" })).not.toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: "Source format" })).toHaveValue("org");
  const editor = screen.getByRole("textbox", { name: "Document content" });
  expect(editor).toHaveValue("* Heading\n\n");
  fireEvent.click(screen.getByRole("button", { name: /^save$/i }));
  await screen.findByDisplayValue("AI changes");
  expect(post.mock.calls[0][1].get("content_format")).toBe("org");
  expect(post.mock.calls[0][1].get("content")).toBe("* Heading\n\n");
  fireEvent.change(screen.getByRole("combobox", { name: "Source format" }), {
    target: { value: "markdown" },
  });
  expect(editor).toHaveValue("* Heading\n\n");
  expect(screen.getByRole("button", { name: "Bold" })).toBeInTheDocument();
});
