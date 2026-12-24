/** A workbook on the screen (ADR-082): its sizes, what the window shows, the cells chosen. The
 * server reads the file (`app/documents/workbook.py`); nothing here changes it. */

/** [row, column, text shown, style, number, formula], rows and columns from 0. */
export type SheetCell = [
  number,
  number,
  string,
  number,
  number | null,
  string | null,
];
/** [first row, first column, last row, last column] */
export type Range = [number, number, number, number];

export type CellStyle = {
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strike?: boolean;
  size?: number;
  color?: string;
  fill?: string;
  across?: "left" | "center" | "right" | "justify";
  down?: "top" | "middle";
  wrap?: boolean;
  indent?: number;
  /** Its lines above, right, below, left (px). */
  border?: [number, number, number, number];
};
export type SheetData = {
  /** Its place in the file: the « page » the analysis cites. */
  number: number;
  name: string;
  rows: number;
  columns: number;
  width: number;
  widths: Record<string, number>;
  height: number;
  heights: Record<string, number>;
  merges: Range[];
  cells: SheetCell[];
  cut: boolean;
};
export type WorkbookData = {
  sheets: SheetData[];
  styles: CellStyle[];
  hidden: number;
  uncounted: boolean;
};
export type At = { row: number; column: number };

const WIDEST = 320; // a column nobody sized grows with its texts, up to there
const ROOM = 12; // around a text
const DIGIT = 7.2; // the usual width of a letter, at the size 11
const LINE = 18;
const SPARE_ROWS = 12; // an empty grid around the table, as in Excel
const SPARE_COLUMNS = 4;
const LEAST = { rows: 60, columns: 26 }; // a large screen is filled

// ---------- the names ---------------------------------------------------------------------

export function columnName(index: number): string {
  let name = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26))
    name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}

export function address(row: number, column: number): string {
  return `${columnName(column)}${row + 1}`;
}

const inside = ([top, left, bottom, right]: Range, row: number, col: number) =>
  row >= top && row <= bottom && col >= left && col <= right;

/** From a cell to another; a merged cell is taken whole. */
export function rangeOf(from: At, to: At, merges: Range[]): Range {
  let range: Range = [
    Math.min(from.row, to.row),
    Math.min(from.column, to.column),
    Math.max(from.row, to.row),
    Math.max(from.column, to.column),
  ];
  for (let grown = true; grown;) {
    grown = false;
    for (const m of merges) {
      const apart =
        m[0] > range[2] ||
        m[2] < range[0] ||
        m[1] > range[3] ||
        m[3] < range[1];
      if (apart) continue;
      const next: Range = [
        Math.min(range[0], m[0]),
        Math.min(range[1], m[1]),
        Math.max(range[2], m[2]),
        Math.max(range[3], m[3]),
      ];
      if (next.some((v, i) => v !== range[i])) {
        range = next;
        grown = true;
      }
    }
  }
  return range;
}

export function rangeName([top, left, bottom, right]: Range): string {
  const first = address(top, left);
  return top === bottom && left === right
    ? first
    : `${first}:${address(bottom, right)}`;
}

// ---------- the sizes ---------------------------------------------------------------------

export type Layout = {
  sheet: SheetData;
  rows: number;
  columns: number;
  /** Where each one starts (px), and where the last one ends. */
  tops: number[];
  lefts: number[];
  /** The width of the table itself, without the empty grid. */
  used: number;
  byRow: Map<number, SheetCell[]>;
  merged: Map<string, Range>;
  styles: CellStyle[];
};

const key = (row: number, column: number) => `${row}:${column}`;

function lengthOf(text: string, style: CellStyle | undefined): number {
  const letter = DIGIT * ((style?.size ?? 11) / 11) * (style?.bold ? 1.08 : 1);
  return text.length * letter + ROOM + (style?.indent ?? 0) * 9;
}

/** The lines a text takes in a width. */
function linesIn(text: string, style: CellStyle, width: number): number {
  return text
    .split("\n")
    .reduce(
      (n, line) =>
        n +
        Math.max(
          1,
          Math.ceil((lengthOf(line, style) - ROOM) / Math.max(width - ROOM, 1)),
        ),
      0,
    );
}

function starts(sizes: number[]): number[] {
  const out = [0];
  for (const size of sizes) out.push(out[out.length - 1]! + size);
  return out;
}

export function layoutOf(sheet: SheetData, styles: CellStyle[]): Layout {
  const rows = Math.max(sheet.rows + SPARE_ROWS, LEAST.rows);
  const columns = Math.max(sheet.columns + SPARE_COLUMNS, LEAST.columns);
  const merged = new Map(sheet.merges.map((m) => [key(m[0], m[1]), m]));
  const byRow = new Map<number, SheetCell[]>();
  const widths = Array.from(
    { length: columns },
    (_, c) => sheet.widths[c] ?? sheet.width,
  );
  const alone = (c: SheetCell) => !merged.has(key(c[0], c[1]));
  for (const cell of sheet.cells) {
    const row = byRow.get(cell[0]);
    if (row) row.push(cell);
    else byRow.set(cell[0], [cell]);
    const [, column, text, style] = cell;
    if (sheet.widths[column] === undefined && alone(cell))
      widths[column] = Math.min(
        WIDEST,
        Math.max(widths[column]!, Math.ceil(lengthOf(text, styles[style]))),
      );
  }
  const heights = Array.from({ length: rows }, (_, r) => {
    if (sheet.heights[r] !== undefined) return sheet.heights[r]!;
    let height = sheet.height;
    for (const cell of byRow.get(r) ?? []) {
      const style = styles[cell[3]] ?? {};
      if (!alone(cell) || !cell[2]) continue;
      const line = Math.round((LINE * (style.size ?? 11)) / 11);
      const lines = style.wrap ? linesIn(cell[2], style, widths[cell[1]]!) : 1;
      height = Math.max(height, lines * line + 2);
    }
    return height;
  });
  const lefts = starts(widths);
  return {
    sheet,
    rows,
    columns,
    tops: starts(heights),
    lefts,
    used: lefts[sheet.columns] ?? 0,
    byRow,
    merged,
    styles,
  };
}

/** The row, or the column, at a place. */
export function indexAt(edges: number[], place: number): number {
  let low = 0;
  let high = edges.length - 2;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (edges[middle]! <= place) low = middle;
    else high = middle - 1;
  }
  return low;
}

// ---------- what the window shows -----------------------------------------------------------

export type Box = { left: number; top: number; width: number; height: number };
export type Drawn = Box & { cell: SheetCell };

export function boxOf(layout: Layout, [top, left, bottom, right]: Range): Box {
  const { tops, lefts } = layout;
  return {
    left: lefts[left]!,
    top: tops[top]!,
    width: lefts[right + 1]! - lefts[left]!,
    height: tops[bottom + 1]! - tops[top]!,
  };
}

/** The whole cell at a place: a merged one is all its cells. */
export function rangeAt(layout: Layout, row: number, column: number): Range {
  return (
    layout.sheet.merges.find((m) => inside(m, row, column)) ?? [
      row,
      column,
      row,
      column,
    ]
  );
}

/** A text runs over the empty cells on its right; a number, or a text on several lines, does
 * not leave its cell. */
function drawn(layout: Layout, cell: SheetCell, row: SheetCell[]): Drawn {
  const [r, c, text, at, value] = cell;
  const merge = layout.merged.get(key(r, c));
  const box = boxOf(layout, merge ?? [r, c, r, c]);
  const style = layout.styles[at] ?? {};
  const stays =
    merge || !text || value !== null || style.wrap || style.across === "center";
  if (stays || style.across === "right" || box.width === 0)
    return { ...box, cell };
  const wanted = lengthOf(text, style);
  const next = row.find((other) => other[1] > c && other[2] !== "");
  const last = Math.min(next ? next[1] : layout.columns, layout.columns);
  for (let i = c + 1; i < last && box.width < wanted; i++)
    box.width = layout.lefts[i + 1]! - layout.lefts[c]!;
  return { ...box, cell };
}

export function visible(layout: Layout, view: Box): Drawn[] {
  const { tops, byRow, merged } = layout;
  const first = indexAt(tops, view.top);
  const last = indexAt(tops, view.top + view.height);
  const seen = (d: Drawn) =>
    d.width > 0 &&
    d.height > 0 &&
    d.left < view.left + view.width &&
    d.left + d.width > view.left;
  const out: Drawn[] = [];
  for (const m of merged.values()) {
    if (m[0] >= first || m[2] < first) continue; // it starts above, and comes down to here
    const row = byRow.get(m[0]) ?? [];
    const cell = row.find((c) => c[1] === m[1]);
    if (cell) out.push(drawn(layout, cell, row));
  }
  for (let r = first; r <= last; r++) {
    const row = byRow.get(r) ?? [];
    for (const cell of row) out.push(drawn(layout, cell, row));
  }
  return out.filter(seen);
}

// ---------- the cells chosen ----------------------------------------------------------------

const cellsIn = (sheet: SheetData, range: Range) =>
  sheet.cells.filter((c) => c[2] !== "" && inside(range, c[0], c[1]));

export function summary(
  sheet: SheetData,
  range: Range,
): { count: number; numbers: number; sum: number } {
  const chosen = cellsIn(sheet, range);
  const numbers = chosen.flatMap((c) => (c[4] === null ? [] : [c[4]]));
  const sum = numbers.reduce((total, n) => total + n, 0);
  return {
    count: chosen.length,
    numbers: numbers.length,
    sum: Number(sum.toPrecision(12)),
  };
}

/** What « Copier » gives: a table Excel, Word or an e-mail takes as it is. */
export function rangeText(sheet: SheetData, range: Range): string {
  const texts = new Map(
    cellsIn(sheet, range).map((c) => [key(c[0], c[1]), c[2]]),
  );
  const bottom = Math.min(range[2], Math.max(range[0], sheet.rows - 1));
  const right = Math.min(range[3], Math.max(range[1], sheet.columns - 1));
  const lines: string[] = [];
  for (let r = range[0]; r <= bottom; r++) {
    const line: string[] = [];
    for (let c = range[1]; c <= right; c++) {
      const text = texts.get(key(r, c)) ?? "";
      line.push(/[\t\n"]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text);
    }
    lines.push(line.join("\t"));
  }
  return lines.join("\n");
}

const STEPS: Record<string, [number, number]> = {
  ArrowUp: [-1, 0],
  ArrowDown: [1, 0],
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1],
  Tab: [0, 1],
  Enter: [1, 0],
};

/** The next cell for an arrow; null for another key. */
export function move(from: At, pressed: string, layout: Layout): At | null {
  const step = STEPS[pressed];
  if (!step) return null;
  const [top, left, bottom, right] = rangeAt(layout, from.row, from.column);
  const row = step[0] > 0 ? bottom + 1 : step[0] < 0 ? top - 1 : from.row;
  const column = step[1] > 0 ? right + 1 : step[1] < 0 ? left - 1 : from.column;
  if (row < 0 || column < 0 || row >= layout.rows || column >= layout.columns)
    return from;
  const [r, c] = rangeAt(layout, row, column);
  return { row: r, column: c };
}

// ---------- the search ----------------------------------------------------------------------

export type Found = { sheet: number; row: number; column: number };

function plain(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/(\d)\s+(?=\d)/g, "$1") // « 1 234 » is found by « 1234 »
    .replace(/\s+/g, " ")
    .trim();
}

export function findCells(book: WorkbookData, words: string): Found[] {
  const wanted = plain(words);
  if (!wanted) return [];
  return book.sheets.flatMap((s, sheet) =>
    s.cells
      .filter((c) => c[2] !== "" && plain(c[2]).includes(wanted))
      .map((c) => ({ sheet, row: c[0], column: c[1] })),
  );
}
