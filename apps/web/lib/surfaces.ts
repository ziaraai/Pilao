/**
 * Rules of « Mes cadences » and « Heures estimées » (ADR-062): the zones to clean read in the
 * DCE, divided by the company's own cadences. Pilao suggests names of rooms, never a figure.
 */
import { fileLabel } from "@/lib/prices";
import type {
  Cadence,
  Estimate,
  SurfaceLine,
  Surfaces,
  Zone,
} from "@/lib/types";

/** Names only: the figures are the company's. */
export const KIND_SUGGESTIONS = [
  "Bureaux",
  "Circulations et halls",
  "Escaliers",
  "Sanitaires",
  "Vestiaires et douches",
  "Salles de classe",
  "Salles de sport",
  "Cuisines et réfectoires",
  "Locaux techniques et réserves",
  "Parkings",
  "Vitrerie",
  "Abords extérieurs",
];
export const MAX_CADENCES = 60;
export const MAX_ZONES = 400;
const MAX_RATE = 100_000;
const MAX_AREA = 10_000_000;
const MAX_PASSES = 3_660;

/** « Hall  d'entrée » and « hall d'entree » are the same type of room. */
const folded = (name: string) =>
  name
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();

const french = (value: string | number, decimals: number) =>
  Number(value).toLocaleString("fr-FR", { maximumFractionDigits: decimals });

/** « 1 250,50 » or « 900 m² » → « 1250.50 »; null when empty; two decimals at most. */
export function decimalInput(
  text: string,
  max: number,
): string | null | "invalid" {
  const t = text
    .replace(/m[²2]\s*$/i, "")
    .replace(/\s+/g, "")
    .replace(",", ".");
  if (t === "") return null;
  if (!/^\d{1,9}(\.\d{1,2})?$/.test(t)) return "invalid";
  return Number(t) > 0 && Number(t) <= max ? t : "invalid";
}

export const areaInput = (text: string) => decimalInput(text, MAX_AREA);
export const passesInput = (text: string) => decimalInput(text, MAX_PASSES);

/** m² per hour; an empty or a tiny figure is refused: a cadence is always a real one. */
export function rateInput(text: string): string | null {
  const value = decimalInput(text, MAX_RATE);
  return value === null || value === "invalid" || Number(value) < 0.1
    ? null
    : value;
}
export const RATE_ERROR = "Indiquez les m² par heure (de 0,1 à 100 000).";

export type CadenceRow = { name: string; rate: string };

const isEmpty = (r: CadenceRow) => !r.name.trim() && !r.rate.trim();

/** What is wrong, by line number; an empty line is ignored. */
export function cadenceErrors(rows: CadenceRow[]): Record<number, string> {
  const errors: Record<number, string> = {};
  const seen = new Set<string>();
  rows.forEach((r, i) => {
    if (isEmpty(r)) return;
    const name = folded(r.name);
    if (!name) errors[i] = "Indiquez le type de local.";
    else if (seen.has(name))
      errors[i] = "Ce type de local est déjà dans la liste.";
    else if (rateInput(r.rate) === null) errors[i] = RATE_ERROR;
    seen.add(name);
  });
  return errors;
}

export function cadencesFromRows(rows: CadenceRow[]): Cadence[] {
  return rows
    .filter((r) => !isEmpty(r))
    .map((r) => ({
      name: r.name.trim(),
      m2_per_hour: rateInput(r.rate) as string,
    }));
}

/** The zones under their site, in the order of the documents. */
export function zonesBySite(zones: Zone[]): { site: string; zones: Zone[] }[] {
  const groups = new Map<string, Zone[]>();
  for (const z of zones) {
    const group = groups.get(z.site);
    if (group) group.push(z);
    else groups.set(z.site, [z]);
  }
  return [...groups].map(([site, list]) => ({ site, zones: list }));
}

/** « 38 zones · 12 450 m² à traiter · environ 1 620 h par an · 2 zones à compléter » */
export function surfacesSummary(s: Surfaces): string {
  const count = (n: number) => (n > 1 ? `${n} zones` : `${n} zone`);
  const hours = Number(s.year_hours);
  return [
    count(s.zones.length),
    `${french(s.area, 2)} m² à traiter`,
    hours > 0 ? `environ ${french(hours, hours < 10 ? 1 : 0)} h par an` : "",
    s.incomplete > 0 ? `${count(s.incomplete)} à compléter` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function zoneSource(z: Zone): string {
  return z.file
    ? `${fileLabel(z.file)}${z.page ? `, p. ${z.page}` : ""}`
    : "ajoutée à la main";
}

/** The types offered for a zone: the company's own, then those of the table and the usual
 * names, never twice the same. */
export function kindOptions(
  cadences: Cadence[],
  zones: Zone[],
): { mine: string[]; others: string[] } {
  const mine = cadences.map((c) => c.name);
  const seen = new Set(mine.map(folded));
  const others: string[] = [];
  for (const name of [...zones.map((z) => z.kind), ...KIND_SUGGESTIONS]) {
    if (!name || seen.has(folded(name))) continue;
    seen.add(folded(name));
    others.push(name);
  }
  return { mine, others };
}

/** The option that stands for a zone's type: « sanitaires » is « Sanitaires ». */
export function kindValue(
  kinds: { mine: string[]; others: string[] },
  kind: string,
): string {
  return (
    [...kinds.mine, ...kinds.others].find((k) => folded(k) === folded(kind)) ??
    ""
  );
}

/** [reference, text] of the price lines; the one a zone is tied to stays in the list. */
export function lineOptions(
  lines: SurfaceLine[],
  current: string | null,
): [string, string][] {
  const options: [string, string][] = lines.map((l) => [
    l.ref,
    `${l.label}${l.unit ? ` (${l.unit})` : ""}${l.section ? ` · ${l.section}` : ""}`,
  ]);
  if (current && !lines.some((l) => l.ref === current))
    options.push([current, "ligne qui n'est plus chiffrée"]);
  return options;
}

/** Reading again replaces the zones read: asked first. Null when nothing would be lost. */
export function confirmReread(zones: Zone[]): string | null {
  return zones.some((z) => z.file)
    ? "Relire les surfaces ? Les zones lues sont remplacées, avec vos corrections. Celles ajoutées à la main restent."
    : null;
}

export type ZoneForm = {
  site: string;
  room: string;
  kind: string;
  area: string;
  passes: string;
  line: string;
};

export const PASSES_ERROR =
  "Passages par an : un nombre, par exemple 260 pour 5 fois par semaine.";
export const AREA_ERROR = "Indiquez la surface en m².";

/** The zone typed by hand, or what is wrong with it. */
export function zoneFromForm(form: ZoneForm, id: string): Zone | string {
  if (!form.room.trim()) return "Indiquez le local ou la zone.";
  if (!form.kind) return "Choisissez le type de local.";
  const area = areaInput(form.area);
  if (area === null || area === "invalid") return AREA_ERROR;
  const passes = passesInput(form.passes);
  if (passes === "invalid") return PASSES_ERROR;
  return {
    id,
    site: form.site.trim(),
    room: form.room.trim(),
    kind: form.kind,
    area,
    frequency: "",
    passes,
    line: form.line || null,
    file: null,
    page: null,
  };
}

/** « Proposé : 2,5 h par jour »; null when there is no proposal. */
export function estimateText(e: Estimate): string | null {
  if (e.hours === null) return null;
  return `Proposé : ${french(e.hours, 4)} h${e.basis ? ` ${e.basis}` : ""}`;
}

/** What prevents a proposal, the first two things only: the table shows them all. */
export function missingEstimate(e: Estimate): string | null {
  if (e.hours !== null || !e.missing.length) return null;
  const more = e.missing.length - 2;
  if (more <= 0) return `Estimation : ${e.missing.join(", ")}`;
  return `Estimation : ${e.missing.slice(0, 2).join(", ")} et ${more} ${more > 1 ? "autres informations" : "autre information"}`;
}

export function sameHours(a: string | null, b: string | null): boolean {
  return a !== null && b !== null && Number(a) === Number(b);
}

/**
 * Saves a value that holds everything (the whole table): one request at a time, and while one
 * runs only the last value waits. An answer is applied when nothing newer is on its way, so
 * two quick corrections never undo each other.
 */
export function saveQueue<T, R>(
  send: (value: T) => Promise<R>,
  on: { done: (answer: R) => void; failed: (error: unknown) => void },
): (value: T) => void {
  let running = false;
  let waiting: { value: T } | null = null;
  async function run(value: T) {
    running = true;
    let next: { value: T } | null = { value };
    while (next) {
      let settle: () => void;
      try {
        const answer = await send(next.value);
        settle = () => on.done(answer);
      } catch (error) {
        settle = () => on.failed(error);
      }
      next = waiting;
      waiting = null;
      if (!next) {
        running = false;
        settle();
      }
    }
  }
  return (value) => {
    if (running) waiting = { value };
    else void run(value);
  };
}
