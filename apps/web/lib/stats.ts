/**
 * The CRM's statistics (lot 3, ADR-060): the axis of the revenue chart (clean steps, euros
 * compact from ten thousand) and the sorting of the « Rentabilité » table.
 */

const STEPS = [1, 2, 2.5, 5, 10];

/** The ticks of a value axis in cents, from 0 to a clean value above ``maxCents`` (at most
 * five steps); an empty chart keeps its baseline only. */
export function niceTicks(maxCents: number): number[] {
  if (maxCents <= 0) return [0];
  const rough = maxCents / 100 / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step =
    (STEPS.find((s) => s * magnitude >= rough) ?? 10) * magnitude * 100;
  const top = Math.ceil(maxCents / step);
  return Array.from({ length: top + 1 }, (_, i) => Math.round(i * step));
}

const whole = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
const short = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

/** « 2 500 € » under ten thousand euros, « 15 k€ » and « 2,5 M€ » above. */
export function axisLabel(cents: number): string {
  const euros = cents / 100;
  const text =
    Math.abs(euros) >= 1_000_000
      ? `${short.format(euros / 1_000_000)} M€`
      : Math.abs(euros) >= 10_000
        ? `${short.format(euros / 1000)} k€`
        : `${whole.format(euros)} €`;
  return text.replace(/[\u202f\u00a0]/g, " ");
}

/** Rows sorted by one column; an empty value (null) always goes last. */
export function sortRows<T, K extends keyof T>(
  rows: T[],
  key: K,
  dir: "asc" | "desc",
): T[] {
  const sign = dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const x = a[key];
    const y = b[key];
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    if (typeof x === "string" && typeof y === "string")
      return sign * x.localeCompare(y, "fr");
    return sign * (Number(x) - Number(y));
  });
}

/** « +20 % sur l'an dernier à la même date »: the year's revenue against last year's on the
 * same day. */
export function yearDelta(current: number, last: number): string {
  if (last <= 0) return "Pas de chiffre l'an dernier";
  const change = Math.round(((current - last) / last) * 100);
  const sign = change > 0 ? "+" : change < 0 ? "−" : "";
  return `${sign}${Math.abs(change)} % sur l'an dernier à la même date`;
}

const oneDecimal = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

/** « 0 jour », « 1,5 jour », « 2 jours »: French keeps the singular below two. */
export function daysText(days: number): string {
  return `${oneDecimal.format(days)} ${days >= 2 ? "jours" : "jour"}`;
}
