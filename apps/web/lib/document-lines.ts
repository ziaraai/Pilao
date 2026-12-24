/**
 * The lines of a pre-filled document (ADR-078): what DC1, DC2… still ask, what they say, and
 * the words around them. Pure functions: the screen only lays them out.
 */
import type { DocumentLine, GeneratedDocument } from "@/lib/types";

export function missingLines(doc: GeneratedDocument): DocumentLine[] {
  return (doc.lines ?? []).filter((line) => line.value === null);
}

export function filledLines(doc: GeneratedDocument): DocumentLine[] {
  return (doc.lines ?? []).filter((line) => line.value !== null);
}

export function pointsToComplete(n: number): string {
  return `${n} point${n > 1 ? "s" : ""} à compléter`;
}

/** The boxes ticked, as the server keeps them: one a line, in the order of the form. */
export function ticked(line: DocumentLine, chosen: string[]): string {
  return line.options.filter((o) => chosen.includes(o)).join("\n");
}

export function chosenOf(line: DocumentLine, text: string): string[] {
  const said = text.split("\n");
  return line.options.filter((o) => said.includes(o));
}

/** What was typed for a line, before it is written; ``keep``: also in the profile. */
export type Typed = { text?: string; keep?: boolean };

export type LineAnswer = { key: string; answer: string | null; keep: boolean };

/** The answers ready to be written: a line left empty is asked again later. */
export function answersOf(
  lines: DocumentLine[],
  typed: Record<string, Typed>,
): LineAnswer[] {
  return lines.flatMap((line) => {
    const said = typed[line.key];
    const answer = said?.text?.trim();
    if (!answer) return [];
    return [
      { key: line.key, answer, keep: line.profile && (said.keep ?? true) },
    ];
  });
}

export function writeLabel(n: number): string {
  return n > 1
    ? `Écrire mes ${n} réponses dans les documents`
    : "Écrire ma réponse dans les documents";
}

/** « Sans objet » makes sense for a detail of the tender, not for the company's own data. */
export function canBeNone(line: DocumentLine): boolean {
  return (
    line.value === null &&
    line.drawer === "tender" &&
    line.options.length === 0 &&
    line.key !== "lieu et date de signature"
  );
}

/** What « Demander à l'assistant » asks: about one line, or everything the document lacks. */
export function lineQuestion(line: DocumentLine, document: string): string {
  return `Dans « ${document} », explique-moi ce que je dois mettre pour « ${line.label} ».`;
}

export function documentQuestion(document: string): string {
  return `Qu'est-ce qui manque dans « ${document} » ? Pose-moi les questions et remplis-le avec mes réponses.`;
}
