import { formatDate, formatDateTime } from "@/lib/format";
import type { Bid, DeadlineNote } from "@/lib/types";

/** What the dossier says of its deadline (ADR-075): it moved, and from which date, or the DCE
 * gives another one and the user decides. */

export type DeadlineTake = "dce" | "former" | "current";
export type DeadlineTexts = {
  tone: "info" | "warning";
  title: string;
  text: string;
  /** The first one is the one to click. */
  actions: { take: DeadlineTake; label: string }[];
};

const FROM: Record<string, string> = {
  dce: "Lu dans le DCE",
  comment: "D'après votre commentaire",
  platform: "D'après la plateforme de l'acheteur",
  notice: "D'après l'avis rectificatif",
};

/** The day alone, with the time when both dates are on the same day. */
function short(iso: string, other: string): string {
  return formatDate(iso) === formatDate(other)
    ? formatDateTime(iso)
    : formatDate(iso);
}

const isLater = (a: string, b: string) => new Date(a) > new Date(b);

export function movedLater(
  bid: Pick<Bid, "deadline_at">,
  note: DeadlineNote,
): boolean {
  return (
    note.state === "moved" &&
    !!note.former &&
    !!bid.deadline_at &&
    isLater(bid.deadline_at, note.former)
  );
}

export function deadlineTexts(
  bid: Pick<Bid, "deadline_at" | "deadline" | "status">,
): DeadlineTexts | null {
  const { deadline: note, deadline_at: now } = bid;
  if (!note || !now || !["to_review", "in_progress"].includes(bid.status))
    return null;
  if (note.state === "moved" && note.former)
    return {
      tone: "info",
      title: `Date limite ${isLater(now, note.former) ? "reportée" : "avancée"} au ${formatDateTime(now)}`,
      text: `${FROM[note.by ?? "dce"] ?? FROM.dce}. Avant : ${formatDateTime(note.former)}. Tout le dossier suit la nouvelle date.`,
      actions: [
        { take: "former", label: `Remettre le ${short(note.former, now)}` },
      ],
    };
  if (note.state === "differs" && note.read)
    return {
      tone: "warning",
      title: `Le DCE donne une autre date limite : ${formatDateTime(note.read)}`,
      text: `Le dossier garde le ${formatDateTime(now)}${note.by === "platform" ? ", la date affichée par la plateforme de l'acheteur" : ""}. Vérifiez, puis choisissez.`,
      actions: [
        { take: "dce", label: `Prendre le ${short(note.read, now)}` },
        { take: "current", label: `Garder le ${short(now, note.read)}` },
      ],
    };
  return null;
}
