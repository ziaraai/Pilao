import { describe, expect, it } from "vitest";

import {
  fillable,
  fillPath,
  partAction,
  pieceBadges,
  pieceStanding,
  piecesSummary,
  rowKey,
  shownLabel,
  stateLabel,
} from "@/lib/pieces";
import type { PiecePart, RequiredPiece } from "@/lib/types";

const part = (more: Partial<PiecePart>): PiecePart => ({
  part: "other",
  label: "Échantillons",
  state: "join",
  count: null,
  detail: null,
  kind: null,
  dce_file_id: null,
  file_id: null,
  ...more,
});
const piece = (...parts: PiecePart[]): RequiredPiece => ({
  name: "Pièce",
  phase: "offre",
  state: parts[0].state,
  parts,
});

describe("the pieces the RC asks for", () => {
  it("says the state in words, with the number of points", () => {
    expect(stateLabel(part({ state: "complete", count: 3 }))).toBe(
      "À compléter (3)",
    );
    expect(stateLabel(part({ state: "complete" }))).toBe("À compléter");
    expect(stateLabel(part({ state: "fill" }))).toBe("Pilao peut le remplir");
    expect(stateLabel(part({ state: "sign" }))).toBe("À relire et à signer");
  });

  it("counts what is ready and what is left", () => {
    const list = [
      piece(part({ state: "ready" })),
      piece(part({ state: "sign" })),
      piece(part({ state: "complete" })),
      piece(part({ state: "join" })),
      piece(part({ state: "join" })),
      piece(part({ state: "maybe" })),
    ];
    expect(piecesSummary(list)).toBe(
      "6 pièces demandées : 1 prête, 1 à signer, 1 à compléter, 2 à joindre.",
    );
    expect(piecesSummary([piece(part({ state: "ready" }))])).toBe(
      "1 pièce demandée : 1 prête.",
    );
  });

  it("gives the analysis the same counts and the same words", () => {
    const two = piece(
      part({ state: "complete", kind: "dc1", count: 2 }),
      part({ state: "sign", kind: "dc2" }),
    );
    const list = [
      two,
      piece(part({ part: "vault", state: "check" })),
      piece(part({ state: "join" })),
      piece(part({ state: "wait" })),
      piece(part({ state: "ready" })),
    ];
    expect(pieceBadges(list)).toEqual([
      { label: "1 à vérifier", tone: "blocking" },
      { label: "1 à compléter", tone: "warning" },
      { label: "1 à joindre", tone: "warning" },
      { label: "1 prête", tone: "neutral" },
    ]);
    // several papers in one line: the first thing to do, without a count that is not its own
    expect(pieceStanding(two)).toEqual({
      label: "À compléter",
      tone: "warning",
    });
    expect(pieceStanding(piece(part({ state: "complete", count: 2 })))).toEqual(
      {
        label: "À compléter (2)",
        tone: "warning",
      },
    );
  });

  it("opens the place where the piece is made", () => {
    const go = (more: Partial<PiecePart>, prices = true) =>
      partAction(part(more), prices);
    expect(go({ state: "fill", kind: "dc1" })).toEqual({
      label: "Remplir",
      fill: true,
    });
    expect(go({ state: "complete", kind: "dc1" })).toEqual({
      label: "Compléter",
      row: "dc1",
    });
    const act = { kind: "commitment", dce_file_id: "a1", file_id: "f1" };
    expect(go({ ...act, state: "complete" })).toEqual({
      label: "Compléter",
      row: "a1",
    });
    expect(go({ ...act, state: "check" })?.row).toBe("a1");
    expect(go({ ...act, state: "sign" })).toEqual({
      label: "Relire",
      href: "/fichier/f1",
    });
    // several acts, one a lot: the row says which
    expect(go({ state: "fill", kind: "commitment" })).toEqual({
      label: "Choisir",
      row: "commitment",
    });
    expect(go({ part: "memoir", state: "fill" })?.step).toBe("memoire");
    expect(go({ part: "prices", state: "fill" })?.step).toBe("prix");
    expect(go({ part: "prices", state: "fill" }, false)).toBeNull();
    expect(go({ part: "prices", state: "join" })).toBeNull();
    expect(go({ part: "vault", state: "join" })?.href).toBe("/coffre-fort");
    expect(go({ part: "vault", state: "ready" })).toBeNull();
    expect(go({ state: "hand", file_id: "f2" })).toEqual({
      label: "Ouvrir le modèle",
      href: "/fichier/f2",
    });
    expect(go({})).toBeNull();
  });

  it("names a part only when it says more than the piece", () => {
    const act = part({
      kind: "commitment",
      dce_file_id: "a1",
      label: "AE.docx",
    });
    expect(shownLabel(piece(act), act)).toBe("AE.docx");
    const dc1 = part({ kind: "dc1", label: "DC1" });
    expect(shownLabel(piece(dc1), dc1)).toBeNull();
    expect(shownLabel(piece(dc1, act), dc1)).toBe("DC1");
    expect(fillPath("b", act)).toBe("/bids/b/commitments/a1");
    expect(fillPath("b", dc1)).toBe("/bids/b/documents/dc1");
  });

  it("lists once what Pilao can fill in one go", () => {
    const dc1 = part({ state: "fill", kind: "dc1", label: "DC1" });
    const act = part({ state: "fill", kind: "commitment", dce_file_id: "a1" });
    const list = [
      piece(dc1, part({ state: "complete", kind: "dc2" })),
      piece(dc1),
      piece(act),
      piece(part({ state: "fill", kind: "commitment" })), // which one is not known
      piece(part({ part: "memoir", state: "fill" })), // has its own step
    ];
    expect(fillable(list).map(rowKey)).toEqual(["dc1", "a1"]);
  });
});
