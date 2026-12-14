import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import PlaylistDetailPage from "./PlaylistDetailPage";
import type { PlaylistDetail, PlaylistDetailUrls, PlaylistSong } from "./types";

const mocks = vi.hoisted(() => ({
  emit: vi.fn(),
  get: vi.fn(),
  post: vi.fn(),
  delete: vi.fn(),
}));

vi.mock("axios", () => ({ default: mocks }));
vi.mock("../utils/reactUtils", () => ({
  EventBus: { $emit: mocks.emit, $on: vi.fn(), $off: vi.fn() },
}));
vi.mock("./EditPlaylistModal", () => ({ default: () => null }));

const playlist: PlaylistDetail = {
  uuid: "p1",
  name: "Recent Music",
  type: "manual",
  parameters: {},
  note: "New discoveries",
};

const urls: PlaylistDetailUrls = {
  getPlaylist: "/songs",
  sortPlaylist: "/sort",
  setSongRating: "/rate",
  deletePlaylistItem: "/item/00000000-0000-0000-0000-000000000000",
  deletePlaylist: "/delete",
  updatePlaylist: "/update",
  editSong: "/edit/00000000-0000-0000-0000-000000000000",
  markListenedTo: "/listen",
  songMedia: "/audio/",
  musicList: "/music/",
  tagSearch: "/tags",
};

const first: PlaylistSong = {
  playlistitem_uuid: "item1",
  uuid: "s1",
  title: "Night Drive",
  artist: "Example Artist",
  length: "10:20",
  year: 2025,
  rating: 3,
  sort_order: 1,
  times_played: 4,
  last_time_played: null,
  note: "Live version",
};
const second = {
  ...first,
  playlistitem_uuid: "item2",
  uuid: "s2",
  title: "Afterglow",
  sort_order: 2,
  length: "2:00",
};

beforeEach(() => {
  vi.resetAllMocks();
  mocks.get.mockResolvedValue({
    data: { playlistitems: [first, second], totalTime: "12 minutes" },
  });
  mocks.post.mockResolvedValue({});
  mocks.delete.mockResolvedValue({});
});

describe("PlaylistDetailPage", () => {
  it("shows manual controls, play stats and the album playback indicator", async () => {
    render(<PlaylistDetailPage playlist={playlist} urls={urls} />);
    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(await screen.findByText("2 songs")).toBeInTheDocument();
    expect(screen.getByText("12 minutes")).toBeInTheDocument();
    expect(screen.getByText(playlist.note)).toBeInTheDocument();
    expect(screen.getByLabelText("Reorder Night Drive")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Title" })).toBeNull();
    const row = screen.getByText(first.title).closest("tr")!;
    expect(within(row).getByText("played 4 times")).toBeInTheDocument();
    fireEvent.click(within(row).getByTitle("Live version"));
    expect(mocks.emit).not.toHaveBeenCalled();
    fireEvent.click(within(row).getByText(first.artist));
    expect(mocks.emit).toHaveBeenCalledWith(
      "play-track",
      expect.objectContaining({
        track: first,
        trackList: [first, second],
      })
    );
    expect(within(row).getByRole("img", { name: "Paused" })).toBeInTheDocument();
  });

  it("sorts smart playlists by duration and plays in displayed order", async () => {
    render(
      <PlaylistDetailPage
        playlist={{ ...playlist, type: "smart", parameters: { tag: "pop", exclude_recent: 1 } }}
        urls={urls}
      />
    );
    const length = await screen.findByRole("button", { name: "Length" });
    expect(screen.getByText("pop")).toBeInTheDocument();
    expect(screen.getByText("1 day")).toBeInTheDocument();
    expect(screen.queryByLabelText("Reorder Night Drive")).toBeNull();
    fireEvent.click(length);
    expect(screen.getAllByRole("row")[1]).toHaveTextContent(second.title);
    fireEvent.click(screen.getByRole("button", { name: "Play playlist" }));
    expect(mocks.emit).toHaveBeenCalledWith(
      "play-track",
      expect.objectContaining({
        track: second,
        trackList: [second, first],
        autoPlayNext: true,
      })
    );
    fireEvent.click(length);
    expect(screen.getAllByRole("row")[1]).toHaveTextContent(first.title);
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("shuffles only the playback queue", async () => {
    render(<PlaylistDetailPage playlist={playlist} urls={urls} />);
    await screen.findByText(first.title);
    const random = vi.spyOn(Math, "random").mockReturnValue(0);
    try {
      fireEvent.click(screen.getByRole("button", { name: "Shuffle" }));
    } finally {
      random.mockRestore();
    }
    expect(mocks.emit).toHaveBeenCalledWith(
      "play-track",
      expect.objectContaining({
        track: second,
        trackList: [second, first],
        autoPlayNext: true,
      })
    );
    expect(screen.getAllByRole("row")[1]).toHaveTextContent(first.title);
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("keeps ratings and item actions separate from playback", async () => {
    render(<PlaylistDetailPage playlist={playlist} urls={urls} />);
    const row = (await screen.findByText(first.title)).closest("tr")!;
    fireEvent.click(row.querySelectorAll(".rating")[4]);
    await waitFor(() => expect(row.querySelectorAll(".rating-star-selected")).toHaveLength(5));
    expect(mocks.post.mock.calls[0][0]).toBe(urls.setSongRating);
    expect(mocks.post.mock.calls[0][1].get("song_uuid")).toBe(first.uuid);
    fireEvent.click(screen.getByLabelText("Actions for Night Drive"));
    expect((await screen.findByText("Edit song")).getAttribute("href")).toContain(
      "/edit/s1?return_url="
    );
    fireEvent.click(screen.getByText("Remove from playlist"));
    expect(mocks.delete).toHaveBeenCalledWith("/item/item1", expect.any(Object));
    expect(mocks.emit).not.toHaveBeenCalledWith("play-track", expect.anything());
  });

  it("disables playback when the playlist is empty", async () => {
    mocks.get.mockResolvedValueOnce({ data: { playlistitems: [] } });
    render(<PlaylistDetailPage playlist={playlist} urls={urls} />);
    expect(await screen.findByText("No songs in this playlist yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Play playlist" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Shuffle" })).toBeDisabled();
  });
});
