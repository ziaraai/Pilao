/**
 * The step « À remplir » (ADR-100): one table of what Pilao has, what is missing and what is to
 * confirm. Pure functions: the words of each line, the server decides its state.
 */
import type { ToFillRow, ToFillState, ToFillTheme } from "@/lib/types";

export const STATES: Record<ToFillState, string> = {
  ok: "Déjà rempli",
  todo: "À compléter",
  ask: "À confirmer",
};

const THEMES: Record<ToFillTheme, string> = {
  team: "Équipe",
  trainings: "Attestations",
  references: "Références",
  means: "Produits et matériel",
  commitments: "Engagements",
  company: "Entreprise",
  market: "Ce marché",
};

/** Named in a memoir: their agreement is asked before their name goes to the next buyers. */
const PEOPLE = ["site_manager", "deputy"];
export const isPerson = (row: ToFillRow) => PEOPLE.includes(row.key);
export const isPromise = (row: ToFillRow) => row.key.startsWith("promise:");
const isContact = (row: ToFillRow) => row.key.startsWith("contact:");

export function countsOf(rows: ToFillRow[]): Record<ToFillState, number> {
  const counts = { ok: 0, todo: 0, ask: 0 };
  for (const row of rows) counts[row.state] += 1;
  return counts;
}

export type ShownTheme = {
  theme: ToFillTheme;
  title: string;
  /** Of the whole theme, whatever the state chosen above. */
  total: number;
  done: number;
  left: number;
  /** The lines to show. */
  rows: ToFillRow[];
};

/** The lines by theme. With a state chosen, only its lines, and those answered since: the
 * question « Garder pour les prochains dossiers ? » must not vanish under the hand. */
export function shownThemes(
  rows: ToFillRow[],
  filter: ToFillState | null,
  touched: ReadonlySet<string>,
): ShownTheme[] {
  return (Object.keys(THEMES) as ToFillTheme[])
    .map((theme) => {
      const all = rows.filter((r) => r.theme === theme);
      const left = all.filter((r) => r.state !== "ok").length;
      return {
        theme,
        title: THEMES[theme],
        total: all.length,
        done: all.length - left,
        left,
        rows: all.filter(
          (r) => !filter || r.state === filter || touched.has(r.key),
        ),
      };
    })
    .filter((t) => t.rows.length > 0);
}

/** The tab to show: the one the person is in while it holds something, else the first with
 * something to do, else the first. */
export function openTheme(
  shown: ShownTheme[],
  chosen: ToFillTheme | null,
): ShownTheme | null {
  return (
    shown.find((t) => t.theme === chosen) ??
    shown.find((t) => t.left > 0) ??
    shown[0] ??
    null
  );
}

/** Where to go once this tab is read: the next with something to do, then those passed over. */
export function nextTheme(
  shown: ShownTheme[],
  current: ToFillTheme,
): ShownTheme | null {
  const at = shown.findIndex((t) => t.theme === current);
  const others = [...shown.slice(at + 1), ...shown.slice(0, Math.max(at, 0))];
  return others.find((t) => t.rows.some((r) => r.state !== "ok")) ?? null;
}

/** « Garder pour les prochains dossiers ? »: an answer given here, not settled yet. */
export function asksToKeep(row: ToFillRow): boolean {
  return (
    row.state === "ok" &&
    row.origin === "dossier" &&
    row.kept === null &&
    !!row.keep_in
  );
}

const ORIGINS: Record<NonNullable<ToFillRow["origin"]>, string> = {
  profile: "Profil",
  stock: "CRM, stock",
  team: "CRM, équipe",
  vault: "Coffre-fort",
  memoir: "Mémoire",
  dossier: "Ce dossier",
};

export function whereText(row: ToFillRow): string {
  if (row.kept && row.keep_in) return `Gardé : ${row.keep_in}`;
  if (!row.origin || row.origin === "dossier") return "Ce dossier seulement";
  return `Vient de : ${ORIGINS[row.origin]}`;
}

/** What a line « À confirmer » asks, and the words of its button. */
export function proposalText(row: ToFillRow): {
  question: string;
  action: string;
} {
  if (isPromise(row))
    return {
      question: "Vous acceptez de tenir cet engagement ?",
      action: "J'accepte",
    };
  if (isContact(row))
    return {
      question: "L'acheteur peut appeler cette personne ?",
      action: "Ce client est d'accord",
    };
  const from =
    row.origin === "dossier"
      ? "Vous avez répondu."
      : `${row.origin === "vault" ? "Votre coffre-fort" : row.origin === "profile" ? "Votre profil" : "Votre CRM"} le dit maintenant.`;
  return {
    question: `${from} Le mémoire le demande encore.`,
    action: "Écrire dans le mémoire",
  };
}

/** « J'accepte les N engagements »: only the promises, and only when there are several. */
export function toAccept(rows: ToFillRow[]): string[] {
  const keys = rows
    .filter((r) => r.state === "ask" && isPromise(r))
    .map((r) => r.key);
  return keys.length > 1 ? keys : [];
}

/** The chapters edited by hand since: Pilao does not touch them, the person must know. */
export function leftText(titles: string[]): string | null {
  if (titles.length === 0) return null;
  const names = titles.map((t) => `« ${t} »`);
  const list =
    names.length > 1
      ? `${names.slice(0, -1).join(", ")} et ${names.at(-1)}`
      : names[0];
  return `Vous avez corrigé à la main ${list} : l'ancienne réponse y est encore. ${names.length > 1 ? "Relisez ces chapitres" : "Relisez ce chapitre"}.`;
}
