import { describe, expect, it } from "vitest";

import {
  bySection,
  decimalText,
  hoursInput,
  hoursPlaceholder,
  hoursWarning,
  lineHint,
  missingText,
  quantityText,
  ratesSummary,
  sourceText,
  hasTotal,
  quantityHint,
  quantityInput,
  totalLabel,
} from "@/lib/prices";
import type { PriceLine, Rates } from "@/lib/types";

const RATES: Rates = {
  hourly_rate_cents: 2500,
  night_pct: 25,
  sunday_pct: null,
  holiday_pct: 100,
};

function line(over: Partial<PriceLine> = {}): PriceLine {
  return {
    id: "DQE!B5",
    section: "prestation quotidienne",
    label: "Gymnase A",
    unit: "jour",
    quantity: "208",
    quantity_from: "file",
    hourly: false,
    surcharge: "none",
    option: false,
    hours: null,
    price_cents: null,
    total_cents: null,
    source: "none",
    excluded: false,
    service_name: null,
    ...over,
  };
}

describe("a quantity the buyer left empty", () => {
  it("reads what is typed, 0 included", () => {
    expect(quantityInput("12,5")).toBe("12.5");
    expect(quantityInput("1 250")).toBe("1250");
    expect(quantityInput("0")).toBe("0");
    expect(quantityInput(" ")).toBeNull();
    expect(quantityInput("beaucoup")).toBe("invalid");
  });

  it("says why it can be typed, and nothing on the buyer's own", () => {
    expect(quantityHint(line({ quantity_from: "file" }))).toBeNull();
    expect(quantityHint(line({ quantity_from: "none" }))).toBeNull();
    expect(
      quantityHint(line({ unit: "Forfait", quantity_from: "lump_sum" })),
    ).toBe("Case vide : 1 pour un forfait");
    expect(quantityHint(line({ quantity_from: "missing" }))).toBe(
      "Case vide : à saisir",
    );
    expect(quantityHint(line({ quantity_from: "typed" }))).toBe(
      "Saisie par vous",
    );
  });

  it("shows no total for a list of unit prices", () => {
    const unitPrice = line({ quantity: null, quantity_from: "none" });
    expect(hasTotal([unitPrice, unitPrice])).toBe(false);
    expect(hasTotal([unitPrice, line({ quantity_from: "missing" })])).toBe(
      true,
    );
    expect(hasTotal([line({ quantity_from: "file" })])).toBe(true);
  });
});

describe("prices", () => {
  it("reads hours the French way", () => {
    expect(hoursInput("2,5")).toBe("2.5");
    expect(hoursInput(" 3 ")).toBe("3");
    expect(hoursInput("")).toBeNull();
    expect(hoursInput("0,0021")).toBe("0.0021"); // hours for one m²
    expect(hoursInput("0,00211")).toBe("invalid");
    expect(hoursInput("abc")).toBe("invalid");
    expect(hoursInput("0")).toBe("invalid");
    expect(decimalText("2.5")).toBe("2,5");
  });

  it("sums up the rates", () => {
    expect(ratesSummary(RATES)).toBe(
      "25,00 € HT/h · nuit +25 % · dimanche — · jour férié +100 %",
    );
    expect(
      ratesSummary({ ...RATES, hourly_rate_cents: null }).startsWith(
        "taux horaire à saisir",
      ),
    ).toBe(true);
  });

  it("says what a line still needs, never a guess", () => {
    expect(lineHint(line({ price_cents: 6250 }), RATES, null)).toBeNull();
    expect(lineHint(line(), RATES, null)).toBe("Heures ou prix à saisir.");
    const noRate = { ...RATES, hourly_rate_cents: null };
    expect(lineHint(line({ hours: "2" }), noRate, null)).toBe(
      "Saisissez votre taux horaire.",
    );
    expect(
      lineHint(line({ hourly: true, surcharge: "sunday" }), RATES, null),
    ).toBe("Saisissez votre majoration « dimanche » ou un prix.");
  });

  it("explains each price", () => {
    expect(sourceText(line({ source: "hours", hours: "2.5" }), 2500)).toBe(
      "2,5 h × 25,00 €",
    );
    expect(
      sourceText(line({ source: "hourly", surcharge: "night" }), 2500),
    ).toBe("taux + majoration nuit");
    expect(sourceText(line({ source: "price" }), null)).toBe("prix saisi");
  });

  it("groups the lines by section in order", () => {
    const groups = bySection([
      line({ id: "a" }),
      line({ id: "b" }),
      line({ id: "c", section: "prestation annuelle" }),
    ]);
    expect(groups.map((g) => [g.section, g.lines.length])).toEqual([
      ["prestation quotidienne", 2],
      ["prestation annuelle", 1],
    ]);
    expect(missingText(0, 0)).toBe("Tous les prix sont remplis");
    expect(missingText(3, 0)).toBe("3 prix à compléter");
    expect(missingText(0, 1)).toBe("1 quantité à compléter");
    expect(missingText(1, 2)).toBe("1 prix et 2 quantités à compléter");
  });

  it("writes the quantities with their unit", () => {
    expect(quantityText("208", "jour")).toBe("208 jours");
    expect(quantityText("2", "heure")).toBe("2 heures");
    expect(quantityText("1", "forfait")).toBe("1 forfait");
    expect(quantityText("12.5", "m²")).toBe("12,5 m²");
    expect(quantityText("3", "u")).toBe("3 u");
    expect(quantityText(null, "jour")).toBe("—");
  });
});

describe("totalLabel", () => {
  it("names the base offer when options are priced apart", () => {
    expect(totalLabel([line()])).toBe("Total HT");
    expect(totalLabel([line(), line({ id: "DPGF!E20", option: true })])).toBe(
      "Total HT de l'offre de base",
    );
  });
});

describe("a price from « Ma liste de prix »", () => {
  it("says which service it came from", () => {
    const priced = line({ source: "price", price_cents: 9000 });
    expect(sourceText(priced, null)).toBe("prix saisi");
    expect(
      sourceText({ ...priced, service_name: "Nettoyage avant OPR" }, null),
    ).toBe("prix de votre liste : Nettoyage avant OPR");
  });
});

describe("hours typed on a line priced by the m²", () => {
  it("are questioned when they cannot be for a single m²", () => {
    const m2 = line({ unit: "m²", hours: "4" });
    expect(hoursWarning(m2)).toBe(
      "4 h par m² : est-ce bien le temps pour un seul m² ? Sinon, saisissez le prix unitaire.",
    );
    expect(hoursWarning({ ...m2, hours: "0.02" })).toBeNull();
    expect(hoursWarning(line({ unit: "jour", hours: "4" }))).toBeNull();
    expect(
      hoursWarning(line({ unit: "ml", hours: "1,5".replace(",", ".") })),
    ).toContain("1,5 h par ml");
  });

  it("names the unit in the hours box", () => {
    expect(hoursPlaceholder("m²")).toBe("h/m²");
    expect(hoursPlaceholder("")).toBe("h");
  });
});
