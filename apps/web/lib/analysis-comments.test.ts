import { describe, expect, it } from "vitest";

import {
  commentsAt,
  commentsElsewhere,
  commentsLine,
  followUp,
  lotSentence,
  outcome,
  placeholder,
  relaunch,
} from "@/lib/analysis-comments";
import { analysisNotes } from "@/lib/notes";
import { analysis, SRC, visitSetAside } from "@/lib/test-fixtures";
import type { AnalysisComment } from "@/lib/types";

const comment = (over: Partial<AnalysisComment>): AnalysisComment => ({
  ...visitSetAside,
  set_aside: false,
  ...over,
});

describe("the comments on the analysis", () => {
  it("shows a comment under its point, by its text of today for an item", () => {
    const all = [
      comment({ id: "a" }),
      comment({
        id: "b",
        point: "requirements",
        item: "CCTP-2",
        shown_item: "CCTP-2",
      }),
      comment({
        id: "c",
        point: "requirements",
        item: "CCTP-3",
        shown_item: "CCTP-3",
      }),
    ];
    expect(commentsAt(all, "site_visit").map((c) => c.id)).toEqual(["a"]);
    expect(commentsAt(all, "requirements", "CCTP-2").map((c) => c.id)).toEqual([
      "b",
    ]);
    expect(commentsAt(all, "watch_points", "x")).toEqual([]);
  });

  it("says on the closed line how many there are, and how many to check", () => {
    expect(commentsLine([]).summary).toBe(
      "Dites-le : Pilao relit le DCE et corrige.",
    );
    expect(commentsLine([comment({})])).toEqual({ summary: "1 commentaire" });
    expect(
      commentsLine([comment({}), comment({ follow_up: "not_found" })]),
    ).toEqual({
      summary: "2 commentaires",
      tag: { text: "1 à vérifier", tone: "warning" },
    });
  });

  it("never loses one: what is not under a point on screen is listed apart", () => {
    const all = [
      comment({ id: "seen" }),
      comment({ id: "whole", point: "all", verdict: "noted", undoable: false }),
      comment({
        id: "gone",
        point: "required_documents",
        item: "Qualibat",
        set_aside: true,
      }),
      comment({ id: "looked", point: "watch_points", verdict: "kept" }),
      comment({ id: "aside", set_aside: true }),
      comment({
        id: "hidden",
        point: "requirements",
        item: "CCTP-2",
        shown_item: "CCTP-2",
      }),
    ];
    // a document set aside is not a comment on the whole list; « Signaler un oubli » is one
    // of the points of the screen
    const shown = ["site_visit", "required_documents", "watch_points"];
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

  it("says what the new analysis did of each comment (ADR-074)", () => {
    const after = (over: Partial<AnalysisComment>) => outcome(comment(over));
    // a correction found again keeps its own words
    expect(after({ follow_up: "carried" }).label).toBe("Corrigé");
    expect(after({ follow_up: "carried", set_aside: true }).label).toBe(
      "Mis de côté",
    );
    expect(after({ follow_up: "conflict", verdict: "company" })).toEqual({
      label: "Le DCE a changé : vérifiez",
      tone: "warning",
    });
    expect(after({ follow_up: "newer", verdict: "kept" }).label).toBe(
      "Le DCE a changé",
    );
    expect(after({ follow_up: "gone", verdict: "kept" }).label).toBe(
      "N'est plus dans le DCE",
    );
    expect(after({ follow_up: "applied", verdict: "noted" })).toEqual({
      label: "Pris en compte",
      tone: "ok",
    });
    expect(after({ follow_up: "contradicted", verdict: "noted" }).tone).toBe(
      "warning",
    );
    expect(after({ follow_up: "not_found", verdict: "noted" }).label).toBe(
      "Pas trouvé dans le DCE",
    );
    expect(after({ follow_up: "replaced", verdict: "noted" })).toEqual({
      label: "Remplacé",
      tone: "neutral",
    });
    expect(after({ follow_up: "silent", verdict: "noted" })).toEqual({
      label: "À vérifier",
      tone: "warning",
    });
    expect(after({ waiting: true, verdict: "noted" }).label).toBe(
      "Noté pour la prochaine analyse",
    );
  });

  it("sums up the comments the analysis took, and those to check", () => {
    expect(followUp([])).toBeNull();
    expect(followUp([comment({})])).toBeNull(); // no whole analysis since
    expect(followUp([comment({ follow_up: "carried" })])).toEqual({
      text: "Votre commentaire est repris dans cette analyse.",
      tone: "ok",
    });
    expect(
      followUp([
        comment({ follow_up: "carried" }),
        comment({ follow_up: "applied", verdict: "noted" }),
        comment({}),
      ]),
    ).toEqual({
      text: "Vos 2 commentaires sont repris dans cette analyse.",
      tone: "ok",
    });
    expect(
      followUp([
        comment({ follow_up: "carried" }),
        comment({ follow_up: "silent", verdict: "noted" }),
        comment({ follow_up: "newer", verdict: "kept" }),
      ]),
    ).toEqual({
      text: "Cette analyse a relu vos 3 commentaires : 2 sont à vérifier.",
      tone: "warning",
    });
  });

  it("offers to run the analysis again when a comment waits for it", () => {
    expect(relaunch([comment({})])).toBeNull();
    expect(relaunch([comment({ waiting: true })])).toBe(
      "Un commentaire attend la prochaine analyse.",
    );
    expect(
      relaunch([comment({ waiting: true }), comment({ waiting: true })]),
    ).toBe("2 commentaires attendent la prochaine analyse.");
    expect(relaunch([comment({ wider: true })])).toBe(
      "Un de vos commentaires touche aussi d'autres points.",
    );
    // undone: it no longer touches anything
    expect(relaunch([comment({ wider: true, undoable: false })])).toBeNull();
  });

  it("lists first the comments to check", () => {
    const all = [
      comment({ id: "ok", point: "all", follow_up: "applied" }),
      comment({ id: "look", point: "all", follow_up: "silent" }),
    ];
    expect(commentsElsewhere(all, []).map((c) => c.id)).toEqual(["look", "ok"]);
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
