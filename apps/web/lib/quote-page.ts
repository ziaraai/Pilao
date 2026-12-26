/**
 * The quote opened by its client from a link, without account (ADR-093): its public routes, the
 * signature drawn with a finger, and the words the client agrees to.
 */
import { API_URL } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { roundHalfUp } from "@/lib/invoices";
import { linkApi } from "@/lib/link-api";
import type { QuotePage } from "@/lib/types";

const root = (token: string) => `/quote-page/${encodeURIComponent(token)}`;

export function quotePageApi(
  token: string,
  path = "",
  json?: unknown,
): Promise<QuotePage> {
  return linkApi<QuotePage>(`${root(token)}${path}`, { json });
}

/** A file of the page (a picture, the PDF), opened by the browser itself. */
export function quotePageUrl(token: string, path: string): string {
  return `${API_URL}${root(token)}${path}`;
}

/** Shares of the frame, from 0 to 1: the same signature on a phone and on the PDF. */
export type Point = [x: number, y: number];
export type Stroke = Point[];

/** The frame is twice as wide as high, here and on the PDF. */
export const FRAME = { width: 200, height: 100 };
const STILL = 0.004;
const SHORTEST = 0.12; // as the server: less is a slip of the finger

const share = (at: number, from: number, size: number) =>
  size ? Math.min(1, Math.max(0, (at - from) / size)) : 0;

export function pointIn(
  box: { left: number; top: number; width: number; height: number },
  x: number,
  y: number,
): Point {
  return [share(x, box.left, box.width), share(y, box.top, box.height)];
}

const between = (a: Point, b: Point) =>
  Math.hypot(b[0] - a[0], ((b[1] - a[1]) * FRAME.height) / FRAME.width);

export function withPoint(
  strokes: Stroke[],
  point: Point,
  starts: boolean,
): Stroke[] {
  if (starts) return [...strokes, [point]];
  const current = strokes.at(-1);
  const last = current?.at(-1);
  if (!current || !last || between(last, point) < STILL) return strokes;
  return [...strokes.slice(0, -1), [...current, point]];
}

export function isSigned(strokes: Stroke[]): boolean {
  let drawn = 0;
  for (const stroke of strokes)
    stroke.forEach((point, i) => {
      const before = stroke[i - 1];
      if (before) drawn += between(before, point);
    });
  return drawn >= SHORTEST;
}

/** A stroke as the path of an SVG of ``FRAME``. */
export function pathOf(stroke: Stroke): string {
  const at = ([x, y]: Point) =>
    `${+(x * FRAME.width).toFixed(1)} ${+(y * FRAME.height).toFixed(1)}`;
  const [first, ...rest] = stroke;
  if (!first) return "";
  return `M${at(first)}${(rest.length ? rest : [first]).map((p) => `L${at(p)}`).join("")}`;
}

type Agreed = Pick<QuotePage, "number" | "total_ttc_cents"> & {
  company: { name: string };
};

export function agreement(quote: Agreed): string {
  const named = `Bon pour accord : j'accepte le devis n° ${quote.number} de ${quote.company.name}`;
  return quote.total_ttc_cents == null
    ? `${named} et ses prix unitaires.`
    : `${named}, d'un montant de ${formatCents(quote.total_ttc_cents)} TTC.`;
}

export function depositCents(
  quote: Pick<QuotePage, "total_ttc_cents" | "deposit_bp">,
): number | null {
  if (!quote.deposit_bp || quote.total_ttc_cents == null) return null;
  return roundHalfUp((quote.total_ttc_cents * quote.deposit_bp) / 10000);
}

/** What goes with the link, by SMS or WhatsApp. */
export function clientMessage(number: string, url: string): string {
  return (
    `Bonjour, voici notre devis n° ${number} : ${url} — vous pouvez le lire, ` +
    "l'accepter et le signer depuis votre téléphone."
  );
}
