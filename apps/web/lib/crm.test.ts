import { describe, expect, it } from "vitest";

import {
  CLIENT_FILTERS,
  KIND_LABELS,
  LOST_REASONS,
  QUOTE_FILTERS,
  QUOTE_FLAG_LABELS,
  STAGE_LABELS,
  clientsPath,
  filterQuery,
  historyLabel,
  marginText,
  percent,
  quotesPath,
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

describe("crm quotes", () => {
  it("shows a margin only with every cost", () => {
    expect(marginText(2667, false)).toBe("26,7 %");
    expect(marginText(null, true)).toBe("coûts à compléter");
    expect(marginText(null, false)).toBe("—");
  });

  it("names the stages and the flags", () => {
    expect(STAGE_LABELS.sent).toBe("Envoyé");
    expect(STAGE_LABELS.draft).toBe("Brouillon");
    expect(STAGE_LABELS.accepted).toBe("Accepté");
    expect(STAGE_LABELS.lost).toBe("Perdu");
    expect(QUOTE_FLAG_LABELS.follow_up).toBe("À relancer");
    expect(QUOTE_FLAG_LABELS.expiring).toBe("Expire bientôt");
    expect(QUOTE_FLAG_LABELS.expired).toBe("Expiré");
  });

  it("offers the reasons of a lost quote", () => {
    expect(LOST_REASONS.map((r) => r.id)).toEqual([
      "price",
      "delay",
      "competitor",
      "no_follow_up",
      "other",
    ]);
    expect(LOST_REASONS[0].label).toBe("Prix");
  });

  it("writes percentages from basis points", () => {
    expect(percent(5000)).toBe("50 %");
    expect(percent(550)).toBe("5,5 %");
    expect(percent(null)).toBe("—");
  });

  it("filters the list of quotes by stage", () => {
    expect(QUOTE_FILTERS.map((f) => f.id)).toEqual([
      "tous",
      "draft",
      "sent",
      "accepted",
      "lost",
    ]);
    expect(quotesPath("tous")).toBe("/crm/quotes");
    expect(quotesPath("sent")).toBe("/crm/quotes?stage=sent");
    expect(quotesPath("inconnu")).toBe("/crm/quotes");
  });
});
