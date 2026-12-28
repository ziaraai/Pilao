/**
 * The CRM's execution (ADR-059) as the screens see it: the team, the planning, the works and
 * the agent's page. Durations are minutes, days are "YYYY-MM-DD" (Paris), instants are UTC.
 */
import { apiAddress, type ListFilters } from "@/lib/list-filters";
import { formatDuration, parseHours } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import type {
  CrmAgent,
  CrmSlot,
  CrmVisit,
  ProjectStatus,
  VisitState,
} from "@/lib/types";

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
export function agentMessage(name: string, url: string): string {
  const first = name.split(" ")[0] || name;
  return (
    `Bonjour ${first}, voici votre lien pour voir vos passages et pointer vos heures ` +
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

/** The first tab is the one the list opens on: what is over leaves it by itself (ADR-103). */
export const PROJECT_FILTERS: {
  id: string;
  label: string;
  status: ProjectStatus | "open" | null;
}[] = [
  { id: "en-cours", label: "En cours", status: "open" },
  { id: "termines", label: "Terminés", status: "done" },
  { id: "annules", label: "Annulés", status: "cancelled" },
  { id: "tous", label: "Tous", status: null },
];

export type ProjectAction = "edit" | "finish" | "cancel" | "reopen" | "delete";

export function projectActions(status: ProjectStatus): ProjectAction[] {
  const open = status === "planned" || status === "in_progress";
  return open
    ? ["edit", "finish", "cancel", "delete"]
    : ["edit", "reopen", "delete"];
}

export function projectsPath(f: ListFilters): string {
  const status = PROJECT_FILTERS.find((o) => o.id === f.filter)?.status;
  return apiAddress("/crm/projects", status ? { status } : {}, f);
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

/** "2027-03" of "2027-03-14". */
export function monthOf(day: string): string {
  return day.slice(0, 7);
}

/** The month ``n`` months later (earlier when negative): "2027-01", -1 → "2026-12". */
export function shiftMonth(month: string, n: number): string {
  const [y, m] = month.split("-").map(Number);
  const index = y * 12 + (m - 1) + n;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

/** The days of the month view: from the Monday on or before the 1st to the Sunday on or
 * after the last day (28, 35 or 42 days). */
export function monthGrid(month: string): string[] {
  const first = `${month}-01`;
  const last = addDays(`${shiftMonth(month, 1)}-01`, -1);
  const start = mondayOf(first);
  const end = addDays(last, 6 - weekdayOf(last));
  const days: string[] = [];
  for (let d = start; d <= end; d = addDays(d, 1)) days.push(d);
  return days;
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

export type AgentRow = {
  agentId: string | null;
  name: string;
  days: Record<string, CrmVisit[]>;
};

/** The week's grid: one row per agent (a visit with two agents is in both rows), then a row
 * « Sans agent » when some visit has none. */
export function groupByAgent(
  visits: CrmVisit[],
  agents: CrmAgent[],
): AgentRow[] {
  const rows: AgentRow[] = agents.map((a) => ({
    agentId: a.id,
    name: a.name,
    days: {},
  }));
  const byId = new Map(rows.map((r) => [r.agentId, r]));
  const none: AgentRow = { agentId: null, name: "Sans agent", days: {} };
  const put = (row: AgentRow, v: CrmVisit) => (row.days[v.day] ??= []).push(v);
  for (const v of visits) {
    if (v.agents.length === 0) put(none, v);
    for (const a of v.agents) {
      let row = byId.get(a.agent_id);
      if (!row) {
        row = { agentId: a.agent_id, name: a.name, days: {} };
        byId.set(a.agent_id, row);
        rows.push(row);
      }
      put(row, v);
    }
  }
  return Object.keys(none.days).length ? [...rows, none] : rows;
}

const PARIS_PARTS = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Paris",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** How many minutes Paris is ahead of UTC at an instant (60 in winter, 120 in summer). */
function parisOffset(ms: number): number {
  const p = Object.fromEntries(
    PARIS_PARTS.formatToParts(new Date(ms)).map((x) => [x.type, x.value]),
  );
  const local = Date.UTC(
    Number(p.year),
    Number(p.month) - 1,
    Number(p.day),
    Number(p.hour),
    Number(p.minute),
  );
  return Math.round((local - Math.floor(ms / 60_000) * 60_000) / 60_000);
}

/** A clock (UTC instant) as the hour in Paris: « 07:05 ». */
export function clockText(iso: string | null): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

/** A Paris day and hour (« 07:05 ») as the UTC instant the API keeps. */
export function parisInstant(day: string, hm: string): string {
  const [y, m, d] = day.split("-").map(Number);
  const [h, mi] = hm.split(":").map(Number);
  const wall = Date.UTC(y, m - 1, d, h, mi);
  let at = wall - parisOffset(wall) * 60_000;
  at = wall - parisOffset(at) * 60_000;
  return new Date(at).toISOString();
}

/** « Aujourd'hui · jeudi 17 décembre », « Demain · … », « Hier · … », else the plain date. */
export function agentDayTitle(day: string, today: string): string {
  const date = new Intl.DateTimeFormat("fr-FR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  }).format(asDate(day));
  if (day === today) return `Aujourd'hui · ${date}`;
  if (day === addDays(today, 1)) return `Demain · ${date}`;
  if (day === addDays(today, -1)) return `Hier · ${date}`;
  return date;
}

/** A press of « J'arrive » / « Je pars » that waits on the phone for the network, with the time
 * it was made (the API keeps that time when it is plausible). */
export type PendingPress = {
  visitId: string;
  kind: "arrive" | "leave";
  at: string;
};

/** Adds a press at the end; a press made twice keeps its first time (as the API does). */
export function queuePress(
  queue: PendingPress[],
  press: PendingPress,
): PendingPress[] {
  if (queue.some((p) => p.visitId === press.visitId && p.kind === press.kind))
    return queue;
  return [...queue, press];
}

/** What waits for a visit: the time of each press, or null. */
export function pendingFor(
  queue: PendingPress[],
  visitId: string,
): { arrive: string | null; leave: string | null } {
  const at = (kind: PendingPress["kind"]) =>
    queue.find((p) => p.visitId === visitId && p.kind === kind)?.at ?? null;
  return { arrive: at("arrive"), leave: at("leave") };
}

export function dropSent(
  queue: PendingPress[],
  sent: PendingPress,
): PendingPress[] {
  return queue.filter(
    (p) => !(p.visitId === sent.visitId && p.kind === sent.kind),
  );
}

/** The queue as stored on the phone; anything unreadable is dropped. */
export function readQueue(raw: string | null): PendingPress[] {
  if (!raw) return [];
  try {
    const data: unknown = JSON.parse(raw);
    if (!Array.isArray(data)) return [];
    return data.filter(
      (p): p is PendingPress =>
        typeof p === "object" &&
        p !== null &&
        typeof p.visitId === "string" &&
        (p.kind === "arrive" || p.kind === "leave") &&
        typeof p.at === "string",
    );
  } catch {
    return [];
  }
}

/** The categorical colours of the charts, in their fixed order (validated palette). */
export const SERIES_COLOURS = [
  "#257de0",
  "#f47230",
  "#00b894",
  "#f2a600",
  "#ee7fac",
  "#008a17",
  "#6a4ce2",
  "#ec4647",
] as const;
export const OTHER_AGENT_COLOUR = "#94a3b8";

/** A colour per agent in the team's order, never cycled: past eight, grey. */
export function agentColours(agentIds: string[]): Record<string, string> {
  return Object.fromEntries(
    agentIds.map((id, i) => [id, SERIES_COLOURS[i] ?? OTHER_AGENT_COLOUR]),
  );
}
