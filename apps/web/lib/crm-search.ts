/** The search bar of the CRM (ADR-066): what each kind of record is called, and its list. */
import { apiAddress } from "@/lib/list-filters";
import type { SearchKind } from "@/lib/types";

export const SEARCH_KINDS: Record<
  SearchKind,
  {
    one: string;
    all: string;
    list: string;
    filters: boolean;
    /** The tab that shows everything, when the list opens on what is under way. */
    every?: string;
  }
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
    every: "tous",
  },
  project: {
    one: "Chantier",
    all: "les chantiers",
    list: "/crm/chantiers",
    filters: true,
    every: "tous",
  },
  quote: {
    one: "Devis",
    all: "les devis",
    list: "/crm/devis",
    filters: true,
    every: "tous",
  },
  invoice: {
    one: "Facture",
    all: "les factures",
    list: "/crm/factures",
    filters: true,
    every: "toutes",
  },
  order: {
    one: "Commande",
    all: "les commandes",
    list: "/crm/commandes",
    filters: true,
    every: "toutes",
  },
  bid: {
    one: "Dossier",
    all: "les dossiers",
    list: "/dossiers",
    filters: true,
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
  const { list, filters, every } = SEARCH_KINDS[kind];
  if (!filters) return list;
  return apiAddress(list, every ? { filtre: every } : {}, { q });
}
