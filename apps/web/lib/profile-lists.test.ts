import { describe, expect, it } from "vitest";

import { formatCents } from "./format";
import {
  EQUIPMENT_COLUMNS,
  HUMAN_RESOURCE_COLUMNS,
  PERSON_COLUMNS,
  REFERENCE_COLUMNS,
} from "./profile-columns";
import {
  detailsOf,
  draftOf,
  fieldsFor,
  heldElsewhere,
  payloadOf,
  unreadable,
} from "./profile-lists";

const columns = [
  { key: "qualification", label: "Qualification" },
  { key: "count", label: "Nombre", type: "number" as const },
  { key: "description", label: "Précisions" },
];

describe("a line of the profile lists, edited in place", () => {
  it("fills the fields with what the line holds", () => {
    expect(
      draftOf(
        {
          id: "x",
          qualification: "NS ENVERENEMENT",
          count: 16,
          description: null,
        },
        columns,
      ),
    ).toEqual({
      qualification: "NS ENVERENEMENT",
      count: "16",
      description: "",
    });
  });

  it("sends what was typed: trimmed, numbers as numbers, empty as nothing", () => {
    expect(
      payloadOf(
        {
          qualification: "  Agent d'environnement ",
          count: "16",
          description: " ",
        },
        columns,
      ),
    ).toEqual({
      qualification: "Agent d'environnement",
      count: 16,
      description: null,
    });
  });
});

describe("a reference, edited in the form", () => {
  const ref = {
    id: "r",
    client_name: "Ville de Lyon",
    client_type: "public",
    title: "Nettoyage des écoles",
    location: "Lyon",
    department: "69",
    amount_cents: 12500050,
    year: 2024,
    surface_m2: 4200,
    sector: "Scolaire",
    contact: "Mme Roy, 04 72 00 00 00",
    citation: "yes",
    cpv_codes: ["90911200"],
  };

  it("shows the amount as typed by a French user, and sends back the same values", () => {
    const draft = draftOf(ref, REFERENCE_COLUMNS);
    expect(draft.amount_cents).toBe("125000,50");
    const { id, cpv_codes, ...typed } = ref;
    expect(id && cpv_codes).toBeTruthy(); // what the form does not show is not sent
    expect(payloadOf(draft, REFERENCE_COLUMNS)).toEqual(typed);
  });

  it("says which amount it cannot read", () => {
    const draft = {
      ...draftOf(ref, REFERENCE_COLUMNS),
      amount_cents: "beaucoup",
    };
    expect(unreadable(draft, REFERENCE_COLUMNS)).toBe(
      "Montant (€ HT) : écrivez un montant, par exemple 85 000.",
    );
    expect(unreadable(draftOf(ref, REFERENCE_COLUMNS), REFERENCE_COLUMNS)).toBe(
      null,
    );
  });

  it("says which obligatory field is empty", () => {
    const draft = { name: "Ana Silva", role: "" };
    expect(unreadable(draft, PERSON_COLUMNS)).toBe(
      "Rôle : choisissez une réponse.",
    );
    expect(unreadable({ name: " " }, PERSON_COLUMNS)).toBe(
      "Prénom et nom : à remplir.",
    );
  });

  it("has no amount for an account that does not see the prices", () => {
    const shown = fieldsFor(REFERENCE_COLUMNS, { prices: false });
    expect(shown.map((c) => c.key)).not.toContain("amount_cents");
    expect(payloadOf(draftOf(ref, shown), shown)).not.toHaveProperty(
      "amount_cents",
    );
  });

  it("is told in one line", () => {
    expect(detailsOf(ref, REFERENCE_COLUMNS)).toEqual([
      "client public",
      "Lyon",
      "69",
      "2024",
      `${formatCents(12500050)} HT`,
      "4\u202f200 m²",
      "Scolaire",
      "contact : Mme Roy, 04 72 00 00 00",
    ]);
  });
});

describe("a line of the profile, told in one line", () => {
  it("says what a buyer asks about a machine", () => {
    expect(
      detailsOf(
        {
          name: "Autolaveuse",
          quantity: 2,
          category: "Autolaveuse",
          brand: "Nilfisk",
          model: "SC351",
          noise_db: 68,
          last_check_on: "2026-03-12",
          ownership: "rented",
        },
        EQUIPMENT_COLUMNS,
      ),
    ).toEqual([
      "× 2",
      "Autolaveuse",
      "Nilfisk",
      "SC351",
      "68 dB(A)",
      "vérifié le 12 mars 2026",
      "en location",
    ]);
  });

  it("says nothing of what is not given, and keeps a zero", () => {
    expect(
      detailsOf(
        { name: "Ana Silva", role: "deputy", years_total: 0, agreed: false },
        PERSON_COLUMNS,
      ),
    ).toEqual(["Suppléant", "0 an d'expérience"]);
  });

  it("turns a ticked box and a choice into what the server reads", () => {
    const columns = PERSON_COLUMNS.filter((c) =>
      ["role", "agreed", "years_total"].includes(c.key),
    );
    expect(
      payloadOf({ role: "deputy", agreed: "yes", years_total: "" }, columns),
    ).toEqual({ role: "deputy", agreed: true, years_total: null });
    expect(draftOf({ role: "deputy", agreed: false }, columns).agreed).toBe("");
  });
});

describe("a line that comes from the CRM", () => {
  it("is changed where it lives: the stock, or the team", () => {
    expect(heldElsewhere({ origin: "stock" }, true)).toEqual({
      label: "Stock",
      href: "/crm/stock",
      change: "Changer dans le stock",
      fields: "all",
    });
    const team = heldElsewhere({ origin: "team" }, true);
    expect(team?.href).toBe("/crm/equipe");
    // the team counts the people; their diplomas are still typed here
    expect(
      fieldsFor(HUMAN_RESOURCE_COLUMNS, { prices: true, held: team }).map(
        (c) => c.key,
      ),
    ).toEqual(["description"]);
  });

  it("belongs to the profile again without the CRM", () => {
    expect(heldElsewhere({ origin: "stock" }, false)).toBe(null);
    expect(heldElsewhere({ origin: null }, true)).toBe(null);
    expect(heldElsewhere({}, true)).toBe(null);
  });

  it("only tells where a reference comes from", () => {
    expect(heldElsewhere({ origin: "contract" }, true)).toMatchObject({
      label: "Contrat",
      fields: "none",
    });
  });
});

it("says the same words once: a role and a post", () => {
  expect(
    detailsOf(
      {
        name: "Ana Silva",
        role: "site_manager",
        job_title: "Responsable de chantier",
        years_total: 12,
      },
      PERSON_COLUMNS,
    ),
  ).toEqual(["Responsable de chantier", "12 ans d'expérience"]);
});
