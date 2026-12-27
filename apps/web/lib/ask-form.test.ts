import { describe, expect, it } from "vitest";

import { chosen, countText, savedText, withoutWord } from "./ask-form";
import type { WordRead } from "./types";

const read: WordRead = {
  other: false,
  answers: [
    {
      key: "deputy",
      label: "Suppléant",
      answer: "Paul Girard",
      current: null,
      keep_in: "encadrement",
    },
    {
      key: "delay",
      label: "Délai",
      answer: "4 heures",
      current: "8 heures",
      keep_in: null,
    },
  ],
  lines: [
    {
      kind: "equipment",
      name: "Autolaveuse",
      into: "e1",
      in_stock: false,
      line: { name: "Autolaveuse", brand: "Nilfisk" },
      changes: [{ label: "Marque", before: null, after: "Nilfisk" }],
    },
  ],
  errors: [],
  unknown: [],
};

describe("the Word filled by someone else (ADR-101)", () => {
  it("sends only what stays ticked", () => {
    expect(chosen(read, new Set(), false)).toEqual({
      answers: [
        { key: "deputy", answer: "Paul Girard" },
        { key: "delay", answer: "4 heures" },
      ],
      lines: [
        {
          kind: "equipment",
          into: "e1",
          line: { name: "Autolaveuse", brand: "Nilfisk" },
        },
      ],
      keep: false,
    });
    const less = chosen(read, new Set(["a:delay", "l:0"]), true);
    expect(less.answers.map((a) => a.key)).toEqual(["deputy"]);
    expect(less.lines).toEqual([]);
    expect(less.keep).toBe(true);
  });

  it("counts in words", () => {
    expect(countText(1, 0)).toBe("1 réponse");
    expect(countText(3, 2)).toBe("3 réponses et 2 lignes du profil");
    expect(countText(0, 1)).toBe("1 ligne du profil");
    expect(savedText({ answers: 1, lines: 0, failed: [], left: [] })).toBe(
      "1 réponse est enregistrée.",
    );
    expect(savedText({ answers: 2, lines: 1, failed: [], left: [] })).toBe(
      "2 réponses et 1 ligne du profil sont enregistrées.",
    );
    expect(savedText({ answers: 0, lines: 0, failed: [], left: [] })).toBe(
      "Rien n'est enregistré.",
    );
  });

  it("takes the window out of the address, not the step", () => {
    expect(withoutWord("/dossiers/1", "onglet=remplir&word=1")).toBe(
      "/dossiers/1?onglet=remplir",
    );
    expect(withoutWord("/profil", "word=1")).toBe("/profil");
  });
});
