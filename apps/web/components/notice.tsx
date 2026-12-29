"use client";

import { type ReactNode, useCallback, useEffect, useState } from "react";

import { Icon } from "@/components/icon";

export type NoticeText = {
  text: string;
  /** « Annuler »: what was just done is undone. */
  undo?: () => void;
  /** Something else to do about it, in one touch. */
  action?: { label: string; onSelect: () => void };
};

export type Notify = (notice: NoticeText) => void;

const SHOWN_MS = 12_000;

/** What a page says at its foot: how to say it, and where it shows. */
export function useNotice(): [Notify, ReactNode] {
  const [notice, setNotice] = useState<NoticeText | null>(null);
  const hush = useCallback(() => setNotice(null), []);
  return [setNotice, <Notice key="notice" notice={notice} onClose={hush} />];
}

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
      className="pointer-events-none fixed inset-x-4 bottom-[max(5rem,calc(var(--desk-bar,0px)+1rem))] z-40 flex justify-center sm:bottom-[calc(var(--desk-bar,0px)+1.5rem)]"
    >
      {notice && (
        <div className="pointer-events-auto flex max-w-xl items-center gap-2 rounded-lg bg-brand-navy py-2 pr-2 pl-4 text-sm text-white shadow-lg">
          <span className="min-w-0 break-words">{notice.text}</span>
          {(notice.undo || notice.action) && (
            <button
              type="button"
              onClick={() => {
                onClose(); // first: what it does may have something to say
                (notice.undo ?? notice.action?.onSelect)?.();
              }}
              className="shrink-0 rounded-md px-2.5 py-1.5 text-left font-semibold text-brand-green hover:bg-white/10"
            >
              {notice.undo ? "Annuler" : notice.action?.label}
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
