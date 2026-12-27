import { afterEach, describe, expect, it, vi } from "vitest";

import { addedErrors, addedFromRows } from "@/lib/consultation";
import { linkApi } from "@/lib/link-api";
import {
  filesProblem,
  kmText,
  needMissing,
  needRows,
  offerPrice,
  ordinal,
  personErrors,
  placeText,
  progressText,
  rowsFromPrepared,
  serviceText,
  sortedScores,
  timeLeft,
  togglePriority,
} from "@/lib/requests";
import type { CompanyRequest, ReceivedOffer, RequestNeed } from "@/lib/types";

const need: RequestNeed = {
  trade: "nettoyage_locaux",
  title: "Nettoyage d'une école",
  postal_code: "42000",
  city: "Saint-Étienne",
  surface_m2: 1200,
  details: ["12 classes"],
  schedule: "Après 18 h",
  starts_on: "2027-03-01",
  services: [
    { label: "Entretien des classes", times: 5, per: "week" },
    { label: "Vitres", times: 2, per: "year" },
    { label: "Remise en état", times: 1, per: "once" },
  ],
  question: { text: "Fournissez-vous les produits ?", choices: [] },
  answer: "Oui",
};

const offer: ReceivedOffer = {
  id: "o1",
  company: "ENG Pro",
  state: "open",
  url: "/d/abc",
  total_ht_cents: 1_200_000,
  total_ttc_cents: 1_440_000,
  monthly_ht_cents: 100_000,
  starts_on: null,
  km: 4,
  message: null,
  is_new: false,
  sent_at: "2026-12-27T10:00:00Z",
  reason: "Le moins cher",
  scores: [
    { key: "price", label: "Prix", score: 100 },
    { key: "experience", label: "Travaux similaires", score: 40 },
    { key: "distance", label: "Distance", score: 90 },
  ],
};
const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, " ");

describe("what matters to the client", () => {
  it("numbers the choices in the order they are touched, three at most", () => {
    let chosen = togglePriority([], "price");
    chosen = togglePriority(chosen, "distance");
    chosen = togglePriority(chosen, "papers");
    expect(chosen).toEqual(["price", "distance", "papers"]);
    expect(togglePriority(chosen, "date")).toEqual(chosen);
    expect(togglePriority(chosen, "price")).toEqual(["distance", "papers"]);
  });

  it("shows the chosen criteria first on a quote", () => {
    expect(
      sortedScores(offer, ["distance", "experience"]).map((s) => s.key),
    ).toEqual(["distance", "experience", "price"]);
    expect(sortedScores(offer, [])).toEqual(offer.scores);
  });
});

describe("the need", () => {
  it("is said in words", () => {
    expect(need.services.map(serviceText)).toEqual([
      "Entretien des classes, 5 fois par semaine",
      "Vitres, 2 fois par an",
      "Remise en état",
    ]);
    expect(placeText(need)).toBe("Saint-Étienne (42000)");
    expect(placeText({ ...need, city: null })).toBeNull();
  });

  it("cannot leave without a trade, a town and a work", () => {
    expect(needMissing(need)).toEqual([]);
    expect(
      needMissing({
        ...need,
        trade: null,
        postal_code: null, // a name alone: many towns share one
        services: [{ label: " ", times: 1, per: "once" }],
      }),
    ).toEqual(["trade", "place", "services"]);
  });

  it("is shown to the company line by line, the empty ones left out", () => {
    const rows = needRows({
      need: { ...need, surface_m2: null },
      trade: "Nettoyage de locaux",
    } as CompanyRequest);
    expect(rows.map((r) => r.label)).toEqual([
      "Métier",
      "Lieu",
      "Travaux",
      "Précisions",
      "Horaires",
      "Début souhaité",
      "Fournissez-vous les produits ?",
    ]);
  });
});

describe("the person", () => {
  const person = {
    kind: "company" as const,
    name: "École Pasteur",
    email: "contact@ecole.fr",
    phone: "",
    address: "",
  };

  it("needs a name and an e-mail; the phone may stay empty", () => {
    expect(personErrors(person)).toEqual({});
    expect(personErrors({ ...person, phone: "04 77 00 00 00" })).toEqual({});
    expect(
      Object.keys(
        personErrors({
          kind: null,
          name: " ",
          email: "ecole.fr",
          phone: "abc",
          address: "",
        }),
      ),
    ).toEqual(["kind", "name", "email", "phone"]);
  });
});

describe("the files", () => {
  const file = (name: string, mb = 1) => ({ name, size: mb * 2 ** 20 });

  it("are five at most, of 10 MB at most", () => {
    expect(filesProblem([file("a.pdf"), file("b.jpg", 10)])).toBeNull();
    expect(filesProblem([file("a.pdf", 11)])).toContain("a.pdf");
    expect(filesProblem([1, 2, 3, 4, 5, 6].map((n) => file(`${n}`)))).toBe(
      "5 fichiers au plus.",
    );
  });
});

describe("the quotes received", () => {
  it("read by the month for a regular work, with the whole quote under it", () => {
    const price = offerPrice(offer, "public");
    expect(plain(price.main)).toBe("1 000,00 €");
    expect(price.unit).toBe("HT par mois en moyenne");
    expect(plain(price.detail)).toBe("Devis : 12 000,00 € HT, 14 400,00 € TTC");
  });

  it("give a private person the amount paid, VAT included", () => {
    expect(plain(offerPrice(offer, "individual").main)).toBe("1 200,00 €");
    const once = { ...offer, monthly_ht_cents: null };
    expect(plain(offerPrice(once, "individual").main)).toBe("14 400,00 €");
    expect(offerPrice(once, "individual").unit).toBe("TTC");
    expect(plain(offerPrice(once, "company").main)).toBe("12 000,00 €");
  });

  it("say how far the answers are", () => {
    const at = (offers: number, asked: number, waiting: number) =>
      progressText({
        offers: Array.from({ length: offers }, () => offer),
        asked,
        waiting,
      });
    expect(at(0, 0, 0)).toContain("Pilao cherche des entreprises");
    expect(at(0, 3, 3)).toBe("3 entreprises préparent leur réponse.");
    expect(at(1, 3, 1)).toBe("1 devis reçu. 1 entreprise prépare sa réponse.");
    expect(at(2, 2, 0)).toBe("2 devis reçus.");
    expect(at(0, 2, 0)).toContain("Pilao en cherche d'autres");
  });
});

describe("the company's answer", () => {
  const lines = [
    {
      label: "Entretien des classes",
      unit: "mois",
      quantity: "12.5",
      price_cents: 98_000,
      source: "Votre devis D-2026-0004",
      to_check: false,
    },
    {
      label: "Vitres",
      unit: "forfait",
      quantity: "2",
      price_cents: null,
      source: null,
      to_check: true,
    },
  ];

  it("starts from the prepared lines, each price with its source", () => {
    const rows = rowsFromPrepared(lines);
    expect(rows[0]).toMatchObject({
      quantity: "12,5",
      note: "Votre devis D-2026-0004",
      check: false,
    });
    expect(rows[1]).toMatchObject({ price: "", check: true });
    expect(rows[1].note).toContain("pas encore de prix");
  });

  it("does not leave with a price missing, and sends no note", () => {
    const rows = rowsFromPrepared(lines);
    expect(addedErrors(rows)).toEqual({ 1: "Donnez votre prix." });
    const sent = addedFromRows([rows[0], { ...rows[1], price: "120" }]);
    expect(sent[1]).toEqual({
      label: "Vitres",
      unit: "forfait",
      quantity: "2",
      price_cents: 12_000,
      option: false,
      keep: false,
    });
  });

  it("counts the time left, then nothing", () => {
    const now = new Date("2026-12-27T10:00:00Z");
    expect(timeLeft("2026-12-30T09:59:00Z", now)).toBe("3 jours");
    expect(timeLeft("2026-12-30T08:00:00Z", now)).toBe("2 jours");
    expect(timeLeft("2026-12-28T10:00:00Z", now)).toBe("24 heures");
    expect(timeLeft("2026-12-27T15:30:00Z", now)).toBe("5 heures");
    expect(timeLeft("2026-12-27T10:20:00Z", now)).toBe("moins d'une heure");
    expect(timeLeft("2026-12-27T09:59:00Z", now)).toBeNull();
    expect([ordinal(1), ordinal(3)]).toEqual(["1er", "3e"]);
    expect([null, 0.4, 7.3].map(kmText)).toEqual([
      null,
      "dans votre ville",
      "à 7\u00a0km",
    ]);
  });
});

describe("a route without an answer's body", () => {
  afterEach(() => vi.unstubAllGlobals());
  const answers = (res: Response) =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => res),
    );

  it("is done on a 204, and a cut on anything else", async () => {
    answers(new Response(null, { status: 204 }));
    await expect(
      linkApi("/client-requests/x", { method: "DELETE" }),
    ).resolves.toBeUndefined();
    answers(new Response("", { status: 200 }));
    await expect(linkApi("/client-requests/x")).rejects.toThrow("réseau");
  });
});
