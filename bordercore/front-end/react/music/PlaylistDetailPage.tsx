import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { createPortal } from "react-dom";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import {
  faGripVertical,
  faPencilAlt,
  faTimes,
  faPlay,
  faShuffle,
  faTrashAlt,
} from "@fortawesome/free-solid-svg-icons";
import axios from "axios";
import {
  DndContext,
  DragOverlay,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
  DragStartEvent,
} from "@dnd-kit/core";
import { arrayMove, sortableKeyboardCoordinates } from "@dnd-kit/sortable";
import type { PlaylistDetail, PlaylistSong, PlaylistDetailUrls } from "./types";
import PlaylistSongTable, { type SongSort, sortSongs } from "./PlaylistSongTable";
import EditPlaylistModal from "./EditPlaylistModal";
import Spinner from "../common/Spinner";
import DropDownMenu from "../common/DropDownMenu";
import { EventBus } from "../utils/reactUtils";

interface PlaylistDetailPageProps {
  playlist: PlaylistDetail;
  urls: PlaylistDetailUrls;
}

function playlistRules({
  tag,
  rating,
  start_year,
  end_year,
  exclude_recent,
  exclude_albums,
  sort_by,
}: PlaylistDetail["parameters"]) {
  const rules: [string, string][] = [];
  if (tag) rules.push(["Tag", tag]);
  if (start_year && end_year) rules.push(["Years", `${start_year}–${end_year}`]);
  if (rating) rules.push(["Rating", `${rating} ${Number(rating) === 1 ? "star" : "stars"}`]);
  if (exclude_recent) {
    rules.push([
      "Skip recent",
      `${exclude_recent} ${Number(exclude_recent) === 1 ? "day" : "days"}`,
    ]);
  }
  if (exclude_albums) rules.push(["Album tracks", "Excluded"]);
  if (sort_by === "random") rules.push(["Order", "Random"]);
  if (sort_by === "recent") rules.push(["Order", "Newest first"]);
  return rules;
}

export function PlaylistDetailPage({ playlist, urls }: PlaylistDetailPageProps) {
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [sort, setSort] = useState<SongSort | null>(null);
  const [songs, setSongs] = useState<PlaylistSong[]>([]);
  const visibleSongs = useMemo(() => sortSongs(songs, sort), [songs, sort]);
  const [totalTime, setTotalTime] = useState<string>("");
  const [currentSongUuid, setCurrentSongUuid] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(null);

  const deleteCancelRef = useRef<HTMLButtonElement>(null);

  // Auto-focus the cancel button when the delete confirmation opens. Defaulting
  // focus to the non-destructive option avoids accidental Enter-key deletions.
  useEffect(() => {
    if (!showDeleteModal) return;
    const t = window.setTimeout(() => deleteCancelRef.current?.focus(), 40);
    return () => window.clearTimeout(t);
  }, [showDeleteModal]);

  // Escape closes the delete confirmation modal.
  useEffect(() => {
    if (!showDeleteModal) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowDeleteModal(false);
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [showDeleteModal]);

  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  const activeSong = useMemo(() => {
    return activeId ? songs.find(song => song.playlistitem_uuid === activeId) : null;
  }, [activeId, songs]);

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setActiveId(event.active.id as string);
  }, []);

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      setActiveId(null);
      const { active, over } = event;

      if (over && active.id !== over.id) {
        const oldIndex = songs.findIndex(item => item.playlistitem_uuid === active.id);
        const newIndex = songs.findIndex(item => item.playlistitem_uuid === over.id);

        const newList = arrayMove(songs, oldIndex, newIndex);
        setSongs(newList);

        const song = songs[oldIndex];
        handleReorder(song.playlistitem_uuid, newIndex + 1);
      }
    },
    [songs]
  );

  // Fetch playlist songs
  const fetchPlaylist = useCallback(async () => {
    try {
      const response = await axios.get(urls.getPlaylist);
      setSongs(response.data.playlistitems || []);
      setTotalTime(response.data.totalTime || "");
      setStatus("ready");
    } catch (error) {
      setStatus("error");
      console.error("Error fetching playlist:", error);
    }
  }, [urls.getPlaylist]);

  useEffect(() => {
    fetchPlaylist();
  }, [fetchPlaylist]);

  useEffect(() => {
    const onPlay = (data: { uuid: string }) => {
      setIsPlaying(true);
      setCurrentSongUuid(data.uuid);
    };
    const onPause = () => {
      setIsPlaying(false);
    };
    const onEnded = () => {
      setIsPlaying(false);
      setCurrentSongUuid(null);
    };

    EventBus.$on("audio-play", onPlay);
    EventBus.$on("audio-pause", onPause);
    EventBus.$on("audio-ended", onEnded);

    return () => {
      EventBus.$off("audio-play", onPlay);
      EventBus.$off("audio-pause", onPause);
      EventBus.$off("audio-ended", onEnded);
    };
  }, []);

  const play = (song: PlaylistSong, trackList = visibleSongs, autoPlayNext?: boolean) => {
    EventBus.$emit("play-track", {
      track: song,
      trackList,
      autoPlayNext,
      songUrl: urls.songMedia,
      markListenedToUrl: urls.markListenedTo,
    });
    setCurrentSongUuid(song.uuid);
  };

  const shuffle = () => {
    const queue = [...visibleSongs];
    for (let i = queue.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [queue[i], queue[j]] = [queue[j], queue[i]];
    }
    play(queue[0], queue, true);
  };

  const handleRatingChange = (uuid: string, rating: number | null) => {
    setSongs(prev => prev.map(song => (song.uuid === uuid ? { ...song, rating } : song)));
  };

  const handleRemoveSong = async (playlistItemUuid: string) => {
    try {
      const deleteUrl = urls.deletePlaylistItem.replace(
        /00000000-0000-0000-0000-000000000000/,
        playlistItemUuid
      );
      await axios.delete(deleteUrl, {
        withCredentials: true,
      });

      EventBus.$emit("toast", {
        body: "Song removed from playlist",
        variant: "success",
      });

      fetchPlaylist();
    } catch (error) {
      console.error("Error removing song from playlist:", error);
      EventBus.$emit("toast", {
        body: "Failed to remove song from playlist",
        variant: "danger",
      });
    }
  };

  const handleReorder = async (playlistItemUuid: string, newPosition: number) => {
    try {
      const formData = new URLSearchParams();
      formData.append("playlistitem_uuid", playlistItemUuid);
      formData.append("position", newPosition.toString());

      await axios.post(urls.sortPlaylist, formData, {
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
        },
        withCredentials: true,
      });
    } catch (error) {
      console.error("Error reordering playlist:", error);
      EventBus.$emit("toast", { body: "Couldn’t save the new order", variant: "danger" });
    }
    fetchPlaylist();
  };

  const handleEditPlaylist = () => {
    setShowEditModal(true);
  };

  const handleDeletePlaylist = async () => {
    try {
      const formData = new URLSearchParams();
      formData.append("Go", "Confirm");

      await axios.post(urls.deletePlaylist, formData, {
        headers: {
          "Content-Type": "application/x-www-form-urlencoded",
        },
        withCredentials: true,
      });

      window.location.href = urls.musicList;
    } catch (error) {
      console.error("Error deleting playlist:", error);
    }
  };

  const manual = playlist.type === "manual";
  const rules = manual ? [] : playlistRules(playlist.parameters);
  const canPlay = status === "ready" && songs.length > 0;

  return (
    <div className="playlist-detail-page">
      <header className="pld-hero">
        <div className="pld-cover" aria-hidden="true" />
        <div className="pld-info">
          <span className="pld-eyebrow">
            {manual ? "Manual" : "Smart"} playlist · in your library
          </span>
          <h1 className="pld-title">{playlist.name}</h1>
          {playlist.note && <p className="pld-note">{playlist.note}</p>}
          {status === "ready" && (
            <div className="pld-meta">
              <span>
                {songs.length} {songs.length === 1 ? "song" : "songs"}
              </span>
              {canPlay && totalTime && <span>{totalTime}</span>}
            </div>
          )}
          <div className="pld-actions">
            <button
              type="button"
              className="refined-btn primary"
              disabled={!canPlay}
              onClick={() => play(visibleSongs[0], visibleSongs, true)}
            >
              <FontAwesomeIcon icon={faPlay} /> Play playlist
            </button>
            <button
              type="button"
              className="refined-btn ghost"
              disabled={!canPlay}
              onClick={shuffle}
            >
              <FontAwesomeIcon icon={faShuffle} /> Shuffle
            </button>
          </div>
        </div>
        <div className="pld-menu">
          <DropDownMenu
            triggerLabel="Playlist actions"
            dropdownSlot={
              <>
                <button type="button" className="bc-menu-item" onClick={handleEditPlaylist}>
                  <FontAwesomeIcon className="bc-menu-icon" icon={faPencilAlt} /> Edit playlist
                </button>
                <button
                  type="button"
                  className="bc-menu-item danger"
                  onClick={() => setShowDeleteModal(true)}
                >
                  <FontAwesomeIcon className="bc-menu-icon" icon={faTrashAlt} /> Delete playlist
                </button>
              </>
            }
          />
        </div>
      </header>

      <div className={rules.length ? "pld-content has-rules" : "pld-content"}>
        {rules.length > 0 && (
          <aside className="pld-rules">
            <h2>Playlist rules</h2>
            <dl>
              {rules.map(([label, value]) => (
                <React.Fragment key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </React.Fragment>
              ))}
            </dl>
          </aside>
        )}
        <section aria-label="Playlist songs" aria-busy={status === "loading"}>
          {status === "loading" ? (
            <div className="pld-message">
              <Spinner />
            </div>
          ) : status === "error" ? (
            <div className="pld-message" role="alert">
              Couldn't load this playlist.
              <button
                type="button"
                className="refined-btn ghost"
                onClick={() => {
                  setStatus("loading");
                  fetchPlaylist();
                }}
              >
                Try again
              </button>
            </div>
          ) : !songs.length ? (
            <p className="pld-message">No songs in this playlist yet.</p>
          ) : (
            <DndContext
              sensors={sensors}
              collisionDetection={closestCenter}
              onDragStart={handleDragStart}
              onDragCancel={() => setActiveId(null)}
              onDragEnd={handleDragEnd}
            >
              <PlaylistSongTable
                songs={visibleSongs}
                sort={sort}
                onSort={setSort}
                currentSongUuid={currentSongUuid}
                isPlaying={isPlaying}
                isManualPlaylist={manual}
                editSongUrlTemplate={urls.editSong}
                setSongRatingUrl={urls.setSongRating}
                onRatingChange={handleRatingChange}
                onSongClick={play}
                onRemoveSong={handleRemoveSong}
              />
              <DragOverlay>
                {activeSong && (
                  <div className="pld-drag-preview">
                    <FontAwesomeIcon icon={faGripVertical} />
                    <strong>{activeSong.title}</strong>
                    <span>{activeSong.artist}</span>
                    <span>{activeSong.length}</span>
                  </div>
                )}
              </DragOverlay>
            </DndContext>
          )}
        </section>
      </div>

      {/* Edit playlist modal */}
      <EditPlaylistModal
        open={showEditModal}
        onClose={() => setShowEditModal(false)}
        playlist={playlist}
        updatePlaylistUrl={urls.updatePlaylist}
        tagSearchUrl={urls.tagSearch}
      />

      {/* Delete confirmation modal */}
      {showDeleteModal &&
        createPortal(
          <>
            <div className="refined-modal-scrim" onClick={() => setShowDeleteModal(false)} />
            <div className="refined-modal" role="dialog" aria-label="delete playlist">
              <button
                type="button"
                className="refined-modal-close"
                onClick={() => setShowDeleteModal(false)}
                aria-label="close"
              >
                <FontAwesomeIcon icon={faTimes} />
              </button>

              <h2 className="refined-modal-title">Delete playlist</h2>

              <p className="refined-modal-lead">Are you sure you want to delete this playlist?</p>

              <div className="refined-modal-actions compact">
                <button
                  ref={deleteCancelRef}
                  type="button"
                  className="refined-btn ghost"
                  onClick={() => setShowDeleteModal(false)}
                >
                  cancel
                </button>
                <button type="button" className="refined-btn danger" onClick={handleDeletePlaylist}>
                  delete
                </button>
              </div>
            </div>
          </>,
          document.body
        )}
    </div>
  );
}

export default PlaylistDetailPage;
