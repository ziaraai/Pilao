/**
 * The CRM's invoices (lot 3, ADR-060) as the screens see them: names, filters and the sums
 * shown while a draft is typed. The server makes the real totals; the same rounding here
 * (half away from zero, to the cent) keeps the screen and the invoice equal.
 */
import type { InvoiceState, PaymentMethod, QuotePart } from "@/lib/types";

export const INVOICE_STATE_LABELS: Record<InvoiceState, string> = {
  draft: "Brouillon",
  issued: "Émise",
  sent: "Envoyée",
  partly_paid: "Payée en partie",
  paid: "Payée",
  cancelled: "Annulée",
};

export const LATE_LABEL = "En retard";

export const INVOICE_FILTERS: { id: string; label: string; filter: string }[] =
  [
    { id: "brouillons", label: "Brouillons", filter: "draft" },
    { id: "a-encaisser", label: "À encaisser", filter: "to_collect" },
    { id: "en-retard", label: "En retard", filter: "late" },
    { id: "payees", label: "Payées", filter: "paid" },
    { id: "toutes", label: "Toutes", filter: "all" },
  ];

/** The address of the list for a filter tab (an unknown one: every invoice) and a search. */
export function invoicesPath(filter: string, q: string): string {
  const wanted = INVOICE_FILTERS.find((f) => f.id === filter)?.filter ?? "all";
  const params = new URLSearchParams({ filter: wanted });
  if (q.trim()) params.set("q", q.trim());
  return `/crm/invoices?${params.toString()}`;
}

export const VAT_OPTIONS: { value: number; label: string }[] = [
  { value: 2000, label: "20 %" },
  { value: 1000, label: "10 %" },
  { value: 550, label: "5,5 %" },
  { value: 210, label: "2,1 %" },
  { value: 0, label: "0 %" },
];

export function vatLabel(bp: number): string {
  return (
    VAT_OPTIONS.find((o) => o.value === bp)?.label ??
    `${(bp / 100).toLocaleString("fr-FR")} %`
  );
}

export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = {
  transfer: "Virement",
  cheque: "Chèque",
  cash: "Espèces",
  card: "Carte",
  direct_debit: "Prélèvement",
};

export const QUOTE_PART_LABELS: Record<QuotePart, string> = {
  advance: "Acompte",
  progress: "Situation",
  balance: "Solde",
};

/** Half away from zero: 2.5 → 3, -2.5 → -3 (the server's ROUND_HALF_UP). */
export function roundHalfUp(x: number): number {
  const rounded = Math.round(Math.abs(x) + 1e-9);
  return x < 0 ? -rounded : rounded;
}

function parseQuantity(text: string): number {
  const value = Number(text.replace(/\s/g, "").replace(",", "."));
  return Number.isFinite(value) ? value : 0;
}

/** A line's total in cents: quantity (« 2,5 » or « 2.5 ») × unit price. */
export function lineTotal(quantity: string, priceCents: number): number {
  if (!quantity.trim()) return 0;
  return roundHalfUp(parseQuantity(quantity) * priceCents);
}

export type DraftLine = {
  quantity: string;
  price_cents: number;
  vat_bp: number;
};

/** The totals of a draft: HT, the VAT of each rate (highest rate first), TTC. */
export function draftTotals(lines: DraftLine[]): {
  ht: number;
  vat: { rate: number; base: number; vat: number }[];
  ttc: number;
} {
  const bases = new Map<number, number>();
  for (const line of lines) {
    const total = lineTotal(line.quantity, line.price_cents);
    bases.set(line.vat_bp, (bases.get(line.vat_bp) ?? 0) + total);
  }
  const vat = [...bases.entries()]
    .sort(([a], [b]) => b - a)
    .map(([rate, base]) => ({
      rate,
      base,
      vat: roundHalfUp((base * rate) / 10000),
    }));
  const ht = vat.reduce((sum, row) => sum + row.base, 0);
  return { ht, vat, ttc: ht + vat.reduce((sum, row) => sum + row.vat, 0) };
}

/** The colour of the « Budget consommé » bar: under 80 % green, up to 100 % amber, over red. */
export function budgetTone(
  bp: number | null,
): "green" | "amber" | "red" | "slate" {
  if (bp == null) return "slate";
  if (bp < 8000) return "green";
  if (bp <= 10000) return "amber";
  return "red";
}

/** « Prochaine facture : … » as typed: the prefix and the next number replace those the server
 * gives (« F-2027-0012 »); what is not valid yet keeps the server's. */
export function nextNumberPreview(
  prefix: string,
  startSeq: string,
  serverNext: string,
): string {
  const [given, year, seq] = serverNext.split("-");
  const p = prefix.trim().toUpperCase();
  const typed = startSeq.trim();
  const n = /^\d{1,6}$/.test(typed) && Number(typed) > 0 ? Number(typed) : null;
  const number = n == null ? seq : String(n).padStart(4, "0");
  return `${/^[A-Z0-9]{1,10}$/.test(p) ? p : given}-${year}-${number}`;
}

/** « 12,5 % » → 1250 basis points; empty → 0; anything else → null. */
export function parsePercent(text: string): number | null {
  const t = text.replace("%", "").replace(/\s/g, "").replace(",", ".");
  if (t === "") return 0;
  if (!/^\d{1,4}(\.\d{1,2})?$/.test(t)) return null;
  return Math.round(Number(t) * 100);
}

export function percentInput(bp: number): string {
  return bp ? (bp / 100).toLocaleString("fr-FR") : "";
}
