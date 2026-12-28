import Link from "next/link";
import { createContext, type ReactNode, useContext } from "react";

import { tableHead, tableRow } from "@/components/ui";

/** From which width of the page a list becomes a table (whole class names: Tailwind reads
 * them here). Under it, columns without their names; on a phone, a few short lines. */
const COLUMNS = {
  row: "@2xl/page:grid @2xl/page:gap-x-4 @2xl/page:gap-y-1 @2xl/page:pr-14 @2xl/page:pl-5",
  cell: "@2xl/page:order-none @2xl/page:m-0 @2xl/page:max-w-none @2xl/page:p-0",
  none: "hidden @2xl/page:block",
};
const WIDE = {
  "45rem": {
    head: "@[45rem]/page:grid",
    row: "@[45rem]/page:grid @[45rem]/page:gap-x-4 @[45rem]/page:items-center @[45rem]/page:pr-3 @[45rem]/page:pl-5",
    menu: "@[45rem]/page:static",
    cell: "@[45rem]/page:order-none @[45rem]/page:m-0 @[45rem]/page:max-w-none @[45rem]/page:p-0",
    none: "hidden @[45rem]/page:block",
    label: "@[45rem]/page:hidden",
    only: "@[45rem]/page:hidden",
    right: "@[45rem]/page:text-right",
  },
  "58rem": {
    head: "@[58rem]/page:grid",
    row: `${COLUMNS.row} @[58rem]/page:items-center @[58rem]/page:pr-3`,
    menu: "@[58rem]/page:static",
    cell: COLUMNS.cell,
    none: COLUMNS.none,
    label: "@[58rem]/page:hidden",
    only: "@2xl/page:hidden",
    right: "@[58rem]/page:text-right",
  },
  "60rem": {
    head: "@[60rem]/page:grid",
    row: `${COLUMNS.row} @[60rem]/page:items-center @[60rem]/page:pr-3`,
    menu: "@[60rem]/page:static",
    cell: COLUMNS.cell,
    none: COLUMNS.none,
    label: "@[60rem]/page:hidden",
    only: "@2xl/page:hidden",
    right: "@[60rem]/page:text-right",
  },
} as const;
const RowWide = createContext<Wide>("58rem");
export type Wide = keyof typeof WIDE;

/** The names of the columns; ``grid`` ends with the menu's own column (2.5rem). */
export function ListHead({
  grid,
  wide,
  children,
}: {
  grid: string;
  wide: Wide;
  children: ReactNode;
}) {
  return (
    <div
      aria-hidden="true"
      className={`hidden gap-x-4 py-2 pr-3 pl-5 ${WIDE[wide].head} ${grid} ${tableHead}`}
    >
      {children}
      <span />
    </div>
  );
}

/** A line of a list (ADR-103): the whole of it opens the record (its ``RowTitle``), « ⋯ » is
 * its last column on a computer, its corner on a phone. ``below``: what opens under it. */
export function ListRow({
  grid,
  wide,
  menu,
  below,
  className = "",
  rowRef,
  children,
}: {
  grid: string;
  wide: Wide;
  menu?: ReactNode;
  below?: ReactNode;
  className?: string;
  rowRef?: React.Ref<HTMLLIElement>;
  children: ReactNode;
}) {
  return (
    <li ref={rowRef} className={`${tableRow} ${className}`}>
      <div
        className={`relative flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-4 py-3 hover:bg-emerald-50/60 ${WIDE[wide].row} ${grid}`}
      >
        <RowWide value={wide}>{children}</RowWide>
        {/* on a phone, the facts start under the lines, never beside the title */}
        <span
          aria-hidden="true"
          className={`order-3 h-0 basis-full ${WIDE[wide].only}`}
        />
        <div className={`absolute top-1.5 right-3 z-10 ${WIDE[wide].menu}`}>
          {menu}
        </div>
      </div>
      {below && <div className="px-5 pb-4">{below}</div>}
    </li>
  );
}

/** Where a cell goes on a phone (ADR-104): the title and the state side by side on the first
 * line (« ⋯ » keeps its corner), a line of its own, then the figure that matters most and the
 * small facts, one after the other. */
const PLACE = {
  title: "order-1 max-w-[calc(100%-2.5rem)]",
  state: "order-2 mr-10",
  line: "order-3 basis-full pr-8",
  figure: "order-4",
  fact: "order-5",
} as const;

/** A cell of a line: a column on a computer. ``label`` names a fact while the columns have no
 * names; ``none``: nothing to say, so nothing on a phone and « — » in its column. */
export function RowCell({
  at,
  label,
  none = false,
  right = false,
  className = "text-sm text-slate-800",
  children,
}: {
  at: keyof typeof PLACE;
  label?: string;
  none?: boolean;
  right?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  const wide = WIDE[useContext(RowWide)];
  return (
    <div
      className={`min-w-0 ${PLACE[at]} ${wide.cell} ${right ? wide.right : ""} ${none ? wide.none : ""} ${className}`}
    >
      {label && <span className={`font-normal ${wide.label}`}>{label} : </span>}
      {none ? "—" : children}
    </div>
  );
}

const TITLE =
  "text-left font-semibold break-words text-brand-navy underline-offset-2 after:absolute after:inset-0 hover:underline";

/** What a click anywhere on the line opens: its page, or a panel under it (``onOpen``). */
export function RowTitle({
  href,
  onOpen,
  open,
  children,
}: {
  href?: string;
  onOpen?: () => void;
  open?: boolean;
  children: ReactNode;
}) {
  return href ? (
    <Link href={href} className={TITLE}>
      {children}
    </Link>
  ) : (
    <button
      type="button"
      aria-expanded={open}
      onClick={onOpen}
      className={TITLE}
    >
      {children}
    </button>
  );
}

/** A link or a button of its own on a line that opens as a whole. */
export function RowOwn({ children }: { children: ReactNode }) {
  return <span className="relative z-10">{children}</span>;
}
