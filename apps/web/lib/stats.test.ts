import { describe, expect, it } from "vitest";

import { axisLabel, daysText, niceTicks, sortRows, yearDelta } from "./stats";

describe("statistics", () => {
  it("writes a delay in days, singular below two", () => {
    expect(daysText(0)).toBe("0 jour");
    expect(daysText(1)).toBe("1 jour");
    expect(daysText(1.5)).toBe("1,5 jour");
    expect(daysText(2)).toBe("2 jours");
    expect(daysText(12.25)).toBe("12,3 jours");
  });

  it("rounds the axis to clean steps", () => {
    expect(niceTicks(0)).toEqual([0]);
    expect(niceTicks(1234567)).toEqual([0, 500000, 1000000, 1500000]);
    expect(niceTicks(800000)).toEqual([0, 200000, 400000, 600000, 800000]);
  });

  it("writes the axis in euros, compact from ten thousand", () => {
    expect(axisLabel(0)).toBe("0 €");
    expect(axisLabel(250000)).toBe("2 500 €");
    expect(axisLabel(1500000)).toBe("15 k€");
    expect(axisLabel(250000000)).toBe("2,5 M€");
  });

  it("sorts the rows by a column, empty values last", () => {
    const rows = [
      { label: "B", margin: 1200 },
      { label: "A", margin: null },
      { label: "C", margin: 3400 },
    ];
    expect(sortRows(rows, "margin", "desc").map((r) => r.label)).toEqual([
      "C",
      "B",
      "A",
    ]);
    expect(sortRows(rows, "margin", "asc").map((r) => r.label)).toEqual([
      "B",
      "C",
      "A",
    ]);
    expect(sortRows(rows, "label", "asc").map((r) => r.label)).toEqual([
      "A",
      "B",
      "C",
    ]);
  });

  it("compares the year with the last one at the same date", () => {
    expect(yearDelta(1200000, 1000000)).toBe(
      "+20 % sur l'an dernier à la même date",
    );
    expect(yearDelta(800000, 1000000)).toBe(
      "−20 % sur l'an dernier à la même date",
    );
    expect(yearDelta(500000, 0)).toBe("Pas de chiffre l'an dernier");
  });
});
