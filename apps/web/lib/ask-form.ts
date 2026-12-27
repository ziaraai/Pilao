/** « Faire remplir par quelqu'un » (ADR-101): the Word with yellow boxes, read back. */
import type { WordRead, WordSave, WordSaved } from "./types";

/** What stays ticked: « a:key » is an answer, « l:0 » a line of the profile. */
export function chosen(
  read: WordRead,
  off: ReadonlySet<string>,
  keep: boolean,
): WordSave {
  return {
    answers: read.answers
      .filter((a) => !off.has(`a:${a.key}`))
      .map(({ key, answer }) => ({ key, answer })),
    lines: read.lines
      .filter((_, i) => !off.has(`l:${i}`))
      .map(({ kind, into, line }) => ({ kind, into, line })),
    keep,
  };
}

const many = (n: number, one: string, more: string) =>
  `${n} ${n > 1 ? more : one}`;

export function countText(answers: number, lines: number): string {
  return [
    answers > 0 && many(answers, "réponse", "réponses"),
    lines > 0 && many(lines, "ligne du profil", "lignes du profil"),
  ]
    .filter(Boolean)
    .join(" et ");
}

export function savedText({ answers, lines }: WordSaved): string {
  if (answers + lines === 0) return "Rien n'est enregistré.";
  const verb = answers + lines > 1 ? "sont enregistrées" : "est enregistrée";
  return `${countText(answers, lines)} ${verb}.`;
}

/** The address once the window is closed: opened again, `?word=1` is a change. */
export function withoutWord(pathname: string, query: string): string {
  const params = new URLSearchParams(query);
  params.delete("word");
  const rest = params.toString();
  return rest ? `${pathname}?${rest}` : pathname;
}
