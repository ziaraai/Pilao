/**
 * The memoir chapter by chapter (ADR-106): what each one still asks the company, where it
 * stands, and what was just changed in it. Rules only: no AI, no credit. The server says what
 * is flagged (`apps/api/app/domain/memoir_checks.py`), the page only places it in the text.
 */
import { inline, type Inline } from "@/lib/markdown";
import { type Passage, passages } from "@/lib/passages";
import type {
  ChapterFlag,
  Memoir,
  MemoirComment,
  MemoirSection,
} from "@/lib/types";

/** missing: an information; promise: a figure to hold; check: a figure or a name unknown. */
export type PointKind = "missing" | "promise" | "check";
export type Point = {
  id: string;
  kind: PointKind;
  /** The line of « À remplir » that answers it; null for a check. */
  key: string | null;
  /** What is missing, or the sentence that promises. */
  text: string;
  /** The figures and the names to confirm with it. */
  terms: string[];
  /** The passage it is asked under; null: at the top of the chapter. */
  place: number | null;
};

const LINE_MARK = /^\s*(?:#{1,6}\s+|[-*•]\s+|\d+[.)]\s+)/;
const MARKER = /\[\s*À\s+COMPLÉTER\s*:\s*([^\]]+)\]/giu;

/** Two spellings of the same missing thing are one (as `marker_key` on the server). */
function spelled(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_]+/gu, " ")
    .trim();
}

const holds = (text: string, term: string) =>
  new RegExp(
    `(?<![\\p{L}\\d])${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\d])`,
    "u",
  ).test(text);

function placeOfPoint(flag: ChapterFlag, found: Passage[]): number | null {
  const at = found.find((p) => {
    if (p.shape === "title") return false;
    if (flag.type === "to_complete")
      return [...p.text.matchAll(MARKER)].some(
        (m) => spelled(m[1]) === spelled(flag.text),
      );
    if (!flag.term) return false;
    return flag.type === "commitment"
      ? p.text.includes(flag.term)
      : holds(p.text.replace(MARKER, ""), flag.term);
  });
  return at?.place ?? null;
}

/** What the chapter asks, in the order of its text. */
export function pointsOf(section: MemoirSection): Point[] {
  if (isWriting(section) || !section.content_md) return [];
  const found = passages(section.content_md);
  const points = new Map<string, Point>();
  for (const flag of section.flags) {
    if (!flag.key || !["to_complete", "commitment"].includes(flag.type))
      continue; // a promise without a figure asks nothing
    const kind = flag.type === "to_complete" ? "missing" : "promise";
    const id = `${kind}:${flag.key}`;
    if (!points.has(id))
      points.set(id, {
        id,
        kind,
        key: flag.key,
        text: flag.type === "commitment" ? (flag.term ?? flag.text) : flag.text,
        terms: [],
        place: placeOfPoint(flag, found),
      });
  }
  const promises = [...points.values()].filter((p) => p.kind === "promise");
  for (const flag of section.flags) {
    if (!["number", "name"].includes(flag.type) || !flag.term) continue;
    const term = flag.term;
    const promise = promises.find((p) => holds(p.text, term));
    const place = placeOfPoint(flag, found);
    const id = `check:${place ?? "top"}`;
    const point: Point = promise ??
      points.get(id) ?? {
        id,
        kind: "check",
        key: null,
        text: "",
        terms: [],
        place,
      };
    if (!point.terms.includes(term)) point.terms.push(term);
    if (!promise) points.set(id, point);
  }
  const last = found.length;
  return [...points.values()].sort(
    (a, b) => (a.place ?? last) - (b.place ?? last),
  );
}

/** How many things the memoir asks: an answer serves every chapter that asks it. The server
 * sends a same figure or name once, in the first chapter that says it. */
export function pointsLeft(sections: MemoirSection[]): number {
  const asked = sections.flatMap((s) =>
    pointsOf(s).map((p) => (p.key ? p.id : `${s.id}:${p.id}`)),
  );
  return new Set(asked).size;
}

// ---------- the list of the chapters -----------------------------------------------------------

export type ChapterState =
  "writing" | "failed" | "points" | "changed" | "read" | "written";

const isWriting = (s: MemoirSection) =>
  s.status === "pending" || s.status === "generating";

export function stateOf(section: MemoirSection): ChapterState {
  if (isWriting(section)) return "writing";
  if (section.status === "error") return "failed";
  if (pointsOf(section).length) return "points";
  if (pendingChanges(section).length) return "changed";
  return section.read ? "read" : "written";
}

/** Where « Voir le premier » leads. */
export function pointedChapter(
  sections: MemoirSection[],
): MemoirSection | null {
  return (
    sections.find((s) => ["points", "failed"].includes(stateOf(s))) ?? null
  );
}

/** After « C'est bon »: the next chapter not read, then one left before; null: all is read. */
export function nextToRead(
  sections: MemoirSection[],
  id: string,
): MemoirSection | null {
  const at = sections.findIndex((s) => s.id === id);
  return (
    [...sections.slice(at + 1), ...sections.slice(0, Math.max(at, 0))].find(
      (s) => !s.read && !isWriting(s) && s.status !== "error",
    ) ?? null
  );
}

/** « 1.200 », « M. Durand »: a full stop that ends nothing. */
const SENTENCE =
  /^.*?(?<!\b(?:M|MM|Mme|Mlle|Dr|art|ex|env|n|p|cf|etc))[.!?…](?=\s|$)/u;

/** The line under a title: the first sentence of the chapter. */
export function summaryOf(section: MemoirSection): string {
  const first = passages(section.content_md ?? "").find(
    (p) => p.shape === "paragraph" || p.shape === "item",
  );
  if (!first) return "";
  const blank = "\uE000"; // not a full stop
  const text = plain(first.text).replace(MARKER, blank);
  return (SENTENCE.exec(text)?.[0] ?? text)
    .replace(/\s*:?\s*\uE000[.\s]*$/u, blank) // what is missing ended the sentence
    .replaceAll(blank, "…");
}

/** « 3. Matériel »: its number goes in the mark; without one, its place in the memoir. */
export function numbered(
  title: string,
  index: number,
): { mark: string; name: string } {
  const own = /^\s*(\d{1,2}(?:\.\d{1,2})+\.?|\d{1,2}[.)])\s+(\S.*)$/u.exec(
    title,
  );
  return own
    ? { mark: own[1].replace(/[.)]$/, ""), name: own[2] }
    : { mark: String(index + 1), name: title };
}

/** « 8 chapitres, 14 pages sur 20 ». */
export function memoirLine(
  memoir: Pick<Memoir, "sections" | "estimated_pages" | "max_pages">,
): string {
  const { sections, estimated_pages: pages, max_pages: max } = memoir;
  const chapters = `${sections.length} chapitre${sections.length > 1 ? "s" : ""}`;
  if (pages == null) return chapters;
  return `${chapters}, ${pages} page${pages > 1 ? "s" : ""}${max ? ` sur ${max}` : ""}`;
}

// ---------- what was changed -------------------------------------------------------------------

export type Change = {
  comment: MemoirComment;
  /** The words that were there; empty: the passage is new. */
  old: string;
  /** « Garder » and « Annuler » go under the last passage of the change. */
  last: boolean;
};
export type Shown = {
  at: Map<number, Change>;
  /** Taken out of the text: shown at the top of the chapter. */
  removed: { comment: MemoirComment; old: string[] }[];
};

/** The passages that hold these new words, one after the other; empty: changed again since. */
function placesOf(words: string, found: Passage[]): number[] {
  const texts = passages(words).map((p) => p.text);
  for (let i = 0; texts.length && i + texts.length <= found.length; i++)
    if (texts.every((text, j) => found[i + j].text === text))
      return texts.map((_, j) => i + j);
  return [];
}

export function shownChanges(section: MemoirSection): Shown {
  const found = passages(section.content_md ?? "");
  const shown: Shown = { at: new Map(), removed: [] };
  if (isWriting(section)) return shown;
  for (const comment of section.comments) {
    if (comment.outcome !== "changed" || comment.undone || comment.kept)
      continue;
    const taken = comment.old_text.filter((_, i) => !comment.new_text[i]);
    if (taken.some(Boolean)) shown.removed.push({ comment, old: taken });
    const places = comment.new_text.flatMap((words, i) =>
      (words ? placesOf(words, found) : []).map((place, j) => ({
        place,
        old: j === 0 ? (comment.old_text[i] ?? "") : "",
      })),
    );
    const end = Math.max(...places.map((p) => p.place));
    for (const { place, old } of places)
      shown.at.set(place, { comment, old, last: place === end });
  }
  return shown;
}

/** The changes the company has not kept nor taken back, still in the text. */
export function pendingChanges(section: MemoirSection): MemoirComment[] {
  const { at, removed } = shownChanges(section);
  return [
    ...new Set([
      ...[...at.values()].map((c) => c.comment),
      ...removed.map((r) => r.comment),
    ]),
  ];
}

const wordsOf = (part: Inline): string =>
  part.t === "todo" ? `[À COMPLÉTER : ${part.v}]` : part.v;

/** The words of a passage as they are read, without the marks of the text. */
export function plain(text: string): string {
  return text
    .split("\n")
    .map((line) => inline(line.replace(LINE_MARK, "")).map(wordsOf).join(""))
    .join(" ")
    .trim();
}

export type Piece = { t: "same" | "del" | "add"; v: string };
const LONG = 1500; // words: beyond, the two texts are shown whole

/** What changed between two passages, word by word; the whole when little is left of the old. */
export function wordDiff(old: string, now: string): Piece[] {
  const cut = (text: string) =>
    plain(text).match(/\[\s*À COMPLÉTER[^\]]*\]\S*|\S+/gu) ?? [];
  const a = cut(old);
  const b = cut(now);
  const whole = (): Piece[] =>
    [
      { t: "del" as const, v: a.join(" ") },
      { t: "add" as const, v: b.join(" ") },
    ].filter((p) => p.v);
  if (!a.length || !b.length || a.length > LONG || b.length > LONG)
    return whole();
  // the longest run of words in common, from the end
  const row = b.length + 1;
  const best = new Uint16Array((a.length + 1) * row);
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      best[i * row + j] =
        a[i] === b[j]
          ? best[(i + 1) * row + j + 1] + 1
          : Math.max(best[(i + 1) * row + j], best[i * row + j + 1]);
  if (best[0] * 3 < Math.max(a.length, b.length)) return whole();
  const out: Piece[] = [];
  const add = (t: Piece["t"], word: string) => {
    const last = out.at(-1);
    if (last?.t === t) last.v += ` ${word}`;
    else out.push({ t, v: word });
  };
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      add("same", a[i++]);
      j++;
    } else if (
      i < a.length &&
      (j === b.length || best[(i + 1) * row + j] >= best[i * row + j + 1])
    )
      add("del", a[i++]);
    else add("add", b[j++]);
  }
  return out;
}
