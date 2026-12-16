/**
 * The CRM's execution (ADR-059) as the screens see it: the team, the planning, the works and
 * the agent's page. Durations are minutes, days are "YYYY-MM-DD" (Paris), instants are UTC.
 */
import { formatDuration, parseHours } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import type { CrmSlot, ProjectStatus, VisitState } from "@/lib/types";

/** 45 → « 45 min », 120 → « 2 h », 90 → « 1 h 30 ». */
export const durationText = formatDuration;

/** « 1,5 », « 1h30 », « 2 h », « 45 min » → minutes; null when unreadable. */
export function parseDuration(text: string): number | null {
  const t = text.trim().toLowerCase().replace(/\s+/g, "");
  const minutes = /^(\d{1,4})(min|mn|m)$/.exec(t);
  if (minutes) return Number(minutes[1]);
  return parseHours(t.replace(/h$/, ""));
}

/** The message that carries the agent's personal link. */
export function linkMessage(name: string, url: string): string {
  return (
    `Bonjour ${name}, voici votre lien pour voir vos passages et pointer vos heures ` +
    `(« J'arrive », « Je pars ») : ${url} — gardez-le pour vous, il ouvre votre page sans mot de passe.`
  );
}

export function smsHref(phone: string | null, text: string): string {
  const to = (phone ?? "").replace(/[^\d+]/g, "");
  return `sms:${to}?&body=${encodeURIComponent(text)}`;
}

export function whatsappHref(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

/** The route to an address, in the phone's map. */
export function mapsHref(address: string): string {
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(address)}`;
}

export const VISIT_STATE_LABELS: Record<VisitState, string> = {
  upcoming: "Prévu",
  in_progress: "En cours",
  done: "Fait",
  late: "En retard",
  cancelled: "Annulé",
};

export const PROJECT_STATUS_LABELS: Record<ProjectStatus, string> = {
  planned: "Prévu",
  in_progress: "En cours",
  done: "Terminé",
  cancelled: "Annulé",
};

export const PROJECT_FILTERS: {
  id: string;
  label: string;
  status: ProjectStatus | null;
}[] = [
  { id: "tous", label: "Tous", status: null },
  { id: "a-venir", label: "À venir", status: "planned" },
  { id: "en-cours", label: "En cours", status: "in_progress" },
  { id: "termines", label: "Terminés", status: "done" },
  { id: "annules", label: "Annulés", status: "cancelled" },
];

export function projectsPath(filter: string): string {
  const status = PROJECT_FILTERS.find((f) => f.id === filter)?.status;
  return status ? `/crm/projects?status=${status}` : "/crm/projects";
}

export const WEEKDAY_LABELS = [
  "Lundi",
  "Mardi",
  "Mercredi",
  "Jeudi",
  "Vendredi",
  "Samedi",
  "Dimanche",
];

/** Days are counted on the calendar alone (UTC noon), never shifted by a clock change. */
function asDate(day: string): Date {
  return new Date(`${day}T12:00:00Z`);
}

function asDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

export function addDays(day: string, n: number): string {
  const d = asDate(day);
  d.setUTCDate(d.getUTCDate() + n);
  return asDay(d);
}

/** 0 = Monday … 6 = Sunday. */
export function weekdayOf(day: string): number {
  return (asDate(day).getUTCDay() + 6) % 7;
}

export function mondayOf(day: string): string {
  return addDays(day, -weekdayOf(day));
}

export function weekDays(monday: string): string[] {
  return Array.from({ length: 7 }, (_, i) => addDays(monday, i));
}

/** Today in Paris, as "YYYY-MM-DD". */
export function parisToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Paris",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

/** « 07:00:00 » → « 07:00 ». */
export function hourText(time: string): string {
  return time.slice(0, 5);
}

const WEEKDAY_SHORT = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

function joinFrench(items: string[]): string {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} et ${items[items.length - 1]}`;
}

/** The rhythm in one line: « Lun. et jeu. à 07:00, 2 h » (days sharing an hour and a length
 * are grouped), « Toutes les 2 semaines : … » when it is not every week. */
export function scheduleSummary(slots: CrmSlot[], everyWeeks: number): string {
  if (slots.length === 0) return "Aucun passage prévu.";
  const groups = new Map<string, { days: number[]; slot: CrmSlot }>();
  for (const s of [...slots].sort((a, b) => a.weekday - b.weekday)) {
    const key = `${s.start_time}|${s.duration_minutes}`;
    const g = groups.get(key) ?? { days: [], slot: s };
    g.days.push(s.weekday);
    groups.set(key, g);
  }
  const text = [...groups.values()]
    .map(
      ({ days, slot }) =>
        `${joinFrench(days.map((d) => WEEKDAY_SHORT[d]))} à ${hourText(slot.start_time)}, ${durationText(slot.duration_minutes)}`,
    )
    .join(" ; ");
  if (everyWeeks > 1) return `Toutes les ${everyWeeks} semaines : ${text}`;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The colour of a visit's state. */
export function visitTone(state: VisitState): Tone {
  if (state === "late") return "danger";
  if (state === "done") return "ok";
  if (state === "in_progress") return "info";
  return "neutral";
}

/** « lun. 21 déc. »: a calendar day, never shifted through a time zone. */
export function dayText(day: string): string {
  return new Intl.DateTimeFormat("fr-FR", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(asDate(day));
}
