import { describe, expect, it } from "vitest";

import {
  KIND_LABEL,
  layoutLine,
  LOOKS,
  quoted,
  noticedLine,
  reviewLine,
  scoreLabel,
} from "@/lib/memoir-review";
import type {
  MemoirLayout,
  MemoirPreparation,
  MemoirReview,
  ReviewFinding,
  ReviewScore,
} from "@/lib/types";

const score = (value: number | null): ReviewScore => ({
  criterion: "Valeur technique (60 %)",
  score: value,
  quote: null,
  section_id: null,
  why: "Le planning est daté.",
  improve: "",
});
const finding = (kind: ReviewFinding["kind"]): ReviewFinding => ({
  kind,
  quotes: [],
  text: "Quatre agents ici, seize là.",
  fix: "Écrire quatre partout.",
});
const review = (changes: Partial<MemoirReview> = {}): MemoirReview => ({
  status: "ready",
  error: null,
  scores: [score(7.5), score(null)],
  findings: [],
  ...changes,
});

describe("the memoir read by someone who did not write it", () => {
  it("says in one line what is left to correct", () => {
    expect(
      reviewLine("ready", review({ findings: [finding("contradiction")] })),
    ).toEqual({
      summary: "Noté comme le ferait l'acheteur, critère par critère",
      tag: { label: "1 point à corriger", tone: "warning" },
    });
    expect(
      reviewLine(
        "ready",
        review({ findings: [finding("generic"), finding("repeated")] }),
      ).tag?.label,
    ).toBe("2 points à corriger");
    expect(reviewLine("ready", review()).tag).toEqual({
      label: "rien à corriger",
      tone: "ok",
    });
  });

  it("says where the reading stands", () => {
    expect(reviewLine("none", null).summary).toBe("Pas encore relu");
    expect(reviewLine("pending", null)).toEqual({
      summary: "Relecture en cours…",
    });
    expect(reviewLine("error", null).tag).toEqual({
      label: "à relancer",
      tone: "warning",
    });
    // the text changed since: what is still true stays, and it can be read again
    expect(reviewLine("stale", review()).tag).toEqual({
      label: "texte changé depuis",
      tone: "neutral",
    });
    expect(
      reviewLine("stale", review({ findings: [finding("generic")] })).tag
        ?.label,
    ).toBe("1 point à corriger");
  });

  it("writes a score as in France, and never invents one", () => {
    expect(scoreLabel(7.5)).toBe("7,5 / 10");
    expect(scoreLabel(8)).toBe("8 / 10");
    expect(scoreLabel(null)).toBe("Pas noté");
  });

  it("quotes the text as it is read, never its marks", () => {
    expect(quoted("Nous venons **chaque jour**.")).toBe(
      "« Nous venons chaque jour. »",
    );
    expect(quoted("- Un registre\n- Une fiche")).toBe(
      "« Un registre Une fiche »",
    );
    expect(
      quoted("| Zone | Fréquence |\n|---|---|\n| Bureaux | **1 fois** |"),
    ).toBe("Le tableau « Zone, Fréquence »");
  });

  it("names each kind of finding in plain words", () => {
    expect(KIND_LABEL.contradiction).toBe("Le mémoire se contredit");
    expect(Object.keys(KIND_LABEL)).toHaveLength(4);
  });
});

describe("what Pilao noticed in the DCE", () => {
  const crossing = (action: "say" | "ask" | "price") => ({
    subject: "Délai",
    kind: "contradiction",
    facts: [],
    consequence: "",
    action,
    text: "Quel délai retenir ?",
  });
  const prep = (
    crossings: MemoirPreparation["crossings"],
  ): MemoirPreparation => ({ guiding_line: null, crossings, commitments: [] });

  it("counts what the company has to do with it", () => {
    expect(
      noticedLine(prep([crossing("ask"), crossing("say"), crossing("ask")])),
    ).toEqual({ label: "2 questions à poser", tone: "warning" });
    expect(noticedLine(prep([crossing("ask"), crossing("price")]))?.label).toBe(
      "1 question à poser",
    );
    expect(noticedLine(prep([crossing("price")]))?.label).toBe(
      "1 point à chiffrer",
    );
    expect(noticedLine(prep([crossing("say")]))).toBeUndefined();
  });
});

describe("the look of the memoir", () => {
  const layout = (changes: Partial<MemoirLayout> = {}): MemoirLayout => ({
    template: "bandeau",
    cover: true,
    contents: true,
    requirements: true,
    chosen: false,
    ...changes,
  });

  it("is said in one line", () => {
    expect(layoutLine(layout(), null)).toBe(
      "Bandeau, avec page de garde et sommaire",
    );
    expect(layoutLine(layout({ contents: false }), null)).toBe(
      "Bandeau, avec page de garde",
    );
    expect(layoutLine(layout({ template: "sobre", cover: false }), null)).toBe(
      "Sobre, avec sommaire",
    );
  });

  it("says why the compact one is proposed", () => {
    const compact = layout({ template: "compact" });
    expect(layoutLine(compact, 20)).toBe(
      "Compact, proposé car le règlement limite le mémoire à 20 pages",
    );
    expect(layoutLine({ ...compact, chosen: true }, 20)).toBe(
      "Compact, avec page de garde et sommaire",
    );
  });

  it("has a picture for each", () => {
    expect(LOOKS.map((l) => l.key)).toEqual([
      "bandeau",
      "moderne",
      "sobre",
      "compact",
    ]);
  });
});
