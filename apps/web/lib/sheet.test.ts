import { describe, expect, it } from "vitest";

import {
  address,
  columnName,
  findCells,
  layoutOf,
  move,
  rangeOf,
  rangeName,
  rangeText,
  summary,
  visible,
  type SheetCell,
  type SheetData,
  type WorkbookData,
} from "./sheet";

const cell = (
  row: number,
  column: number,
  text: string,
  value: number | null = null,
  style = 0,
  formula: string | null = null,
): SheetCell => [row, column, text, style, value, formula];

function sheet(over: Partial<SheetData> = {}): SheetData {
  return {
    number: 1,
    name: "DPGF",
    rows: 3,
    columns: 3,
    width: 64,
    widths: { "0": 200 },
    height: 20,
    heights: { "0": 40 },
    merges: [],
    cells: [
      cell(0, 0, "Nettoyage des écoles"),
      cell(1, 0, "Vitrerie"),
      cell(1, 1, "120", 120),
      cell(1, 2, "2,50 €", 2.5),
      cell(2, 2, "300,00 €", 300, 0, "=B2*C2"),
    ],
    cut: false,
    ...over,
  };
}
const book = (...sheets: SheetData[]): WorkbookData => ({
  sheets,
  styles: [{}, { wrap: true }, { size: 20 }],
  hidden: 0,
  uncounted: false,
});

describe("the names of the cells", () => {
  it("counts the columns as Excel does", () => {
    expect([0, 25, 26, 51, 52, 701, 702].map(columnName)).toEqual([
      "A",
      "Z",
      "AA",
      "AZ",
      "BA",
      "ZZ",
      "AAA",
    ]);
    expect(address(4, 1)).toBe("B5");
  });
  it("names a range from its corners, whichever was touched first", () => {
    const range = rangeOf({ row: 4, column: 3 }, { row: 1, column: 1 }, []);
    expect(range).toEqual([1, 1, 4, 3]);
    expect(rangeName(range)).toBe("B2:D5");
    expect(rangeName([1, 1, 1, 1])).toBe("B2");
  });
  it("takes a merged cell whole", () => {
    const merges: [number, number, number, number][] = [
      [0, 0, 0, 2],
      [1, 2, 3, 2],
    ];
    const at = { row: 0, column: 1 };
    expect(rangeOf(at, at, merges)).toEqual([0, 0, 0, 2]);
    expect(rangeOf(at, { row: 1, column: 1 }, merges)).toEqual([0, 0, 3, 2]);
  });
});

describe("the sizes", () => {
  it("keeps those of the file, and shows a grid beyond the last cell", () => {
    const l = layoutOf(sheet(), book().styles);
    expect(l.lefts.slice(0, 2)).toEqual([0, 200]);
    expect(l.tops.slice(0, 3)).toEqual([0, 40, 60]);
    expect(l.columns).toBeGreaterThan(3);
    expect(l.rows).toBeGreaterThan(3);
    expect(l.used).toBe(l.lefts[3]);
  });
  it("widens a column nobody sized, never without end", () => {
    const l = layoutOf(
      sheet({
        widths: {},
        cells: [
          cell(0, 0, "x".repeat(200)),
          cell(0, 1, "1 234 567,00 €", 1234567),
        ],
      }),
      book().styles,
    );
    expect(l.lefts[1]).toBe(320);
    expect(l.lefts[2]! - l.lefts[1]!).toBeGreaterThan(90);
    expect(l.lefts[3]! - l.lefts[2]!).toBe(64);
  });
  it("makes room for a text on several lines, and for a big one", () => {
    const l = layoutOf(
      sheet({
        heights: {},
        widths: { "0": 100, "1": 100 },
        cells: [
          cell(0, 0, "mot ".repeat(30), null, 1),
          cell(1, 0, "un\ndeux\ntrois", null, 1),
          cell(2, 0, "Titre", null, 2),
        ],
      }),
      book().styles,
    );
    const [one, two, three] = [0, 1, 2].map((r) => l.tops[r + 1]! - l.tops[r]!);
    expect(one).toBeGreaterThan(120);
    expect(two).toBe(56);
    expect(three).toBeGreaterThan(30);
  });
  it("leaves nothing to a hidden row", () => {
    const l = layoutOf(sheet({ heights: { "1": 0 } }), book().styles);
    expect(l.tops[2]).toBe(l.tops[1]);
  });
});

describe("what the window shows", () => {
  const long = sheet({
    rows: 2000,
    widths: { "0": 64 },
    heights: {},
    merges: [[5, 0, 1500, 1]],
    cells: [
      cell(5, 0, "Bloc"),
      ...Array.from({ length: 2000 }, (_, r) => cell(r, 2, `${r}`, r)),
      cell(1000, 3, "un texte qui dépasse sur les cases vides"),
    ],
  });
  const l = layoutOf(long, book().styles);
  it("draws the cells in view only, a tall merged cell included", () => {
    const seen = visible(l, { left: 0, top: 20_000, width: 600, height: 400 });
    expect(seen.length).toBeLessThan(60);
    expect(seen.map((c) => c.cell[2])).toContain("Bloc");
    expect(seen.map((c) => c.cell[2])).toContain("1000");
    expect(seen.map((c) => c.cell[2])).not.toContain("0");
  });
  it("lets a text run over the empty cells on its right, as Excel does", () => {
    const seen = visible(l, { left: 0, top: 20_000, width: 600, height: 400 });
    const text = seen.find((c) => c.cell[1] === 3)!;
    expect(text.width).toBeGreaterThan(64);
    const stopped = layoutOf(
      sheet({
        widths: { "0": 64, "1": 64 },
        cells: [cell(0, 0, "un texte trop long"), cell(0, 1, "stop")],
      }),
      book().styles,
    );
    const all = { left: 0, top: 0, width: 600, height: 400 };
    expect(visible(stopped, all)[0]!.width).toBe(64);
  });
});

describe("the cells chosen", () => {
  const s = sheet();
  it("adds up the numbers", () => {
    expect(summary(s, [1, 0, 2, 2])).toEqual({
      count: 4,
      numbers: 3,
      sum: 422.5,
    });
    expect(summary(s, [0, 0, 0, 0])).toEqual({ count: 1, numbers: 0, sum: 0 });
  });
  it("never adds the noise of the computer", () => {
    const noisy = sheet({
      cells: [cell(0, 0, "0,1", 0.1), cell(1, 0, "0,2", 0.2)],
    });
    expect(summary(noisy, [0, 0, 1, 0]).sum).toBe(0.3);
  });
  it("copies them as a table", () => {
    expect(rangeText(s, [1, 0, 2, 2])).toBe(
      "Vitrerie\t120\t2,50 €\n\t\t300,00 €",
    );
  });
  it("moves with the arrows, over a merged cell, inside the sheet", () => {
    const merged = sheet({ merges: [[0, 0, 0, 2]] });
    const l = layoutOf(merged, book().styles);
    const start = { row: 0, column: 0 };
    expect(move(start, "ArrowRight", l)).toEqual({ row: 0, column: 3 });
    expect(move(start, "ArrowDown", l)).toEqual({ row: 1, column: 0 });
    expect(move(start, "ArrowUp", l)).toEqual(start);
    expect(move({ row: 1, column: 1 }, "ArrowUp", l)).toEqual(start);
    expect(move(start, "a", l)).toBeNull();
  });
});

describe("the search", () => {
  it("finds a word in every sheet, without its accents nor its capitals", () => {
    const other = sheet({ name: "BPU", cells: [cell(3, 1, "ECOLE Jaurès")] });
    expect(findCells(book(sheet(), other), "école")).toEqual([
      { sheet: 0, row: 0, column: 0 },
      { sheet: 1, row: 3, column: 1 },
    ]);
    expect(findCells(book(sheet()), "  ")).toEqual([]);
    expect(findCells(book(sheet()), "300,00 €")).toHaveLength(1);
  });
});
