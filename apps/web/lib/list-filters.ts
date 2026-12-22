/**
 * The filters of a list live in its address (ADR-066): `?filtre=`, `?q=`, `?du=`, `?au=`. A
 * reload, « Précédent » or a link give the same list back; an unknown value is ignored.
 */
export type ListFilters = {
  filter: string;
  q: string;
  from: string; // a day (2026-12-01), or ""
  to: string;
};
export type ListSearch = Pick<ListFilters, "q" | "from" | "to">;

const SEARCH_MAX = 200; // the API's limit

/** A real day of this century: a date field gives « 0202-12-01 » while its year is typed. */
export function isDay(text: string): boolean {
  if (!/^20\d{2}-\d{2}-\d{2}$/.test(text)) return false;
  const day = new Date(`${text}T12:00:00Z`);
  return !Number.isNaN(+day) && day.toISOString().startsWith(text);
}

/** The filters written in an address; `ids` are the tabs the list knows. */
export function readFilters(
  params: { get(name: string): string | null },
  ids: readonly string[],
  fallback: string,
): ListFilters {
  const filter = params.get("filtre") ?? "";
  const day = (name: string) => {
    const text = params.get(name) ?? "";
    return isDay(text) ? text : "";
  };
  return {
    filter: ids.includes(filter) ? filter : fallback,
    q: (params.get("q") ?? "").trim().slice(0, SEARCH_MAX),
    from: day("du"),
    to: day("au"),
  };
}

/** The query of the address with these filters; what is not a filter stays as it was. */
export function writeFilters(
  current: string,
  value: ListFilters,
  fallback: string,
): string {
  const params = new URLSearchParams(current);
  const set = (name: string, text: string) =>
    text ? params.set(name, text) : params.delete(name);
  set("filtre", value.filter === fallback ? "" : value.filter);
  set("q", value.q.trim());
  set("du", value.from);
  set("au", value.to);
  return params.toString();
}

/** The API's address for a list: its own parameters, then the words and the dates. */
export function apiAddress(
  base: string,
  own: Record<string, string>,
  search: Partial<ListSearch>,
): string {
  const params = new URLSearchParams(own);
  if (search.q?.trim()) params.set("q", search.q.trim());
  if (search.from) params.set("from", search.from);
  if (search.to) params.set("to", search.to);
  const query = params.toString();
  return query ? `${base}?${query}` : base;
}

/** A search or a date is set: an empty list says so, instead of « ajoutez le premier ». */
export function isNarrowed(search: Partial<ListSearch>): boolean {
  return Boolean(search.q?.trim() || search.from || search.to);
}

function plain(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^0-9a-z]+/g, " ")
    .trim();
}

/** The search of the API, for a list already here: every word, in any order. */
export function matchesWords(
  q: string,
  texts: readonly (string | null | undefined)[],
): boolean {
  const text = plain(texts.filter(Boolean).join(" "));
  return plain(q)
    .split(" ")
    .every((word) => text.includes(word));
}
