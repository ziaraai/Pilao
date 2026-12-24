import { describe, expect, it } from "vitest";

import {
  answersOf,
  canBeNone,
  chosenOf,
  filledLines,
  lineQuestion,
  missingLines,
  pointsToComplete,
  ticked,
  writeLabel,
} from "@/lib/document-lines";
import type { DocumentLine, GeneratedDocument } from "@/lib/types";

const line = (more: Partial<DocumentLine>): DocumentLine => ({
  key: "k",
  label: "Téléphone",
  value: null,
  source: null,
  answered: false,
  options: [],
  several: false,
  drawer: "identity",
  help: null,
  example: null,
  profile: false,
  ...more,
});

describe("the lines of a pre-filled document", () => {
  it("separates what is missing from what can be corrected", () => {
    const doc = {
      lines: [line({ key: "a" }), line({ key: "b", value: "04 78" })],
    } as GeneratedDocument;
    expect(missingLines(doc).map((l) => l.key)).toEqual(["a"]);
    expect(filledLines(doc).map((l) => l.key)).toEqual(["b"]);
    // a document of an API that does not know the lines yet
    expect(missingLines({} as GeneratedDocument)).toEqual([]);
  });

  it("keeps the boxes in the order of the form", () => {
    const lots = line({ options: ["Lot 1", "Lot 2", "Lot 3"], several: true });
    expect(ticked(lots, ["Lot 3", "Lot 1"])).toBe("Lot 1\nLot 3");
    expect(chosenOf(lots, "Lot 1\nLot 3")).toEqual(["Lot 1", "Lot 3"]);
    expect(chosenOf(lots, "")).toEqual([]);
  });

  it("sends only the lines answered, kept in the profile when they have a place", () => {
    const lines = [
      line({ key: "phone", profile: true }),
      line({ key: "address", profile: true }),
      line({ key: "signed" }),
      line({ key: "empty" }),
    ];
    const typed = {
      phone: { text: " 04 78 " },
      address: { text: "Lyon", keep: false },
      signed: { text: "Lyon, demain", keep: true },
      empty: { text: "  " },
      gone: { text: "x" },
    };
    expect(answersOf(lines, typed)).toEqual([
      { key: "phone", answer: "04 78", keep: true },
      { key: "address", answer: "Lyon", keep: false },
      { key: "signed", answer: "Lyon, demain", keep: false },
    ]);
    expect(writeLabel(1)).toBe("Écrire ma réponse dans les documents");
    expect(writeLabel(3)).toBe("Écrire mes 3 réponses dans les documents");
    expect(canBeNone(line({}))).toBe(false);
    expect(canBeNone(line({ drawer: "tender" }))).toBe(true);
  });

  it("says it in words", () => {
    expect(pointsToComplete(1)).toBe("1 point à compléter");
    expect(pointsToComplete(7)).toBe("7 points à compléter");
    expect(lineQuestion(line({}), "DC1 — Lettre de candidature")).toContain(
      "« Téléphone »",
    );
  });
});
