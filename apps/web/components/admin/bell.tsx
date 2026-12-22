"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { Icon } from "@/components/icon";
import { noticePath, waitingSince } from "@/lib/dce-library";
import { formatDateTimeShort } from "@/lib/format";
import type { AdminNotification, AdminNotifications } from "@/lib/types";

/** The number beside the bell and « Tous les DCE ». */
export function Count({ n }: { n: number }) {
  if (n === 0) return null;
  return (
    <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-red-600 px-1.5 text-xs font-bold text-white">
      {n > 99 ? "99+" : n}
    </span>
  );
}

/**
 * The bell of the administration (ADR-064): the DCE a client waits for. A click opens the
 * notice, ready for its file; the line leaves by itself once the DCE is there.
 */
export function Bell({
  notifications,
  place,
}: {
  notifications: AdminNotifications | undefined;
  /** beside the menu on a computer, under the top bar on a phone */
  place: "menu" | "bar";
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  const count = notifications?.count ?? 0;

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onPointer = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <div ref={box}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        aria-label={
          count === 0
            ? "Notifications : aucune"
            : `Notifications : ${count} DCE attendu${count > 1 ? "s" : ""} par des clients`
        }
        onClick={() => setOpen((o) => !o)}
        className="relative inline-flex rounded-md p-2 text-white hover:bg-white/10"
      >
        <Icon name="bell" />
        <span className="absolute -right-1 -top-1">
          <Count n={count} />
        </span>
      </button>
      {open && (
        <section
          id={id}
          aria-label="Notifications"
          className={`${place === "menu" ? "absolute left-full top-4 ml-2 w-96" : "fixed inset-x-3 top-16"} z-50 max-h-[75vh] overflow-y-auto rounded-lg border border-slate-300 bg-white text-slate-900 shadow-xl`}
        >
          <h2 className="border-b border-slate-200 px-4 py-3 text-sm font-bold text-brand-navy">
            Des clients attendent un DCE
          </h2>
          {!notifications ? (
            <p className="px-4 py-4 text-sm text-slate-600">
              Notifications indisponibles pour le moment.
            </p>
          ) : count === 0 ? (
            <p className="px-4 py-4 text-sm text-slate-600">
              Rien à signaler : chaque dossier client a son DCE.
            </p>
          ) : (
            <ul className="divide-y divide-slate-200">
              {notifications.items.map((n) => (
                <li key={n.id}>
                  <Line n={n} onOpen={() => setOpen(false)} />
                </li>
              ))}
            </ul>
          )}
          {count > (notifications?.items.length ?? 0) && (
            <p className="border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
              Et {count - (notifications?.items.length ?? 0)} de plus dans «
              Tous les DCE ».
            </p>
          )}
        </section>
      )}
    </div>
  );
}

function Line({ n, onOpen }: { n: AdminNotification; onOpen: () => void }) {
  const who =
    n.dossiers > 1
      ? `${n.dossiers} clients attendent ce DCE`
      : "Un client attend ce DCE";
  return (
    <Link
      href={noticePath(n)}
      onClick={onOpen}
      className="block space-y-0.5 px-4 py-3 text-sm hover:bg-slate-50"
    >
      <span className="block font-semibold text-red-700">
        {who} {waitingSince(n.since, new Date())}
      </span>
      <span className="block font-medium break-words">{n.title}</span>
      <span className="block text-xs text-slate-600">
        {n.buyer_name ?? "Acheteur inconnu"} ·{" "}
        {n.deadline_at
          ? `date limite ${formatDateTimeShort(n.deadline_at)}`
          : "sans date limite"}
      </span>
      {n.robot && (
        <span className="block text-xs text-sky-800">
          Le robot le prendra ce soir, ou prenez-le maintenant.
        </span>
      )}
    </Link>
  );
}
