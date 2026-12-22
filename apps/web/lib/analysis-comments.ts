/**
 * Comments on the analysis (ADR-068): the company says what is wrong with a point, the AI reads
 * the DCE again for it. Where each comment shows, and what became of it in two words.
 */
import type { Tone } from "@/lib/labels";
import type { AnalysisComment } from "@/lib/types";

export const WHOLE = "all";

export function pointKey(point: string, item?: string | null): string {
  return item == null ? point : `${point}:${item}`;
}

export function commentsAt(
  comments: AnalysisComment[],
  point: string,
  item?: string | null,
): AnalysisComment[] {
  const key = pointKey(point, item);
  return comments.filter((c) => commentKey(c) === key);
}

/** The point of the screen a comment is shown under; null once its item left the analysis. */
function commentKey(c: AnalysisComment): string | null {
  if (c.shown_item !== null) return pointKey(c.point, c.shown_item);
  return c.item === null ? c.point : null;
}

/** What no point on the screen carries: about the whole analysis, set aside, further down. */
export function commentsElsewhere(
  comments: AnalysisComment[],
  shown: string[],
): AnalysisComment[] {
  return comments.filter((c) => {
    const key = commentKey(c);
    return key === null || !shown.includes(key);
  });
}

/** The visit left the analysis: it is for another lot than the company's. */
export function visitSetAside(comments: AnalysisComment[]): boolean {
  return comments.some(
    (c) => c.point === "site_visit" && c.set_aside && c.undoable,
  );
}

export function outcome(c: AnalysisComment): { label: string; tone: Tone } {
  if (c.status === "reading")
    return { label: "Relecture en cours", tone: "info" };
  if (c.status === "error") return { label: "Échec", tone: "danger" };
  if (c.verdict === "kept")
    return { label: "Le DCE ne le confirme pas", tone: "warning" };
  if (c.verdict === "answered") return { label: "Réponse", tone: "neutral" };
  if (c.verdict === "noted") return { label: "Pris en compte", tone: "info" };
  if (c.set_aside) return { label: "Mis de côté", tone: "neutral" };
  return c.verdict === "company"
    ? { label: "D'après votre commentaire", tone: "info" }
    : { label: "Corrigé", tone: "ok" };
}

const EXAMPLES: Record<string, string> = {
  site_visit: "Exemple : la visite est seulement pour le lot 1, pas pour nous.",
  lots: "Exemple : il manque le lot 3.",
  amount: "Exemple : ce montant est pour tous les lots, le nôtre est plus bas.",
  submission_deadline: "Exemple : la date a été repoussée d'une semaine.",
  award_criteria: "Exemple : le prix compte pour 50 %, pas 40 %.",
  memoir_requirements: "Exemple : le mémoire est limité à 20 pages.",
  required_documents: "Exemple : cette pièce est demandée au lot toiture.",
  requirements: "Exemple : c'est deux fois par semaine, pas tous les jours.",
  watch_points: "Exemple : ce point ne concerne pas le nettoyage.",
};

export function placeholder(point: string): string {
  return (
    EXAMPLES[point] ?? "Exemple : ce n'est pas exact, regardez l'article 4."
  );
}

/** « Nous répondons seulement au lot 2 (Nettoyage). »: a market cut into small lots. */
export function lotSentence(lot: {
  number: string | null;
  title: string;
}): string {
  return lot.number
    ? `Nous répondons seulement au lot ${lot.number} (${lot.title}).`
    : `Nous répondons seulement au lot « ${lot.title} ».`;
}
