import { describe, expect, it } from "vitest";

import { guideSteps, nextStep, stepFromQuery } from "@/lib/guide";
import type { Bid, DossierProgress, QuoteState } from "@/lib/types";

const NONE: DossierProgress = {
  dce_ready: false,
  analysis_ready: false,
  memoir_ready: false,
  documents_ready: false,
  exported: false,
  blocking_points: 0,
  to_fill: 0,
  to_confirm: 0,
  price_files: 0,
  prices_ready: false,
};

function bid(progress: Partial<DossierProgress>, over: Partial<Bid> = {}): Bid {
  return {
    id: "b1",
    kind: "tender",
    contact_name: null,
    contact_email: null,
    title: "Nettoyage des bâtiments communaux",
    buyer_name: "Ville de Montbrison",
    reference: null,
    deadline_at: "2026-12-05T11:00:00Z",
    status: "in_progress",
    lot_label: null,
    submitted_amount_cents: null,
    result_rank: null,
    result_notes: null,
    minutes_with_pilao: null,
    minutes_usual: null,
    created_at: "2026-11-20T10:00:00Z",
    progress: { ...NONE, ...progress },
    ...over,
  };
}

const ids = (b: Bid, q?: QuoteState | null) =>
  guideSteps(b, q).map((s) => `${s.id}:${s.state}`);

describe("the steps of a tender", () => {
  it("start at the DCE, without « Prix » while no price file is known", () => {
    expect(ids(bid({}))).toEqual([
      "dce:current",
      "analyse:todo",
      "remplir:todo",
      "memoire:todo",
      "documents:todo",
      "export:todo",
    ]);
  });

  it("show « Prix » once the DCE holds a price file", () => {
    const b = bid({ dce_ready: true, analysis_ready: true, price_files: 1 });
    expect(ids(b)).toEqual([
      "dce:done",
      "analyse:done",
      "remplir:done",
      "memoire:current",
      "prix:todo",
      "documents:todo",
      "export:todo",
    ]);
  });

  it("open « À remplir » between the analysis and the memoir", () => {
    const b = bid({ dce_ready: true, analysis_ready: true, to_fill: 12 });
    expect(ids(b).slice(1, 4)).toEqual([
      "analyse:done",
      "remplir:current",
      "memoire:todo",
    ]);
    const note = (p: Partial<DossierProgress>) =>
      guideSteps(bid(p)).find((s) => s.id === "remplir")?.note;
    expect(note({})).toBe("à venir");
    expect(note({ analysis_ready: true, to_fill: 12 })).toBe("12 à compléter");
    expect(note({ analysis_ready: true, to_confirm: 2 })).toBe("2 à confirmer");
    expect(note({ analysis_ready: true })).toBe("rempli");
  });

  it("come back to it when the drafted memoir asks something", () => {
    const drafted = {
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
    };
    expect(ids(bid({ ...drafted, to_fill: 3 })).slice(2, 4)).toEqual([
      "remplir:current",
      "memoire:done",
    ]);
    expect(ids(bid({ ...drafted, to_confirm: 1 }))[2]).toBe("remplir:current");
    expect(ids(bid(drafted))[2]).toBe("remplir:done");
  });

  it("say the analysis is to launch once the DCE is read (it waits for the go)", () => {
    expect(guideSteps(bid({ dce_ready: true }))[1]).toMatchObject({
      id: "analyse",
      note: "à lancer",
    });
    expect(guideSteps(bid({}))[1].note).toBe("à venir");
  });

  it("flag the analysis when it found a blocking point", () => {
    const b = bid({
      dce_ready: true,
      analysis_ready: true,
      blocking_points: 2,
    });
    expect(guideSteps(b).find((s) => s.id === "analyse")).toMatchObject({
      state: "done",
      alert: true,
      note: "2 points bloquants",
    });
  });

  it("name the last step « Envoi », done once the offer is deposited", () => {
    const all = {
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
      documents_ready: true,
      exported: true,
    };
    expect(guideSteps(bid(all)).at(-1)).toMatchObject({
      label: "Envoi",
      state: "current",
      note: "à déposer",
    });
    const sent = guideSteps(bid(all, { status: "submitted" }));
    expect(sent.every((s) => s.state === "done")).toBe(true);
  });
});

describe("the next step of a tender", () => {
  it("asks for the DCE first", () => {
    expect(nextStep(bid({}))).toMatchObject({
      id: "dce",
      index: 1,
      total: 6,
      title: "Récupérer le DCE",
      action: "Récupérer le DCE",
    });
  });

  it("says when the analysis waits for credits or failed", () => {
    const b = bid({ dce_ready: true });
    expect(nextStep(b, null, null, "waiting_credits")).toMatchObject({
      id: "analyse",
      title: "Lancer l'analyse du DCE",
      action: "Ouvrir l'analyse",
    });
    expect(nextStep(b, null, null, "error")).toMatchObject({
      id: "analyse",
      title: "Relancer l'analyse du DCE",
      action: "Ouvrir l'analyse",
    });
    expect(nextStep(b, null, null, "processing")).toMatchObject({
      title: "Lire l'analyse du DCE",
    });
    // deposited by hand (23/11): the analysis waits for the go, pieces can be added first
    expect(nextStep(b, null, null, "none")).toMatchObject({
      id: "dce",
      index: 2,
      title: "Lancer l'analyse du DCE",
      action: "Vérifier les pièces",
    });
  });

  it("asks to fill what is missing before the memoir, without blocking it", () => {
    const b = bid({ dce_ready: true, analysis_ready: true, to_fill: 12 });
    expect(nextStep(b)).toMatchObject({
      id: "remplir",
      index: 3,
      total: 6,
      title: "Remplir 12 informations",
      action: "Remplir maintenant",
      anchor: "a-remplir",
      other: { id: "memoire", label: "Rédiger le mémoire sans attendre" },
    });
  });

  it("asks for what the memoir misses by its number, then what to confirm", () => {
    const drafted = {
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
      price_files: 1,
    };
    const next = nextStep(bid({ ...drafted, to_fill: 1, to_confirm: 2 }));
    expect(next).toMatchObject({
      id: "remplir",
      index: 3,
      total: 7,
      title: "Compléter 1 information pour le mémoire",
      action: "Compléter maintenant",
      anchor: "a-remplir",
    });
    expect(next.other).toBeUndefined();
    expect(nextStep(bid({ ...drafted, to_confirm: 2 }))).toMatchObject({
      id: "remplir",
      title: "Confirmer 2 réponses",
      action: "Confirmer maintenant",
    });
  });

  it("asks to fill the price file before the documents", () => {
    const b = bid({
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
      price_files: 1,
    });
    expect(nextStep(b)).toMatchObject({
      id: "prix",
      title: "Remplir le bordereau de prix",
    });
  });

  it("reminds that Pilao never deposits the offer, with the platform and the deadline", () => {
    const b = bid({
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
      documents_ready: true,
    });
    const next = nextStep(b, null, "PLACE");
    expect(next).toMatchObject({
      id: "export",
      title: "Télécharger le dossier complet",
    });
    expect(next.text).toContain(
      "déposez-le vous-même sur PLACE avant le 5 décembre 2026",
    );
    expect(next.text).toContain("Pilao ne dépose jamais à votre place");
  });

  it("asks to confirm the deposit once the dossier is exported", () => {
    const b = bid({
      dce_ready: true,
      analysis_ready: true,
      memoir_ready: true,
      documents_ready: true,
      exported: true,
    });
    expect(nextStep(b)).toMatchObject({
      id: "export",
      title: "Déposer votre offre",
      action: "J'ai déposé mon offre",
      deposit: true,
    });
  });

  it("asks for the result after the deposit, and says when the dossier is over", () => {
    const done = { dce_ready: true, analysis_ready: true, memoir_ready: true };
    expect(nextStep(bid(done, { status: "submitted" }))).toMatchObject({
      title: "Noter le résultat",
      action: "Indiquer le résultat",
      result: true, // the card asks « gagné » or « perdu » in one click
    });
    // deposited without Pilao's documents: nothing is pushed as « current » any more
    expect(ids(bid(done, { status: "submitted" }))).not.toContain(
      "documents:current",
    );
    expect(nextStep(bid(done, { status: "won" }))).toMatchObject({
      title: "Marché gagné",
      action: null,
    });
    expect(nextStep(bid({}, { status: "dropped" }))).toMatchObject({
      title: "Réponse abandonnée",
      action: null,
    });
  });
});

describe("a consultation", () => {
  const consult = (p: Partial<DossierProgress>, over: Partial<Bid> = {}) =>
    bid(p, { kind: "consultation", ...over });
  const quote = (over: Partial<QuoteState>): QuoteState => ({
    quote: null,
    blocking: null,
    cctp: true,
    ...over,
  });

  it("has its three light steps", () => {
    expect(ids(consult({}), null)).toEqual([
      "dce:current",
      "prix:todo",
      "devis:todo",
    ]);
    expect(guideSteps(consult({}), null).map((s) => s.label)).toEqual([
      "Documents reçus",
      "Prix",
      "Devis",
    ]);
  });

  it("passes the server's reason when prices are missing", () => {
    const q = quote({
      blocking: "Il reste 2 prix à saisir dans l'onglet Prix.",
    });
    expect(nextStep(consult({ dce_ready: true }), q)).toMatchObject({
      id: "prix",
      title: "Remplir le fichier de prix",
      text: "Il reste 2 prix à saisir.",
    });
  });

  it("asks to prepare, then to send the quote", () => {
    expect(nextStep(consult({ dce_ready: true }), quote({}))).toMatchObject({
      id: "devis",
      title: "Préparer le devis",
    });
    const ready = quote({
      quote: { status: "ready", number: "D-2026-0001" } as QuoteState["quote"],
    });
    expect(nextStep(consult({ dce_ready: true }), ready)).toMatchObject({
      id: "devis",
      title: "Relire puis envoyer le devis",
      deposit: true,
    });
  });
});

describe("a lump-sum quote (30/11)", () => {
  it("goes on without documents nor price file once the quote is made", () => {
    const b = bid({}, { kind: "consultation" });
    const lump: QuoteState = {
      quote: { status: "ready", number: "EG-2026-119" } as QuoteState["quote"],
      blocking: null,
      cctp: false,
      price_file: false,
    };
    expect(ids(b, lump)).toEqual(["dce:done", "prix:done", "devis:current"]);
    expect(guideSteps(b, lump)[0].note).toBe("aucun (forfait)");
    expect(nextStep(b, lump)).toMatchObject({
      id: "devis",
      title: "Relire puis envoyer le devis",
    });
  });
});

describe("the step opened from the address (?onglet=…)", () => {
  it("opens a step the dossier has, nothing otherwise", () => {
    const steps = guideSteps(bid({ dce_ready: true }));
    expect(stepFromQuery("analyse", steps)).toBe("analyse");
    expect(stepFromQuery("prix", steps)).toBeNull(); // no price file in this DCE
    expect(stepFromQuery("apercu", steps)).toBeNull(); // the old overview is the page itself
    expect(stepFromQuery("", steps)).toBeNull();
    expect(stepFromQuery(null, steps)).toBeNull();
    const consult = guideSteps(bid({}, { kind: "consultation" }), null);
    expect(stepFromQuery("devis", consult)).toBe("devis");
    expect(stepFromQuery("memoire", consult)).toBeNull();
  });
});

describe("a dossier for an account without the prices (ADR-066)", () => {
  const ready = {
    dce_ready: true,
    analysis_ready: true,
    memoir_ready: true,
    documents_ready: true,
    price_files: 1,
  };

  it("has no « Prix » step, and says at the end when the bordereau is not filled", () => {
    const b = bid(ready);
    expect(guideSteps(b, null, false).map((s) => s.id)).toEqual([
      "dce",
      "analyse",
      "remplir",
      "memoire",
      "documents",
      "export",
    ]);
    const next = nextStep(b, null, null, "ready", false);
    expect(next).toMatchObject({ id: "export", index: 6, total: 6 });
    expect(next.text).toContain("Le bordereau de prix n'est pas rempli");
    const filled = bid({ ...ready, prices_ready: true });
    expect(nextStep(filled, null, null, "ready", false).text).not.toContain(
      "bordereau",
    );
  });

  it("keeps the received documents of a consultation, the quote is for another account", () => {
    const b = bid({}, { kind: "consultation" });
    expect(guideSteps(b, null, false).map((s) => s.id)).toEqual(["dce"]);
    expect(nextStep(b, null, null, null, false)).toMatchObject({
      id: "dce",
      index: 1,
      total: 1,
    });
    const received = bid({ dce_ready: true }, { kind: "consultation" });
    expect(nextStep(received, null, null, null, false)).toMatchObject({
      id: null,
      title: "Devis à préparer",
      elsewhere: true,
    });
    const sent = bid({}, { kind: "consultation", status: "submitted" });
    expect(nextStep(sent, null, null, null, false)).toMatchObject({
      result: true,
    });
  });
});
