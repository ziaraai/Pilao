/**
 * The CRM (ADR-058) as the screens see it: names, filters and small helpers. Amounts go
 * through `formatCents`, dates through `formatDate` (lib/format.ts).
 */
import type { ClientKind } from "@/lib/types";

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
