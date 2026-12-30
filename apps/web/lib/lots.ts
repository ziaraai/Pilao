/** Which lots of its market a company answers (ADR-107): asked before any opinion is given. */
import type { LotChoice, MarketLots } from "@/lib/types";

const EVERY = "Tous les lots";
const FIRST = 5;

/** The ones shown before « Voir les N lots »: all of its trades, a few at least. */
export function firstLots(choices: LotChoice[]): LotChoice[] {
  const count = Math.max(FIRST, choices.filter((c) => c.fits).length);
  return choices.length <= count + 1 ? choices : choices.slice(0, count);
}

/** How the choice is kept with the dossier (`lot_label`). */
export function keptAs(labels: string[], choices: LotChoice[]): string {
  const own = choices.filter((c) => labels.includes(c.label));
  return own.length === choices.length
    ? EVERY
    : own.map((c) => c.label).join(" ; ");
}

export function yourLots(
  lots: MarketLots,
): { title: string; text: string } | null {
  const own = lots.choices.filter((c) => c.chosen);
  if (!own.length) return null;
  return {
    title: own.length > 1 ? "Vos lots" : "Votre lot",
    text: keptAs(
      own.map((c) => c.label),
      lots.choices,
    ),
  };
}
