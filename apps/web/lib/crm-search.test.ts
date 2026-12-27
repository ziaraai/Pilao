import { describe, expect, it } from "vitest";

import { SEARCH_KINDS, moreHref } from "./crm-search";

describe("the search of the CRM", () => {
  it("opens the list of a kind with the same words", () => {
    expect(moreHref("contract", "vitres dupont")).toBe(
      "/crm/contrats?filtre=tous&q=vitres+dupont",
    );
    expect(moreHref("client", "école")).toBe("/crm/clients?q=%C3%A9cole");
    expect(moreHref("order", "gants")).toBe("/crm/commandes?q=gants");
  });

  it("has a name for every kind, and a list for the ones that filter", () => {
    expect(SEARCH_KINDS.quote.one).toBe("Devis");
    expect(moreHref("bid", "école")).toBe("/dossiers");
    expect(moreHref("agent", "karim")).toBe("/crm/equipe");
    expect(moreHref("supplier", "hygiene")).toBe(
      "/crm/commandes?onglet=fournisseurs",
    );
  });
});
