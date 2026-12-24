import { describe, expect, it } from "vitest";

import { emptyRow, linesProblem } from "./consultation";
import { fitted, isPhoto, numbered } from "./photos";
import {
  type ImportDraft,
  clientDraft,
  draftProblem,
  importBody,
  importLine,
  kindOf,
  lineNotes,
  notesOn,
  quotesIn,
  totalCheck,
} from "./quote-import";
import type { QuoteFound } from "./types";

const file = (name: string, type = "") => ({ name, type });
const row = (label: string, quantity: string, price: string) => ({
  ...emptyRow(),
  label,
  quantity,
  price,
});
const found: QuoteFound = {
  client: { name: "Syndic Les Tilleuls" },
  site_address: null,
  title: "Halls",
  number: "EG-2025-041",
  issued_on: "2025-03-12",
  validity_days: 30,
  lines: [
    {
      label: "Halls",
      unit: "m²",
      quantity: "120",
      price_cents: 250,
      option: false,
    },
  ],
  vat_bp: 2000,
  total_ht_cents: 30000,
  written_ht_cents: 30000,
  written_ttc_cents: 36000,
  notes: [],
};
const draft: ImportDraft = {
  clientId: "",
  client: clientDraft(found.client),
  contact: " ",
  site: "",
  title: " Halls ",
  number: "",
  issuedOn: "2025-03-12",
  validity: "30",
  vatBp: 2000,
  rows: [row("Halls", "120", "2,50"), row("Remise", "1", "-50")],
  globalPrice: false,
  stage: "draft",
  lostReason: "price",
};

describe("what is sent", () => {
  it("photos together are one quote, every other file is one", () => {
    const [a, b] = [file("1.JPG"), file("image", "image/heic")];
    const [x, p] = [file("devis.xlsx"), file("devis.pdf", "application/pdf")];
    expect(quotesIn([x, a, p, b])).toEqual([[a, b], [x], [p]]);
    expect(quotesIn([x])).toEqual([[x]]);
    expect(isPhoto(x)).toBe(false);
  });

  it("a photo is made smaller, never bigger", () => {
    expect(fitted(4000, 3000)).toEqual([2400, 1800]);
    expect(fitted(800, 600)).toEqual([800, 600]);
  });
});

describe("the client", () => {
  it("its kind is proposed from its name", () => {
    expect(kindOf({ name: "Mairie de Givors" })).toBe("public");
    expect(kindOf({ name: "École Jules Ferry" })).toBe("public");
    expect(kindOf({ name: "Mme Durand" })).toBe("individual");
    expect(kindOf({ name: "M. Durand", siret: "73282932000074" })).toBe(
      "company",
    );
    expect(kindOf({ name: "Villeneuve Bâtiment" })).toBe("company");
    expect(kindOf({})).toBe("company");
  });
});

describe("what to check", () => {
  const notes = [
    { on: "number", text: "À vérifier." },
    { on: "lines.1", text: "Prix illisible." },
  ];
  it("each note goes to its field, or its line", () => {
    expect(notesOn(notes, "number")).toBe("À vérifier.");
    expect(notesOn(notes, "vat")).toBeNull();
    expect(lineNotes(notes)).toEqual(["Ligne 2 : Prix illisible."]);
  });

  it("the lines are compared with the total written, as they are typed", () => {
    const rows = [row("Halls", "120", "2,50")];
    expect(totalCheck(rows, 2000, found)?.ok).toBe(true);
    expect(totalCheck([row("Halls", "12", "2,50")], 2000, found)?.ok).toBe(
      false,
    );
    const onlyTtc = { written_ht_cents: null, written_ttc_cents: 36000 };
    expect(totalCheck(rows, 2000, onlyTtc)?.ok).toBe(true);
    expect(totalCheck(rows, 1000, onlyTtc)?.ok).toBe(false);
    expect(
      totalCheck(rows, 2000, {
        written_ht_cents: null,
        written_ttc_cents: null,
      }),
    ).toBeNull();
  });
});

describe("saving", () => {
  it("what is missing is said before sending", () => {
    const today = "2026-12-24";
    expect(draftProblem(draft, today)).toBeNull();
    const nobody = { ...draft, client: clientDraft({}) };
    expect(draftProblem(nobody, today)).toMatch(/client/);
    expect(draftProblem({ ...nobody, clientId: "c1" }, today)).toBeNull();
    expect(draftProblem({ ...draft, issuedOn: "" }, today)).toMatch(/date/);
    expect(draftProblem({ ...draft, issuedOn: "2027-01-02" }, today)).toMatch(
      /futur/,
    );
    expect(draftProblem({ ...draft, validity: "0" }, today)).toMatch(/365/);
    const lost: ImportDraft = { ...draft, stage: "lost", lostReason: "" };
    expect(draftProblem(lost, today)).toMatch(/perdu/);
  });

  it("the body: empty fields are none, a discount stays below zero", () => {
    const body = importBody(draft);
    expect(body.client).toMatchObject({
      name: "Syndic Les Tilleuls",
      siret: null,
      kind: "company",
    });
    expect([body.title, body.number, body.contact_name]).toEqual([
      "Halls",
      null,
      null,
    ]);
    expect(body.lines[1].price_cents).toBe(-5000);
    expect(body.lost_reason).toBeNull(); // only for a lost quote
    const known = importBody({
      ...draft,
      clientId: "c1",
      client: clientDraft({}),
    });
    expect([known.client_id, known.client]).toEqual(["c1", null]);
  });

  it("a discount never exceeds the quote, nor joins the price list", () => {
    expect(linesProblem(draft.rows)).toBeNull();
    expect(linesProblem([row("Remise", "1", "-50")])).toMatch(/dépasse/);
    const kept = { ...row("Remise", "1", "-50"), keep: true };
    expect(linesProblem([row("Halls", "1", "80"), kept])).toMatch(/rouge/);
    expect(linesProblem([emptyRow()])).toMatch(/au moins une ligne/);
  });

  it("the line of the list", () => {
    expect(importLine(found).replace(/\s/g, " ")).toBe(
      "Syndic Les Tilleuls, n° EG-2025-041, 300,00 € HT",
    );
    expect(importLine(null)).toBe("");
  });
});

it("numbers the photos of a phone, which names them all the same", () => {
  const taken = [1, 2].map(
    () => new File(["x"], "image.jpg", { type: "image/jpeg" }),
  );
  expect(numbered(taken, 3).map((f) => f.name)).toEqual([
    "Photo 4.jpg",
    "Photo 5.jpg",
  ]);
});
