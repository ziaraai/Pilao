"use client";

import { type KeyboardEvent, useEffect, useRef } from "react";

import { Icon, type IconName } from "@/components/icon";
import type { ShownTheme } from "@/lib/to-fill";
import type { ToFillTheme } from "@/lib/types";

/** A light colour and an icon for each theme: its name always says it too. Never the green, the
 * yellow or the blue of the three states above. */
const LOOK: Record<
  ToFillTheme,
  { icon: IconName; tile: string; ink: string; bar: string; on: string }
> = {
  team: {
    icon: "team",
    tile: "bg-indigo-50",
    ink: "text-indigo-700",
    bar: "bg-indigo-500",
    on: "ring-indigo-500",
  },
  trainings: {
    icon: "vault",
    tile: "bg-fuchsia-50",
    ink: "text-fuchsia-700",
    bar: "bg-fuchsia-500",
    on: "ring-fuchsia-500",
  },
  references: {
    icon: "star",
    tile: "bg-orange-50",
    ink: "text-orange-700",
    bar: "bg-orange-500",
    on: "ring-orange-500",
  },
  means: {
    icon: "stock",
    tile: "bg-teal-50",
    ink: "text-teal-700",
    bar: "bg-teal-500",
    on: "ring-teal-500",
  },
  commitments: {
    icon: "todo",
    tile: "bg-pink-50",
    ink: "text-pink-700",
    bar: "bg-pink-500",
    on: "ring-pink-500",
  },
  company: {
    icon: "profile",
    tile: "bg-blue-50",
    ink: "text-blue-700",
    bar: "bg-blue-500",
    on: "ring-blue-500",
  },
  market: {
    icon: "pin",
    tile: "bg-lime-50",
    ink: "text-lime-700",
    bar: "bg-lime-500",
    on: "ring-lime-600",
  },
};

export const themeTab = (theme: ToFillTheme) => `tab-remplir-${theme}`;
export const themePanel = (theme: ToFillTheme) => `panel-remplir-${theme}`;

/** The themes of « À remplir », one open at a time: how far each one is, in small. */
export function ThemeTabs({
  themes,
  current,
  onSelect,
}: {
  themes: ShownTheme[];
  current: ToFillTheme;
  onSelect: (theme: ToFillTheme) => void;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const tabs = useRef<Partial<Record<ToFillTheme, HTMLButtonElement | null>>>(
    {},
  );

  useEffect(() => {
    // on a phone the tabs are longer than the screen: the open one is in sight
    const tab = tabs.current[current];
    if (tab && strip.current)
      strip.current.scrollLeft =
        tab.offsetLeft - (strip.current.clientWidth - tab.offsetWidth) / 2;
  }, [current]);

  function onKey(e: KeyboardEvent) {
    const i = themes.findIndex((t) => t.theme === current);
    const last = themes.length - 1;
    const next = {
      ArrowRight: i === last ? 0 : i + 1,
      ArrowLeft: i === 0 ? last : i - 1,
      Home: 0,
      End: last,
    }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    onSelect(themes[next].theme);
    tabs.current[themes[next].theme]?.focus();
  }

  return (
    <div
      ref={strip}
      role="tablist"
      aria-label="Ce qu'il y a à remplir"
      onKeyDown={onKey}
      style={{ maxWidth: `${themes.length * 14}rem` }} // one tab alone does not stretch
      // the padding leaves room for the ring of the open tab
      className="relative flex gap-2 overflow-x-auto px-5 pt-1 pb-4 [contain:inline-size] [scrollbar-width:none] @2xl/page:grid @2xl/page:grid-cols-[repeat(auto-fit,minmax(7.75rem,1fr))]"
    >
      {themes.map((t) => {
        const look = LOOK[t.theme];
        const open = t.theme === current;
        return (
          <button
            key={t.theme}
            ref={(el) => {
              tabs.current[t.theme] = el;
            }}
            type="button"
            role="tab"
            id={themeTab(t.theme)}
            aria-selected={open}
            aria-controls={open ? themePanel(t.theme) : undefined}
            tabIndex={open ? 0 : -1}
            onClick={() => onSelect(t.theme)}
            className={`flex w-36 shrink-0 scroll-mt-20 flex-col rounded-lg p-2.5 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy lg:scroll-mt-4 @2xl/page:w-auto ${look.tile} ${
              open ? `ring-2 ${look.on}` : "hover:brightness-95"
            }`}
          >
            <Icon name={look.icon} className={`h-5 w-5 ${look.ink}`} />
            <span className="mt-1.5 text-sm leading-tight font-semibold text-brand-navy">
              {t.title}
            </span>
            <span className="mt-auto block w-full pt-2">
              <span className="block h-1.5 overflow-hidden rounded-full bg-slate-900/10">
                <span
                  className={`block h-full rounded-full ${look.bar}`}
                  style={{ width: `${(100 * t.done) / t.total}%` }}
                />
              </span>
              <span className="mt-1 flex justify-between gap-2 text-xs text-slate-700 tabular-nums">
                {t.left > 0 ? (
                  <span className="font-medium">{t.left} à faire</span>
                ) : (
                  <span className="flex items-center gap-1 font-medium">
                    <Icon name="check" className={`h-3.5 w-3.5 ${look.ink}`} />
                    complet
                  </span>
                )}
                <span aria-hidden>
                  {t.done}/{t.total}
                </span>
                <span className="sr-only">
                  , {t.done} sur {t.total} déjà fait{t.done > 1 ? "s" : ""}
                </span>
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
