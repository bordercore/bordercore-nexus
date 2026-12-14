import React, { useCallback, useLayoutEffect, useRef } from "react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import {
  faGripVertical,
  faPencilAlt,
  faTrashAlt,
  faStickyNote,
  faAngleUp,
  faAngleDown,
} from "@fortawesome/free-solid-svg-icons";
import { SortableContext, verticalListSortingStrategy, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import type { PlaylistSong } from "./types";
import DropDownMenu from "../common/DropDownMenu";
import StarRating from "./StarRating";
import { TrackEqualizer } from "./TrackEqualizer";
import { playStats } from "./playStats";

type SortField = "title" | "artist" | "year" | "length";
export type SongSort = { field: SortField; direction: "ascending" | "descending" };

export function sortSongs(songs: PlaylistSong[], sort: SongSort | null) {
  if (!sort) return songs;
  const { field, direction } = sort;
  const value = (song: PlaylistSong) => {
    if (field === "length") {
      return song.length.split(":").reduce((seconds, part) => seconds * 60 + Number(part), 0) || 0;
    }
    return song[field] ?? 0;
  };
  return [...songs].sort((a, b) => {
    const left = value(a);
    const right = value(b);
    const comparison =
      typeof left === "number" && typeof right === "number"
        ? left - right
        : String(left).localeCompare(String(right));
    return direction === "ascending" ? comparison : -comparison;
  });
}

interface SongControls {
  currentSongUuid: string | null;
  isPlaying: boolean;
  isManualPlaylist: boolean;
  editSongUrlTemplate: string;
  setSongRatingUrl: string;
  onRatingChange: (uuid: string, rating: number | null) => void;
  onSongClick: (song: PlaylistSong) => void;
  onRemoveSong: (playlistItemUuid: string) => void;
}

interface PlaylistSongTableProps extends SongControls {
  songs: PlaylistSong[];
  sort: SongSort | null;
  onSort: (sort: SongSort) => void;
}

export default function PlaylistSongTable({
  songs,
  sort,
  onSort,
  ...controls
}: PlaylistSongTableProps) {
  const header = (field: SortField, label: string) => {
    const direction = sort?.field === field ? sort.direction : undefined;
    return (
      <th scope="col" aria-sort={direction} className={`pld-${field}-head`}>
        {controls.isManualPlaylist ? (
          label
        ) : (
          <button
            type="button"
            onClick={() =>
              onSort({
                field,
                direction: direction === "ascending" ? "descending" : "ascending",
              })
            }
          >
            {label}
            {direction && (
              <FontAwesomeIcon icon={direction === "ascending" ? faAngleUp : faAngleDown} />
            )}
          </button>
        )}
      </th>
    );
  };

  return (
    <div className="song-table-container">
      <table className="song-table" aria-label="Songs">
        <thead>
          <tr>
            {controls.isManualPlaylist && <th scope="col" aria-label="Reorder" />}
            <th scope="col" className="pld-number">
              #
            </th>
            {header("title", "Title")}
            {header("artist", "Artist")}
            {header("year", "Year")}
            <th scope="col">Rating</th>
            {header("length", "Length")}
            <th scope="col" aria-label="Song actions" />
          </tr>
        </thead>
        <tbody>
          <SortableContext
            items={songs.map(song => song.playlistitem_uuid)}
            strategy={verticalListSortingStrategy}
          >
            {songs.map((song, index) => (
              <SongRow
                key={song.playlistitem_uuid}
                song={song}
                position={index + 1}
                {...controls}
              />
            ))}
          </SortableContext>
        </tbody>
      </table>
    </div>
  );
}

function SongRow({
  song,
  position,
  isManualPlaylist,
  currentSongUuid,
  isPlaying,
  editSongUrlTemplate,
  setSongRatingUrl,
  onRatingChange,
  onSongClick,
  onRemoveSong,
}: SongControls & { song: PlaylistSong; position: number }) {
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: song.playlistitem_uuid,
    disabled: !isManualPlaylist,
  });
  const elRef = useRef<HTMLTableRowElement | null>(null);
  const refCallback = useCallback(
    (el: HTMLTableRowElement | null) => {
      setNodeRef(el);
      elRef.current = el;
    },
    [setNodeRef]
  );

  useLayoutEffect(() => {
    const el = elRef.current;
    if (el) {
      el.style.setProperty("--sortable-transform", CSS.Transform.toString(transform) ?? "none");
      el.style.setProperty("--sortable-transition", transition ?? "none");
    }
  }, [transform, transition]);

  const current = currentSongUuid === song.uuid;
  const play = () => onSongClick(song);
  const editUrl =
    editSongUrlTemplate.replace("00000000-0000-0000-0000-000000000000", song.uuid) +
    "?return_url=" +
    encodeURIComponent(window.location.pathname);

  return (
    <tr
      ref={refCallback}
      aria-current={current || undefined}
      className={`play-stats-row${isDragging ? " is-dragging" : ""}`}
    >
      {isManualPlaylist && (
        <td className="pld-handle">
          <button
            type="button"
            ref={setActivatorNodeRef}
            {...attributes}
            {...listeners}
            aria-label={`Reorder ${song.title}`}
          >
            <FontAwesomeIcon icon={faGripVertical} />
          </button>
        </td>
      )}
      <td className="pld-number" onClick={play}>
        {current ? <TrackEqualizer isPlaying={isPlaying} /> : String(position).padStart(2, "0")}
      </td>
      <td className="pld-title-cell play-stats-anchor" onClick={play}>
        <span className="play-stats-pop">{playStats(song)}</span>
        <button type="button" aria-label={`Play ${song.title}`}>
          {song.title}
        </button>
        {song.note && (
          <span
            className="pld-note-icon"
            title={song.note}
            onClick={event => event.stopPropagation()}
          >
            <FontAwesomeIcon icon={faStickyNote} />
          </span>
        )}
      </td>
      <td className="pld-artist" onClick={play}>
        {song.artist}
      </td>
      <td className="pld-year" onClick={play}>
        {song.year ?? "—"}
      </td>
      <td>
        <StarRating
          compact
          songUuid={song.uuid}
          rating={song.rating}
          setSongRatingUrl={setSongRatingUrl}
          onRatingChange={onRatingChange}
        />
      </td>
      <td className="pld-length" onClick={play}>
        {song.length}
      </td>
      <td>
        <DropDownMenu
          triggerLabel={`Actions for ${song.title}`}
          dropdownSlot={
            <>
              <a className="bc-menu-item" href={editUrl}>
                <FontAwesomeIcon className="bc-menu-icon" icon={faPencilAlt} /> Edit song
              </a>
              <button
                type="button"
                className="bc-menu-item danger"
                onClick={() => onRemoveSong(song.playlistitem_uuid)}
              >
                <FontAwesomeIcon className="bc-menu-icon" icon={faTrashAlt} /> Remove from playlist
              </button>
            </>
          }
        />
      </td>
    </tr>
  );
}
