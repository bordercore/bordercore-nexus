import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import DesignSystemPage from "./DesignSystemPage";
import { colorTokens } from "./tokens";

const themes = [
  { id: "dark", name: "Midnight Slate" },
  { id: "light", name: "Light" },
  { id: "cyberpunk", name: "Cyberpunk" },
];
const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  document.documentElement.setAttribute("color-mode", "dark");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("previews a theme without saving it", () => {
  render(<DesignSystemPage themes={themes} currentTheme="dark" />);

  fireEvent.change(screen.getByLabelText("Preview theme"), { target: { value: "cyberpunk" } });

  expect(document.documentElement.getAttribute("color-mode")).toBe("cyberpunk");
  expect(fetchMock).not.toHaveBeenCalled();
});

it("restores the real theme on unmount", () => {
  const { unmount } = render(<DesignSystemPage themes={themes} currentTheme="dark" />);
  fireEvent.change(screen.getByLabelText("Preview theme"), { target: { value: "light" } });

  unmount();

  expect(document.documentElement.getAttribute("color-mode")).toBe("dark");
});

it("loads Inter only while mounted", () => {
  const selector = 'link[data-ds-inter="true"]';
  expect(document.head.querySelector(selector)).toBeNull();

  const { unmount } = render(<DesignSystemPage themes={themes} currentTheme="dark" />);
  const link = document.head.querySelector<HTMLLinkElement>(selector);
  expect(link?.href).toContain("family=Inter");

  unmount();
  expect(document.head.querySelector(selector)).toBeNull();
});

it("renders a swatch for every color token", () => {
  const { container } = render(<DesignSystemPage themes={themes} currentTheme="dark" />);

  for (const token of colorTokens) {
    expect(container.querySelector(`[data-token="${token.name}"]`), token.name).not.toBeNull();
  }
});
