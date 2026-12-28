import Link from "next/link";
import type { ReactNode } from "react";

import { tableHead, tableRow } from "@/components/ui";

/** From which width of the page a list becomes a table (whole class names: Tailwind reads
 * them here). */
const WIDE = {
  "45rem": {
    head: "@[45rem]/page:grid",
    row: "@[45rem]/page:items-center @[45rem]/page:pr-3",
    menu: "@[45rem]/page:static",
  },
  "58rem": {
    head: "@[58rem]/page:grid",
    row: "@[58rem]/page:items-center @[58rem]/page:pr-3",
    menu: "@[58rem]/page:static",
  },
  "60rem": {
    head: "@[60rem]/page:grid",
    row: "@[60rem]/page:items-center @[60rem]/page:pr-3",
    menu: "@[60rem]/page:static",
  },
  "64rem": {
    head: "@5xl/page:grid",
    row: "@5xl/page:items-center @5xl/page:pr-3",
    menu: "@5xl/page:static",
  },
} as const;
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
        className={`relative grid gap-x-4 gap-y-1 py-3 pr-14 pl-5 hover:bg-emerald-50/60 ${WIDE[wide].row} ${grid}`}
      >
        {children}
        <div className={`absolute top-1.5 right-3 z-10 ${WIDE[wide].menu}`}>
          {menu}
        </div>
      </div>
      {below && <div className="px-5 pb-4">{below}</div>}
    </li>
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
