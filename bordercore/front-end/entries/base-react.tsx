import React from "react";
import AmbientBackground from "../react/backgrounds/AmbientBackground";
import { createRoot } from "react-dom/client";
import { BaseStoreProvider, useBaseStore } from "../react/stores/BaseStore";
import Toast from "../react/common/Toast";
import RefinedTopBar from "../react/topbar/RefinedTopBar";
import LazyChatBot from "../react/chatbot/LazyChatBot";
import SidebarMenu from "../react/common/SidebarMenu";
import GlobalAudioPlayer from "../react/music/GlobalAudioPlayer";
import { createMarkdown } from "../react/common/markdown";
import { EventBus, doGet, doPost } from "../react/utils/reactUtils";

// Initialize markdown-it renderer
const markdown = createMarkdown({
  html: true,
  linkify: true,
  typographer: true,
});

// Set up globals for compatibility with code that expects them
if (typeof window !== "undefined") {
  window.EventBus = EventBus;
  window.doGet = doGet;
  window.doPost = doPost;
  window.markdown = markdown;
}

// Declare global types for window object
declare global {
  interface Window {
    BASE_TEMPLATE_DATA?: any;
    EventBus?: any;
    doPost?: (url: string, params: any, callback: (response: any) => void) => void;
    doGet?: (url: string, callback: (response: any) => void, errorMsg?: string) => void;
    markdown?: any;
  }
}

function ChatBotContent() {
  const data = window.BASE_TEMPLATE_DATA || {};

  return (
    <LazyChatBot
      blobUuid={data.chatBotConfig?.blobUuid || ""}
      chatUrl={data.chatBotConfig?.chatUrl || ""}
      followupsUrl={data.chatBotConfig?.followupsUrl || ""}
      djangoChatUrl={data.chatBotConfig?.djangoChatUrl || ""}
    />
  );
}

function parseInitialOrder(raw: unknown): string[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.filter((h): h is string => typeof h === "string");
}

function applyOrder<T extends { href: string }>(items: T[], order: string[]): T[] {
  if (!order.length) {
    return items;
  }
  const byHref = new Map(items.map(i => [i.href, i]));
  const ordered: T[] = [];
  for (const href of order) {
    const item = byHref.get(href);
    if (item) {
      ordered.push(item);
      byHref.delete(href);
    }
  }
  // Append any items not present in the saved order (e.g., new menu entries)
  for (const item of items) {
    if (byHref.has(item.href)) {
      ordered.push(item);
    }
  }
  return ordered;
}

function SidebarContent() {
  const { sidebarCollapsed, setSidebarCollapsed } = useBaseStore();
  const data = window.BASE_TEMPLATE_DATA || {};
  const [menu, setMenu] = React.useState<any[]>([]);

  // Sync wrapper class for any other CSS dependencies
  React.useEffect(() => {
    const wrapper = document.querySelector(".wrapper");
    if (wrapper) {
      if (sidebarCollapsed) {
        wrapper.classList.add("collapsed");
      } else {
        wrapper.classList.remove("collapsed");
      }
    }
  }, [sidebarCollapsed]);

  React.useEffect(() => {
    // Build menu structure. The per-item `color` is an intentional fixed
    // identity palette (Home = slate, Search = sky, Bookmarks = yellow, etc.)
    // and does not retint with the active theme — same precedent as the
    // $tag-colors map in static/scss/pages/_collections.scss. The color is
    // pushed through SidebarMenu's --row-color CSS var (see
    // front-end/react/common/SidebarMenu.tsx) so a single literal here
    // controls the swatch wherever a row is rendered.
    const menuItems = [
      {
        href: "/",
        title: "Home",
        class: "first-item",
        color: "#cbd5e1",
        icon: { element: "font-awesome-icon", attributes: { icon: "home" }, class: "fa-xs" },
      },
      {
        href: "/search/",
        title: "Search",
        alias: "/search/*",
        color: "#38bdf8",
        icon: { element: "font-awesome-icon", attributes: { icon: "search" }, class: "" },
      },
      {
        href: "/bookmark/",
        title: "Bookmarks",
        alias: "/bookmark/*",
        color: "#fcd34d",
        icon: { element: "font-awesome-icon", attributes: { icon: "bookmark" }, class: "" },
        badge: { text: "", class: "" },
      },
      {
        href: "/node/",
        title: "Nodes",
        alias: "/node/*",
        color: "#818cf8",
        icon: { element: "font-awesome-icon", attributes: { icon: "box" }, class: "" },
      },
      {
        href: "/collection/",
        title: "Collections",
        alias: "/collection/*",
        color: "#22d3ee",
        icon: { element: "font-awesome-icon", attributes: { icon: "grip-horizontal" }, class: "" },
      },
      {
        href: "/feed/",
        title: "Feeds",
        color: "#fb7185",
        icon: { element: "font-awesome-icon", attributes: { icon: "newspaper" }, class: "" },
      },
      {
        href: "/blob/notes/",
        title: "Notes",
        color: "#eab308",
        icon: { element: "font-awesome-icon", attributes: { icon: "sticky-note" }, class: "" },
      },
      {
        href: "/blob/list",
        title: "Blobs",
        // Detail pages and their sub-routes (/update/, /pdf-viewer/, /clone/...)
        // all contain a UUID, which is the only blob path with 4 hyphens —
        // sibling sidebar routes (/blob/notes/, etc.) have none. The remaining
        // operations (create/import/bookshelf) are listed explicitly.
        alias: [
          "/blob/list",
          "/blob/create/",
          "/blob/import",
          "/blob/bookshelf",
          "/blob/*-*-*-*-*",
        ],
        color: "#94a3b8",
        icon: { element: "font-awesome-icon", attributes: { icon: "copy" }, class: "" },
      },
      {
        href: "/drill/",
        title: "Drill",
        alias: "/drill/*",
        color: "#a78bfa",
        icon: { element: "font-awesome-icon", attributes: { icon: "graduation-cap" }, class: "" },
      },
      {
        href: "/lumen/",
        title: "Lumen",
        alias: "/lumen/*",
        color: "#e8b85a",
        icon: { element: "font-awesome-icon", attributes: { icon: "graduation-cap" }, class: "" },
      },
      {
        href: "/music/",
        title: "Music",
        alias: ["/music/artist/*", "/music/album/*", "/music/tag/*"],
        color: "#e879f9",
        icon: { element: "font-awesome-icon", attributes: { icon: "music" }, class: "" },
      },
      {
        href: "/todo/",
        title: "Todo",
        alias: "/todo/*",
        color: "#fb923c",
        icon: { element: "font-awesome-icon", attributes: { icon: "tasks" }, class: "" },
        badge: data.sidebarConfig?.todoCount
          ? { text: data.sidebarConfig.todoCount }
          : undefined,
      },
      {
        href: "/reminder/",
        title: "Reminders",
        alias: "/reminder/*",
        color: "#fbbf24",
        icon: { element: "font-awesome-icon", attributes: { icon: "clock" }, class: "" },
      },
      {
        href: "/habit/",
        title: "Habits",
        alias: "/habit/*",
        color: "#2dd4bf",
        icon: { element: "font-awesome-icon", attributes: { icon: "check-double" }, class: "" },
      },
      {
        href: "/tag/",
        title: "Tags",
        alias: "/tag/*",
        color: "#f472b6",
        icon: { element: "font-awesome-icon", attributes: { icon: "tags" }, class: "" },
      },
      {
        href: "/quantified-self/",
        title: "Quantified Self",
        alias: "/quantified-self/*",
        color: "#5eead4",
        icon: { element: "font-awesome-icon", attributes: { icon: "chart-line" }, class: "" },
      },
      {
        href: "/fitness/",
        title: "Fitness",
        alias: "/fitness/*",
        color: "#a3e635",
        icon: { element: "font-awesome-icon", attributes: { icon: "running" }, class: "" },
        badge: data.sidebarConfig?.exerciseCount
          ? { text: data.sidebarConfig.exerciseCount }
          : undefined,
      },
      {
        href: "/visualize/",
        title: "Constellation",
        alias: "/visualize/*",
        color: "#8ab4ff",
        icon: { element: "font-awesome-icon", attributes: { icon: "project-diagram" }, class: "" },
      },
    ];
    const savedOrder = parseInitialOrder(data.initialSidebarOrder);
    setMenu(applyOrder(menuItems, savedOrder));
  }, [data.sidebarConfig, data.initialSidebarOrder]);

  React.useEffect(() => {
    // Update bookmark count every minute
    if (data.sidebarConfig?.getNewBookmarksCountUrl) {
      const getUntaggedBookmarkCount = () => {
        const currentTime = new Date().getTime();
        const url = data.sidebarConfig.getNewBookmarksCountUrl.replace(/666/, currentTime.toString());
        doGet(
          url,
          (response: any) => {
            const count = response.data.count;
            setMenu((prev) =>
              prev.map((item) =>
                item.title === "Bookmarks"
                  ? {
                      ...item,
                      badge: { text: count, class: count === 0 ? "hidden" : "" },
                    }
                  : item
              )
            );
          },
          "Error getting new bookmarks count"
        );
      };
      const interval = setInterval(getUntaggedBookmarkCount, 60000);
      getUntaggedBookmarkCount(); // Initial call
      return () => clearInterval(interval);
    }
  }, [data.sidebarConfig]);

  const onToggleCollapse = (newCollapsed: boolean) => {
    setSidebarCollapsed(newCollapsed);

    if (data.sidebarConfig?.storeInSessionUrl) {
      doPost(
        data.sidebarConfig.storeInSessionUrl,
        { show_sidebar: !newCollapsed },
        () => {}
      );
    }
  };

  const onReorder = (newOrder: string[]) => {
    setMenu(prev => applyOrder(prev, newOrder));
    if (data.sidebarConfig?.updateSidebarOrderUrl) {
      doPost(
        data.sidebarConfig.updateSidebarOrderUrl,
        { order: JSON.stringify(newOrder) },
        () => {}
      );
    }
  };

  return (
    <SidebarMenu
      menu={menu}
      collapsed={sidebarCollapsed}
      onToggleCollapse={onToggleCollapse}
      onReorder={onReorder}
      headerSlot={
        <div
          className="flex items-center"
          style={{
            padding: "1rem",
            paddingBottom: "0.5rem",
            justifyContent: sidebarCollapsed ? "center" : "flex-start"
          }}
        >
          <img
            src={(window.BASE_TEMPLATE_DATA?.staticUrl || "/static/") + "img/bordercore-logo.jpg"}
            width={sidebarCollapsed ? "64" : "48"}
            height={sidebarCollapsed ? "64" : "48"}
            alt="Bordercore"
            style={{ flexShrink: 0 }}
          />
          {!sidebarCollapsed && (
            <span style={{ marginLeft: "12px", fontSize: "16px", fontWeight: 600, color: "var(--sidebar-color)" }}>
              Bordercore
            </span>
          )}
        </div>
      }
    />
  );
}

// Expose the OS scrollbar width as a global CSS variable. It is 0 on
// overlay-scrollbar systems (e.g. macOS) and ~15px on classic-scrollbar
// systems (Linux/Windows). Components that reserve a `scrollbar-gutter` use
// this to offset absolutely-positioned chrome (see .refined-modal-close) so
// their spacing stays consistent across platforms.
function setScrollbarWidthVar(): void {
  const probe = document.createElement("div");
  probe.style.cssText =
    "position:absolute;top:-9999px;width:50px;height:50px;overflow:scroll;visibility:hidden";
  document.body.appendChild(probe);
  const width = probe.offsetWidth - probe.clientWidth;
  probe.remove();
  document.documentElement.style.setProperty("--scrollbar-width", `${width}px`);
}
setScrollbarWidthVar();

// Mount components to their respective DOM elements
const toastContainer = document.getElementById("react-toast");
if (toastContainer) {
  const toastRoot = createRoot(toastContainer);
  const data = window.BASE_TEMPLATE_DATA || {};
  toastRoot.render(
    <BaseStoreProvider initialCollapsed={data.initialSidebarCollapsed || false}>
      <Toast initialMessages={data.initialMessages || []} />
    </BaseStoreProvider>
  );
}

const topBarContainer = document.getElementById("top-bar");
if (topBarContainer) {
  // Read title from server-rendered span before React replaces it
  const originalTitleEl = document.getElementById("top-title-text");
  if (originalTitleEl?.textContent?.trim()) {
    window.BASE_TEMPLATE_DATA = window.BASE_TEMPLATE_DATA || {};
    window.BASE_TEMPLATE_DATA.title = originalTitleEl.textContent.trim();
  }

  const topBarRoot = createRoot(topBarContainer);
  const data = window.BASE_TEMPLATE_DATA || {};
  topBarRoot.render(
    <BaseStoreProvider initialCollapsed={data.initialSidebarCollapsed || false}>
      <RefinedTopBar />
    </BaseStoreProvider>
  );
}

const sidebarContainer = document.getElementById("sidebar");
if (sidebarContainer) {
  const sidebarRoot = createRoot(sidebarContainer);
  const data = window.BASE_TEMPLATE_DATA || {};
  sidebarRoot.render(
    <BaseStoreProvider initialCollapsed={data.initialSidebarCollapsed || false}>
      <SidebarContent />
    </BaseStoreProvider>
  );
}

const chatBotContainer = document.getElementById("chat-bot");
if (chatBotContainer) {
  const chatBotRoot = createRoot(chatBotContainer);
  chatBotRoot.render(<ChatBotContent />);
}

const audioPlayerContainer = document.getElementById("global-audio-player");
if (audioPlayerContainer) {
  const audioPlayerRoot = createRoot(audioPlayerContainer);
  audioPlayerRoot.render(<GlobalAudioPlayer />);
}

const backgroundContainer = document.getElementById("ambient-background");
if (backgroundContainer) {
  createRoot(backgroundContainer).render(<AmbientBackground />);
}
