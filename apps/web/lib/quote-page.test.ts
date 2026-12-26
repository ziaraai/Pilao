import { describe, expect, it } from "vitest";

import {
  type Stroke,
  agreement,
  clientMessage,
  depositCents,
  isSigned,
  pathOf,
  pointIn,
  withPoint,
} from "@/lib/quote-page";

const box = { left: 100, top: 50, width: 400, height: 200 };

describe("the signature", () => {
  it("keeps each point as a share of the frame, whatever the screen", () => {
    expect(pointIn(box, 300, 150)).toEqual([0.5, 0.5]);
    expect(pointIn(box, 90, 999)).toEqual([0, 1]); // out of the frame: its edge
  });

  it("starts a stroke, follows it, and leaves out the points on the spot", () => {
    let strokes: Stroke[] = withPoint([], [0.1, 0.5], true);
    strokes = withPoint(strokes, [0.1, 0.501], false);
    strokes = withPoint(strokes, [0.3, 0.4], false);
    strokes = withPoint(strokes, [0.6, 0.6], true);
    expect(strokes).toEqual([
      [
        [0.1, 0.5],
        [0.3, 0.4],
      ],
      [[0.6, 0.6]],
    ]);
    expect(withPoint([], [0.5, 0.5], false)).toEqual([]); // the finger was never down
  });

  it("is a signature once something was drawn", () => {
    expect(isSigned([])).toBe(false);
    expect(isSigned([[[0.5, 0.5]]])).toBe(false);
    expect(
      isSigned([
        [
          [0.1, 0.5],
          [0.4, 0.5],
        ],
      ]),
    ).toBe(true);
  });

  it("is drawn in a frame twice as wide as high", () => {
    expect(
      pathOf([
        [0.1, 0.5],
        [0.4, 1],
      ]),
    ).toBe("M20 50L80 100");
    expect(pathOf([[0.5, 0.5]])).toBe("M100 50L100 50"); // a dot
  });
});

describe("what the client agrees to", () => {
  const quote = {
    number: "D-2026-0012",
    total_ttc_cents: 112_320,
    deposit_bp: 3000,
    company: { name: "ENG Pro" },
  };

  it("names the quote, the company and the amount", () => {
    expect(agreement(quote).replace(/\s/g, " ")).toBe(
      "Bon pour accord : j'accepte le devis n° D-2026-0012 de ENG Pro, d'un montant de 1 123,20 € TTC.",
    );
    expect(agreement({ ...quote, total_ttc_cents: null })).toBe(
      "Bon pour accord : j'accepte le devis n° D-2026-0012 de ENG Pro et ses prix unitaires.",
    );
  });

  it("counts the deposit on the total with VAT", () => {
    expect(depositCents(quote)).toBe(33_696);
    expect(depositCents({ ...quote, deposit_bp: 0 })).toBeNull();
    expect(depositCents({ ...quote, total_ttc_cents: null })).toBeNull();
  });
});

it("writes the message of the link", () => {
  expect(clientMessage("D-2026-0012", "https://app.pilao.pro/d/abc")).toBe(
    "Bonjour, voici notre devis n° D-2026-0012 : https://app.pilao.pro/d/abc — vous pouvez le lire, l'accepter et le signer depuis votre téléphone.",
  );
});
