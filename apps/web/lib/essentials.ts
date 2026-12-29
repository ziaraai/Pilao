/**
 * The analysis, calm (ADR-106): the opinion in a sentence, then five lines one opens. The same
 * notes as before (`lib/notes.ts`), each with its page; none is left out.
 */
import { commentsAt } from "@/lib/analysis-comments";
import type { Note, NoteTone } from "@/lib/notes";
import type { Analysis, AnalysisComment } from "@/lib/types";

export type EssentialId = "todo" | "score" | "send" | "dates" | "watch";
export type Essential = {
  id: EssentialId;
  title: string;
  /** Said while the line is closed. */
  summary: string;
  badge?: { label: string; tone: NoteTone };
  notes: Note[];
};

const TITLES: Record<EssentialId, string> = {
  todo: "Ce qu'il faut faire",
  score: "Comment on vous note",
  send: "Ce qu'il faut envoyer",
  dates: "Les dates",
  watch: "À surveiller",
};
const LINE_OF: Record<string, EssentialId> = {
  date: "dates",
  visite: "dates",
  questions: "dates",
  criteres: "score",
  memoire: "score",
  pieces: "send",
  "a-noter": "watch",
};
const isWatch = (key: string) => /^(?:bloquant|attention)-/.test(key);

function badgeOf(id: EssentialId, notes: Note[]): Essential["badge"] {
  if (id === "watch") {
    const points = notes.filter((n) => isWatch(n.key));
    if (!points.length) return undefined;
    const blocks = points.some((n) => n.key.startsWith("bloquant"));
    return {
      label: `${points.length} point${points.length > 1 ? "s" : ""}`,
      tone: blocks ? "danger" : "warning",
    };
  }
  const tone = (["danger", "warning"] as const).find((t) =>
    notes.some((n) => n.tone === t),
  );
  return tone && { label: "à voir", tone };
}

export function essentials(notes: Note[]): Essential[] {
  return (Object.keys(TITLES) as EssentialId[]).flatMap((id) => {
    const own = notes.filter(
      (n) =>
        n.key !== "avis" && // the title of the page
        (isWatch(n.key) ? "watch" : (LINE_OF[n.key] ?? "todo")) === id,
    );
    if (!own.length) return [];
    return [
      {
        id,
        title: TITLES[id],
        summary: own[0].text,
        badge: badgeOf(id, own),
        notes: own,
      },
    ];
  });
}

/** Where a comment is read: under its note, else with those on the whole analysis. */
export function lineOfComment(
  rows: Essential[],
  comment: AnalysisComment,
): EssentialId | "comments" {
  const row = rows.find((r) =>
    r.notes.some((n) => n.point && commentsAt([comment], n.point, n.item)[0]),
  );
  return row?.id ?? "comments";
}

export type Opinion = {
  title: string;
  /** The first reason: what fits for a yes; else what blocks, then what worries. */
  reason: string;
  score: number;
  tone: NoteTone;
};

const VERDICTS: Record<string, { title: string; tone: NoteTone }> = {
  go: { title: "Ce marché est pour vous", tone: "ok" },
  to_study: { title: "Ce marché est à étudier", tone: "warning" },
  no_go: { title: "Ce marché n'est pas pour vous", tone: "danger" },
};

export function opinionOf(a: Pick<Analysis, "go_no_go">): Opinion | null {
  const g = a.go_no_go;
  if (!g) return null;
  const said = VERDICTS[g.verdict] ?? VERDICTS.to_study;
  const order =
    g.verdict === "go"
      ? ["ok", "warning", "blocking"]
      : ["blocking", "warning", "ok"];
  const reason = order
    .map((status) => g.factors.find((f) => f.status === status))
    .find(Boolean);
  return { ...said, reason: reason?.detail ?? "", score: g.score };
}
