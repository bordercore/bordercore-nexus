import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faTimes, faTrashCan } from "@fortawesome/free-solid-svg-icons";
import type { CollectionObject } from "./types";

interface RemoveCollectionObjectModalProps {
  object: CollectionObject;
  onClose: () => void;
  onConfirm: (object: CollectionObject) => Promise<void>;
}

export function RemoveCollectionObjectModal({
  object,
  onClose,
  onConfirm,
}: RemoveCollectionObjectModalProps) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleClose = useCallback(() => {
    if (!submitting) onClose();
  }, [submitting, onClose]);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") handleClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleClose]);

  const handleConfirm = async () => {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await onConfirm(object);
      onClose();
    } catch (err) {
      console.error("Error removing object:", err);
      setError("Unable to remove this item. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <>
      <div className="refined-modal-scrim" onClick={handleClose} />
      <div
        className="refined-modal"
        role="dialog"
        aria-modal="true"
        aria-label="confirm remove item from collection"
      >
        <button
          type="button"
          className="refined-modal-close"
          onClick={handleClose}
          disabled={submitting}
          aria-label="close"
        >
          <FontAwesomeIcon icon={faTimes} />
        </button>

        <h2 className="refined-modal-title">Remove this item from the collection?</h2>
        <p className="refined-modal-lead">
          <strong>{object.name || "This item"}</strong> will be removed from this collection. The
          {object.type === "blob" ? " blob" : " bookmark"} itself will not be deleted.
        </p>

        {error && <p role="alert">{error}</p>}

        <div className="refined-modal-actions compact">
          <button
            ref={cancelRef}
            type="button"
            className="refined-btn ghost"
            onClick={handleClose}
            disabled={submitting}
          >
            cancel
          </button>
          <button
            type="button"
            className="refined-btn danger"
            onClick={handleConfirm}
            disabled={submitting}
          >
            <FontAwesomeIcon icon={faTrashCan} className="refined-btn-icon" />
            {submitting ? "removing…" : "remove"}
          </button>
        </div>
      </div>
    </>,
    document.body
  );
}

export default RemoveCollectionObjectModal;
