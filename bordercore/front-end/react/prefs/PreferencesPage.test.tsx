import React from "react";
import axios from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PreferencesPage, { type PreferencesPageProps } from "./PreferencesPage";

vi.mock("axios");
const props: PreferencesPageProps = {
  formAction: "/prefs/",
  passwordUrl: "/password/",
  prefsUrl: "/prefs/",
  authToken: "",
  username: "test",
  groups: "",
  sidebarImageUrl: "",
  sidebarImageName: "",
  backgroundImageUrl: "/existing.jpg",
  backgroundImageName: "existing.jpg",
  eyeCandy: true,
  instagramUsername: "",
  instagramPassword: "",
  formFields: [
    {
      name: "background_animation",
      label: "Background animation",
      value: "none",
      choices: [
        ["none", "None"],
        ["aurora", "Aurora"],
        ["aurora-stars", "Aurora with stars"],
      ],
      type: "",
      widget: "",
      required: true,
      errors: [],
    },
  ],
};
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ambient background preference", () => {
  it("previews without saving and restores on discard or unmount", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<PreferencesPage {...props} />);
    const select = screen.getByLabelText("Background animation");
    await user.selectOptions(select, "aurora-stars");
    expect(document.documentElement).toHaveAttribute("background-animation", "aurora-stars");
    expect(axios.post).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "discard" }));
    expect(select).toHaveValue("none");
    expect(document.documentElement).toHaveAttribute("background-animation", "none");
    await user.selectOptions(select, "aurora");
    unmount();
    expect(document.documentElement).toHaveAttribute("background-animation", "none");
  });
  it("saves the selection while preserving the uploaded image and retains it on unmount", async () => {
    vi.mocked(axios.post).mockResolvedValue({ data: { status: "ok" } });
    const user = userEvent.setup();
    const { unmount } = render(<PreferencesPage {...props} />);
    await user.selectOptions(screen.getByLabelText("Background animation"), "aurora-stars");
    await user.click(screen.getByTestId("prefs-save"));
    await waitFor(() =>
      expect(screen.getByText("saved · all changes applied")).toBeInTheDocument()
    );
    const data = vi.mocked(axios.post).mock.calls[0][1] as FormData;
    expect(data.get("background_animation")).toBe("aurora-stars");
    expect(data.get("background_image")).toBe("existing.jpg");
    expect(data.has("delete_background")).toBe(false);
    unmount();
    expect(document.documentElement).toHaveAttribute("background-animation", "aurora-stars");
  });
  it("keeps failed saves unsaved so discard restores the prior preference", async () => {
    vi.mocked(axios.post).mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    render(<PreferencesPage {...props} />);
    await user.selectOptions(screen.getByLabelText("Background animation"), "aurora");
    await user.click(screen.getByTestId("prefs-save"));
    await screen.findByText("Failed to save preferences. Please try again.");
    await user.click(screen.getByRole("button", { name: "discard" }));
    expect(document.documentElement).toHaveAttribute("background-animation", "none");
  });
});
