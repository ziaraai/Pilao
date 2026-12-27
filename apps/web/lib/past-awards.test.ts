import { describe, expect, it } from "vitest";

import {
  amountText,
  datedText,
  endsText,
  remarks,
  sourceText,
  titleText,
  winnersText,
} from "@/lib/past-awards";
import type { PastAward, PastAwards } from "@/lib/types";

const NOW = new Date("2026-12-27T10:00:00Z");
const award = (more: Partial<PastAward> = {}): PastAward => ({
  source: "decp",
  title: "Nettoyage des locaux",
  lot: null,
  signed_on: "2023-02-20",
  dated_by: "contract",
  ends_on: "2027-02-20",
  months: 48,
  published_amount_cents: 400_000_00,
  published_yearly_cents: 100_000_00,
  ceiling: false,
  offers: 8,
  winners: [{ name: "PROPRE NET", siret: "55210055400013" }],
  url: null,
  note: null,
  ...more,
});
const found = (more: Partial<PastAwards> = {}): PastAwards => ({
  status: "ready",
  buyer_name: "Ville d'Ici",
  buyer_known: true,
  before: [award()],
  others: [],
  missing: [],
  ...more,
});

describe("one contract", () => {
  it("says who won", () => {
    expect(winnersText(award())).toBe("PROPRE NET");
    const group = [
      { name: "PROPRE NET", siret: null },
      { name: "VITRES ET CIE", siret: null },
    ];
    expect(winnersText(award({ winners: group }))).toBe(
      "PROPRE NET + VITRES ET CIE",
    );
    const unnamed = [{ name: null, siret: "55210055400013" }];
    expect(winnersText(award({ winners: unnamed }))).toBe(
      "SIRET 55210055400013",
    );
    expect(winnersText(award({ winners: [] }))).toBe("Titulaire non publié");
  });

  it("says a ceiling is not what was paid", () => {
    expect(amountText(award())).toEqual({
      total: "400 000 € HT",
      yearly: "100 000 € par an",
    });
    expect(amountText(award({ ceiling: true })).total).toBe(
      "Jusqu'à 400 000 € HT",
    );
    expect(
      amountText(
        award({ published_amount_cents: null, published_yearly_cents: null }),
      ),
    ).toEqual({ total: "Montant non publié", yearly: null });
  });

  it("leaves to its own words a result written in words", () => {
    const told = award({
      source: "boamp",
      note: "Lot 1 : VITRES ET CIE pour 61 000 euros HT",
      winners: [],
      published_amount_cents: null,
      published_yearly_cents: null,
      ends_on: null,
    });
    expect(winnersText(told)).toBe("Résultat écrit dans l'avis");
    expect(amountText(told).total).toBeNull();
    expect(endsText(told, NOW).text).toBeNull();
  });

  it("says when it ends, from today", () => {
    expect(endsText(award(), NOW)).toEqual({
      text: "Finit vers le 20 février 2027",
      tone: "warning",
      badge: "Finit bientôt",
    });
    expect(endsText(award({ ends_on: "2029-02-20" }), NOW).badge).toBe(
      "En cours",
    );
    expect(endsText(award({ ends_on: "2026-02-20" }), NOW)).toEqual({
      text: "Fini vers le 20 février 2026",
      tone: "neutral",
      badge: "Terminé",
    });
    expect(endsText(award({ ends_on: null, months: null }), NOW)).toEqual({
      text: "Durée non publiée",
      tone: "neutral",
      badge: null,
    });
  });

  it("never calls a signature the day a notice was published", () => {
    expect(datedText(award())).toBe("Signé le 20 février 2023");
    expect(datedText(award({ source: "boamp", dated_by: "notice" }))).toBe(
      "Avis publié le 20 février 2023",
    );
    expect(datedText(award({ signed_on: null }))).toBeNull();
  });

  it("names the lot once", () => {
    expect(titleText(award({ lot: "2" }))).toBe("Lot 2 : Nettoyage des locaux");
    expect(titleText(award({ lot: "2", title: "Lot 2 : vitrerie" }))).toBe(
      "Lot 2 : vitrerie",
    );
    expect(titleText(award({ title: "NETTOYAGE DES LOCAUX DU SDIS" }))).toBe(
      "NETTOYAGE DES LOCAUX DU SDIS",
    );
  });

  it("says where it was read", () => {
    expect(sourceText(award())).toBe("Ministère de l'Économie");
    expect(sourceText(award({ source: "boamp" }))).toBe("BOAMP");
  });
});

describe("what to know of the whole", () => {
  it("says nothing when everything was read", () => {
    expect(remarks(found())).toEqual([]);
  });

  it("explains a ceiling once", () => {
    const texts = remarks(
      found({ before: [award({ ceiling: true }), award({ ceiling: true })] }),
    );
    expect(texts).toHaveLength(1);
    expect(texts[0]).toContain("maximum");
  });

  it("says a list that did not answer, and a buyer not recognised", () => {
    expect(remarks(found({ missing: ["boamp"] }))[0]).toContain("BOAMP");
    expect(remarks(found({ buyer_known: false }))[0]).toContain("reconnu");
    // the list is down: the buyer may be unknown for that reason alone
    expect(
      remarks(found({ buyer_known: false, missing: ["boamp"] })),
    ).toHaveLength(1);
  });
});
