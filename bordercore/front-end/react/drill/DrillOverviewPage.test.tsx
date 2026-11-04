import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, within, act } from "@testing-library/react";
import DrillOverviewPage from "./DrillOverviewPage";
import type { DrillPayload } from "./types";

// DrillPinnedTags and DrillMutedTags fetch on mount via axios (doGet).
// Mock axios at the module level so those calls resolve silently.
vi.mock("axios", () => {
  const resolved = { data: { tag_list: [] } };
  const mock = Object.assign(vi.fn().mockResolvedValue(resolved), {
    get: vi.fn().mockResolvedValue(resolved),
    defaults: { xsrfCookieName: "", xsrfHeaderName: "", withCredentials: false },
  });
  return { default: mock };
});

const payload: DrillPayload = {
  title: "Drill",
  urls: {
    drillList: "/drill/",
    drillAdd: "/drill/question/add/",
    startStudySession: "/drill/start_study_session",
    resume: "/drill/resume",
    getPinnedTags: "/drill/get_pinned_tags",
    pinTag: "/drill/pin_tag",
    unpinTag: "/drill/unpin_tag",
    sortPinnedTags: "/drill/sort_pinned_tags",
    getMutedTags: "/drill/get_muted_tags",
    muteTag: "/drill/mute_tag",
    unmuteTag: "/drill/unmute_tag",
    tagSearch: "/tag/search",
    featuredTagInfo: "/drill/featured_tag_info",
  },
  session: null,
  studyScope: [
    { key: "all", label: "all questions", count: 642 },
    { key: "review", label: "needs review", count: 395 },
    { key: "favorites", label: "favorites", count: 51 },
    { key: "recent", label: "recent · 7d", count: 18 },
    { key: "random", label: "random · 10", count: 10 },
    { key: "keyword", label: "keyword search", count: null },
  ],
  intervals: [1, 2, 3, 5, 8, 13, 21, 30],
  responsesByKind: { easy: 412, good: 198, hard: 64, reset: 14 },
  totalProgress: {
    pct: 38,
    remaining: 395,
    total: 642,
    reviewedToday: 21,
    reviewedWeek: 148,
  },
  favoritesProgress: {
    pct: 27,
    remaining: 37,
    total: 51,
    reviewedToday: 4,
    reviewedWeek: 12,
  },
  schedule: [{ dow: "thu", date: "24", due: 395, state: "today" }],
  tagsNeedingReview: [
    {
      name: "numpy",
      progress: 30,
      todo: 5,
      count: 22,
      last_reviewed: "Jun 27, 2025",
      url: "/drill/start_study_session?study_method=tag&tags=numpy",
      overdueDays: 301,
      pip: "danger",
    },
  ],
  pinned: [],
  muted: [],
  featured: null,
  streak: 17,
  nextDue: "in 02h 14m",
  activity28d: Array.from({ length: 28 }, (_, i) => i % 5),
  recentResponses: [{ question: "lambda calculus", response: "easy", ago: "2m" }],
};

describe("DrillOverviewPage", () => {
  it("renders the page head, hero, schedule, sidebar, and tags table", () => {
    // Wrapped `DrillPinnedTags` / `DrillMutedTags` fetch on mount.
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ tag_list: [] }),
    }) as unknown as typeof fetch;

    render(<DrillOverviewPage payload={payload} />);

    // Page head
    expect(screen.getByText(/spaced-repetition overview/i)).toBeInTheDocument();
    // Sidebar scope
    expect(screen.getByText("all questions")).toBeInTheDocument();
    // Sidebar sub-block headings
    expect(screen.getByText(/^study scope$/)).toBeInTheDocument();
    expect(screen.getByText(/^intervals$/)).toBeInTheDocument();
    expect(screen.getByText(/^by response$/)).toBeInTheDocument();
    // Hero action card (getAllByRole because the StudyModal also renders a "Study" submit button)
    expect(screen.getAllByRole("button", { name: /Study/i }).length).toBeGreaterThan(0);
    // Streak in eyebrow meta (appears in both ActionCard and SessionMeta)
    expect(screen.getAllByText(/17 days/).length).toBeGreaterThan(0);
    // Tags table
    expect(screen.getByText(/Tags needing review/i)).toBeInTheDocument();
    expect(screen.getByText("numpy")).toBeInTheDocument();
    // Schedule
    expect(screen.getByText(/Review Schedule/i)).toBeInTheDocument();
  });

  it("initializes activeScope from session.type when a session exists", () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ tag_list: [] }),
    }) as unknown as typeof fetch;

    const withSession: DrillPayload = {
      ...payload,
      session: {
        type: "favorites",
        tag: null,
        list: ["u1", "u2"],
        current: "u1",
        completed: 0,
        total: 2,
        scopeLabel: "favorites",
        nextIn: "in 02h 14m",
      },
    };

    render(<DrillOverviewPage payload={withSession} />);

    // Resume link appears when a session exists
    const resume = screen.getByRole("link", { name: /Resume/i });
    expect(resume).toHaveAttribute("href", withSession.urls.resume);

    // Session-status line shows the scope label
    expect(screen.getByText(/studying/i)).toBeInTheDocument();
    // "favorites" appears in both the scope nav and session-status; check it's present at least once
    expect(screen.getAllByText(/favorites/).length).toBeGreaterThan(0);

    // Direct check that activeScope was initialized to "favorites":
    // the "favorites" nav item in StudyScopeNav should have the `active` class.
    const favoritesNavItem = screen
      .getAllByText("favorites")
      .find(el => el.tagName === "SPAN" && el.className === "label");
    expect(favoritesNavItem).toBeDefined();
    expect(favoritesNavItem?.closest("a")).toHaveClass("active");
  });

  it("opens the study modal when the Study button is clicked", () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ tag_list: [] }),
    }) as unknown as typeof fetch;

    render(<DrillOverviewPage payload={payload} />);

    // Modal closed initially: title isn't rendered.
    expect(screen.queryByText("Start a session")).not.toBeInTheDocument();

    // Click Study (the hero button).
    const studyButton = screen.getAllByRole("button", { name: /Study/i })[0];
    fireEvent.click(studyButton);

    // Modal title is now in the DOM (portaled to body — testing-library still finds it).
    expect(screen.getByText("Start a session")).toBeInTheDocument();
    // Form action points at startStudySession.
    const form = document.querySelector(`form[action="${payload.urls.startStudySession}"]`);
    expect(form).not.toBeNull();
  });

  it("opens a prefilled tag dialog and waits for an explicit start", async () => {
    const submit = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(() => {});
    await act(async () => {
      render(<DrillOverviewPage payload={{ ...payload, initialStudyTag: "c & assembly / cpu" }} />);
    });
    const dialog = screen.getByRole("dialog", { name: "start study session" });
    expect(within(dialog).getByRole("radio", { name: /Pick one or more tags/ })).toBeChecked();
    expect(within(dialog).getByText("c & assembly / cpu")).toBeInTheDocument();
    const data = new FormData(dialog as HTMLFormElement);
    expect(data.get("study_method")).toBe("tag");
    expect(data.get("tags")).toBe("c & assembly / cpu");
    expect(data.get("filter")).toBe("review");
    expect(submit).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "start session" }));
    expect(submit).toHaveBeenCalledOnce();
    submit.mockRestore();
  });

  it("can cancel the prefilled dialog without starting a session", async () => {
    const submit = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(() => {});
    await act(async () => {
      render(<DrillOverviewPage payload={{ ...payload, initialStudyTag: "6502 opcodes" }} />);
    });
    fireEvent.click(screen.getByRole("button", { name: "cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(submit).not.toHaveBeenCalled();
    submit.mockRestore();
  });

  describe("keyboard shortcuts", () => {
    const realLocation = window.location;

    beforeEach(() => {
      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ tag_list: [] }),
      }) as unknown as typeof fetch;
      // jsdom refuses assignments to the real location, so swap in a plain
      // object to observe what the shortcut would navigate to.
      Object.defineProperty(window, "location", {
        value: { href: "" },
        writable: true,
        configurable: true,
      });
    });

    afterEach(() => {
      Object.defineProperty(window, "location", {
        value: realLocation,
        writable: true,
        configurable: true,
      });
    });

    it("opens the study modal on 's'", () => {
      render(<DrillOverviewPage payload={payload} />);
      expect(screen.queryByText("Start a session")).not.toBeInTheDocument();

      fireEvent.keyDown(window, { key: "s" });

      expect(screen.getByText("Start a session")).toBeInTheDocument();
    });

    it("navigates to the add-question page on 'n'", () => {
      render(<DrillOverviewPage payload={payload} />);

      fireEvent.keyDown(window, { key: "n" });

      expect(window.location.href).toBe(payload.urls.drillAdd);
    });

    it("ignores keys typed into a field", () => {
      render(<DrillOverviewPage payload={payload} />);
      const input = document.createElement("input");
      document.body.appendChild(input);
      input.focus();

      fireEvent.keyDown(input, { key: "s" });
      fireEvent.keyDown(input, { key: "n" });

      expect(screen.queryByText("Start a session")).not.toBeInTheDocument();
      input.remove();
    });

    it("ignores modifier chords so browser shortcuts still work", () => {
      render(<DrillOverviewPage payload={payload} />);

      fireEvent.keyDown(window, { key: "n", ctrlKey: true });
      fireEvent.keyDown(window, { key: "n", metaKey: true });
      fireEvent.keyDown(window, { key: "s", ctrlKey: true });

      expect(screen.queryByText("Start a session")).not.toBeInTheDocument();
    });

    it("does not reopen the study modal while it is already open", () => {
      render(<DrillOverviewPage payload={payload} />);
      fireEvent.keyDown(window, { key: "s" });
      expect(screen.getByText("Start a session")).toBeInTheDocument();

      // 'n' must not navigate out from under an open modal.
      fireEvent.keyDown(window, { key: "n" });

      expect(window.location.href).not.toBe(payload.urls.drillAdd);
    });
  });
});
