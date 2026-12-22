import { describe, expect, it } from "vitest";

import {
  commentsAt,
  commentsElsewhere,
  lotSentence,
  outcome,
  placeholder,
  pointKey,
} from "@/lib/analysis-comments";
import { analysisNotes } from "@/lib/notes";
import { analysis, SRC } from "@/lib/test-fixtures";
import type { AnalysisComment } from "@/lib/types";

const comment = (over: Partial<AnalysisComment>): AnalysisComment => ({
  id: "c1",
  point: "site_visit",
  shown_item: null,
  label: "Visite",
  text: "pas notre lot",
  author: "Ali",
  created_at: "2026-12-22T10:00:00Z",
  status: "done",
  error: null,
  verdict: "fixed",
  answer: "Corrigé.",
  source: SRC,
  set_aside: false,
  wider: false,
  undoable: true,
  can_keep: false,
  ...over,
});

describe("the comments on the analysis", () => {
  it("shows a comment under its point, by its text of today for an item", () => {
    const all = [
      comment({ id: "a" }),
      comment({ id: "b", point: "requirements", shown_item: "CCTP-2" }),
      comment({ id: "c", point: "requirements", shown_item: "CCTP-3" }),
    ];
    expect(commentsAt(all, "site_visit").map((c) => c.id)).toEqual(["a"]);
    expect(commentsAt(all, "requirements", "CCTP-2").map((c) => c.id)).toEqual([
      "b",
    ]);
    expect(commentsAt(all, "watch_points", "x")).toEqual([]);
  });

  it("never loses one: what is not under a point on screen is listed apart", () => {
    const all = [
      comment({ id: "seen" }),
      comment({ id: "whole", point: "all", verdict: "noted", undoable: false }),
      comment({ id: "gone", point: "watch_points", set_aside: true }),
      comment({ id: "aside", set_aside: true }),
      comment({ id: "hidden", point: "requirements", shown_item: "CCTP-2" }),
    ];
    const shown = [pointKey("site_visit"), pointKey("watch_points", "Autre")];
    expect(commentsElsewhere(all, shown).map((c) => c.id)).toEqual([
      "whole",
      "gone",
      "hidden",
    ]);
  });

  it("says in two words what became of it", () => {
    expect(outcome(comment({}))).toEqual({ label: "Corrigé", tone: "ok" });
    expect(outcome(comment({ set_aside: true })).label).toBe("Mis de côté");
    expect(outcome(comment({ verdict: "company" })).label).toBe(
      "D'après votre commentaire",
    );
    expect(outcome(comment({ verdict: "kept", set_aside: true }))).toEqual({
      label: "Le DCE ne le confirme pas",
      tone: "warning",
    });
    expect(outcome(comment({ verdict: "answered" })).label).toBe("Réponse");
    expect(outcome(comment({ verdict: "noted" })).label).toBe("Pris en compte");
    expect(outcome(comment({ status: "reading", verdict: null })).label).toBe(
      "Relecture en cours",
    );
    expect(outcome(comment({ status: "error", verdict: null })).tone).toBe(
      "danger",
    );
  });

  it("gives an example that fits the point, and a sentence for a lot", () => {
    expect(placeholder("site_visit")).toContain("visite");
    expect(placeholder("duration")).toContain("Exemple");
    expect(lotSentence({ number: "2", title: "Nettoyage" })).toBe(
      "Nous répondons seulement au lot 2 (Nettoyage).",
    );
    expect(lotSentence({ number: null, title: "Nettoyage" })).toBe(
      "Nous répondons seulement au lot « Nettoyage ».",
    );
  });
});

describe("the notes that can be commented", () => {
  const NOW = new Date("2026-11-14T10:00:00Z");
  it("says which point each note is about", () => {
    const a = analysis({
      visit: { mandatory: true, dates: [] },
      watch: [{ text: "Texte entier", severity: "blocking", source: SRC }],
      lots: [
        { number: "1", title: "Toiture" },
        { number: "2", title: "Nettoyage" },
      ],
    });
    const notes = analysisNotes(a, NOW);
    const by = (key: string) => notes.find((n) => n.key === key);
    expect(by("avis")?.point).toBeUndefined(); // computed by Pilao, not read in the DCE
    expect(by("visite")).toMatchObject({ point: "site_visit" });
    expect(by("bloquant-0")).toMatchObject({
      point: "watch_points",
      item: "Texte entier",
    });
    expect(by("lots")).toMatchObject({
      text: "2 lots : 1 Toiture · 2 Nettoyage",
      point: "lots",
    });
  });

  it("keeps the visit in view when a comment set it aside", () => {
    const a = analysis({});
    a.comments = [comment({ set_aside: true })];
    expect(analysisNotes(a, NOW).find((n) => n.key === "visite")).toMatchObject(
      { text: "Ne vous concerne pas", tone: "neutral" },
    );
    a.comments = [comment({ set_aside: true, undoable: false })];
    expect(analysisNotes(a, NOW).some((n) => n.key === "visite")).toBe(false);
  });
});
