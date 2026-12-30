/**
 * What surrounds the text of the memoir (ADR-108): the reader who did not write it, what Pilao
 * noticed by comparing the pieces of the DCE, and how the Word looks. Rules only: the server
 * reads and checks (`apps/api/app/domain/memoir_review.py`), the page says it in one line.
 */
import type { NoteTone } from "@/lib/notes";
import type {
  MemoirLayout,
  MemoirPreparation,
  MemoirReview,
  ReviewFinding,
} from "@/lib/types";

type Tag = { label: string; tone: NoteTone };

const plural = (n: number, one: string, many: string) =>
  `${n} ${n > 1 ? many : one}`;

export const KIND_LABEL: Record<ReviewFinding["kind"], string> = {
  contradiction: "Le mémoire se contredit",
  unsupported: "Rien ne le prouve dans le mémoire",
  repeated: "Dit deux fois",
  generic: "Trop général",
};

export function reviewLine(
  status: MemoirReview["status"],
  review: MemoirReview | null,
): { summary: string; tag?: Tag } {
  if (status === "pending") return { summary: "Relecture en cours…" };
  if (status === "none") return { summary: "Pas encore relu" };
  const summary = "Noté comme le ferait l'acheteur, critère par critère";
  if (status === "error")
    return { summary, tag: { label: "à relancer", tone: "warning" } };
  if (!review) return { summary };
  const left = review.findings.length;
  if (left)
    return {
      summary,
      tag: {
        label: `${plural(left, "point", "points")} à corriger`,
        tone: "warning",
      },
    };
  return {
    summary,
    tag:
      status === "stale"
        ? { label: "texte changé depuis", tone: "neutral" }
        : { label: "rien à corriger", tone: "ok" },
  };
}

/** A passage as it is read on the page: a table by its columns, a text without its marks. */
export function quoted(markdown: string): string {
  const plain = (text: string) =>
    text
      .replace(/^\s*(?:#{1,6}|[-*•]|\d+[.)])\s+/gm, "")
      .replace(/\*\*/g, "")
      .replace(/\s+/g, " ")
      .trim();
  const [head] = markdown.trim().split("\n");
  if (/^\|.*\|$/.test(head.trim()))
    return `Le tableau « ${head
      .split("|")
      .map(plain)
      .filter(Boolean)
      .join(", ")} »`;
  return `« ${plain(markdown)} »`;
}

export const scoreLabel = (score: number | null): string =>
  score === null ? "Pas noté" : `${score.toLocaleString("fr-FR")} / 10`;

/** What the company has to do with what Pilao noticed; what goes in the text asks nothing. */
export function noticedLine(prep: MemoirPreparation): Tag | undefined {
  const count = (action: "ask" | "price") =>
    prep.crossings.filter((c) => c.action === action).length;
  if (count("ask"))
    return {
      label: `${plural(count("ask"), "question", "questions")} à poser`,
      tone: "warning",
    };
  if (count("price"))
    return {
      label: `${plural(count("price"), "point", "points")} à chiffrer`,
      tone: "warning",
    };
  return undefined;
}

export const LOOKS: {
  key: MemoirLayout["template"];
  label: string;
  text: string;
}[] = [
  {
    key: "bandeau",
    label: "Bandeau",
    text: "Titres sur un bandeau à votre couleur",
  },
  {
    key: "moderne",
    label: "Moderne",
    text: "Une colonne de couleur sur la page de garde",
  },
  { key: "sobre", label: "Sobre", text: "Un filet fin, beaucoup de blanc" },
  {
    key: "compact",
    label: "Compact",
    text: "Le plus court, quand les pages sont comptées",
  },
];

export function layoutLine(
  layout: MemoirLayout,
  maxPages: number | null,
): string {
  const label = LOOKS.find((l) => l.key === layout.template)?.label ?? "";
  if (layout.template === "compact" && !layout.chosen && maxPages)
    return `${label}, proposé car le règlement limite le mémoire à ${maxPages} pages`;
  const parts = [
    layout.cover && "page de garde",
    layout.contents && "sommaire",
  ].filter(Boolean);
  return parts.length ? `${label}, avec ${parts.join(" et ")}` : label;
}
