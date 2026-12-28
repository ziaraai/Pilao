/**
 * The CRM's logistics (lot 4, ADR-061) as the screens see it: the stock, the orders to the
 * suppliers and the lists « à emporter ». Quantities come from the API as "12.00"; the screen
 * writes them the French way without « ,00 ».
 */
import { apiAddress, type ListFilters } from "@/lib/list-filters";
import type {
  CrmOrder,
  CrmOrderLine,
  MoveKind,
  OrderStatus,
  ProductKind,
  PickSource,
  Rhythm,
  StockFilter,
  StockState,
} from "@/lib/types";
import { weekdayOf } from "@/lib/crm-execution";
import type { Tone } from "@/lib/labels";

/** "2.50" → « 2,5 », "12.00" → « 12 », "-1.00" → « -1 ». */
export function qtyText(quantity: string): string {
  const n = Number(quantity);
  if (!Number.isFinite(n)) return quantity;
  return n
    .toLocaleString("fr-FR", { maximumFractionDigits: 2 })
    .replace(/\s/g, " ")
    .replace("−", "-");
}

/** « 2,5 bidon », « 12 u »: the unit as the company typed it. */
export function quantityText(quantity: string, unit: string): string {
  return `${qtyText(quantity)} ${unit}`.trim();
}

/** A typed quantity: « 2,5 » → "2.5"; null when empty, "invalid" when unreadable (or
 * negative without ``signed``). */
export function qtyInput(
  text: string,
  { signed = false }: { signed?: boolean } = {},
): string | null | "invalid" {
  const t = text.trim().replace(/\s+/g, "").replace(",", ".");
  if (t === "") return null;
  const re = signed ? /^-?\d{1,7}(\.\d{1,2})?$/ : /^\d{1,7}(\.\d{1,2})?$/;
  if (!re.test(t)) return "invalid";
  return String(Number(t));
}

/** The text an input starts with: « 2,5 » for "2.50", empty for null. */
export function qtyField(quantity: string | null): string {
  return quantity == null ? "" : qtyText(quantity).replace(/\s/g, "");
}

export const MOVE_LABELS: Record<MoveKind, string> = {
  received: "Reçu",
  loaded: "Chargé",
  returned: "Rapporté",
  count: "Inventaire",
  adjust: "Correction",
};

export const STOCK_STATE_LABELS: Record<StockState, string> = {
  ok: "",
  to_order: "À commander",
  to_count: "À compter",
};

export function stockStateTone(state: StockState): Tone {
  return state === "to_count"
    ? "danger"
    : state === "to_order"
      ? "warning"
      : "neutral";
}

export const STOCK_FILTERS: {
  id: string;
  label: string;
  key: StockFilter;
}[] = [
  { id: "tout", label: "Tout", key: "all" },
  { id: "commander", label: "À commander", key: "order" },
  { id: "compter", label: "À compter", key: "count" },
  { id: "materiel", label: "Matériel", key: "equipment" },
  { id: "archives", label: "Archivés", key: "archived" },
];

/** The API's filter for a tab (an unknown one: everything). */
export function stockFilterOf(id: string | null): StockFilter {
  return STOCK_FILTERS.find((f) => f.id === id)?.key ?? "all";
}

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
  draft: "Brouillon",
  ordered: "Commandée",
  partial: "Livrée en partie",
  received: "Livrée",
  cancelled: "Annulée",
};

export function orderStateLabel(
  o: Pick<CrmOrder, "status" | "closed_short">,
): string {
  return o.status === "received" && o.closed_short
    ? "Livrée, reste non livré"
    : ORDER_STATUS_LABELS[o.status];
}

export function orderTone(o: Pick<CrmOrder, "status" | "late">): Tone {
  if (o.late) return "danger";
  const tones: Record<OrderStatus, Tone> = {
    draft: "neutral",
    ordered: "info",
    partial: "warning",
    received: "ok",
    cancelled: "neutral",
  };
  return tones[o.status];
}

function daysBetween(from: string, to: string): number {
  const a = Date.UTC(
    +from.slice(0, 4),
    +from.slice(5, 7) - 1,
    +from.slice(8, 10),
  );
  const b = Date.UTC(+to.slice(0, 4), +to.slice(5, 7) - 1, +to.slice(8, 10));
  return Math.round((b - a) / 86_400_000);
}

/** « dans 3 jours », « demain », « aujourd'hui », « 2 jours de retard », « livrée », « — ». */
export function expectedText(
  o: Pick<CrmOrder, "status" | "expected_on" | "closed_short">,
  today: string,
): string {
  if (o.status === "received") return "livrée";
  if (o.status === "cancelled" || !o.expected_on) return "—";
  const d = daysBetween(today, o.expected_on);
  if (d === 0) return "aujourd'hui";
  if (d === 1) return "demain";
  if (d > 1) return `dans ${d} jours`;
  return `${-d} jour${d < -1 ? "s" : ""} de retard`;
}

/** The first tab is the one the list opens on: what is over leaves it by itself (ADR-103). */
export const ORDER_FILTERS: {
  id: string;
  label: string;
  status: OrderStatus | "open" | null;
}[] = [
  { id: "en-cours", label: "En cours", status: "open" },
  { id: "brouillons", label: "Brouillons", status: "draft" },
  { id: "commandees", label: "Commandées", status: "ordered" },
  { id: "livrees-en-partie", label: "Livrées en partie", status: "partial" },
  { id: "livrees", label: "Livrées", status: "received" },
  { id: "annulees", label: "Annulées", status: "cancelled" },
  { id: "toutes", label: "Toutes", status: null },
];

export type OrderAction =
  "edit" | "see" | "send" | "other" | "receive" | "close" | "cancel" | "delete";

/** What « ⋯ » offers on an order: once something came, it is closed, no longer cancelled. */
export function orderActions(
  order: Pick<CrmOrder, "status" | "sent_at" | "file_status"> & {
    lines: Pick<CrmOrderLine, "received_qty">[];
  },
): OrderAction[] {
  if (order.status === "draft") return ["edit", "delete"];
  const ready = order.file_status === "ready";
  const open = order.status === "ordered" || order.status === "partial";
  const came = order.lines.some((l) => Number(l.received_qty) > 0);
  const actions: OrderAction[] = [];
  if (ready) actions.push("see");
  if (order.status !== "cancelled" && !order.sent_at) {
    if (ready) actions.push("send");
    actions.push("other");
  }
  if (open) actions.push("receive");
  if (order.status === "partial") actions.push("close");
  if (open && !came) actions.push("cancel");
  return actions;
}

/** The address of the list of orders for its filters (an unknown tab: every order). */
export function ordersPath(f: ListFilters): string {
  const status = ORDER_FILTERS.find((o) => o.id === f.filter)?.status;
  return apiAddress("/crm/orders", status ? { status } : {}, f);
}

export const RHYTHM_LABELS: Record<Rhythm, string> = {
  each: "à chaque passage",
  week: "au 1er passage de la semaine",
  month: "au 1er passage du mois",
};

/** What is left to receive on a line, as a quantity ("0.00" at least). */
export function leftToReceive(line: {
  quantity: string;
  received_qty: string;
}): string {
  return Math.max(0, Number(line.quantity) - Number(line.received_qty)).toFixed(
    2,
  );
}

/** The natural order of the storages (A1, A2, A10, B1…), the articles without one last, then
 * by name: the order the depot is walked in. */
export function byStorage<T extends { storage: string | null; name: string }>(
  items: readonly T[],
): T[] {
  const coll = new Intl.Collator("fr", { numeric: true, sensitivity: "base" });
  return [...items].sort((a, b) => {
    if (!a.storage !== !b.storage) return a.storage ? -1 : 1;
    return (
      coll.compare(a.storage ?? "", b.storage ?? "") ||
      coll.compare(a.name, b.name)
    );
  });
}

/** « Tout reçu »: one entry per line with something left, the remainder as its quantity. */
export function receiveAll(order: {
  lines: { id: string; quantity: string; received_qty: string }[];
}): { line_id: string; quantity: string }[] {
  return order.lines
    .map((line) => ({ line_id: line.id, quantity: leftToReceive(line) }))
    .filter((entry) => Number(entry.quantity) > 0);
}

/** « 2 pour Les Pins, 1 pour Mairie »: a line's quantities by client, in their order. */
export function partsText(
  parts: readonly { client_name: string; quantity: string }[],
): string {
  const sums = new Map<string, number>();
  for (const p of parts)
    sums.set(
      p.client_name,
      (sums.get(p.client_name) ?? 0) + Number(p.quantity),
    );
  return [...sums]
    .map(([client, n]) => `${qtyText(n.toFixed(2))} pour ${client}`)
    .join(", ");
}

const SHORT_DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

/** « Aujourd'hui », else « mar. 22 ». */
export function pickDayLabel(day: string, today: string): string {
  if (day === today) return "Aujourd'hui";
  return `${SHORT_DAYS[weekdayOf(day)]} ${Number(day.slice(8, 10))}`;
}

export const PICK_SOURCE_LABELS: Record<PickSource, string> = {
  item: "liste type",
  added: "ajoutée",
  missing: "manque signalé",
};

/** The agent's lines: equipment first, then products, each in the order received (the depot's). */
export function groupPicks<T extends { kind: ProductKind }>(
  lines: readonly T[],
): { equipment: T[]; products: T[] } {
  return {
    equipment: lines.filter((l) => l.kind === "equipment"),
    products: lines.filter((l) => l.kind !== "equipment"),
  };
}

/** The articles that can be noted as used on a visit: never a machine, which comes back (its
 * cost would land in the margin). */
export function consumables<T extends { kind: ProductKind }>(items: T[]): T[] {
  return items.filter((p) => p.kind !== "equipment");
}

/** Ticking a line of « À emporter »: the agent the page shows goes along, so the answer keeps
 * the page on that agent (none: the whole team). */
export function pickLoadPath(agent: string): string {
  return agent
    ? `/crm/picks/load?${new URLSearchParams({ agent_id: agent })}`
    : "/crm/picks/load";
}
