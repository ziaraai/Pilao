import { describe, expect, it } from "vitest";

import {
  budgetTone,
  draftTotals,
  INVOICE_FILTERS,
  INVOICE_STATE_LABELS,
  invoicesPath,
  LATE_LABEL,
  lineTotal,
  nextNumberPreview,
  parsePercent,
  percentInput,
  PAYMENT_METHOD_LABELS,
  QUOTE_PART_LABELS,
  roundHalfUp,
  VAT_OPTIONS,
} from "./invoices";

describe("invoices", () => {
  it("names the states", () => {
    expect(INVOICE_STATE_LABELS).toEqual({
      draft: "Brouillon",
      issued: "Émise",
      sent: "Envoyée",
      partly_paid: "Payée en partie",
      paid: "Payée",
      cancelled: "Annulée",
    });
    expect(LATE_LABEL).toBe("En retard");
    expect(PAYMENT_METHOD_LABELS.transfer).toBe("Virement");
    expect(Object.values(QUOTE_PART_LABELS)).toEqual([
      "Acompte",
      "Situation",
      "Solde",
    ]);
    expect(VAT_OPTIONS.map((o) => o.label)).toEqual([
      "20 %",
      "10 %",
      "5,5 %",
      "2,1 %",
      "0 %",
    ]);
  });

  it("rounds half away from zero like the server", () => {
    expect(roundHalfUp(2.5)).toBe(3);
    expect(roundHalfUp(-2.5)).toBe(-3);
    expect(lineTotal("2.5", 1999)).toBe(4998);
    expect(lineTotal("0,5", -1001)).toBe(-501);
    expect(lineTotal("", 1000)).toBe(0);
  });

  it("counts the VAT per rate", () => {
    expect(
      draftTotals([
        { quantity: "1", price_cents: 10000, vat_bp: 2000 },
        { quantity: "2", price_cents: 2500, vat_bp: 1000 },
        { quantity: "1", price_cents: -1000, vat_bp: 2000 },
      ]),
    ).toEqual({
      ht: 14000,
      vat: [
        { rate: 2000, base: 9000, vat: 1800 },
        { rate: 1000, base: 5000, vat: 500 },
      ],
      ttc: 16300,
    });
  });

  it("builds the list address", () => {
    expect(INVOICE_FILTERS.map((f) => f.id)).toEqual([
      "brouillons",
      "a-encaisser",
      "en-retard",
      "payees",
      "toutes",
    ]);
    expect(invoicesPath("en-retard", "")).toBe("/crm/invoices?filter=late");
    expect(invoicesPath("toutes", "Vitres")).toBe(
      "/crm/invoices?filter=all&q=Vitres",
    );
    expect(invoicesPath("inconnu", " ")).toBe("/crm/invoices?filter=all");
  });

  it("colours the budget", () => {
    expect([
      budgetTone(5000),
      budgetTone(9000),
      budgetTone(10500),
      budgetTone(null),
    ]).toEqual(["green", "amber", "red", "slate"]);
  });
});

describe("billing settings", () => {
  it("shows the next number as typed", () => {
    expect(nextNumberPreview("F", "", "F-2027-0012")).toBe("F-2027-0012");
    expect(nextNumberPreview("fa", "", "F-2027-0012")).toBe("FA-2027-0012");
    expect(nextNumberPreview("F", "150", "F-2027-0012")).toBe("F-2027-0150");
    expect(nextNumberPreview("", "x", "F-2027-0012")).toBe("F-2027-0012");
  });

  it("reads a markup in percent", () => {
    expect(parsePercent("20")).toBe(2000);
    expect(parsePercent("12,5 %")).toBe(1250);
    expect(parsePercent("")).toBe(0);
    expect(parsePercent("beaucoup")).toBeNull();
    expect(percentInput(1250)).toBe("12,5");
    expect(percentInput(0)).toBe("");
  });
});
