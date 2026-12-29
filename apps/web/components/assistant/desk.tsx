"use client";

import { type ReactNode, useEffect, useRef, useSyncExternalStore } from "react";

import { Icon } from "@/components/icon";
import type { Idea } from "@/lib/assistant";
import { plain } from "@/lib/chapters";

/** Room for the page and the conversation side by side (Tailwind's `xl`). */
const BESIDE = "(min-width: 1280px)";
export const beside = () => window.matchMedia(BESIDE).matches;

const onWidth = (heard: () => void) => {
  const query = window.matchMedia(BESIDE);
  query.addEventListener("change", heard);
  return () => query.removeEventListener("change", heard);
};
export const useBeside = () =>
  useSyncExternalStore(onWidth, beside, () => true);

/** Closed by the person beside the memoir: it no longer opens there by itself, in this tab. */
const SHUT = "pilao:desk-shut";
export function shutOnDesk(shut: boolean): void {
  try {
    if (shut) window.sessionStorage.setItem(SHUT, "1");
    else window.sessionStorage.removeItem(SHUT);
  } catch {
    // no storage: it opens again at the next chapter, at worst
  }
}
export function isShutOnDesk(): boolean {
  try {
    return window.sessionStorage.getItem(SHUT) !== null;
  } catch {
    return false;
  }
}

/** « … »: the passage the next words are about. */
export function About({ text, onDrop }: { text: string; onDrop: () => void }) {
  return (
    <div className="mb-2 flex items-center gap-1 rounded-xl bg-sky-50 py-0.5 pr-0.5 pl-3 text-sm text-slate-800">
      <span className="min-w-0 flex-1 truncate">« {plain(text)} »</span>
      <button
        type="button"
        onClick={onDrop}
        aria-label="Ne plus parler de ce passage"
        title="Ne plus parler de ce passage"
        className="grid h-9 w-9 shrink-0 place-items-center rounded-full hover:bg-sky-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
      >
        <Icon name="close" className="h-4 w-4" />
      </button>
    </div>
  );
}

/** What can be said in one touch about what is open. */
export function Hints({
  ideas,
  onPick,
}: {
  ideas: Idea[];
  onPick: (idea: Idea) => void;
}) {
  return (
    // in the bar of a phone, one line that slides: the document keeps its height
    <div className="mb-2 flex gap-1.5 overflow-x-auto p-0.5 [scrollbar-width:none] xl:flex-wrap">
      {ideas.map((idea) => (
        <button
          key={idea.label}
          type="button"
          onClick={() => onPick(idea)}
          className="min-h-10 shrink-0 rounded-full border border-slate-300 px-3.5 text-sm text-slate-800 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
        >
          {idea.label}
        </button>
      ))}
    </div>
  );
}

/**
 * On a screen with no room beside the page, the assistant is a bar at its foot: its last
 * answer and the field, the document in sight above. The page keeps this height free.
 */
export function DeskBar({ children }: { children: ReactNode }) {
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const [root, box] = [document.documentElement, bar.current];
    if (!box) return;
    const measure = () =>
      root.style.setProperty("--desk-bar", `${box.offsetHeight}px`);
    const seen = new ResizeObserver(measure);
    seen.observe(box);
    measure();
    return () => {
      seen.disconnect();
      root.style.removeProperty("--desk-bar");
    };
  }, []);
  return (
    <section
      ref={bar}
      aria-label="Assistant"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-300 bg-white px-3 pt-2.5 pb-[max(0.75rem,env(safe-area-inset-bottom))] shadow-[0_-8px_24px_rgba(1,24,68,0.12)] lg:left-60 xl:hidden print:hidden"
    >
      <div className="mx-auto max-w-3xl">{children}</div>
    </section>
  );
}
