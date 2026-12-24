"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { Icon, type IconName } from "@/components/icon";
import { goTo, zoomLabel } from "@/lib/pdf";

const FOCUS =
  "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy";

export function BarButton({
  icon,
  label,
  onClick,
  disabled,
  pressed,
  className = "",
}: {
  icon: IconName;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  /** For a button that stays pushed (thumbnails, search). */
  pressed?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onClick}
      className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-700 hover:bg-slate-200/70 hover:text-brand-navy disabled:opacity-35 disabled:hover:bg-transparent ${pressed ? "bg-slate-200 text-brand-navy" : ""} ${FOCUS} ${className}`}
    >
      <Icon name={icon} />
    </button>
  );
}

export function BarLine() {
  return (
    <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-slate-300" />
  );
}

/** « ‹ 3 / 71 › »: the page is typed, or turned one by one. */
export function PageTurner({
  page,
  pages,
  onGo,
}: {
  page: number;
  pages: number;
  onGo: (page: number) => void;
}) {
  const [typed, setTyped] = useState<string | null>(null); // null: nobody is typing
  return (
    <form
      className="flex items-center"
      onSubmit={(e) => {
        e.preventDefault();
        const wanted = goTo(typed ?? "", pages);
        setTyped(null);
        if (wanted !== null) onGo(wanted);
      }}
    >
      <BarButton
        icon="back"
        label="Page précédente"
        disabled={page <= 1}
        onClick={() => onGo(page - 1)}
      />
      <input
        aria-label="Aller à la page"
        inputMode="numeric"
        value={typed ?? page}
        onFocus={(e) => e.target.select()}
        onChange={(e) => setTyped(e.target.value)}
        onBlur={() => setTyped(null)}
        className="h-8 w-11 rounded-md border-0 bg-white px-1 text-center text-sm text-slate-900 tabular-nums ring-1 ring-slate-300 ring-inset focus:ring-2 focus:ring-brand-navy"
      />
      <span className="px-1.5 text-sm whitespace-nowrap text-slate-600 tabular-nums">
        / {pages}
      </span>
      <BarButton
        icon="chevron"
        label="Page suivante"
        disabled={page >= pages}
        onClick={() => onGo(page + 1)}
      />
    </form>
  );
}

const STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];

/** « − 125 % + », and the sizes that follow the window (« Largeur », « Page entière »). */
export function Zoom({
  scale,
  fit,
  fits,
  onScale,
  onFit,
  onStep,
}: {
  scale: number;
  /** The size that follows the window, when one is chosen. */
  fit: string | null;
  fits: { value: string; label: string }[];
  onScale: (scale: number) => void;
  onFit: (fit: string) => void;
  onStep: (direction: 1 | -1) => void;
}) {
  const round = Math.round(scale * 100) / 100;
  const known = fits.some((f) => f.value === fit);
  return (
    <div className="flex items-center">
      <BarButton icon="minus" label="Réduire" onClick={() => onStep(-1)} />
      <select
        aria-label="Zoom"
        value={known ? fit! : String(round)}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isNaN(n)) onFit(e.target.value);
          else onScale(n);
        }}
        className="h-8 w-26 rounded-md border-0 bg-white py-0 pr-6 pl-2 @sm/reader:w-32 text-sm text-slate-900 ring-1 ring-slate-300 ring-inset focus:ring-2 focus:ring-brand-navy"
      >
        {fits.map((f) => (
          <option key={f.value} value={f.value}>
            {f.label}
          </option>
        ))}
        {!known && !STEPS.includes(round) && (
          <option value={String(round)}>{zoomLabel(round)}</option>
        )}
        {STEPS.map((s) => (
          <option key={s} value={String(s)}>
            {zoomLabel(s)}
          </option>
        ))}
      </select>
      <BarButton icon="plus" label="Agrandir" onClick={() => onStep(1)} />
    </div>
  );
}

/** The words looked for, under the bar. */
export function SearchBar({
  words,
  onWords,
  onNext,
  onPrevious,
  onClose,
  found,
  none,
  asked,
}: {
  words: string;
  onWords: (words: string) => void;
  onNext: () => void;
  onPrevious: () => void;
  onClose: () => void;
  /** « 3 sur 12 » */
  found: string;
  none: boolean;
  /** Grows each time the search is asked for: the cursor goes back to the words. */
  asked: number;
}) {
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, [asked]);
  const typed = words.trim() !== "";
  return (
    <div className="flex items-center gap-1 border-b border-slate-200 bg-white px-2 py-1.5">
      <Icon name="tenders" className="ml-1 h-4 w-4 text-slate-500" />
      <input
        ref={input}
        type="text"
        enterKeyHint="search"
        aria-label="Chercher dans le fichier"
        placeholder="Chercher un mot…"
        value={words}
        onChange={(e) => onWords(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            if (e.shiftKey) onPrevious();
            else onNext();
          } else if (e.key === "Escape") {
            e.stopPropagation(); // the search closes, nothing else
            onClose();
          }
        }}
        className="h-8 min-w-0 flex-1 border-0 bg-transparent px-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
      />
      <span
        role="status"
        className={`shrink-0 px-1 text-xs whitespace-nowrap tabular-nums ${none ? "text-red-700" : "text-slate-600"}`}
      >
        {typed ? found : ""}
      </span>
      <BarButton
        icon="up"
        label="Résultat précédent"
        disabled={!typed || none}
        onClick={onPrevious}
      />
      <BarButton
        icon="down"
        label="Résultat suivant"
        disabled={!typed || none}
        onClick={onNext}
      />
      <BarButton icon="close" label="Fermer la recherche" onClick={onClose} />
    </div>
  );
}

/** The frame of a file: its bar, its content, and the whole screen when asked. */
export function ReaderFrame({
  label,
  full,
  onFull,
  onSearch,
  primary,
  children,
  className = "h-full",
}: {
  label: string;
  full: boolean;
  onFull: (full: boolean) => void;
  /** Ctrl + F looks in the file: the browser only sees the pages already drawn. */
  onSearch?: () => void;
  /** The file is the page itself: Ctrl + F is for it wherever the cursor is. */
  primary: boolean;
  children: ReactNode;
  className?: string;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const search = useRef(onSearch);
  useEffect(() => {
    search.current = onSearch;
  });

  // The top layer of the browser: over the menu and the assistant, whatever holds the frame.
  useEffect(() => {
    const el = frame.current;
    if (!el || !full) return;
    const root = document.documentElement;
    const before = root.style.overflow;
    root.style.overflow = "hidden";
    if (typeof el.showPopover === "function") {
      el.setAttribute("popover", "manual");
      el.showPopover();
    }
    return () => {
      root.style.overflow = before;
      if (el.hasAttribute("popover")) {
        el.hidePopover();
        el.removeAttribute("popover");
      }
    };
  }, [full]);

  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      const el = frame.current;
      if (!el || el.getClientRects().length === 0) return; // its page is hidden
      const ours = el.contains(document.activeElement);
      const find = (e.ctrlKey || e.metaKey) && !e.altKey && e.key === "f";
      if (find && search.current && (primary || ours || full)) {
        e.preventDefault();
        search.current();
      } else if (e.key === "Escape" && full && !e.defaultPrevented) {
        e.stopPropagation();
        onFull(false);
      }
    };
    window.addEventListener("keydown", keys, true);
    return () => window.removeEventListener("keydown", keys, true);
  }, [full, onFull, primary]);

  return (
    <div
      ref={frame}
      role="region"
      aria-label={label}
      className={`@container/reader flex-col overflow-hidden bg-slate-200 text-slate-900 ${
        full
          ? "fixed inset-0 z-[70] m-0 flex h-dvh max-h-none w-screen max-w-none border-0 p-0"
          : `flex rounded-xl border border-slate-300 shadow-sm ${className}`
      }`}
    >
      {children}
    </div>
  );
}

export function Bar({ children }: { children: ReactNode }) {
  return (
    <div
      role="toolbar"
      aria-label="Outils de lecture"
      className="flex shrink-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-slate-300 bg-slate-50 px-2 py-1.5"
    >
      {children}
    </div>
  );
}

export function FullButton({
  full,
  onFull,
}: {
  full: boolean;
  onFull: (full: boolean) => void;
}) {
  return (
    <BarButton
      icon={full ? "shrink" : "expand"}
      label={full ? "Quitter le plein écran" : "Plein écran"}
      onClick={() => onFull(!full)}
    />
  );
}
