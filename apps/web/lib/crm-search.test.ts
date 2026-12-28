import { describe, expect, it } from "vitest";

import { SEARCH_KINDS, moreHref } from "./crm-search";

describe("the search of the CRM", () => {
  it("looks in every tab: the lists open on what is under way", () => {
    expect(moreHref("quote", "vitres")).toBe("/crm/devis?filtre=tous&q=vitres");
    expect(moreHref("project", "vitres")).toBe(
      "/crm/chantiers?filtre=tous&q=vitres",
    );
    expect(moreHref("invoice", "vitres")).toBe(
      "/crm/factures?filtre=toutes&q=vitres",
    );
    expect(moreHref("order", "vitres")).toBe(
      "/crm/commandes?filtre=toutes&q=vitres",
    );
    expect(moreHref("client", "vitres")).toBe("/crm/clients?q=vitres");
  });

  it("opens the list of a kind with the same words", () => {
    expect(moreHref("contract", "vitres dupont")).toBe(
      "/crm/contrats?filtre=tous&q=vitres+dupont",
    );
    expect(moreHref("client", "école")).toBe("/crm/clients?q=%C3%A9cole");
  });

  it("has a name for every kind, and a list for the ones that filter", () => {
    expect(SEARCH_KINDS.quote.one).toBe("Devis");
    expect(moreHref("bid", "école")).toBe("/dossiers?q=%C3%A9cole");
    expect(moreHref("agent", "karim")).toBe("/crm/equipe");
    expect(moreHref("supplier", "hygiene")).toBe(
      "/crm/commandes?onglet=fournisseurs",
    );
  });
});
