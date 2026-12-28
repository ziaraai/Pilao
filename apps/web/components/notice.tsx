"use client";

import { useEffect } from "react";

import { Icon } from "@/components/icon";

export type NoticeText = {
  text: string;
  /** « Annuler »: what was just done is undone. */
  undo?: () => void;
};

const SHOWN_MS = 12_000;

/** « C'est archivé. Annuler »: what was just done, at the foot of the screen, for a while. */
export function Notice({
  notice,
  onClose,
}: {
  notice: NoticeText | null;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(onClose, SHOWN_MS);
    return () => clearTimeout(timer);
  }, [notice, onClose]);
  return (
    // there from the start: a reader of the screen says what comes into it
    <div
      role="status"
      className="pointer-events-none fixed inset-x-4 bottom-20 z-30 flex justify-center sm:bottom-6"
    >
      {notice && (
        <div className="pointer-events-auto flex max-w-xl items-center gap-2 rounded-lg bg-brand-navy py-2 pr-2 pl-4 text-sm text-white shadow-lg">
          <span className="min-w-0 break-words">{notice.text}</span>
          {notice.undo && (
            <button
              type="button"
              onClick={() => {
                notice.undo?.();
                onClose();
              }}
              className="shrink-0 rounded-md px-2.5 py-1.5 font-semibold text-brand-green hover:bg-white/10"
            >
              Annuler
            </button>
          )}
          <button
            type="button"
            aria-label="Fermer"
            onClick={onClose}
            className="shrink-0 rounded-md p-1.5 hover:bg-white/10"
          >
            <Icon name="close" className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}
