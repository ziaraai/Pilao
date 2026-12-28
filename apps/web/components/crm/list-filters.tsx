"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { Button, Empty, Input } from "@/components/ui";
import {
  isDay,
  isNarrowed,
  readFilters,
  writeFilters,
  type ListFilters,
} from "@/lib/list-filters";

type Change = (patch: Partial<ListFilters>) => void;

/** The filters of the list on screen, read from and written to its address. The page needs a
 * `<Suspense>` around it (`useSearchParams`). */
export function useListFilters(
  options: readonly { id: string }[],
  fallback: string,
): [ListFilters, Change] {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const value = readFilters(
    params,
    options.map((o) => o.id),
    fallback,
  );
  const change: Change = (patch) => {
    const query = writeFilters(
      params.toString(),
      { ...value, ...patch },
      fallback,
    );
    router.replace(query ? `${path}?${query}` : path, { scroll: false });
  };
  return [value, change];
}

/** A field that writes to the address a moment after the last key, and follows the address
 * when it changes by itself (« Précédent », « Effacer », a link). */
function useTyped(
  value: string,
  send: (text: string) => void,
  delay: number,
  complete: (text: string) => boolean = () => true,
): [string, (text: string) => void] {
  const [typed, setTyped] = useState(value);
  const [seen, setSeen] = useState(value);
  const [sent, setSent] = useState(value);
  if (value !== seen) {
    setSeen(value);
    if (value !== sent) {
      setTyped(value);
      setSent(value);
    }
  }
  const latest = useRef({ send, complete });
  useEffect(() => {
    latest.current = { send, complete };
  });
  useEffect(() => {
    const text = typed.trim();
    if (text === value || (text && !latest.current.complete(text))) return;
    const timer = setTimeout(() => {
      setSent(text);
      latest.current.send(text);
    }, delay);
    return () => clearTimeout(timer);
  }, [typed, value, delay]);
  return [typed, setTyped];
}

export function SearchBox({
  value,
  onChange,
  label,
  placeholder,
  className = "w-full @2xl/page:w-72",
}: {
  value: string;
  onChange: (q: string) => void;
  label: string;
  placeholder: string;
  className?: string;
}) {
  const [typed, setTyped] = useTyped(value, onChange, 300);
  return (
    <Input
      type="search"
      aria-label={label}
      placeholder={placeholder}
      maxLength={200}
      className={className}
      value={typed}
      onChange={(e) => setTyped(e.target.value)}
    />
  );
}

function DayBox({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (day: string) => void;
  label: string;
}) {
  const [typed, setTyped] = useTyped(value, onChange, 0, isDay);
  return (
    <Input
      type="date"
      aria-label={label}
      className="w-40"
      value={typed}
      onChange={(e) => setTyped(e.target.value)}
    />
  );
}

/** An empty list: why, and « Chercher partout » when the words were looked for in one tab. */
export function NothingFound({
  value,
  all,
  onChange,
  nothing,
  children,
}: {
  value: ListFilters;
  /** The tab that shows everything. */
  all: string;
  onChange: Change;
  /** « Aucun devis ne correspond à cette recherche. » */
  nothing: string;
  /** What to say when nothing was looked for. */
  children: ReactNode;
}) {
  if (!isNarrowed(value)) return <Empty>{children}</Empty>;
  return (
    <Empty>
      {nothing}
      {value.filter !== all && (
        <span className="mt-3 block">
          <Button variant="secondary" onClick={() => onChange({ filter: all })}>
            Chercher partout
          </Button>
        </span>
      )}
    </Empty>
  );
}

/** Above a list: its tabs, « Rechercher », and the dates when it has some. */
export function ListFilterBar({
  label,
  options,
  value,
  onChange,
  search,
  dates,
}: {
  label: string;
  options: readonly { id: string; label: string }[];
  value: ListFilters;
  onChange: Change;
  search: { label: string; placeholder: string };
  dates?: string; // what the dates are: « Date du devis »
}) {
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-3 @2xl/page:flex-row @2xl/page:items-center @2xl/page:justify-between">
        <div role="group" aria-label={label} className="flex flex-wrap gap-2">
          {options.map((o) => (
            <button
              key={o.id}
              type="button"
              aria-pressed={value.filter === o.id}
              onClick={() => onChange({ filter: o.id })}
              className={`rounded-full px-3 py-1.5 text-sm font-medium ring-1 ring-inset ${value.filter === o.id ? "bg-brand-navy text-white ring-brand-navy" : "bg-white text-slate-800 ring-slate-300 hover:bg-slate-50"}`}
            >
              {o.label}
            </button>
          ))}
        </div>
        <SearchBox
          value={value.q}
          onChange={(q) => onChange({ q })}
          label={search.label}
          placeholder={search.placeholder}
        />
      </div>
      {(dates || isNarrowed(value)) && (
        <div className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
          {dates && (
            <>
              <span>{dates} : du</span>
              <DayBox
                value={value.from}
                onChange={(from) => onChange({ from })}
                label={`${dates}, à partir du`}
              />
              <span>au</span>
              <DayBox
                value={value.to}
                onChange={(to) => onChange({ to })}
                label={`${dates}, jusqu'au`}
              />
            </>
          )}
          {isNarrowed(value) && (
            <Button
              variant="ghost"
              onClick={() => onChange({ q: "", from: "", to: "" })}
            >
              Effacer la recherche
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
