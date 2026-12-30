import { describe, expect, it } from "vitest";

import { firstLots, keptAs, yourLots } from "@/lib/lots";
import type { LotChoice, MarketLots } from "@/lib/types";

const lot = (n: number, changes: Partial<LotChoice> = {}): LotChoice => ({
  label: `Lot ${n} : Travaux ${n}`,
  amount_eur_ht: null,
  fits: false,
  chosen: false,
  ...changes,
});
const market = (choices: LotChoice[]): MarketLots => ({
  asked: !choices.some((c) => c.chosen),
  read_again: false,
  choices,
});

describe("the lots a company answers", () => {
  it("shows a few first, those of its trades before the others", () => {
    const fifteen = Array.from({ length: 15 }, (_, i) => lot(i + 1));
    expect(firstLots(fifteen).map((c) => c.label)).toEqual(
      fifteen.slice(0, 5).map((c) => c.label),
    );
    const ours = fifteen.map((c, i) => ({ ...c, fits: i < 7 }));
    expect(firstLots(ours)).toHaveLength(7); // none of its own lots is hidden
    expect(firstLots(fifteen.slice(0, 6))).toHaveLength(6); // no button for a single one
  });

  it("keeps the choice as the dossier writes it", () => {
    const three = [lot(1), lot(2), lot(3)];
    expect(keptAs([three[1].label], three)).toBe("Lot 2 : Travaux 2");
    expect(keptAs([three[2].label, three[0].label], three)).toBe(
      "Lot 1 : Travaux 1 ; Lot 3 : Travaux 3",
    );
    expect(
      keptAs(
        three.map((c) => c.label),
        three,
      ),
    ).toBe("Tous les lots");
  });

  it("says what was chosen", () => {
    expect(yourLots(market([lot(1), lot(2)]))).toBeNull();
    expect(yourLots(market([lot(1), lot(2, { chosen: true })]))).toEqual({
      title: "Votre lot",
      text: "Lot 2 : Travaux 2",
    });
    const two = [lot(1), lot(2, { chosen: true }), lot(3, { chosen: true })];
    expect(yourLots(market(two))).toEqual({
      title: "Vos lots",
      text: "Lot 2 : Travaux 2 ; Lot 3 : Travaux 3",
    });
    expect(yourLots(market([lot(1, { chosen: true })]))?.text).toBe(
      "Tous les lots",
    );
  });
});
