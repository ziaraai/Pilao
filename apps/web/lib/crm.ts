/**
 * The CRM (ADR-058) as the screens see it: names, filters and small helpers. Amounts go
 * through `formatCents`, dates through `formatDate` (lib/format.ts).
 */
import type {
  ClientKind,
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
];

/** The query of the list for a filter tab (an unknown one: every client). */
export function filterQuery(id: string): Record<string, string> {
  return CLIENT_FILTERS.find((f) => f.id === id)?.query ?? {};
}

/** The address of the list of clients, with its filter and its search. */
export function clientsPath(filter: string, q: string): string {
  const params = new URLSearchParams(filterQuery(filter));
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  return query ? `/crm/clients?${query}` : "/crm/clients";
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

export const QUOTE_FILTERS: { id: string; label: string }[] = [
  { id: "tous", label: "Tous" },
  { id: "draft", label: "Brouillons" },
  { id: "sent", label: "Envoyés" },
  { id: "accepted", label: "Acceptés" },
  { id: "lost", label: "Perdus" },
];

/** The address of the list of quotes for a stage tab (an unknown one: every quote). */
export function quotesPath(filter: string): string {
  return Object.hasOwn(STAGE_LABELS, filter)
    ? `/crm/quotes?stage=${filter}`
    : "/crm/quotes";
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
