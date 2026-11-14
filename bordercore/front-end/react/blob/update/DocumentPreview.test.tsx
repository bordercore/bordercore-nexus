import React from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { DocumentPreview } from "./DocumentPreview";
const post = vi.fn();
vi.mock("axios", () => ({
  default: { post: (...args: unknown[]) => post(...args), isAxiosError: () => true },
}));
beforeEach(() => {
  post.mockReset();
});

it("previews unsaved source and sanitizes the returned HTML", async () => {
  post.mockResolvedValue({
    data: { html: '<h2>Heading</h2><script>alert(1)</script><img onerror="alert(1)">' },
  });
  const { container } = render(
    <DocumentPreview url="/preview" contentFormat="org" getSource={() => "* Heading"} />
  );
  fireEvent.click(screen.getByRole("button", { name: "Preview source" }));
  await screen.findByRole("heading", { name: "Heading" });
  expect(post).toHaveBeenCalledWith("/preview", { content: "* Heading", content_format: "org" });
  expect(container.querySelector("script,[onerror]")).toBeNull();
});

it("discards a render if GhostText changed the draft while it was running", async () => {
  let complete!: (value: unknown) => void;
  post.mockImplementation(
    () =>
      new Promise(resolve => {
        complete = resolve;
      })
  );
  let source = "* Original";
  render(<DocumentPreview url="/preview" contentFormat="org" getSource={() => source} />);
  fireEvent.click(screen.getByRole("button", { name: "Preview source" }));
  source = "* Newer";
  complete({ data: { html: "<h2>Original</h2>" } });
  expect(await screen.findByRole("alert")).toHaveTextContent("draft changed");
  expect(screen.queryByRole("heading", { name: "Original" })).not.toBeInTheDocument();
});

it("discards a response for a previous format and reports retryable errors", async () => {
  let complete!: (value: unknown) => void;
  post.mockImplementationOnce(
    () =>
      new Promise(resolve => {
        complete = resolve;
      })
  );
  const { rerender } = render(
    <DocumentPreview url="/preview" contentFormat="org" getSource={() => "* Source"} />
  );
  fireEvent.click(screen.getByRole("button", { name: "Preview source" }));
  rerender(
    <DocumentPreview url="/preview" contentFormat="markdown" getSource={() => "* Source"} />
  );
  complete({ data: { html: "<h2>Old format</h2>" } });
  await waitFor(() => expect(screen.getByRole("button", { name: "Preview source" })).toBeEnabled());
  expect(screen.queryByRole("heading", { name: "Old format" })).not.toBeInTheDocument();
  post.mockRejectedValue({ response: { data: { error: "Renderer unavailable" } } });
  fireEvent.click(screen.getByRole("button", { name: "Preview source" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Renderer unavailable");
  expect(screen.getByRole("button", { name: "Preview source" })).toBeEnabled();
});
