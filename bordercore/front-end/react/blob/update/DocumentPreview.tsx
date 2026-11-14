import React, { useEffect, useRef, useState } from "react";
import axios from "axios";
import DOMPurify from "dompurify";

export function DocumentPreview({
  url,
  contentFormat,
  getSource,
}: {
  url: string;
  contentFormat: "markdown" | "org";
  getSource: () => string;
}) {
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const generation = useRef(0);
  useEffect(() => {
    generation.current++;
    setHtml(null);
    setError("");
    setLoading(false);
    return () => {
      generation.current++;
    };
  }, [contentFormat]);

  const preview = async () => {
    const source = getSource();
    const request = ++generation.current;
    setLoading(true);
    setError("");
    setHtml(null);
    try {
      const response = await axios.post(url, { content: source, content_format: contentFormat });
      if (request !== generation.current) return;
      if (source !== getSource()) {
        setError("The draft changed while rendering. Refresh the preview.");
        return;
      }
      setHtml(DOMPurify.sanitize(response.data.html));
    } catch (failure: unknown) {
      if (request !== generation.current) return;
      const data = axios.isAxiosError(failure) ? failure.response?.data : null;
      setError(
        data?.error || data?.detail || "Preview is unavailable. Your source is still editable."
      );
    } finally {
      if (request === generation.current) setLoading(false);
    }
  };

  return (
    <section className="be-section be-document-preview" aria-label="Document preview">
      <h2 className="refined-section-title">Preview</h2>
      <p>Preview the current source without saving. Refresh after further edits.</p>
      <button
        type="button"
        className="refined-btn"
        onClick={() => void preview()}
        disabled={loading}
      >
        {loading ? "Rendering…" : "Preview source"}
      </button>
      {error && <p role="alert">{error}</p>}
      {html !== null && (
        <article className="be-rendered-source" dangerouslySetInnerHTML={{ __html: html }} />
      )}
    </section>
  );
}
