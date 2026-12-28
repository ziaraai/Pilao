"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { Icon, type IconName } from "@/components/icon";

export type MenuItem = {
  label: string;
  icon: IconName;
  danger?: boolean;
  onSelect: () => void;
};

const WIDTH = 256;
const ITEM = 40;

/** Under the button, or above it at the foot of the screen; never cut by the table. */
function placeOf(button: DOMRect, items: number): React.CSSProperties {
  const height = items * ITEM + 12;
  const left = Math.max(8, Math.min(button.right, innerWidth - 8) - WIDTH);
  return button.bottom + height + 8 > innerHeight && button.top > height
    ? { left, bottom: innerHeight - button.top + 4 }
    : { left, top: button.bottom + 4 };
}

/** « ⋯ »: what can be done with a line of a list, the same everywhere (ADR-102). */
export function RowMenu({
  label,
  items,
}: {
  /** Of which line: « Actions sur … ». */
  label: string;
  items: MenuItem[];
}) {
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<React.CSSProperties | null>(null);
  const open = place !== null;

  useEffect(() => {
    if (!open) return;
    list.current?.querySelector("button")?.focus({ preventScroll: true });
    const shut = () => setPlace(null);
    // a page that ends its scroll under the finger does not shut the menu just opened
    const from = button.current!.getBoundingClientRect().top;
    const moved = () => {
      const top = button.current?.getBoundingClientRect().top ?? 0;
      if (Math.abs(top - from) > 4) shut();
    };
    const away = (e: Event) => {
      const at = e.target as Node;
      if (!list.current?.contains(at) && !button.current?.contains(at)) shut();
    };
    document.addEventListener("pointerdown", away);
    window.addEventListener("scroll", moved, true);
    window.addEventListener("resize", shut);
    return () => {
      document.removeEventListener("pointerdown", away);
      window.removeEventListener("scroll", moved, true);
      window.removeEventListener("resize", shut);
    };
  }, [open]);

  function close() {
    setPlace(null);
    button.current?.focus();
  }

  function keys(e: React.KeyboardEvent) {
    const all = Array.from(list.current?.querySelectorAll("button") ?? []);
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const to: Record<string, number> = {
      ArrowDown: at + 1,
      ArrowUp: at - 1,
      Home: 0,
      End: -1,
    };
    if (e.key === "Escape") close();
    else if (e.key === "Tab") setPlace(null);
    else if (e.key in to) all.at(to[e.key] % all.length)?.focus();
    if (e.key === "Escape" || e.key in to) {
      e.preventDefault();
      e.stopPropagation();
    }
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title="Actions"
        onClick={() =>
          open
            ? close()
            : setPlace(
                placeOf(button.current!.getBoundingClientRect(), items.length),
              )
        }
        className={`inline-flex h-10 w-10 items-center justify-center rounded-md text-slate-600 hover:bg-slate-200/70 hover:text-brand-navy focus-visible:outline-2 focus-visible:outline-brand-navy ${open ? "bg-slate-200/70 text-brand-navy" : ""}`}
      >
        <Icon name="more" />
      </button>
      {open &&
        createPortal(
          <div
            ref={list}
            role="menu"
            aria-label={label}
            onKeyDown={keys}
            style={{ ...place, width: WIDTH }}
            className="fixed z-40 rounded-lg border border-slate-200 bg-white p-1.5 shadow-xl"
          >
            {items.map((item) => (
              <button
                key={item.label}
                type="button"
                role="menuitem"
                onClick={() => {
                  close();
                  item.onSelect();
                }}
                className={`flex h-10 w-full items-center gap-3 rounded-md px-3 text-left text-sm font-medium focus-visible:outline-2 focus-visible:outline-brand-navy ${item.danger ? "text-red-700 hover:bg-red-50" : "text-slate-800 hover:bg-slate-100"}`}
              >
                <Icon name={item.icon} className="h-4.5 w-4.5" />
                {item.label}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}
