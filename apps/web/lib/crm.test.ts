import { describe, expect, it } from "vitest";

import {
  BILLING_LABELS,
  CLIENT_FILTERS,
  CONTRACT_FILTERS,
  CONTRACT_FLAG_LABELS,
  CONTRACT_STATUS_LABELS,
  contractActions,
  contractsPath,
  frequencyText,
  KIND_LABELS,
  LOST_REASONS,
  validUntilText,
  QUOTE_FILTERS,
  QUOTE_FLAG_LABELS,
  STAGE_LABELS,
  clientsPath,
  filterQuery,
  historyLabel,
  marginText,
  percent,
  quoteActions,
  quotesPath,
  searchKind,
} from "./crm";

const NONE = { q: "", from: "", to: "" };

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
      "Archivés",
    ]);
  });

  it("turns a filter into the query of the list", () => {
    expect(filterQuery("avec-contrat")).toEqual({ with_contract: "true" });
    expect(filterQuery("particuliers")).toEqual({ kind: "individual" });
    expect(filterQuery("publics")).toEqual({ kind: "public" });
    expect(filterQuery("archives")).toEqual({ archived: "true" });
    expect(filterQuery("tous")).toEqual({});
    expect(filterQuery("n'importe quoi")).toEqual({});
  });

  it("builds the address of the list", () => {
    expect(clientsPath({ filter: "tous", q: "" })).toBe("/crm/clients");
    expect(clientsPath({ filter: "entreprises", q: " Tilleuls " })).toBe(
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
      "en-cours",
      "brouillons",
      "envoyes",
      "acceptes",
      "perdus",
      "tous",
    ]);
    expect(quotesPath({ filter: "en-cours", ...NONE })).toBe(
      "/crm/quotes?stage=open",
    );
    expect(quotesPath({ filter: "tous", ...NONE })).toBe("/crm/quotes");
    expect(
      quotesPath({
        filter: "envoyes",
        q: "vitres",
        from: "2026-12-01",
        to: "",
      }),
    ).toBe("/crm/quotes?stage=sent&q=vitres&from=2026-12-01");
    expect(quotesPath({ filter: "inconnu", ...NONE })).toBe("/crm/quotes");
  });

  it("offers on a quote what its stage allows", () => {
    const quote = {
      stage: "draft",
      status: "ready",
      has_pdf: true,
      bid_id: null,
    } as const;
    expect(quoteActions(quote)).toEqual([
      "see",
      "send",
      "mark_sent",
      "accept",
      "lose",
      "copy",
      "delete",
    ]);
    // its document is still being made: nothing to see nor to send
    expect(
      quoteActions({ ...quote, status: "drafting", has_pdf: false }),
    ).toEqual(["accept", "lose", "copy", "delete"]);
    expect(quoteActions({ ...quote, stage: "sent" })).toEqual([
      "see",
      "send",
      "accept",
      "lose",
      "copy",
      "redraft",
    ]);
    // sent or signed: never deleted
    expect(quoteActions({ ...quote, stage: "accepted" })).toEqual([
      "see",
      "contract",
      "project",
      "copy",
      "redraft",
    ]);
    expect(quoteActions({ ...quote, stage: "lost" })).toEqual([
      "see",
      "copy",
      "redraft",
    ]);
    // a consultation's quote is copied and deleted in its dossier
    expect(quoteActions({ ...quote, bid_id: "b" })).toEqual([
      "see",
      "send",
      "mark_sent",
      "accept",
      "lose",
    ]);
  });
});

describe("crm contracts", () => {
  it("says how often the work is done", () => {
    expect(frequencyText(3, "week", null)).toBe("3 passages par semaine");
    expect(frequencyText(1, "month", null)).toBe("1 passage par mois");
    expect(frequencyText(null, null, "à la demande")).toBe("à la demande");
    expect(frequencyText(2, "year", "vitrerie")).toBe(
      "2 passages par an · vitrerie",
    );
    expect(frequencyText(null, null, null)).toBe("—");
  });

  it("names the states, the flags and the billing", () => {
    expect(CONTRACT_STATUS_LABELS.active).toBe("Actif");
    expect(CONTRACT_STATUS_LABELS.paused).toBe("En pause");
    expect(CONTRACT_STATUS_LABELS.stopped).toBe("Arrêté");
    expect(CONTRACT_FLAG_LABELS.notice_soon).toBe("Préavis proche");
    expect(CONTRACT_FLAG_LABELS.renewal_soon).toBe("Échéance proche");
    expect(BILLING_LABELS.monthly).toBe("Mensuelle");
  });

  it("filters the list of contracts by state, the active ones first", () => {
    expect(CONTRACT_FILTERS.map((f) => f.label)).toEqual([
      "Actifs",
      "En pause",
      "Arrêtés",
      "Tous",
    ]);
    expect(contractsPath({ filter: "actifs", q: "" })).toBe(
      "/crm/contracts?status=active",
    );
    expect(contractsPath({ filter: "tous", q: "parc" })).toBe(
      "/crm/contracts?q=parc",
    );
  });

  it("offers on a contract what its state allows", () => {
    expect(contractActions("active")).toEqual([
      "edit",
      "pause",
      "stop",
      "delete",
    ]);
    expect(contractActions("paused")).toEqual([
      "edit",
      "resume",
      "stop",
      "delete",
    ]);
    expect(contractActions("stopped")).toEqual(["edit", "resume", "delete"]);
  });
});

describe("crm quote validity", () => {
  it("says how long a quote is valid", () => {
    expect(validUntilText("2027-02-12", "2027-02-07")).toBe(
      "valable jusqu'au 12/02/2027 (dans 5 jours)",
    );
    expect(validUntilText("2027-02-08", "2027-02-07")).toBe(
      "valable jusqu'au 08/02/2027 (demain)",
    );
    expect(validUntilText("2027-02-07", "2027-02-07")).toBe(
      "valable jusqu'au 07/02/2027 (aujourd'hui)",
    );
    expect(validUntilText("2027-02-04", "2027-02-07")).toBe(
      "expiré depuis le 04/02/2027",
    );
    expect(validUntilText(null, "2027-02-07")).toBe("");
  });
});
