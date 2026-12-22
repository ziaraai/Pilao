/** « Tous les DCE » (administration, ADR-063) and its order (ADR-064): the rules of the screen. */

import type { Progress } from "./big-upload";
import { formatDateTimeShort } from "./format";
import type {
  AdminDceLibrary,
  AdminDceNotice,
  AdminDceRank,
  AdminDceTrade,
  AdminNotification,
} from "./types";

export const TRADES: { value: AdminDceTrade; label: string }[] = [
  { value: "cleaning", label: "Nettoyage" },
  { value: "works", label: "BTP" },
  { value: "others", label: "Autres métiers" },
];

/** The order to work them. */
export const RANKS: { value: AdminDceRank; label: string }[] = [
  { value: "urgent", label: "Urgent" },
  { value: "asked", label: "Demandé" },
  { value: "proposed", label: "Proposé" },
  { value: "later", label: "Avec le temps" },
  { value: "late", label: "Trop tard" },
];

const plural = (n: number, one: string, many: string) =>
  `${n} ${n > 1 ? many : one}`;

/** Why a notice is where it is in the list. */
export function reasonOf(n: AdminDceNotice): string | null {
  switch (n.rank) {
    case "urgent":
      return `Dans ${plural(n.dossiers, "dossier client", "dossiers clients")}`;
    case "asked":
      return `Consultée par ${plural(n.viewers, "entreprise", "entreprises")}`;
    case "proposed":
      return `Proposée à ${plural(n.proposed, "entreprise", "entreprises")}`;
    case "late":
      return "Ferme bientôt";
    case "later":
      return null;
  }
}

/** The notices to take by hand; one that waits for the robot too, when it is the one chosen. */
export function handRows(
  d: Pick<AdminDceLibrary, "manual" | "robot">,
  chosen: string | null,
): AdminDceNotice[] {
  return [...d.robot.filter((n) => n.id === chosen), ...d.manual];
}

/** « depuis 40 min », « depuis 2 h », « depuis 3 jours ». */
export function waitingSince(iso: string, now: Date): string {
  const minutes = Math.floor((now.getTime() - Date.parse(iso)) / 60_000);
  if (minutes < 60) return `depuis ${Math.max(minutes, 1)} min`;
  const hours = Math.floor(minutes / 60);
  return hours < 48
    ? `depuis ${hours} h`
    : `depuis ${Math.floor(hours / 24)} jours`;
}

/** From the bell to the notice, ready for its DCE. */
export function noticePath(n: Pick<AdminNotification, "id" | "trade">): string {
  return `/admin/dce?${new URLSearchParams({ metier: n.trade, annonce: n.id })}`;
}

export function askedNotice(
  params: Pick<URLSearchParams, "get">,
): { trade: AdminDceTrade; id: string } | null {
  const id = params.get("annonce");
  if (!id) return null;
  const trade = TRADES.find((t) => t.value === params.get("metier"));
  return { trade: trade?.value ?? "cleaning", id };
}

/** A DCE dropped on the page, sent then checked while the next notice is already open. */
export type Upload = {
  title: string;
  filename: string;
  state: "sending" | "checking" | "error";
  error: string | null;
  progress?: Progress; // while it is sent
  before?: unknown; // the page as it was when the last part went
  uploadId?: string; // on the server
};
export type Uploads = Record<string, Upload>;

/** What this page sends, and what the server checks or refused (ADR-065), by notice. A DCE that
 * has just gone counts as « checked » until the page is read again: the server then says. */
export function allUploads(
  local: Uploads,
  d: Pick<AdminDceLibrary, "uploads"> | undefined,
): Uploads {
  const out: Uploads = {};
  for (const u of d?.uploads ?? [])
    out[u.tender_id] = {
      title: u.title,
      filename: u.filename,
      state: u.status,
      error: u.error,
      uploadId: u.id,
    };
  for (const [id, u] of Object.entries(local)) {
    if (u.state === "checking" && u.before !== d) continue;
    if (u.state === "error" && out[id]?.state === "checking") continue;
    out[id] = u;
  }
  return out;
}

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
