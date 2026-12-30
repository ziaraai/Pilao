import { describe, expect, it } from "vitest";

import { mergeText, typedHeadcount } from "@/lib/headcount";

describe("the total headcount (ADR-107)", () => {
  it("says which line stays and which one goes away", () => {
    const line = (name: string, count: number, kept: boolean) => ({
      id: name,
      name,
      count,
      kept,
    });
    expect(
      mergeText([
        line("Agent de propreté", 10, false),
        line("Agents de service", 13, true),
      ]),
    ).toBe(
      "Pilao garde « 13 Agents de service » et enlève « 10 Agent de propreté ». Vous pourrez encore changer le nombre.",
    );
  });

  it("reads a number of people, an emptied field, and refuses the rest", () => {
    expect(typedHeadcount(" 1 200 ")).toBe(1200);
    expect(typedHeadcount("0")).toBe(0);
    expect(typedHeadcount("")).toBeNull();
    expect(typedHeadcount("une dizaine")).toBeUndefined();
    expect(typedHeadcount("-3")).toBeUndefined();
    expect(typedHeadcount("999999")).toBeUndefined();
  });
});
