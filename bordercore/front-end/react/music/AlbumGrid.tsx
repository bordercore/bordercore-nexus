import React from "react";
import type { ArtistDetailAlbum } from "./types";

interface AlbumGridProps {
  albums: ArtistDetailAlbum[];
  imagesUrl: string;
  albumDetailUrlTemplate: string;
  // Optional. When omitted, the grid renders without an internal heading — used
  // when the count is shown elsewhere (e.g. alongside a page title).
  title?: string;
  className?: string;
}

export function AlbumGrid({
  albums,
  imagesUrl,
  albumDetailUrlTemplate,
  title,
  className = "",
}: AlbumGridProps) {
  const getAlbumDetailUrl = (albumUuid: string) => {
    return albumDetailUrlTemplate.replace(/00000000-0000-0000-0000-000000000000/, albumUuid);
  };

  const getAlbumArtworkUrl = (albumUuid: string) => {
    return `${imagesUrl}album_artwork/${albumUuid}`;
  };

  if (albums.length === 0) {
    return null;
  }

  return (
    <div className={`card backdrop-filter hover-target me-0 mb-4 ${className}`}>
      <div className="card-body">
        {title && <h4 className="font-bold">{title}</h4>}
        <div className="album-grid-items flex flex-wrap">
          {albums.map(album => (
            <div key={album.uuid} className="album-grid-item flex flex-col w-25 hoverable p-2">
              <div className="album-grid-art mt-4">
                <a href={getAlbumDetailUrl(album.uuid)}>
                  <img
                    src={getAlbumArtworkUrl(album.uuid)}
                    height={150}
                    width={150}
                    alt={album.title}
                  />
                </a>
              </div>
              <div className="album-grid-title mt-2 font-bold">{album.title}</div>
              <div className="album-grid-year">{album.year}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export default AlbumGrid;
