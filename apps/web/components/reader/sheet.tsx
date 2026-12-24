"use client";

import {
  type CSSProperties,
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  Bar,
  BarButton,
  BarLine,
  FullButton,
  ReaderFrame,
  SearchBar,
  Zoom,
} from "@/components/reader/bar";
import { usePinch } from "@/components/reader/use-pinch";
import { countLabel, nextZoom } from "@/lib/pdf";
import {
  type At,
  boxOf,
  type Box,
  columnName,
  type Drawn,
  findCells,
  indexAt,
  layoutOf,
  type Layout,
  move,
  rangeAt,
  rangeName,
  rangeOf,
  rangeText,
  summary,
  visible,
  type WorkbookData,
} from "@/lib/sheet";

const SIDE = 46; // the numbers of the rows
const HEAD = 24; // the letters of the columns
const LEAST = 0.4;
const MOST = 4;
const NUMBER = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });

const within = (zoom: number) =>
  Math.round(Math.min(MOST, Math.max(LEAST, zoom)) * 100) / 100;

const ACROSS = { left: "flex-start", center: "center", right: "flex-end" };

function look(d: Drawn, layout: Layout, zoom: number): CSSProperties {
  const [, , , at, value] = d.cell;
  const s = layout.styles[at] ?? {};
  const across =
    s.across === "justify"
      ? "left"
      : (s.across ?? (value === null ? "left" : "right"));
  const line = (px: number | undefined) =>
    px ? `${px}px solid #475569` : undefined;
  const [top, right, bottom, left] = s.border ?? [];
  return {
    left: d.left * zoom,
    top: d.top * zoom,
    width: d.width * zoom + 1, // its line covers the one of the grid
    height: d.height * zoom + 1,
    background: s.fill,
    color: s.color,
    fontSize: ((s.size ?? 11) * 4 * zoom) / 3,
    fontWeight: s.bold ? 700 : undefined,
    fontStyle: s.italic ? "italic" : undefined,
    textDecoration:
      [s.underline && "underline", s.strike && "line-through"]
        .filter(Boolean)
        .join(" ") || undefined,
    justifyContent: ACROSS[across],
    textAlign: across,
    alignItems:
      s.down === "top"
        ? "flex-start"
        : s.down === "middle"
          ? "center"
          : "flex-end",
    whiteSpace: s.wrap ? "pre-wrap" : "pre",
    paddingLeft: (3 + (s.indent ?? 0) * 9) * zoom,
    paddingRight: 3 * zoom,
    borderTop: line(top),
    borderRight: line(right),
    borderBottom: line(bottom),
    borderLeft: line(left),
    zIndex: s.border ? 1 : undefined, // a colour never covers the line beside it
  };
}

/** The lines of the empty grid, drawn once for all the cells in view. */
function Grid({
  layout,
  view,
  zoom,
}: {
  layout: Layout;
  view: Box;
  zoom: number;
}) {
  const rows = [
    indexAt(layout.tops, view.top),
    indexAt(layout.tops, view.top + view.height),
  ];
  const columns = [
    indexAt(layout.lefts, view.left),
    indexAt(layout.lefts, view.left + view.width),
  ];
  const path: string[] = [];
  const [x0, x1] = [
    layout.lefts[columns[0]!]! * zoom,
    layout.lefts[columns[1]! + 1]! * zoom,
  ];
  const [y0, y1] = [
    layout.tops[rows[0]!]! * zoom,
    layout.tops[rows[1]! + 1]! * zoom,
  ];
  for (let r = rows[0]!; r <= rows[1]! + 1; r++)
    path.push(`M0 ${Math.round(layout.tops[r]! * zoom - y0) + 0.5}H${x1 - x0}`);
  for (let c = columns[0]!; c <= columns[1]! + 1; c++)
    path.push(
      `M${Math.round(layout.lefts[c]! * zoom - x0) + 0.5} 0V${y1 - y0}`,
    );
  return (
    <svg
      aria-hidden="true"
      className="pointer-events-none absolute text-slate-200"
      style={{ left: x0, top: y0, width: x1 - x0 + 1, height: y1 - y0 + 1 }}
    >
      <path d={path.join("")} stroke="currentColor" fill="none" />
    </svg>
  );
}

/** A workbook of Pilao, read as in Excel: its sheets, its colours, its merged cells. */
export default function SheetReader({
  book,
  name,
  wanted,
  primary = false,
}: {
  book: WorkbookData;
  name: string;
  /** The sheet to show first (its number in the file). */
  wanted: number | null;
  primary?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const holding = useRef(false); // the mouse button, while cells are chosen
  const anchor = useRef<{ zoom: number; x: number; y: number } | null>(null);
  const [index, setIndex] = useState(() =>
    Math.max(
      0,
      book.sheets.findIndex((s) => s.number === wanted),
    ),
  );
  const [zoom, setZoom] = useState(1);
  const [fitted, setFitted] = useState(false);
  const [view, setView] = useState<Box>({
    left: 0,
    top: 0,
    width: 0,
    height: 0,
  });
  const [from, setFrom] = useState<At>({ row: 0, column: 0 });
  const [to, setTo] = useState<At>({ row: 0, column: 0 });
  const [full, setFull] = useState(false);
  const [copied, setCopied] = useState(false);
  const [search, setSearch] = useState(false);
  const [asked, setAsked] = useState(0);
  const [words, setWords] = useState("");
  const [current, setCurrent] = useState(0);

  // The same file opened at another sheet (a source of the analysis, the assistant).
  const [asksFor, setAsksFor] = useState(wanted);
  if (wanted !== asksFor) {
    setAsksFor(wanted);
    const there = book.sheets.findIndex((s) => s.number === wanted);
    if (there >= 0 && there !== index) {
      setIndex(there);
      setFrom({ row: 0, column: 0 });
      setTo({ row: 0, column: 0 });
    }
  }

  const sheet = book.sheets[index]!;
  const layout = useMemo(
    () => layoutOf(sheet, book.styles),
    [sheet, book.styles],
  );
  const range = useMemo(
    () => rangeOf(from, to, sheet.merges),
    [from, to, sheet.merges],
  );
  const found = useMemo(() => findCells(book, words), [book, words]);
  const here = useMemo(
    () =>
      new Set(
        found
          .filter((f) => f.sheet === index)
          .map((f) => `${f.row}:${f.column}`),
      ),
    [found, index],
  );

  const measureView = useCallback(() => {
    const el = box.current;
    if (!el) return;
    setView({
      left: el.scrollLeft / zoom,
      top: el.scrollTop / zoom,
      width: el.clientWidth / zoom,
      height: el.clientHeight / zoom,
    });
  }, [zoom]);

  // The width of the table on a small screen; the size of Excel on a large one.
  const fitWidth = useCallback(
    (most: number) => {
      const room = (box.current?.clientWidth ?? 0) - SIDE - 2;
      return room > 0 && layout.used > 0
        ? within(Math.min(most, Math.floor((room / layout.used) * 100) / 100))
        : 1;
    },
    [layout.used],
  );

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => {
      if (el.clientWidth > 0 && el.clientWidth < 640 && !fitted) {
        setFitted(true);
        setZoom(Math.max(0.6, fitWidth(1)));
      }
      measureView();
    };
    measure();
    const follow = new ResizeObserver(measure);
    follow.observe(el);
    return () => follow.disconnect();
  }, [measureView, fitWidth, fitted]);

  // The place under the fingers stays there while the sheet grows.
  useLayoutEffect(() => {
    const el = box.current;
    const kept = anchor.current;
    anchor.current = null;
    if (!el || !kept) return;
    const ratio = zoom / kept.zoom;
    el.scrollLeft = (el.scrollLeft + kept.x) * ratio - kept.x;
    el.scrollTop = (el.scrollTop + kept.y) * ratio - kept.y;
  }, [zoom]);

  usePinch(box, (factor, origin) => {
    const el = box.current?.getBoundingClientRect();
    if (!el) return;
    anchor.current = {
      zoom,
      x: Math.max(0, origin.x - el.left - SIDE),
      y: Math.max(0, origin.y - el.top - HEAD),
    };
    setZoom(within(zoom * factor));
  });

  const show = useCallback((at: Layout, cell: At, size: number) => {
    const el = box.current;
    if (!el) return;
    const b = boxOf(at, rangeAt(at, cell.row, cell.column));
    const [left, top] = [b.left * size, b.top * size];
    const [right, bottom] = [left + b.width * size, top + b.height * size];
    const [width, height] = [el.clientWidth - SIDE, el.clientHeight - HEAD];
    if (left < el.scrollLeft || right > el.scrollLeft + width)
      el.scrollLeft =
        right - left > width ? left : Math.max(0, left - width / 4);
    if (top < el.scrollTop) el.scrollTop = top;
    else if (bottom > el.scrollTop + height)
      el.scrollTop = Math.max(0, bottom - height);
  }, []);

  function open(next: number) {
    setIndex(next);
    setFrom({ row: 0, column: 0 });
    setTo({ row: 0, column: 0 });
    box.current?.scrollTo(0, 0);
  }

  function result(next: number) {
    if (found.length === 0) return;
    const at = (next + found.length) % found.length;
    const f = found[at]!;
    setCurrent(at);
    const cell = { row: f.row, column: f.column };
    if (f.sheet !== index) setIndex(f.sheet);
    setFrom(cell);
    setTo(cell);
    const its =
      f.sheet === index ? layout : layoutOf(book.sheets[f.sheet]!, book.styles);
    requestAnimationFrame(() => show(its, cell, zoom));
  }

  function searchFor(typed: string) {
    setWords(typed);
    setCurrent(0);
    const first = findCells(book, typed)[0];
    if (!first) return;
    const cell = { row: first.row, column: first.column };
    if (first.sheet !== index) setIndex(first.sheet);
    setFrom(cell);
    setTo(cell);
    const its =
      first.sheet === index
        ? layout
        : layoutOf(book.sheets[first.sheet]!, book.styles);
    requestAnimationFrame(() => show(its, cell, zoom));
  }

  const openSearch = useCallback(() => {
    setSearch(true);
    setAsked((n) => n + 1);
  }, []);

  /** The cell under the pointer. */
  function under(e: React.PointerEvent | React.MouseEvent): At | null {
    const el = box.current;
    if (!el) return null;
    const area = el.getBoundingClientRect();
    const [x, y] = [e.clientX - area.left - SIDE, e.clientY - area.top - HEAD];
    if (
      x < 0 ||
      y < 0 ||
      x > el.clientWidth - SIDE ||
      y > el.clientHeight - HEAD
    )
      return null; // the letters, the numbers or the scroll bar
    return {
      row: indexAt(layout.tops, (y + el.scrollTop) / zoom),
      column: indexAt(layout.lefts, (x + el.scrollLeft) / zoom),
    };
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(rangeText(sheet, range));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false); // the browser refuses: nothing was copied, nothing is said
    }
  }

  const shown = view.width > 0 ? visible(layout, view) : [];
  const chosen = boxOf(layout, range);
  const active = sheet.cells.find(
    (c) => c[0] === range[0] && c[1] === range[1],
  );
  const sums = summary(sheet, range);
  const [width, height] = [
    layout.lefts[layout.columns]! * zoom,
    layout.tops[layout.rows]! * zoom,
  ];
  const rows: number[] = [];
  const columns: number[] = [];
  if (view.width > 0) {
    const [r, c] = [
      indexAt(layout.tops, view.top),
      indexAt(layout.lefts, view.left),
    ];
    for (let i = r; i <= indexAt(layout.tops, view.top + view.height); i++)
      rows.push(i);
    for (let i = c; i <= indexAt(layout.lefts, view.left + view.width); i++)
      columns.push(i);
  }

  return (
    <ReaderFrame
      label={name}
      full={full}
      onFull={setFull}
      onSearch={openSearch}
      primary={primary}
    >
      <Bar>
        <Zoom
          scale={zoom}
          fit={null}
          fits={[{ value: "width", label: "Largeur" }]}
          onScale={(s) => setZoom(within(s))}
          onFit={() => setZoom(fitWidth(MOST))}
          onStep={(d) => setZoom(within(nextZoom(zoom, d)))}
        />
        {sums.numbers > 1 && (
          <span
            role="status"
            className="order-last w-full px-2 text-sm text-slate-700 tabular-nums @xl/reader:order-none @xl/reader:w-auto"
          >
            Somme&nbsp;: <strong>{NUMBER.format(sums.sum)}</strong> ·
            Moyenne&nbsp;: {NUMBER.format(sums.sum / sums.numbers)} ·
            Nombre&nbsp;: {sums.numbers}
          </span>
        )}
        <div className="flex items-center">
          <BarButton
            icon={copied ? "check" : "copy"}
            label={copied ? "Copié" : "Copier la sélection"}
            onClick={() => void copy()}
          />
          <BarButton
            icon="tenders"
            label="Chercher"
            pressed={search}
            onClick={() => {
              if (search) {
                setSearch(false);
                setWords("");
              } else openSearch();
            }}
          />
          <BarLine />
          <FullButton full={full} onFull={setFull} />
        </div>
      </Bar>
      {search && (
        <SearchBar
          words={words}
          asked={asked}
          onWords={searchFor}
          onNext={() => result(current + 1)}
          onPrevious={() => result(current - 1)}
          onClose={() => {
            setSearch(false);
            setWords("");
            box.current?.focus();
          }}
          found={countLabel(
            { current: found.length ? current + 1 : 0, total: found.length },
            false,
          )}
          none={found.length === 0}
        />
      )}
      <div className="flex shrink-0 items-stretch border-b border-slate-300 bg-white text-sm">
        <span className="w-24 shrink-0 border-r border-slate-200 px-3 py-1.5 text-center font-medium text-slate-700 tabular-nums">
          {rangeName(range)}
        </span>
        <span
          aria-live="polite"
          className="max-h-16 min-w-0 flex-1 overflow-y-auto px-3 py-1.5 whitespace-pre-wrap text-slate-900 [overflow-wrap:anywhere]"
        >
          {active?.[2]}
          {active?.[5] && (
            <span className="ml-2 text-xs text-slate-500">{active[5]}</span>
          )}
        </span>
      </div>
      <div
        ref={box}
        tabIndex={0}
        role="group"
        aria-label={`Feuille ${sheet.name}`}
        className="relative min-h-0 flex-1 cursor-cell touch-pan-x touch-pan-y overflow-auto bg-white select-none focus-visible:outline-none"
        onScroll={measureView}
        onPointerDown={(e) => {
          if (e.pointerType !== "mouse" || e.button !== 0) return;
          const at = under(e);
          if (!at) return;
          holding.current = true;
          if (!e.shiftKey) setFrom(at);
          setTo(at);
        }}
        onPointerMove={(e) => {
          if (!holding.current) return;
          if (e.buttons === 0) holding.current = false;
          else {
            const at = under(e);
            if (at && (at.row !== to.row || at.column !== to.column)) setTo(at);
          }
        }}
        onPointerUp={() => {
          holding.current = false;
        }}
        onClick={(e) => {
          // a finger: a tap, never the start of a scroll
          if ((e.nativeEvent as PointerEvent).pointerType === "mouse") return;
          const at = under(e);
          if (!at) return;
          setFrom(at);
          setTo(at);
        }}
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "c") {
            e.preventDefault();
            void copy();
            return;
          }
          if (e.ctrlKey || e.metaKey || e.altKey || e.key === "Tab") return;
          const next = move(e.shiftKey ? to : from, e.key, layout);
          if (!next) return;
          e.preventDefault();
          if (!e.shiftKey) setFrom(next);
          setTo(next);
          show(layout, next, zoom);
        }}
      >
        <div
          className="relative"
          style={{ width: SIDE + width, height: HEAD + height }}
        >
          <div
            aria-hidden="true"
            className="sticky top-0 z-20 border-b border-slate-300 bg-slate-100 text-xs text-slate-600"
            style={{ height: HEAD }}
          >
            <div
              className="sticky left-0 z-10 border-r border-slate-300 bg-slate-100"
              style={{ width: SIDE, height: HEAD - 1 }}
            />
            {columns.map((c) => (
              <span
                key={c}
                className={`absolute top-0 flex items-center justify-center overflow-hidden border-r border-slate-300 ${c >= range[1] && c <= range[3] ? "bg-emerald-100 font-semibold text-brand-navy" : ""}`}
                style={{
                  left: SIDE + layout.lefts[c]! * zoom,
                  width: (layout.lefts[c + 1]! - layout.lefts[c]!) * zoom + 1,
                  height: HEAD - 1,
                }}
              >
                {columnName(c)}
              </span>
            ))}
          </div>
          <div
            aria-hidden="true"
            className="sticky left-0 z-10 border-r border-slate-300 bg-slate-100 text-xs text-slate-600 tabular-nums"
            style={{ width: SIDE, height }}
          >
            {rows.map((r) => (
              <span
                key={r}
                className={`absolute inset-x-0 flex items-center justify-center overflow-hidden border-b border-slate-300 ${r >= range[0] && r <= range[2] ? "bg-emerald-100 font-semibold text-brand-navy" : ""}`}
                style={{
                  top: layout.tops[r]! * zoom,
                  height: (layout.tops[r + 1]! - layout.tops[r]!) * zoom + 1,
                }}
              >
                {r + 1}
              </span>
            ))}
          </div>
          <div
            className="absolute font-[Calibri,Carlito,Arial,sans-serif] leading-tight"
            style={{ left: SIDE, top: HEAD, width, height }}
          >
            {view.width > 0 && <Grid layout={layout} view={view} zoom={zoom} />}
            {shown.map((d) => {
              const at = `${d.cell[0]}:${d.cell[1]}`;
              return (
                <div
                  key={at}
                  data-cell={`${columnName(d.cell[1])}${d.cell[0] + 1}`}
                  className={`absolute flex overflow-hidden ${here.has(at) ? "outline-2 -outline-offset-2 outline-amber-400" : ""}`}
                  style={look(d, layout, zoom)}
                >
                  <span className={here.has(at) ? "bg-amber-200" : ""}>
                    {d.cell[2]}
                  </span>
                </div>
              );
            })}
            <div
              aria-hidden="true"
              className={`pointer-events-none absolute z-[2] border-2 border-emerald-600 ${rangeName(range).includes(":") && sums.count > 1 ? "bg-emerald-500/10" : ""}`}
              style={{
                left: chosen.left * zoom,
                top: chosen.top * zoom,
                width: chosen.width * zoom + 1,
                height: chosen.height * zoom + 1,
              }}
            />
          </div>
        </div>
      </div>
      {(sheet.cut || book.uncounted) && (
        <p className="shrink-0 border-t border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
          {sheet.cut
            ? "Cette feuille est très longue : seul son début est affiché. Téléchargez le fichier pour tout voir."
            : "Certains totaux de ce fichier ne sont pas calculés ici : ils le seront dans Excel."}
        </p>
      )}
      <div className="flex shrink-0 items-center gap-3 border-t border-slate-300 bg-slate-50 pr-3">
        <div
          role="tablist"
          aria-label="Feuilles"
          className={`flex min-w-0 overflow-x-auto ${primary && !full ? "pr-16 @xl/reader:pr-32" : ""}`} // clear of the assistant's bubble
        >
          {book.sheets.map((s, i) => (
            <button
              key={s.number}
              type="button"
              role="tab"
              aria-selected={i === index}
              onClick={() => open(i)}
              className={`shrink-0 border-r border-slate-200 px-4 py-2 text-sm whitespace-nowrap focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy ${
                i === index
                  ? "bg-white font-semibold text-brand-navy shadow-[inset_0_-3px_0_#059669]"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {s.name}
            </button>
          ))}
        </div>
        {book.hidden > 0 && (
          <span className="shrink-0 text-xs text-slate-500 @max-md/reader:hidden">
            {book.hidden > 1
              ? `${book.hidden} feuilles masquées`
              : "1 feuille masquée"}
          </span>
        )}
      </div>
    </ReaderFrame>
  );
}
