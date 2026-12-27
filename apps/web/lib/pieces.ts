/**
 * The pieces the RC asks for (ADR-098): their state in words, and the place where each one is
 * made. Pure functions: the screen only lays them out.
 */
import type { TabId } from "@/lib/dossier";
import type { PiecePart, PieceState, RequiredPiece } from "@/lib/types";

type Tone = "neutral" | "ok" | "warning" | "danger" | "info";

export const PIECE_STATE: Record<PieceState, { label: string; tone: Tone }> = {
  check: { label: "À vérifier", tone: "danger" },
  fill: { label: "Pilao peut le remplir", tone: "info" },
  complete: { label: "À compléter", tone: "warning" },
  hand: { label: "À remplir à la main", tone: "warning" },
  join: { label: "À joindre", tone: "warning" },
  wait: { label: "En cours", tone: "info" },
  sign: { label: "À relire et à signer", tone: "ok" },
  maybe: { label: "Selon votre cas", tone: "neutral" },
  ready: { label: "Prête", tone: "ok" },
};

export function stateLabel(part: PiecePart): string {
  const { label } = PIECE_STATE[part.state];
  return part.count ? `${label} (${part.count})` : label;
}

/** The line of the RC in the analysis: one paper with its count, or the first thing to do. */
export function pieceStanding(piece: RequiredPiece): {
  label: string;
  tone: Tone;
} {
  const { label, tone } = PIECE_STATE[piece.state];
  return {
    label: piece.parts.length === 1 ? stateLabel(piece.parts[0]) : label,
    tone,
  };
}

type Count = {
  states: PieceState[];
  one: string;
  many: string;
  tone: "blocking" | "warning" | "neutral";
};
const same = (words: string) => ({ one: words, many: words });
const READY: Count = {
  states: ["ready"],
  one: "prête",
  many: "prêtes",
  tone: "neutral",
};
const SIGN: Count = {
  states: ["sign"],
  ...same("à signer"),
  tone: "neutral",
};
const TO_DO: Count[] = [
  { states: ["check"], ...same("à vérifier"), tone: "blocking" },
  {
    states: ["fill", "complete", "hand"],
    ...same("à compléter"),
    tone: "warning",
  },
  { states: ["join"], ...same("à joindre"), tone: "warning" },
];

function counted(pieces: RequiredPiece[], groups: Count[]) {
  return groups.flatMap(({ states, one, many, tone }) => {
    const n = pieces.filter((p) => states.includes(p.state)).length;
    return n ? [{ label: `${n} ${n > 1 ? many : one}`, tone }] : [];
  });
}

/** What is left first: the badges of « Pièces à fournir » in the analysis. */
export function pieceBadges(pieces: RequiredPiece[]) {
  return counted(pieces, [...TO_DO, SIGN, READY]);
}

/** « 9 pièces demandées : 3 prêtes, 2 à signer, 4 à joindre. » */
export function piecesSummary(pieces: RequiredPiece[]): string {
  const parts = counted(pieces, [READY, SIGN, ...TO_DO]).map((c) => c.label);
  const total = pieces.length;
  const asked = `${total} pièce${total > 1 ? "s demandées" : " demandée"}`;
  return parts.length ? `${asked} : ${parts.join(", ")}.` : `${asked}.`;
}

/** The row of the document, lower in the page: its act, or its kind. */
export function rowKey(part: PiecePart): string {
  return part.dce_file_id ?? part.kind ?? "";
}

export type PartAction = {
  label: string;
  /** Pilao writes the document now. */
  fill?: true;
  row?: string;
  step?: TabId;
  href?: string;
};

export function partAction(
  part: PiecePart,
  seesPrices: boolean,
): PartAction | null {
  const file = part.file_id ? `/fichier/${part.file_id}` : null;
  if (part.kind) {
    if (part.state === "fill")
      return part.kind === "commitment" && !part.dce_file_id
        ? { label: "Choisir", row: part.kind }
        : { label: "Remplir", fill: true };
    if (part.state === "complete")
      return { label: "Compléter", row: rowKey(part) };
    if (part.state === "check") return { label: "Voir", row: rowKey(part) };
    return file ? { label: "Relire", href: file } : null;
  }
  if (part.part === "memoir")
    return { label: "Ouvrir le mémoire", step: "memoire" };
  if (part.part === "prices")
    return seesPrices && part.state !== "join"
      ? { label: "Ouvrir les prix", step: "prix" }
      : null;
  if (part.part === "vault")
    return part.state === "ready"
      ? null
      : { label: "Ouvrir le coffre-fort", href: "/coffre-fort" };
  return file ? { label: "Ouvrir le modèle", href: file } : null;
}

/** What one click can write: DC1, DC2, the act of the lot… each once. */
export function fillable(pieces: RequiredPiece[]): PiecePart[] {
  const found = new Map<string, PiecePart>();
  for (const part of pieces.flatMap((p) => p.parts))
    if (partAction(part, true)?.fill && !found.has(rowKey(part)))
      found.set(rowKey(part), part);
  return [...found.values()];
}

export function fillPath(bidId: string, part: PiecePart): string {
  return part.kind === "commitment"
    ? `/bids/${bidId}/commitments/${part.dce_file_id}`
    : `/bids/${bidId}/documents/${part.kind}`;
}

/** The name of a part, when it says more than the piece: one of several, or a file. */
export function shownLabel(
  piece: RequiredPiece,
  part: PiecePart,
): string | null {
  const isFile = /\.\w{2,5}$/.test(part.label);
  return piece.parts.length > 1 || isFile ? part.label : null;
}
