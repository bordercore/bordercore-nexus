import React, { lazy, Suspense, useEffect, useState } from "react";

const AuroraBackground = lazy(() => import("./AuroraBackground"));

function readChoice() {
  const value = document.documentElement.getAttribute("background-animation");
  return value === "aurora" || value === "aurora-stars" ? value : "none";
}

export default function AmbientBackground() {
  const [choice, setChoice] = useState(readChoice);
  useEffect(() => {
    const observer = new MutationObserver(() => setChoice(readChoice()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["background-animation"],
    });
    return () => observer.disconnect();
  }, []);

  if (choice === "none") return null;
  return (
    <div className="ambient-background" aria-hidden="true">
      <Suspense fallback={null}>
        <AuroraBackground stars={choice === "aurora-stars"} />
      </Suspense>
    </div>
  );
}
