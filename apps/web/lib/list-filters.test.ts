import { describe, expect, it } from "vitest";

import {
  apiAddress,
  isNarrowed,
  matchesWords,
  readFilters,
  writeFilters,
} from "./list-filters";

const IDS = ["tous", "envoyes"];
const read = (query: string) =>
  readFilters(new URLSearchParams(query), IDS, "tous");

describe("the filters of a list, kept in its address", () => {
  it("reads them back", () => {
    expect(
      read("filtre=envoyes&q=vitres+dupont&du=2026-12-01&au=2026-12-31"),
    ).toEqual({
      filter: "envoyes",
      q: "vitres dupont",
      from: "2026-12-01",
      to: "2026-12-31",
    });
    expect(read("")).toEqual({ filter: "tous", q: "", from: "", to: "" });
  });

  it("ignores a value it does not know", () => {
    expect(read("filtre=nimporte&du=hier&au=2026-02-30")).toEqual({
      filter: "tous",
      q: "",
      from: "",
      to: "",
    });
  });

  it("writes only what is set, and keeps the rest of the address", () => {
    const before = "onglet=fournisseurs&filtre=envoyes&du=2026-12-01";
    const value = { filter: "tous", q: "école", from: "", to: "2026-12-31" };
    expect(writeFilters(before, value, "tous")).toBe(
      "onglet=fournisseurs&q=%C3%A9cole&au=2026-12-31",
    );
    expect(
      writeFilters("", { filter: "tous", q: " ", from: "", to: "" }, "tous"),
    ).toBe("");
  });

  it("asks the API for the same list", () => {
    const value = {
      q: " vitres dupont ",
      from: "2026-12-01",
      to: "2026-12-31",
    };
    expect(apiAddress("/crm/quotes", { stage: "sent" }, value)).toBe(
      "/crm/quotes?stage=sent&q=vitres+dupont&from=2026-12-01&to=2026-12-31",
    );
    expect(apiAddress("/crm/quotes", {}, { q: "", from: "", to: "" })).toBe(
      "/crm/quotes",
    );
  });

  it("knows when a search or a date narrows the list", () => {
    expect(isNarrowed({ q: " ", from: "", to: "" })).toBe(false);
    expect(isNarrowed({ q: "", from: "2026-12-01", to: "" })).toBe(true);
    expect(isNarrowed({ q: "gants", from: "", to: "" })).toBe(true);
  });

  it("finds every word, in any order, without accents or case", () => {
    const article = ["Sac poubelle 90 l", "Étagère B", null];
    expect(matchesWords("etagere SAC", article)).toBe(true);
    expect(matchesWords("sac gants", article)).toBe(false);
    expect(matchesWords("  ", article)).toBe(true);
  });
});
