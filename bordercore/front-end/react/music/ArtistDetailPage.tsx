import React from "react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faPencilAlt, faInfo, faUser } from "@fortawesome/free-solid-svg-icons";
import axios from "axios";
import type {
  ArtistSong,
  ArtistDetail,
  ArtistDetailAlbum,
  ArtistDetailUrls,
  Playlist,
} from "./types";
import ArtistSongTable from "./ArtistSongTable";
import AlbumGrid from "./AlbumGrid";
import EditArtistImageModal from "./EditArtistImageModal";
import DropDownMenu from "../common/DropDownMenu";
import ImageLightbox from "../common/ImageLightbox";
import { extractImageUrl } from "../common/imageFile";
import { EventBus } from "../utils/reactUtils";

interface ArtistDetailPageProps {
  artist: ArtistDetail;
  albums: ArtistDetailAlbum[];
  compilationAlbums: ArtistDetailAlbum[];
  songs: ArtistSong[];
  playlists: Playlist[];
  urls: ArtistDetailUrls;
  imagesUrl: string;
  staticUrl: string;
  defaultPlaylist: string;
  hasArtistImage: boolean;
}

export function ArtistDetailPage({
  artist,
  albums,
  compilationAlbums,
  songs: initialSongs,
  playlists,
  urls,
  imagesUrl,
  staticUrl,
  defaultPlaylist,
  hasArtistImage,
}: ArtistDetailPageProps) {
  const [songs, setSongs] = React.useState<ArtistSong[]>(initialSongs);
  const [currentSongUuid, setCurrentSongUuid] = React.useState<string | null>(null);
  const [isPlaying, setIsPlaying] = React.useState(false);
  const [isDragOver, setIsDragOver] = React.useState(false);
  const [artistImageKey, setArtistImageKey] = React.useState(Date.now());
  const [editImageOpen, setEditImageOpen] = React.useState(false);
  const [imageOpen, setImageOpen] = React.useState(false);

  const [imageAvailable, setImageAvailable] = React.useState(hasArtistImage);

  const artistImageUrl = `${imagesUrl}artist_images/${artist.uuid}`;

  React.useEffect(() => {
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

  const handleSongClick = (song: ArtistSong) => {
    EventBus.$emit("play-track", {
      track: song,
      trackList: songs,
      songUrl: urls.songMedia,
      markListenedToUrl: urls.markListenedTo,
    });
    setCurrentSongUuid(song.uuid);
  };

  const handleRatingChange = (songUuid: string, newRating: number | null) => {
    setSongs(prevSongs =>
      prevSongs.map(song => (song.uuid === songUuid ? { ...song, rating: newRating } : song))
    );
  };

  const handlePlaylistToggle = (
    songUuid: string,
    playlistUuid: string,
    action: "added" | "removed"
  ) => {
    setSongs(prevSongs =>
      prevSongs.map(song => {
        if (song.uuid !== songUuid) return song;
        if (action === "added") {
          return { ...song, playlists: [...song.playlists, playlistUuid] };
        } else {
          return { ...song, playlists: song.playlists.filter(p => p !== playlistUuid) };
        }
      })
    );
  };

  const handleArtistInfo = () => {
    EventBus.$emit("chat", {
      content: `Tell me about the artist or band ${artist.name}`,
    });
  };

  const handleEditArtistImage = () => {
    setEditImageOpen(true);
  };

  const handleImageUpdated = () => {
    // Force image reload by updating the key
    setArtistImageKey(Date.now());
    setImageAvailable(true);
  };

  const uploadArtistImage = async (file: File) => {
    try {
      const formData = new FormData();
      formData.append("artist_uuid", artist.uuid);
      formData.append("image", file);

      await axios.post(urls.updateArtistImage, formData, {
        headers: {
          "Content-Type": "multipart/form-data",
        },
        withCredentials: true,
      });

      handleImageUpdated();
    } catch (error) {
      console.error("Error uploading artist image:", error);
    }
  };

  const uploadArtistImageFromUrl = async (imageUrl: string) => {
    try {
      const formData = new FormData();
      formData.append("artist_uuid", artist.uuid);
      formData.append("image_url", imageUrl);

      await axios.post(urls.updateArtistImage, formData, {
        withCredentials: true,
      });

      handleImageUpdated();
    } catch (error) {
      console.error("Error uploading artist image from URL:", error);
    }
  };

  const handleImageDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);

    const file = e.dataTransfer.files[0];
    if (file && file.type.startsWith("image/")) {
      uploadArtistImage(file);
      return;
    }

    // An image dragged from another browser tab arrives as a URL, not a file.
    const imageUrl = extractImageUrl(e.dataTransfer);
    if (imageUrl) {
      uploadArtistImageFromUrl(imageUrl);
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(true);
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
  };

  const albumCount = albums.length;
  const compilationCount = compilationAlbums.length;
  const songCount = songs.length;

  const dropdownMenu = (
    <DropDownMenu
      dropdownSlot={
        <ul className="dropdown-menu-list">
          <li>
            <button className="dropdown-menu-item" onClick={handleArtistInfo}>
              <span className="dropdown-menu-icon">
                <FontAwesomeIcon icon={faInfo} />
              </span>
              <span className="dropdown-menu-text">Artist Info</span>
            </button>
          </li>
          <li>
            <button className="dropdown-menu-item" onClick={handleEditArtistImage}>
              <span className="dropdown-menu-icon">
                <FontAwesomeIcon icon={faPencilAlt} />
              </span>
              <span className="dropdown-menu-text">Edit Artist Image</span>
            </button>
          </li>
        </ul>
      }
    />
  );

  return (
    <div className="artist-detail-page">
      <section className="arp-hero" aria-labelledby="artist-title">
        {imageAvailable && (
          <img
            src={`${artistImageUrl}?t=${artistImageKey}`}
            alt=""
            aria-hidden="true"
            className="arp-hero-art"
          />
        )}
        <div className="arp-hero-scrim" />
        <div className="arp-hero-content">
          <div
            className={`arp-portrait ${isDragOver ? "is-drag-over" : ""}`}
            onDrop={handleImageDrop}
            onDragOver={handleDragOver}
            onDragEnter={handleDragOver}
            onDragLeave={handleDragLeave}
          >
            <button
              type="button"
              className="arp-portrait-button"
              onClick={() => (imageAvailable ? setImageOpen(true) : handleEditArtistImage())}
              aria-label={imageAvailable ? "View artist image fullscreen" : "Add artist image"}
            >
              {imageAvailable ? (
                <img
                  src={`${artistImageUrl}?t=${artistImageKey}`}
                  alt={artist.name}
                  onError={() => setImageAvailable(false)}
                />
              ) : (
                <FontAwesomeIcon icon={faUser} />
              )}
            </button>
          </div>
          <div className="arp-hero-text">
            <span className="arp-eyebrow">artist · in your library</span>
            <h1 className="arp-title" id="artist-title">
              {artist.name}
            </h1>
            <div className="arp-meta">
              <span>
                {albumCount} {albumCount === 1 ? "album" : "albums"}
              </span>
              {compilationCount > 0 && (
                <span>
                  {compilationCount} {compilationCount === 1 ? "compilation" : "compilations"}
                </span>
              )}
              <span>
                {songCount} {songCount === 1 ? "standalone song" : "standalone songs"}
              </span>
            </div>
            <div className="arp-actions">
              <button type="button" className="refined-btn ghost" onClick={handleArtistInfo}>
                <FontAwesomeIcon icon={faInfo} />
                Artist info
              </button>
            </div>
          </div>
          <div className="arp-menu">{dropdownMenu}</div>
        </div>
      </section>

      <div className="arp-content">
        {albumCount > 0 && (
          <section className="arp-section" aria-labelledby="artist-albums-title">
            <h2 className="arp-section-title" id="artist-albums-title">
              Albums <span>{albumCount}</span>
            </h2>
            <AlbumGrid
              albums={albums}
              imagesUrl={imagesUrl}
              albumDetailUrlTemplate={urls.albumDetail}
              className="arp-albums"
            />
          </section>
        )}
        {compilationCount > 0 && (
          <section className="arp-section" aria-labelledby="artist-compilations-title">
            <h2 className="arp-section-title" id="artist-compilations-title">
              Appears on <span>{compilationCount}</span>
            </h2>
            <AlbumGrid
              albums={compilationAlbums}
              imagesUrl={imagesUrl}
              albumDetailUrlTemplate={urls.albumDetail}
              className="arp-albums"
            />
          </section>
        )}
        {songCount > 0 && (
          <section
            className="arp-section"
            id="album-song-list"
            aria-labelledby="artist-songs-title"
          >
            <h2 className="arp-section-title" id="artist-songs-title">
              Standalone songs <span>{songCount}</span>
            </h2>
            <ArtistSongTable
              songs={songs}
              currentSongUuid={currentSongUuid}
              isPlaying={isPlaying}
              staticUrl={staticUrl}
              setSongRatingUrl={urls.setSongRating}
              editSongUrlTemplate={urls.editSong}
              addToPlaylistUrl={urls.addToPlaylist}
              playlists={playlists}
              onSongClick={handleSongClick}
              onRatingChange={handleRatingChange}
              onPlaylistToggle={handlePlaylistToggle}
            />
          </section>
        )}
        {albumCount === 0 && compilationCount === 0 && songCount === 0 && (
          <p className="arp-empty">No music by this artist in your library yet.</p>
        )}
      </div>

      {/* Edit Artist Image Modal */}
      <EditArtistImageModal
        open={editImageOpen}
        onClose={() => setEditImageOpen(false)}
        artistUuid={artist.uuid}
        updateArtistImageUrl={urls.updateArtistImage}
        onImageUpdated={handleImageUpdated}
      />

      {imageAvailable && imageOpen && (
        <ImageLightbox
          src={`${artistImageUrl}?t=${artistImageKey}`}
          alt={artist.name}
          onClose={() => setImageOpen(false)}
        />
      )}
    </div>
  );
}

export default ArtistDetailPage;
