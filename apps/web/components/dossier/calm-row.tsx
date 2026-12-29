"use client";

import type { ReactNode } from "react";

import { Icon } from "@/components/icon";
import type { NoteTone } from "@/lib/notes";

const MARK: Record<"plain" | "see" | "bad" | "ok", string> = {
  plain: "bg-sidebar text-brand-navy",
  see: "bg-amber-100 text-amber-900 ring-1 ring-amber-300 ring-inset",
  bad: "bg-red-50 text-red-800 ring-1 ring-red-300 ring-inset",
  ok: "bg-brand-green text-brand-navy",
};
const TAG: Record<NoteTone, string> = {
  neutral: "text-slate-600",
  ok: "text-emerald-800",
  info: "text-slate-600",
  warning: "font-semibold text-amber-900",
  danger: "font-semibold text-red-700",
};

/**
 * A closed line that opens (ADR-106): a chapter of the memoir, a part of the analysis. Closed,
 * it says what it holds in one line; the page shows one open at a time.
 */
export function CalmRow({
  id,
  mark,
  title,
  summary,
  tag,
  open,
  busy = false,
  onToggle,
  children,
}: {
  id: string;
  mark?: { tone: keyof typeof MARK; content: ReactNode };
  title: string;
  /** Said while it is closed. */
  summary?: string;
  tag?: { label: string; tone: NoteTone };
  open: boolean;
  busy?: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <article
      id={id}
      aria-label={title}
      aria-busy={busy}
      className={`scroll-mt-20 overflow-clip rounded-2xl border bg-white lg:scroll-mt-4 ${open ? "border-slate-400 shadow-md" : "border-slate-300"}`}
    >
      <h3 className="m-0">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={`${id}-contenu`}
          onClick={onToggle}
          className="flex min-h-16 w-full items-center gap-3 px-4 py-3 text-left hover:bg-slate-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy"
        >
          {mark && (
            <span
              aria-hidden
              className={`grid h-8 min-w-8 shrink-0 place-items-center rounded-full px-1 text-sm font-semibold ${MARK[mark.tone]}`}
            >
              {mark.content}
            </span>
          )}
          <span className="min-w-0 flex-1">
            <span className="block leading-snug font-semibold text-brand-navy">
              {title}
            </span>
            {summary && !open && (
              <span className="mt-0.5 line-clamp-2 text-sm font-normal text-slate-600 @2xl/page:line-clamp-1">
                {summary}
              </span>
            )}
          </span>
          {tag && (
            <span className={`shrink-0 text-sm ${TAG[tag.tone]}`}>
              {tag.label}
            </span>
          )}
          <Icon
            name="chevron"
            className={`h-5 w-5 shrink-0 text-slate-500 motion-safe:transition-transform ${open ? "rotate-90" : ""}`}
          />
        </button>
      </h3>
      {open && (
        <div
          id={`${id}-contenu`}
          className="border-t border-slate-200 px-4 pt-3 pb-5 @2xl/page:px-6"
        >
          {children}
        </div>
      )}
    </article>
  );
}
