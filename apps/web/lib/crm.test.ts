import { describe, expect, it } from "vitest";

import {
  CLIENT_FILTERS,
  KIND_LABELS,
  clientsPath,
  filterQuery,
  historyLabel,
  searchKind,
} from "./crm";

describe("crm clients", () => {
  it("names the kinds of clients", () => {
    expect(KIND_LABELS.public).toBe("Acheteur public");
    expect(KIND_LABELS.company).toBe("Entreprise");
    expect(KIND_LABELS.individual).toBe("Particulier");
  });

  it("offers the filters of the list", () => {
    expect(CLIENT_FILTERS.map((f) => f.label)).toEqual([
      "Tous",
      "Entreprises",
      "Acheteurs publics",
      "Particuliers",
      "Avec contrat",
    ]);
  });

  it("turns a filter into the query of the list", () => {
    expect(filterQuery("avec-contrat")).toEqual({ with_contract: "true" });
    expect(filterQuery("particuliers")).toEqual({ kind: "individual" });
    expect(filterQuery("publics")).toEqual({ kind: "public" });
    expect(filterQuery("tous")).toEqual({});
    expect(filterQuery("n'importe quoi")).toEqual({});
  });

  it("builds the address of the list", () => {
    expect(clientsPath("tous", "")).toBe("/crm/clients");
    expect(clientsPath("entreprises", " Tilleuls ")).toBe(
      "/crm/clients?kind=company&q=Tilleuls",
    );
  });

  it("names each line of the history", () => {
    expect(historyLabel("bid")).toBe("Dossier d'appel d'offres");
    expect(historyLabel("quote")).toBe("Devis");
    expect(historyLabel("contract")).toBe("Contrat");
    expect(historyLabel("note")).toBe("Note");
  });

  it("tells a SIRET from a name to look for", () => {
    expect(searchKind("123 456 789 00012")).toBe("siret");
    expect(searchKind("nettoyage")).toBe("name");
    expect(searchKind("ne")).toBeNull();
    expect(searchKind("1234")).toBeNull();
  });
});
