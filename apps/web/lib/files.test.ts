import { describe, expect, it } from "vitest";

import { pageAsked } from "./files";

describe("the page of a file", () => {
  it("is a whole number, or none", () => {
    expect(pageAsked("12")).toBe(12);
    for (const bad of [null, "", "0", "-1", "1.5", "deux"])
      expect(pageAsked(bad)).toBeNull();
  });
});
