import { describe, expect, it } from "vitest";

import {
  activeHref,
  commonNav,
  hasModule,
  homeFor,
  menuGroups,
  MODULE_KEYS,
  moduleName,
  NEW_PLAN_MODULES,
  openWorkspace,
  redirectFor,
  visibleNav,
  visibleProfileTabs,
  workspaceOfPath,
  workspacesOf,
} from "./modules";

const ALL = ["veille", "reponse", "crm"];
const labels = (modules: string[]) => visibleNav(modules).map((n) => n.label);

describe("modules", () => {
  it("can put the assistant in a plan, never ticked by default", () => {
    expect(MODULE_KEYS).toContain("assistant");
    expect(NEW_PLAN_MODULES).toEqual(["veille", "reponse", "crm"]);
  });

  it("keeps the usual menu without the CRM", () => {
    expect(labels(["veille", "reponse"])).toEqual([
      "Tableau de bord",
      "Annonces",
      "Dossiers",
      "Coffre-fort",
      "Base documentaire",
      "Profil",
    ]);
  });

  it("keeps only the entries of the active modules", () => {
    expect(labels(["veille"])).toEqual([
      "Tableau de bord",
      "Annonces",
      "Profil",
    ]);
    expect(labels(["reponse"])).toEqual([
      "Tableau de bord",
      "Dossiers",
      "Coffre-fort",
      "Base documentaire",
      "Profil",
    ]);
  });

  it("gives a CRM-only company the CRM menu", () => {
    expect(labels(["crm"])).toEqual([
      "Tableau de bord",
      "Planning",
      "Clients",
      "Devis",
      "Contrats",
      "Chantiers",
      "À emporter",
      "Stock",
      "Commandes",
      "Factures",
      "Statistiques",
      "Équipe",
      "Réglages",
      "Profil",
    ]);
    expect(visibleNav(["crm"])[0].href).toBe("/crm");
    const hrefs = visibleNav(["crm"]).map((n) => n.href);
    expect(hrefs).toContain("/crm/factures");
    expect(hrefs).toContain("/crm/statistiques");
    expect(labels([])).toEqual(["Tableau de bord", "Profil"]);
  });

  it("puts the clients' requests in the CRM menu, for those who see the prices", () => {
    const modules = ["crm", "demandes"];
    expect(labels(modules)).toContain("Demandes");
    expect(labels(["crm"])).not.toContain("Demandes");
    expect(MODULE_KEYS).toContain("demandes"); // offered in a plan, never ticked at first
    expect(moduleName("demandes")).toBe("Demandes de clients");
    expect(visibleNav(modules, false).map((n) => n.label)).not.toContain(
      "Demandes",
    );
    expect(workspaceOfPath("/crm/demandes")).toBe("crm");
  });

  it("names the CRM", () => {
    expect(moduleName("crm")).toBe("CRM");
    expect(moduleName("assistant")).toBe("Assistant");
  });

  it("tells whether a module is active", () => {
    expect(hasModule(["veille"], "veille")).toBe(true);
    expect(hasModule(["veille"], "reponse")).toBe(false);
    expect(hasModule(["crm"], "crm")).toBe(true);
    expect(hasModule([], "veille")).toBe(false);
  });

  it("groups the menu by workspace", () => {
    expect(workspacesOf(ALL)).toEqual(["appels-offres", "crm"]);
    expect(workspacesOf(["crm"])).toEqual(["crm"]);
    expect(workspacesOf(["veille", "crm"])).toEqual(["appels-offres", "crm"]);
    expect(workspacesOf([])).toEqual(["appels-offres"]);
    expect(menuGroups(ALL).map((g) => [g.label, g.home])).toEqual([
      ["Appels d'offres", "/tableau-de-bord"],
      ["CRM", "/crm"],
    ]);
    expect(menuGroups(ALL)[1].items.map((n) => n.label)).toEqual([
      "Tableau de bord",
      "Planning",
      "Clients",
      "Devis",
      "Contrats",
      "Chantiers",
      "À emporter",
      "Stock",
      "Commandes",
      "Factures",
      "Statistiques",
      "Équipe",
      "Réglages",
    ]);
    expect(menuGroups(ALL)[1].items.map((n) => n.href)).toContain(
      "/crm/planning",
    );
    expect(commonNav(ALL).map((n) => n.label)).toEqual(["Profil"]);
  });

  it("knows the workspace of each page", () => {
    expect(workspaceOfPath("/crm")).toBe("crm");
    expect(workspaceOfPath("/crm/devis/1")).toBe("crm");
    expect(workspaceOfPath("/crmx")).toBe("appels-offres");
    expect(workspaceOfPath("/profil")).toBeNull();
    expect(workspaceOfPath("/accueil")).toBeNull();
    expect(workspaceOfPath("/dossiers/2")).toBe("appels-offres");
  });

  it("opens the workspace of the page shown", () => {
    expect(openWorkspace("/crm/devis/1", ALL, null)).toBe("crm");
    expect(openWorkspace("/dossiers/2", ALL, "crm")).toBe("appels-offres");
    expect(openWorkspace("/profil", ALL, "crm")).toBe("crm");
    expect(openWorkspace("/profil", ALL, null)).toBe("appels-offres");
    expect(openWorkspace("/profil", ALL, "n'importe quoi")).toBe(
      "appels-offres",
    );
    expect(openWorkspace("/profil", ["veille"], "crm")).toBe("appels-offres");
    expect(openWorkspace("/profil", ["crm"], null)).toBe("crm");
  });

  it("lights the closest entry", () => {
    const items = menuGroups(ALL)[1].items;
    expect(activeHref("/crm/clients/5", items)).toBe("/crm/clients");
    expect(activeHref("/crm", items)).toBe("/crm");
    expect(activeHref("/crm/devis", items)).toBe("/crm/devis");
    expect(activeHref("/crmx", items)).toBeNull();
  });

  it("sends each company home to its own workspace", () => {
    expect(homeFor(ALL, null)).toBe("/tableau-de-bord");
    expect(homeFor(ALL, "crm")).toBe("/crm");
    expect(homeFor(["crm"], null)).toBe("/crm");
    expect(homeFor(["veille"], "crm")).toBe("/tableau-de-bord");
  });

  it("sends each company to a page of its own", () => {
    expect(redirectFor("/tableau-de-bord", ["crm"], null)).toBe("/crm");
    expect(redirectFor("/dossiers/3", ["crm"], null)).toBe("/crm");
    expect(redirectFor("/crm/clients", ["veille"], null)).toBe(
      "/tableau-de-bord",
    );
    expect(redirectFor("/profil", ["crm"], null)).toBeNull();
    expect(redirectFor("/accueil", ALL, "crm")).toBe("/crm");
    expect(redirectFor("/accueil", ALL, null)).toBe("/tableau-de-bord");
    expect(redirectFor("/dossiers", ALL, "crm")).toBeNull();
    expect(redirectFor("/crm", ALL, null)).toBeNull();
  });

  it("hides the memoir drawers from a CRM-only company", () => {
    const ids = [
      "identite",
      "veille",
      "chiffre-affaires",
      "moyens",
      "certifications",
      "references",
      "utilisateurs",
      "formule",
      "donnees",
    ];
    expect(visibleProfileTabs(["crm"], ids)).toEqual([
      "identite",
      "chiffre-affaires",
      "utilisateurs",
      "formule",
      "donnees",
    ]);
    expect(visibleProfileTabs(["veille", "reponse"], ids)).toEqual(ids);
    // « Métiers » stays with the answers alone, as before the CRM
    expect(visibleProfileTabs(["reponse", "crm"], ids)).toEqual(ids);
    expect(visibleProfileTabs(["veille"], ids)).toEqual(ids);
  });

  it("shows the promises of the company where a memoir is written", () => {
    const ids = ["identite", "moyens", "engagements"];
    expect(visibleProfileTabs(["reponse"], ids)).toEqual(ids);
    expect(visibleProfileTabs(["crm"], ids)).toEqual(["identite"]);
  });

  it("shows « Devis et factures » where quotes are made", () => {
    const ids = ["identite", "facturation", "utilisateurs"];
    expect(visibleProfileTabs(["crm"], ids)).toEqual(ids);
    expect(visibleProfileTabs(["veille", "reponse"], ids)).toEqual(ids);
    expect(visibleProfileTabs(["veille"], ids)).toEqual([
      "identite",
      "utilisateurs",
    ]);
  });

  it("leaves out what is made of prices for an account that does not see them", () => {
    const menu = visibleNav(["crm"], false).map((n) => n.label);
    expect(menu).toEqual([
      "Tableau de bord",
      "Planning",
      "Clients",
      "Contrats",
      "Chantiers",
      "À emporter",
      "Stock",
      "Équipe",
      "Profil",
    ]);
    const crm = menuGroups(ALL, false).find((g) => g.key === "crm");
    expect(crm?.items.map((n) => n.label)).not.toContain("Devis");
    const ids = ["identite", "chiffre-affaires", "facturation"];
    expect(visibleProfileTabs(["crm"], ids, false)).toEqual(["identite"]);
    expect(visibleProfileTabs(["reponse"], ids, false)).toEqual([
      "identite",
      "chiffre-affaires", // its speeds of work
    ]);
  });
});
