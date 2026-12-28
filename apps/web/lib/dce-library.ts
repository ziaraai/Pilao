/** « Tous les DCE » (administration, ADR-063) and its order (ADR-064): the rules of the screen. */

import { formatDateTimeShort } from "./format";
import type {
  AdminDceDeskKey,
  AdminDceFile,
  AdminDceFileKind,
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

/** The Windows program (ADR-105): always its last version. */
export const DESK_PROGRAM_URL =
  "https://github.com/ziaraai/pilao/releases/download/pilao-dce/Pilao-DCE.exe";

export function deskKeyLine(key: AdminDceDeskKey): string {
  if (!key.created_at) return "Aucune clé pour le moment.";
  const used = key.used_at
    ? `Utilisée pour la dernière fois le ${formatDateTimeShort(key.used_at)}.`
    : "Pas encore utilisée.";
  return `Clé créée le ${formatDateTimeShort(key.created_at)}. ${used}`;
}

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

/** The notice open in « À prendre à la main » and the ones that follow. */
export function openNotice(
  rows: AdminDceNotice[],
  chosen: string | null,
): { current: AdminDceNotice | null; rest: AdminDceNotice[] } {
  const current = rows.find((r) => r.id === chosen) ?? rows[0] ?? null;
  return { current, rest: rows.filter((r) => r !== current) };
}

/** The types of files, in the order they are read. */
export const PIECES: { value: AdminDceFileKind; label: string }[] = [
  { value: "rc", label: "Règlement de la consultation (RC)" },
  { value: "cctp", label: "CCTP" },
  { value: "ccap", label: "CCAP" },
  { value: "ae", label: "Acte d'engagement" },
  { value: "bpu", label: "Bordereau de prix (BPU)" },
  { value: "dpgf", label: "DPGF" },
  { value: "dqe", label: "DQE" },
  { value: "annex", label: "Annexes" },
  { value: "plan", label: "Plans" },
  { value: "other", label: "Autres fichiers" },
];

export type FileGroup = {
  kind: AdminDceFileKind;
  label: string;
  files: AdminDceFile[];
};

export function groupFiles(files: AdminDceFile[]): FileGroup[] {
  return PIECES.map(({ value, label }) => ({
    kind: value,
    label,
    files: files.filter((f) => f.kind === value),
  })).filter((g) => g.files.length > 0);
}

/** The pieces nearly every DCE has, when none was recognised: something may be missing. */
export function notSeen(files: AdminDceFile[]): string[] {
  if (files.length === 0) return [];
  const there = new Set(files.filter((f) => f.received).map((f) => f.kind));
  const main: [string, AdminDceFileKind[]][] = [
    ["RC", ["rc"]],
    ["CCTP", ["cctp"]],
    ["fichier de prix", ["bpu", "dpgf", "dqe"]],
  ];
  return main
    .filter(([, kinds]) => !kinds.some((k) => there.has(k)))
    .map(([label]) => label);
}

export const nameOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);
export const folderOf = (path: string) =>
  path.slice(0, Math.max(path.lastIndexOf("/"), 0));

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

/** « 340 Ko », « 12,3 Mo »: one file, to compare with the site's list. */
export function fileSize(bytes: number): string {
  const ko = bytes / 1024;
  return ko >= 1000 ? sizeLabel(bytes) : `${Math.ceil(ko)} Ko`;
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
