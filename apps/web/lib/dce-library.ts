/** « Tous les DCE » (administration, ADR-063): the rules of the screen. */

import { formatDateTimeShort } from "./format";
import type { AdminDceNotice, AdminDceTrade } from "./types";

/** A DCE dropped on the page, sent while the next notice is already open. */
export type Upload = {
  title: string;
  filename: string;
  state: "sending" | "sent" | "error";
  error: string | null;
};
export type Uploads = Record<string, Upload>;

/** The notice open in « À prendre à la main » and the ones that follow. A notice whose DCE is
 * being sent leaves the list at once; it comes back if the server refuses the file. */
export function queue(
  rows: AdminDceNotice[],
  uploads: Uploads,
  chosen: string | null,
): { current: AdminDceNotice | null; rest: AdminDceNotice[] } {
  const waiting = rows.filter(
    (r) => !uploads[r.id] || uploads[r.id].state === "error",
  );
  const current = waiting.find((r) => r.id === chosen) ?? waiting[0] ?? null;
  return { current, rest: waiting.filter((r) => r !== current) };
}

export function sendingCount(uploads: Uploads): number {
  return Object.values(uploads).filter((u) => u.state === "sending").length;
}

const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" });

/** « 26/12/2026 12:00 (4 jours) », counted in days of the calendar, Paris time. */
export function deadlineLabel(
  iso: string | null,
  now: Date,
): { text: string; urgent: boolean } {
  if (!iso) return { text: "Sans date limite", urgent: false };
  const at = new Date(iso);
  const days = Math.round(
    (Date.parse(day.format(at)) - Date.parse(day.format(now))) / 86_400_000,
  );
  const left =
    at <= now
      ? "passée"
      : days === 0
        ? "aujourd'hui"
        : days === 1
          ? "demain"
          : `${days} jours`;
  return {
    text: `${formatDateTimeShort(iso)} (${left})`,
    urgent: at > now && days <= 3,
  };
}

/** « 12,3 Mo », « 2,4 Go »; never « 0 Mo » for a real file. */
export function sizeLabel(bytes: number): string {
  if (bytes === 0) return "0 Mo";
  const mo = bytes / 1024 ** 2;
  const [value, unit] = mo >= 1024 ? [mo / 1024, "Go"] : [mo, "Mo"];
  const shown = Math.max(value, 0.1);
  return `${shown.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} ${unit}`;
}

export function downloadText(
  kept: number,
  fresh: number,
  onlyNew: boolean,
): string {
  const n = onlyNew ? fresh : kept;
  return n === 0 ? "Télécharger la liste" : `Télécharger ${n} DCE`;
}

export function archivePath(
  trade: AdminDceTrade,
  days: number,
  onlyNew: boolean,
): string {
  return `/admin/dce-library/archive?trade=${trade}&days=${days}&only_new=${onlyNew}`;
}
