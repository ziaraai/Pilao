/** The search bar of the CRM (ADR-066): what each kind of record is called, and its list. */
import { apiAddress } from "@/lib/list-filters";
import type { SearchKind } from "@/lib/types";

export const SEARCH_KINDS: Record<
  SearchKind,
  { one: string; all: string; list: string; filters: boolean }
> = {
  client: {
    one: "Client",
    all: "les clients",
    list: "/crm/clients",
    filters: true,
  },
  contract: {
    one: "Contrat",
    all: "les contrats",
    list: "/crm/contrats",
    filters: true,
  },
  project: {
    one: "Chantier",
    all: "les chantiers",
    list: "/crm/chantiers",
    filters: true,
  },
  quote: { one: "Devis", all: "les devis", list: "/crm/devis", filters: true },
  invoice: {
    one: "Facture",
    all: "les factures",
    list: "/crm/factures",
    filters: true,
  },
  order: {
    one: "Commande",
    all: "les commandes",
    list: "/crm/commandes",
    filters: true,
  },
  bid: {
    one: "Dossier",
    all: "les dossiers",
    list: "/dossiers",
    filters: false,
  },
  agent: {
    one: "Agent",
    all: "les agents",
    list: "/crm/equipe",
    filters: false,
  },
  product: {
    one: "Article",
    all: "les articles",
    list: "/crm/stock",
    filters: true,
  },
  supplier: {
    one: "Fournisseur",
    all: "les fournisseurs",
    list: "/crm/commandes?onglet=fournisseurs",
    filters: false,
  },
};

/** The list of a kind, with the same words when it can take them. */
export function moreHref(kind: SearchKind, q: string): string {
  const { list, filters } = SEARCH_KINDS[kind];
  if (!filters) return list;
  // the contracts open on « Actifs »: a stopped one must be found too
  return apiAddress(list, kind === "contract" ? { filtre: "tous" } : {}, { q });
}
