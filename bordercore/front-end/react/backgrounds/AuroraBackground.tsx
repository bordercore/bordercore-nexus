import React, { useEffect, useRef } from "react";
import { createAuroraRenderer } from "./renderer";

export default function AuroraBackground({ stars }: { stars: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const paletteRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!canvasRef.current || !paletteRef.current) return;
    return createAuroraRenderer(canvasRef.current, paletteRef.current, stars);
  }, [stars]);

  return (
    <>
      <canvas ref={canvasRef} aria-hidden="true" />
      <div ref={paletteRef}>
        <span className="ambient-color ambient-color--base" />
        <span className="ambient-color ambient-color--primary" />
        <span className="ambient-color ambient-color--secondary" />
        <span className="ambient-color ambient-color--highlight" />
      </div>
    </>
  );
}
