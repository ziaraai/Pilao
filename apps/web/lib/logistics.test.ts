import { describe, expect, it } from "vitest";

import {
  byStorage,
  consumables,
  expectedText,
  groupPicks,
  MOVE_LABELS,
  ORDER_FILTERS,
  ORDER_STATUS_LABELS,
  orderActions,
  orderStateLabel,
  partsText,
  pickDayLabel,
  pickLoadPath,
  qtyInput,
  quantityText,
  receiveAll,
  RHYTHM_LABELS,
  STOCK_FILTERS,
  ordersPath,
  stockFilterOf,
} from "./logistics";

const order = (fields: Record<string, unknown>) =>
  ({
    status: "ordered",
    expected_on: null,
    closed_short: false,
    ...fields,
  }) as Parameters<typeof expectedText>[0];

const NONE = { q: "", from: "", to: "" };

describe("logistics", () => {
  it("writes a quantity the French way, without « ,00 »", () => {
    expect(quantityText("2.50", "bidon")).toBe("2,5 bidon");
    expect(quantityText("12.00", "u")).toBe("12 u");
    expect(quantityText("-1.00", "pièce")).toBe("-1 pièce");
    expect(quantityText("0.25", "l")).toBe("0,25 l");
  });

  it("reads a typed quantity", () => {
    expect(qtyInput("2,5")).toBe("2.5");
    expect(qtyInput(" 12 ")).toBe("12");
    expect(qtyInput("")).toBeNull();
    expect(qtyInput("abc")).toBe("invalid");
    expect(qtyInput("-3", { signed: true })).toBe("-3");
    expect(qtyInput("-3")).toBe("invalid");
  });

  it("names the moves, the states and the rhythms", () => {
    expect(MOVE_LABELS.received).toBe("Reçu");
    expect(MOVE_LABELS.count).toBe("Inventaire");
    expect(MOVE_LABELS.adjust).toBe("Correction");
    expect(ORDER_STATUS_LABELS).toEqual({
      draft: "Brouillon",
      ordered: "Commandée",
      partial: "Livrée en partie",
      received: "Livrée",
      cancelled: "Annulée",
    });
    expect(RHYTHM_LABELS.week).toBe("au 1er passage de la semaine");
  });

  it("says an order closed short", () => {
    expect(orderStateLabel(order({ status: "received" }))).toBe("Livrée");
    expect(
      orderStateLabel(order({ status: "received", closed_short: true })),
    ).toBe("Livrée, reste non livré");
  });

  it("says when an order is expected", () => {
    const today = "2026-12-21";
    expect(expectedText(order({ expected_on: "2026-12-24" }), today)).toBe(
      "dans 3 jours",
    );
    expect(expectedText(order({ expected_on: "2026-12-22" }), today)).toBe(
      "demain",
    );
    expect(expectedText(order({ expected_on: today }), today)).toBe(
      "aujourd'hui",
    );
    expect(expectedText(order({ expected_on: "2026-12-19" }), today)).toBe(
      "2 jours de retard",
    );
    expect(expectedText(order({ expected_on: "2026-12-20" }), today)).toBe(
      "1 jour de retard",
    );
    expect(
      expectedText(
        order({ status: "received", expected_on: "2026-12-01" }),
        today,
      ),
    ).toBe("livrée");
    expect(expectedText(order({ expected_on: null }), today)).toBe("—");
  });

  it("asks for the orders of a tab, a search or a period", () => {
    expect(ordersPath({ filter: "livrees", ...NONE, q: "gants" })).toBe(
      "/crm/orders?status=received&q=gants",
    );
    expect(ordersPath({ filter: "toutes", ...NONE })).toBe("/crm/orders");
  });

  it("maps the stock filters to French addresses", () => {
    expect(STOCK_FILTERS.map((f) => f.label)).toEqual([
      "Tout",
      "À commander",
      "À compter",
      "Matériel",
      "Archivés",
    ]);
    expect(stockFilterOf("compter")).toBe("count");
    expect(stockFilterOf("materiel")).toBe("equipment");
    expect(stockFilterOf(null)).toBe("all");
    expect(stockFilterOf("n'importe")).toBe("all");
  });

  it("walks the depot in the natural order of the storages", () => {
    const items = [
      { name: "Gants", storage: "A10" },
      { name: "Seau", storage: null },
      { name: "Sacs", storage: "a2" },
      { name: "Savon", storage: "B1" },
      { name: "Éponges", storage: "A2" },
    ];
    expect(byStorage(items).map((i) => i.name)).toEqual([
      "Éponges",
      "Sacs",
      "Gants",
      "Savon",
      "Seau",
    ]);
  });

  it("receives what is left on each line, and only there", () => {
    const lines = [
      { id: "a", quantity: "10.00", received_qty: "4.00" },
      { id: "b", quantity: "3.00", received_qty: "3.00" },
      { id: "c", quantity: "2.50", received_qty: "0.00" },
    ];
    expect(receiveAll({ lines })).toEqual([
      { line_id: "a", quantity: "6.00" },
      { line_id: "c", quantity: "2.50" },
    ]);
  });

  it("says for whom the quantities are", () => {
    const part = (client_name: string, quantity: string) => ({
      visit_id: client_name,
      client_name,
      start_time: "08:00:00",
      quantity,
    });
    expect(partsText([part("Les Pins", "2.00"), part("Mairie", "1.00")])).toBe(
      "2 pour Les Pins, 1 pour Mairie",
    );
    expect(
      partsText([part("Les Pins", "1.50"), part("Les Pins", "1.00")]),
    ).toBe("2,5 pour Les Pins");
    expect(partsText([])).toBe("");
  });

  it("names the days of the week to load", () => {
    expect(pickDayLabel("2026-12-21", "2026-12-21")).toBe("Aujourd'hui");
    expect(pickDayLabel("2026-12-22", "2026-12-21")).toBe("mar. 22");
    expect(pickDayLabel("2026-12-27", "2026-12-21")).toBe("dim. 27");
  });

  it("splits the agent's lines into equipment then products, order kept", () => {
    const line = (name: string, kind: "product" | "equipment") => ({
      name,
      kind,
    });
    const lines = [
      line("Savon", "product"),
      line("Aspirateur", "equipment"),
      line("Gants", "product"),
      line("Escabeau", "equipment"),
    ];
    const { equipment, products } = groupPicks(lines);
    expect(equipment.map((l) => l.name)).toEqual(["Aspirateur", "Escabeau"]);
    expect(products.map((l) => l.name)).toEqual(["Savon", "Gants"]);
    expect(groupPicks([])).toEqual({ equipment: [], products: [] });
  });
});

describe("consumables", () => {
  it("leaves the equipment out: a machine is never noted as used", () => {
    const items = [
      { id: "1", name: "Aspirateur", kind: "equipment" as const },
      { id: "2", name: "Savon 5 l", kind: "product" as const },
    ];
    expect(consumables(items).map((p) => p.name)).toEqual(["Savon 5 l"]);
  });
});

describe("pickLoadPath", () => {
  it("sends the agent the page shows, so the answer stays on that agent", () => {
    expect(pickLoadPath("")).toBe("/crm/picks/load");
    expect(pickLoadPath("a-1")).toBe("/crm/picks/load?agent_id=a-1");
  });
});

describe("orders", () => {
  it("opens on the orders under way", () => {
    expect(ORDER_FILTERS[0].id).toBe("en-cours");
    expect(ordersPath({ filter: "en-cours", ...NONE })).toBe(
      "/crm/orders?status=open",
    );
    expect(ordersPath({ filter: "toutes", ...NONE })).toBe("/crm/orders");
  });

  it("offers on an order what its state allows", () => {
    const placed = {
      status: "ordered",
      sent_at: null,
      file_status: "ready",
      lines: [{ received_qty: "0.00" }],
    } as const;
    const with_ = (fields: object) =>
      orderActions({ ...placed, lines: [...placed.lines], ...fields });
    expect(with_({ status: "draft", file_status: "none" })).toEqual([
      "edit",
      "delete",
    ]);
    expect(with_({})).toEqual(["see", "send", "other", "receive", "cancel"]);
    expect(with_({ sent_at: "2026-12-28", file_status: "making" })).toEqual([
      "receive",
      "cancel",
    ]);
    expect(
      with_({
        status: "partial",
        sent_at: "2026-12-28",
        lines: [{ received_qty: "2.00" }],
      }),
    ).toEqual(["see", "receive", "close"]);
    expect(with_({ status: "received", sent_at: "2026-12-28" })).toEqual([
      "see",
    ]);
    expect(with_({ status: "cancelled" })).toEqual(["see"]);
  });
});
