/**
 * The modules of Pilao (lot 3, ADR-041), as the company space sees them: which menu entries
 * belong to which module, and to which workspace (ADR-058: « Appels d'offres » and « CRM »,
 * the open one folds the other). The API is the authority (`me.modules`, `module_disabled`);
 * this file only decides what to show.
 */
import type { IconName } from "@/components/icon";

export type ModuleKey = "veille" | "reponse" | "crm" | "demandes" | "assistant";
export type WorkspaceKey = "appels-offres" | "crm";

export type NavItem = {
  href: string;
  label: string;
  icon: IconName;
  module: ModuleKey | null; // null: in every company that has its workspace
  workspace: WorkspaceKey | null; // null: common to every company (after a line)
  prices?: true; // made of prices: only for an account that sees them (ADR-066)
};

export const NAV: NavItem[] = [
  {
    href: "/tableau-de-bord",
    label: "Tableau de bord",
    icon: "dashboard",
    module: null,
    workspace: "appels-offres",
  },
  {
    href: "/annonces",
    label: "Annonces",
    icon: "tenders",
    module: "veille",
    workspace: "appels-offres",
  },
  {
    href: "/dossiers",
    label: "Dossiers",
    icon: "bids",
    module: "reponse",
    workspace: "appels-offres",
  },
  {
    href: "/coffre-fort",
    label: "Coffre-fort",
    icon: "vault",
    module: "reponse",
    workspace: "appels-offres",
  },
  {
    href: "/documents",
    label: "Base documentaire",
    icon: "documents",
    module: "reponse",
    workspace: "appels-offres",
  },
  {
    href: "/crm",
    label: "Tableau de bord",
    icon: "dashboard",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/demandes",
    label: "Demandes",
    icon: "requests",
    module: "demandes",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/crm/planning",
    label: "Planning",
    icon: "planning",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/clients",
    label: "Clients",
    icon: "clients",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/devis",
    label: "Devis",
    icon: "quotes",
    module: "crm",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/crm/contrats",
    label: "Contrats",
    icon: "contracts",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/chantiers",
    label: "Chantiers",
    icon: "projects",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/a-emporter",
    label: "À emporter",
    icon: "pick",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/stock",
    label: "Stock",
    icon: "stock",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/commandes",
    label: "Commandes",
    icon: "orders",
    module: "crm",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/crm/factures",
    label: "Factures",
    icon: "invoice",
    module: "crm",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/crm/statistiques",
    label: "Statistiques",
    icon: "chart",
    module: "crm",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/crm/equipe",
    label: "Équipe",
    icon: "team",
    module: "crm",
    workspace: "crm",
  },
  {
    href: "/crm/reglages",
    label: "Réglages",
    icon: "settings",
    module: "crm",
    workspace: "crm",
    prices: true,
  },
  {
    href: "/profil",
    label: "Profil",
    icon: "profile",
    module: null,
    workspace: null,
  },
];

const WORKSPACES: Record<
  WorkspaceKey,
  { label: string; home: string; icon: IconName }
> = {
  "appels-offres": {
    label: "Appels d'offres",
    home: "/tableau-de-bord",
    icon: "tenders",
  },
  crm: { label: "CRM", home: "/crm", icon: "clients" },
};

/** What a company has when nothing says otherwise (the API's default, too). */
export const DEFAULT_MODULES: string[] = ["veille", "reponse"];

/** The modules of the registry, in its order (lot 4: plan form). */
export const MODULE_KEYS: string[] = [
  "veille",
  "reponse",
  "crm",
  "demandes",
  "assistant",
];
/** What a new plan has at first: the clients' requests (ADR-095) and the assistant (ADR-069)
 * are ticked on purpose. */
export const NEW_PLAN_MODULES = MODULE_KEYS.filter(
  (k) => k !== "assistant" && k !== "demandes",
);

const MODULE_NAMES: Record<string, string> = {
  veille: "Veille des annonces",
  reponse: "Réponse aux appels d'offres",
  crm: "CRM",
  demandes: "Demandes de clients",
  assistant: "Assistant",
};

export function moduleName(key: string): string {
  return MODULE_NAMES[key] ?? key;
}

export function hasModule(modules: string[], key: ModuleKey): boolean {
  return modules.includes(key);
}

/** The assistant answers this account: the module, and the conditions accepted. */
export const assisted = (me: {
  modules: string[];
  terms_current?: boolean;
}): boolean => hasModule(me.modules, "assistant") && me.terms_current !== false;

/** The workspaces of a company: « Appels d'offres » with the watch or the answers (or with
 * no module at all, as before the CRM), « CRM » with the CRM. */
export function workspacesOf(modules: string[]): WorkspaceKey[] {
  const out: WorkspaceKey[] = [];
  if (
    hasModule(modules, "veille") ||
    hasModule(modules, "reponse") ||
    !hasModule(modules, "crm")
  )
    out.push("appels-offres");
  if (hasModule(modules, "crm")) out.push("crm");
  return out;
}

function shown(
  item: NavItem,
  modules: string[],
  spaces: WorkspaceKey[],
  seesPrices: boolean,
) {
  return (
    (seesPrices || !item.prices) &&
    (item.workspace === null || spaces.includes(item.workspace)) &&
    (item.module === null || hasModule(modules, item.module))
  );
}

/** The menu of a company, flat: its workspaces' entries, then the common ones. */
export function visibleNav(modules: string[], seesPrices = true): NavItem[] {
  const spaces = workspacesOf(modules);
  return NAV.filter((item) => shown(item, modules, spaces, seesPrices));
}

/** The menu by workspace: a header (name, home page) and the entries of each. */
export function menuGroups(
  modules: string[],
  seesPrices = true,
): {
  key: WorkspaceKey;
  label: string;
  home: string;
  icon: IconName;
  items: NavItem[];
}[] {
  const spaces = workspacesOf(modules);
  return spaces.map((key) => ({
    key,
    ...WORKSPACES[key],
    items: NAV.filter(
      (item) =>
        item.workspace === key && shown(item, modules, spaces, seesPrices),
    ),
  }));
}

/** The entries every company has, shown after a line (Profil). */
export function commonNav(modules: string[]): NavItem[] {
  return visibleNav(modules).filter((item) => item.workspace === null);
}

function under(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** The workspace a page belongs to; null for the pages of every workspace. */
export function workspaceOfPath(pathname: string): WorkspaceKey | null {
  if (under(pathname, "/crm")) return "crm";
  if (under(pathname, "/profil") || under(pathname, "/accueil")) return null;
  return "appels-offres";
}

function isWorkspace(value: string | null): value is WorkspaceKey {
  return value === "appels-offres" || value === "crm";
}

/** The workspace opened in the menu: the page's own, else the one used last, else the first. */
export function openWorkspace(
  pathname: string,
  modules: string[],
  remembered: string | null,
): WorkspaceKey {
  const spaces = workspacesOf(modules);
  const own = workspaceOfPath(pathname);
  if (own && spaces.includes(own)) return own;
  if (isWorkspace(remembered) && spaces.includes(remembered)) return remembered;
  return spaces[0];
}

/** The entry lit in the menu: the longest one the page is in. */
export function activeHref(pathname: string, items: NavItem[]): string | null {
  let best: string | null = null;
  for (const item of items) {
    if (under(pathname, item.href) && (!best || item.href.length > best.length))
      best = item.href;
  }
  return best;
}

/** The first page of a company: the home of the workspace used last, else of its first. */
export function homeFor(modules: string[], remembered: string | null): string {
  return WORKSPACES[openWorkspace("/accueil", modules, remembered)].home;
}

/** Where to send a page the company cannot see (or « /accueil »); null: stay. */
export function redirectFor(
  pathname: string,
  modules: string[],
  remembered: string | null,
): string | null {
  if (under(pathname, "/accueil")) return homeFor(modules, remembered);
  const own = workspaceOfPath(pathname);
  if (own && !workspacesOf(modules).includes(own))
    return homeFor(modules, remembered);
  return null;
}

const STORAGE_KEY = "pilao.espace";

/** The workspace used last, on this browser (a convenience: never required). */
export function rememberWorkspace(key: WorkspaceKey): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, key);
  } catch {
    // private window or storage blocked: the menu simply opens the first workspace
  }
}

export function rememberedWorkspace(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

const TENDER_TABS = [
  "veille",
  "moyens",
  "engagements",
  "certifications",
  "references",
];
const DOCUMENT_TABS = ["facturation"];

/** The tabs of the Profile a company needs: the trades and watch, means, certifications and
 * references only with the watch or the answers (a CRM-only company has no memoir). */
export function visibleProfileTabs(
  modules: string[],
  ids: readonly string[],
  seesPrices = true,
): string[] {
  const tenders = hasModule(modules, "veille") || hasModule(modules, "reponse");
  // « Devis et factures » (ADR-090): the consultations make quotes too, without the CRM
  const documents =
    (hasModule(modules, "crm") || hasModule(modules, "reponse")) && seesPrices;
  return ids.filter(
    (id) =>
      (tenders || !TENDER_TABS.includes(id)) &&
      // the turnover and the rates; the speeds of work stay, without the prices
      (id !== "chiffre-affaires" ||
        seesPrices ||
        hasModule(modules, "reponse")) &&
      (documents || !DOCUMENT_TABS.includes(id)),
  );
}
