import React from "react";

export function TrackEqualizer({ isPlaying }: { isPlaying: boolean }) {
  return (
    <span
      role="img"
      aria-label={isPlaying ? "Playing" : "Paused"}
      className={`adp-eq ${isPlaying ? "" : "adp-eq-paused"}`}
    >
      <span className="adp-eq-bar" />
      <span className="adp-eq-bar" />
      <span className="adp-eq-bar" />
    </span>
  );
}
