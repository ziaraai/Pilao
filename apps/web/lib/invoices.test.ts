import { parseLinePrice } from "@/lib/format";
import { describe, expect, it } from "vitest";

import {
  budgetBarWidth,
  budgetText,
  budgetTone,
  draftTotals,
  INVOICE_FILTERS,
  INVOICE_STATE_LABELS,
  invoiceActions,
  invoiceRowErrors,
  invoicesPath,
  LATE_LABEL,
  lineTotal,
  linesFromRows,
  nextNumberPreview,
  parsePercent,
  quotePartPreview,
  percentInput,
  PAYMENT_METHOD_LABELS,
  QUOTE_PART_LABELS,
  roundHalfUp,
  VAT_OPTIONS,
} from "./invoices";

const NONE = { q: "", from: "", to: "" };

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
    expect(invoicesPath({ filter: "en-retard", ...NONE })).toBe(
      "/crm/invoices?filter=late",
    );
    expect(invoicesPath({ filter: "toutes", ...NONE, q: "Vitres" })).toBe(
      "/crm/invoices?filter=all&q=Vitres",
    );
    expect(invoicesPath({ filter: "inconnu", ...NONE, q: " " })).toBe(
      "/crm/invoices?filter=all",
    );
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

  it("tells what the invoice page offers in each state", () => {
    expect(
      invoiceActions({
        state: "draft",
        late: false,
        file_status: "none",
        kind: "free",
      }),
    ).toEqual(["edit", "issue", "delete"]);
    expect(
      invoiceActions({
        state: "issued",
        late: false,
        file_status: "ready",
        kind: "free",
      }),
    ).toEqual(["download", "send", "mark_sent", "pay", "cancel"]);
    expect(
      invoiceActions({
        state: "sent",
        late: true,
        file_status: "ready",
        kind: "free",
      }),
    ).toEqual(["download", "remind", "pay", "cancel"]);
    expect(
      invoiceActions({
        state: "paid",
        late: false,
        file_status: "ready",
        kind: "free",
      }),
    ).toEqual(["download", "copy"]);
    expect(
      invoiceActions({
        state: "cancelled",
        late: false,
        file_status: "ready",
        kind: "free",
      }),
    ).toEqual(["download", "copy"]);
    expect(
      invoiceActions({
        state: "issued",
        late: false,
        file_status: "error",
        kind: "credit",
      }),
    ).toEqual(["remake"]);
  });

  it("reads a line's price, a deduction included", () => {
    expect(parseLinePrice("1 200,50")).toBe(120050);
    expect(parseLinePrice("-300")).toBe(-30000);
    expect(parseLinePrice("− 12,5 €")).toBe(-1250);
    expect(parseLinePrice("")).toBeNull();
    expect(parseLinePrice("abc")).toBeNull();
  });

  it("turns the typed rows into the lines sent, with an error per bad row", () => {
    const rows = [
      {
        label: " Entretien de janvier ",
        unit: "mois",
        quantity: "1",
        price: "1 500",
        vat_bp: 2000,
        origin: "contract" as const,
        flag: null,
      },
      {
        label: "Heures",
        unit: "heure",
        quantity: "2,5",
        price: "",
        vat_bp: 2000,
        origin: "hours" as const,
        flag: "no_price" as const,
      },
      {
        label: "",
        unit: "",
        quantity: "0",
        price: "x",
        vat_bp: 2000,
        origin: "free" as const,
        flag: null,
      },
    ];
    // a line « sans prix » stays at 0 €, flagged: it does not block (spec 5.1)
    expect(invoiceRowErrors(rows)).toEqual({
      2: "Écrivez la désignation, l'unité, une quantité et un prix.",
    });
    expect(linesFromRows(rows.slice(0, 2))).toEqual([
      {
        label: "Entretien de janvier",
        unit: "mois",
        quantity: "1",
        price_cents: 150000,
        vat_bp: 2000,
        origin: "contract",
        flag: null,
      },
      {
        label: "Heures",
        unit: "heure",
        quantity: "2.5",
        price_cents: 0,
        vat_bp: 2000,
        origin: "hours",
        flag: "no_price",
      },
    ]);
  });

  it("proposes the quote part from what is left", () => {
    expect(
      quotePartPreview(
        { part: "advance", percentBp: 3000 },
        { agreed: 1000000, invoiced: 0 },
      ),
    ).toBe(300000);
    expect(
      quotePartPreview(
        { part: "progress", percentBp: 6000 },
        { agreed: 1000000, invoiced: 300000 },
      ),
    ).toBe(300000);
    expect(
      quotePartPreview(
        { part: "balance" },
        { agreed: 1000000, invoiced: 600000 },
      ),
    ).toBe(400000);
    expect(
      quotePartPreview(
        { part: "advance", amountCents: 150000 },
        { agreed: 1000000, invoiced: 0 },
      ),
    ).toBe(150000);
  });

  it("says the budget used of a work", () => {
    expect(budgetText(10000, 20000)).toBe(
      "Coût réel 100,00 € sur 200,00 € prévus",
    );
    expect(budgetBarWidth(5000)).toBe(50);
    expect(budgetBarWidth(13000)).toBe(100);
  });
});
