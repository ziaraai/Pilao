/**
 * The passages of a chapter: what one touches to have it changed (ADR-078). Cut exactly as the
 * server does (`apps/api/app/domain/passages.py`): a passage is named by its words and its place.
 */

import { chapterBody } from "@/lib/markdown";
import type { MemoirComment } from "@/lib/types";

export type Shape = "title" | "heading" | "item" | "table" | "paragraph";
export type Passage = {
  place: number;
  start: number;
  end: number;
  text: string;
  shape: Shape;
  /** A line of a numbered list. */
  ordered: boolean;
};

const HEADING = /^#{1,6}\s+/;
const ITEM = /^\s*(?:[-*•]|\d+[.)])\s+/;
const NUMBERED = /^\s*\d+[.)]\s+/;
const TABLE_RULE = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;
const TODO = /\[\s*À\s+COMPLÉTER\s*:\s*([^\]]+)\]/iu;

export function passages(markdown: string): Passage[] {
  const lines = markdown.split("\n");
  const starts: number[] = [];
  let at = 0;
  for (const line of lines) {
    starts.push(at);
    at += line.length + 1;
  }
  const out: Passage[] = [];
  const add = (first: number, last: number, shape: Shape) => {
    const start = starts[first];
    const end = starts[last] + lines[last].trimEnd().length;
    const text = markdown.slice(start, end);
    out.push({
      place: out.length,
      start,
      end,
      text,
      shape,
      ordered: shape === "item" && NUMBERED.test(text),
    });
  };
  const isTable = (i: number) =>
    lines[i].trim().startsWith("|") &&
    i + 1 < lines.length &&
    TABLE_RULE.test(lines[i + 1]);

  for (let i = 0; i < lines.length; i++) {
    const first = i;
    if (!lines[i].trim()) continue;
    if (HEADING.test(lines[i])) {
      add(first, i, out.length ? "heading" : "title"); // the planned title opens it
    } else if (isTable(i)) {
      i++;
      while (i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) i++;
      add(first, i, "table");
    } else if (ITEM.test(lines[i])) {
      add(first, i, "item");
    } else {
      while (
        i + 1 < lines.length &&
        lines[i + 1].trim() &&
        !HEADING.test(lines[i + 1]) &&
        !ITEM.test(lines[i + 1]) &&
        !isTable(i + 1)
      )
        i++;
      add(first, i, "paragraph");
    }
  }
  return out;
}

/** The lines of one list together, everything else alone. */
export function grouped(found: Passage[]): Passage[][] {
  const out: Passage[][] = [];
  for (const p of found) {
    const last = out.at(-1);
    if (
      p.shape === "item" &&
      last?.[0].shape === "item" &&
      last[0].ordered === p.ordered
    )
      last.push(p);
    else out.push([p]);
  }
  return out;
}

/** What is missing in this passage, in words; null when nothing is. */
export function missingIn(text: string): string | null {
  return TODO.exec(text)?.[1].trim() ?? null;
}

/** The body of the chapter with this passage written by hand (empty: removed). */
export function withPassage(
  markdown: string,
  passage: Passage,
  text: string,
): string {
  const after = markdown.slice(passage.end);
  const next =
    markdown.slice(0, passage.start) +
    text.trim() +
    (text.trim() ? after : after.replace(/^\n/, ""));
  return chapterBody(next.replace(/\n{3,}/g, "\n\n"));
}

function find(found: Passage[], text: string, place: number | null) {
  if (place !== null && found[place]?.text === text) return place;
  const same = found.filter((p) => p.text === text);
  return same.length === 1 ? same[0].place : null;
}

/** Under which passage a comment is shown; null: at the top of the chapter. */
export function placeOf(
  comment: MemoirComment,
  found: Passage[],
): number | null {
  if (comment.outcome === "changed" && !comment.undone) {
    for (const text of comment.new_text) {
      const at = text ? find(found, text, null) : null;
      if (at !== null) return at;
    }
    return null;
  }
  return comment.passage === null
    ? null
    : find(found, comment.passage, comment.place);
}

/** « Vos commentaires sur ce chapitre »: one line saying what each became. */
export function becameOf(comment: MemoirComment): string {
  if (comment.status === "working") return "Correction en cours…";
  if (comment.status === "error") return comment.error ?? "Non corrigé.";
  if (comment.undone) return "Correction annulée.";
  return comment.answer ?? "C'est corrigé.";
}
