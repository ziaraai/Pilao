import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { countLabel, goTo, nextZoom, PDFJS, zoomLabel } from "./pdf";

describe("the PDF reader", () => {
  it("asks for the files the build copies", () => {
    const { dependencies } = JSON.parse(readFileSync("package.json", "utf8"));
    expect(PDFJS).toBe(`/pdfjs/${dependencies["pdfjs-dist"]}`);
  });
  it("goes to the page typed, inside the file", () => {
    expect(goTo("12", 71)).toBe(12);
    expect(goTo(" 3 ", 71)).toBe(3);
    expect(goTo("500", 71)).toBe(71);
    expect(goTo("0", 71)).toBe(1);
    expect(goTo("abc", 71)).toBeNull();
    expect(goTo("", 71)).toBeNull();
  });
  it("says what the search found", () => {
    expect(countLabel({ current: 3, total: 12 }, false)).toBe("3 sur 12");
    expect(countLabel({ current: 0, total: 0 }, true)).toBe("Recherche…");
    expect(countLabel({ current: 0, total: 4 }, true)).toBe("4 trouvés");
    expect(countLabel({ current: 0, total: 0 }, false)).toBe("Aucun résultat");
  });
  it("zooms by steps one can see, from any size", () => {
    expect(nextZoom(1, 1)).toBe(1.25);
    expect(nextZoom(1, -1)).toBe(0.8);
    expect(nextZoom(1.17, 1)).toBe(1.25);
    expect(nextZoom(0.4512, 1)).toBe(0.5);
    expect(nextZoom(0.2501, -1)).toBe(0.25); // the end: it stays
    expect(nextZoom(9, 1)).toBe(9);
  });
  it("writes the zoom as French does", () => {
    expect(zoomLabel(1.254)).toMatch(/^125\s%$/);
  });
});
