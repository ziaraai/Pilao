/**
 * The CRM (ADR-058) as the screens see it: names, filters and small helpers. Amounts go
 * through `formatCents`, dates through `formatDate` (lib/format.ts).
 */
import { apiAddress, type ListFilters } from "@/lib/list-filters";
import type {
  Billing,
  ClientKind,
  ContractFlag,
  ContractStatus,
  CrmQuote,
  LostReason,
  QuoteFlag,
  QuoteStage,
} from "@/lib/types";

export const KIND_LABELS: Record<ClientKind, string> = {
  company: "Entreprise",
  public: "Acheteur public",
  individual: "Particulier",
};

export const CLIENT_FILTERS: {
  id: string;
  label: string;
  query: Record<string, string>;
}[] = [
  { id: "tous", label: "Tous", query: {} },
  { id: "entreprises", label: "Entreprises", query: { kind: "company" } },
  { id: "publics", label: "Acheteurs publics", query: { kind: "public" } },
  {
    id: "particuliers",
    label: "Particuliers",
    query: { kind: "individual" },
  },
  {
    id: "avec-contrat",
    label: "Avec contrat",
    query: { with_contract: "true" },
  },
  { id: "archives", label: "Archivés", query: { archived: "true" } },
];

/** The query of the list for a filter tab (an unknown one: every client). */
export function filterQuery(id: string): Record<string, string> {
  return CLIENT_FILTERS.find((f) => f.id === id)?.query ?? {};
}

/** The address of the list of clients, with its filter and its search. */
export function clientsPath(f: Pick<ListFilters, "filter" | "q">): string {
  return apiAddress("/crm/clients", filterQuery(f.filter), { q: f.q });
}

const HISTORY_LABELS: Record<string, string> = {
  quote: "Devis",
  contract: "Contrat",
  bid: "Dossier d'appel d'offres",
  note: "Note",
};

export function historyLabel(kind: string): string {
  return HISTORY_LABELS[kind] ?? kind;
}

/** What the « SIRET ou nom de l'entreprise » field asks the directory: a SIRET (14 digits),
 * a name (3 characters or more), or nothing yet. */
export function searchKind(text: string): "siret" | "name" | null {
  const compact = text.replace(/\s/g, "");
  if (/^\d{14}$/.test(compact)) return "siret";
  if (/^\d+$/.test(compact)) return null;
  return text.trim().length >= 3 ? "name" : null;
}

export const STAGE_LABELS: Record<QuoteStage, string> = {
  draft: "Brouillon",
  sent: "Envoyé",
  accepted: "Accepté",
  lost: "Perdu",
};

export const QUOTE_FLAG_LABELS: Record<QuoteFlag, string> = {
  follow_up: "À relancer",
  expiring: "Expire bientôt",
  expired: "Expiré",
};

export const LOST_REASONS: { id: LostReason; label: string }[] = [
  { id: "price", label: "Prix" },
  { id: "delay", label: "Délai" },
  { id: "competitor", label: "Un concurrent" },
  { id: "no_follow_up", label: "Sans suite" },
  { id: "other", label: "Autre" },
];

/** The first tab is the one the list opens on: what is over leaves it by itself (ADR-103). */
export const QUOTE_FILTERS: {
  id: string;
  label: string;
  stage: QuoteStage | "open" | null;
}[] = [
  { id: "en-cours", label: "En cours", stage: "open" },
  { id: "brouillons", label: "Brouillons", stage: "draft" },
  { id: "envoyes", label: "Envoyés", stage: "sent" },
  { id: "acceptes", label: "Acceptés", stage: "accepted" },
  { id: "perdus", label: "Perdus", stage: "lost" },
  { id: "tous", label: "Tous", stage: null },
];

/** The address of the list of quotes for its filters (an unknown tab: every quote). */
export function quotesPath(f: ListFilters): string {
  const stage = QUOTE_FILTERS.find((o) => o.id === f.filter)?.stage;
  return apiAddress("/crm/quotes", stage ? { stage } : {}, f);
}

export type QuoteAction =
  | "see"
  | "send"
  | "mark_sent"
  | "accept"
  | "lose"
  | "contract"
  | "project"
  | "copy"
  | "redraft"
  | "delete";

/** What « ⋯ » offers on a quote. Sent or signed, it is never deleted; a consultation's quote
 * is copied and deleted in its dossier. */
export function quoteActions(
  quote: Pick<CrmQuote, "stage" | "status" | "has_pdf" | "bid_id">,
): QuoteAction[] {
  const { stage } = quote;
  const ready = quote.status === "ready";
  const waiting = stage === "draft" || stage === "sent";
  const actions: QuoteAction[] = [];
  if (ready && quote.has_pdf) actions.push("see");
  if (ready && quote.has_pdf && waiting) actions.push("send");
  if (ready && stage === "draft") actions.push("mark_sent");
  if (waiting) actions.push("accept", "lose");
  if (stage === "accepted") actions.push("contract", "project");
  if (!quote.bid_id) actions.push("copy");
  if (stage !== "draft") actions.push("redraft");
  else if (!quote.bid_id) actions.push("delete");
  return actions;
}

/** « 26,7 % » from basis points (2667); « — » when unknown. */
export function percent(bp: number | null): string {
  if (bp == null) return "—";
  const value = (bp / 100).toLocaleString("fr-FR", {
    maximumFractionDigits: 1,
  });
  return `${value} %`;
}

/** The margin next to the total of a quote (never on its document): a line without cost
 * price leaves it « à compléter », a quote with a price file has none. */
export function marginText(marginBp: number | null, costsMissing: boolean) {
  if (costsMissing) return "coûts à compléter";
  return percent(marginBp);
}

export const CONTRACT_STATUS_LABELS: Record<ContractStatus, string> = {
  active: "Actif",
  paused: "En pause",
  stopped: "Arrêté",
};

export const CONTRACT_FLAG_LABELS: Record<ContractFlag, string> = {
  notice_soon: "Préavis proche",
  renewal_soon: "Échéance proche",
};

export const BILLING_LABELS: Record<Billing, string> = {
  monthly: "Mensuelle",
  quarterly: "Trimestrielle",
  yearly: "Annuelle",
};

const PERIODS: Record<string, string> = {
  week: "par semaine",
  month: "par mois",
  year: "par an",
};

export const PERIOD_OPTIONS = [
  { id: "week", label: "par semaine" },
  { id: "month", label: "par mois" },
  { id: "year", label: "par an" },
] as const;

/** « 3 passages par semaine · le lundi », or the note alone (« à la demande »). */
export function frequencyText(
  count: number | null,
  period: string | null,
  note: string | null,
): string {
  const parts: string[] = [];
  if (count != null && period && PERIODS[period])
    parts.push(`${count} passage${count > 1 ? "s" : ""} ${PERIODS[period]}`);
  if (note?.trim()) parts.push(note.trim());
  return parts.length ? parts.join(" · ") : "—";
}

export const CONTRACT_FILTERS: {
  id: string;
  label: string;
  status: ContractStatus | null;
}[] = [
  { id: "actifs", label: "Actifs", status: "active" },
  { id: "en-pause", label: "En pause", status: "paused" },
  { id: "arretes", label: "Arrêtés", status: "stopped" },
  { id: "tous", label: "Tous", status: null },
];

/** The address of the list of contracts for its filters (an unknown tab: every contract). */
export function contractsPath(f: Pick<ListFilters, "filter" | "q">): string {
  const status = CONTRACT_FILTERS.find((o) => o.id === f.filter)?.status;
  return apiAddress("/crm/contracts", status ? { status } : {}, { q: f.q });
}

export type ContractAction = "edit" | "pause" | "resume" | "stop" | "delete";

export function contractActions(status: ContractStatus): ContractAction[] {
  const moves: Record<ContractStatus, ContractAction[]> = {
    active: ["pause", "stop"],
    paused: ["resume", "stop"],
    stopped: ["resume"],
  };
  return ["edit", ...moves[status], "delete"];
}

function dayNumber(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86_400_000;
}

function shortDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

/** « valable jusqu'au 12/02/2027 (dans 5 jours) », « (demain) », « (aujourd'hui) », or
 * « expiré depuis le 04/02/2027 »; nothing without a date. */
export function validUntilText(
  validUntil: string | null,
  today: string,
): string {
  if (!validUntil) return "";
  const left = dayNumber(validUntil) - dayNumber(today);
  if (left < 0) return `expiré depuis le ${shortDate(validUntil)}`;
  const when =
    left === 0 ? "aujourd'hui" : left === 1 ? "demain" : `dans ${left} jours`;
  return `valable jusqu'au ${shortDate(validUntil)} (${when})`;
}
