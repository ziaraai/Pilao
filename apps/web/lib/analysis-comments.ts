/**
 * Comments on the analysis (ADR-068): the company says what is wrong with a point, the AI reads
 * the DCE again for it. Where each comment shows, and what became of it in two words.
 */
import type { Tone } from "@/lib/labels";
import type { AnalysisComment } from "@/lib/types";

export const WHOLE = "all";

type Outcome = { label: string; tone: Tone };
type Said = { text: string; tone: "ok" | "warning" };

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
  const apart = comments.filter((c) => {
    const key = commentKey(c);
    return key === null || !shown.includes(key);
  });
  return [...apart.filter(toCheck), ...apart.filter((c) => !toCheck(c))];
}

/** What a new analysis did of a comment (ADR-074), when it is more than « found again ». */
const AFTER: Partial<
  Record<NonNullable<AnalysisComment["follow_up"]>, Outcome>
> = {
  conflict: { label: "Le DCE a changé : vérifiez", tone: "warning" },
  newer: { label: "Le DCE a changé", tone: "warning" },
  gone: { label: "N'est plus dans le DCE", tone: "warning" },
  not_found: { label: "Pas trouvé dans le DCE", tone: "warning" },
  silent: { label: "À vérifier", tone: "warning" },
  applied: { label: "Pris en compte", tone: "ok" },
  replaced: { label: "Remplacé", tone: "neutral" },
};

function toCheck(c: AnalysisComment): boolean {
  return c.follow_up !== null && outcome(c).tone === "warning";
}

/** « Vos 4 commentaires sont repris dans cette analyse. »; null before any new analysis. */
export function followUp(comments: AnalysisComment[]): Said | null {
  const read = comments.filter((c) => c.follow_up !== null);
  const check = read.filter(toCheck).length;
  const n = read.length;
  if (n === 0) return null;
  if (check === 0)
    return {
      text:
        n === 1
          ? "Votre commentaire est repris dans cette analyse."
          : `Vos ${n} commentaires sont repris dans cette analyse.`,
      tone: "ok",
    };
  return {
    text:
      n === 1
        ? "Cette analyse a relu votre commentaire : il est à vérifier."
        : `Cette analyse a relu vos ${n} commentaires : ${check} ${check > 1 ? "sont" : "est"} à vérifier.`,
    tone: "warning",
  };
}

/** The closed line of the comments (ADR-106): how many, and how many to check. */
export function commentsLine(comments: AnalysisComment[]): {
  summary: string;
  tag?: Said;
} {
  const n = comments.length;
  if (n === 0) return { summary: "Dites-le : Pilao relit le DCE et corrige." };
  const check = comments.filter(toCheck).length;
  return {
    summary: n === 1 ? "1 commentaire" : `${n} commentaires`,
    ...(check > 0 && { tag: { text: `${check} à vérifier`, tone: "warning" } }),
  };
}

/** Why the analysis is worth running again; null when nothing waits for it. */
export function relaunch(comments: AnalysisComment[]): string | null {
  const waiting = comments.filter((c) => c.waiting).length;
  if (waiting > 0)
    return waiting === 1
      ? "Un commentaire attend la prochaine analyse."
      : `${waiting} commentaires attendent la prochaine analyse.`;
  return comments.some((c) => c.wider && c.undoable)
    ? "Un de vos commentaires touche aussi d'autres points."
    : null;
}

/** The visit left the analysis: it is for another lot than the company's. */
export function visitSetAside(comments: AnalysisComment[]): boolean {
  return comments.some(
    (c) => c.point === "site_visit" && c.set_aside && c.undoable,
  );
}

export function outcome(c: AnalysisComment): Outcome {
  if (c.status === "reading")
    return { label: "Relecture en cours", tone: "info" };
  if (c.status === "error") return { label: "Échec", tone: "danger" };
  const after = c.follow_up && AFTER[c.follow_up];
  if (after) return after;
  if (c.verdict === "kept" || c.follow_up === "contradicted")
    return { label: "Le DCE ne le confirme pas", tone: "warning" };
  if (c.verdict === "answered") return { label: "Réponse", tone: "neutral" };
  if (c.waiting)
    return { label: "Noté pour la prochaine analyse", tone: "info" };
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
