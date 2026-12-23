/**
 * The assistant's window (ADR-070): what it proposes to an account, what it remembers in the
 * tab, how an answer lost on the way is found again. The server decides everything else: which
 * records, which figures, which screen (ADR-069).
 */
import type { IconName } from "@/components/icon";

export type AssistantCard = {
  kind: string;
  id: string;
  title: string;
  detail: string;
  href: string;
  draft: boolean; // made by the assistant, still a draft
};

export type Turn = {
  id?: string; // of an answer: to have it read aloud
  kind: "user" | "assistant";
  text: string;
  cards: AssistantCard[];
};

export type AssistantAnswer = {
  conversation_id: string;
  id: string;
  text: string;
  open: string | null;
  cards: AssistantCard[];
};

export type AssistantHistory = { id: string; entries: Turn[] };

// ---------- what to ask ----------------------------------------------------------------------

export type Idea = {
  label: string;
  detail: string;
  text: string; // what is asked, or the beginning of it
  sent: boolean; // false: it fills the bar, for the person to finish
};

const idea = (label: string, detail: string, text: string): Idea => ({
  label,
  detail,
  text,
  sent: !text.endsWith(" "),
});

/** On a dossier's page: what it holds, asked in one touch (ADR-075). */
const DOSSIER_IDEAS: Idea[] = [
  idea(
    "Résumer ce dossier",
    "l'analyse en bref",
    "Qu'est-ce qu'il y a dans l'analyse de ce dossier ?",
  ),
  idea(
    "Ce qu'on me demande",
    "pièces et visite",
    "Quelles pièces dois-je fournir pour ce dossier, et y a-t-il une visite ?",
  ),
  idea(
    "Chercher dans le DCE",
    "un mot, une clause",
    "Cherche dans les pièces de ce dossier : ",
  ),
  idea(
    "Ce qu'il manque",
    "avant de déposer",
    "Que manque-t-il à ce dossier avant de déposer l'offre ?",
  ),
];

/** Four things this account can really ask, by its modules, its right to see the prices and
 * the page it is on. */
export function ideas(
  modules: string[],
  seesPrices: boolean,
  page = "",
): Idea[] {
  const crm = modules.includes("crm");
  const bids = modules.includes("reponse");
  if (bids && /^\/dossiers\/[0-9a-f-]{36}/.test(page)) return DOSSIER_IDEAS;
  const planning = idea(
    "Voir le planning",
    "de demain",
    "Montre-moi le planning de demain",
  );
  const bid = idea(
    "Ouvrir un dossier",
    "d'appel d'offres",
    "Je veux voir le dossier ",
  );
  const crmIdeas = seesPrices
    ? [
        idea(
          "Ouvrir un devis",
          "celui d'un client",
          "Je veux voir le devis de ",
        ),
        idea("Faire un devis", "en brouillon", "Fais un devis pour "),
        idea(
          "Suivre les impayés",
          "de ce mois",
          "Quelles factures de ce mois ne sont pas payées ?",
        ),
        planning,
      ]
    : [
        planning,
        idea("Ouvrir une fiche", "de client", "Je veux voir la fiche de "),
        idea(
          "Vérifier le stock",
          "ce qui manque",
          "Que manque-t-il en stock ?",
        ),
        idea(
          "Voir les heures",
          "de ce mois, par agent",
          "Combien d'heures ce mois-ci, par agent ?",
        ),
      ];
  const bidIdeas = [
    ...(bids
      ? [
          bid,
          idea(
            "Dates limites",
            "des 7 prochains jours",
            "Quels dossiers sont à déposer dans les 7 prochains jours ?",
          ),
        ]
      : []),
    ...(modules.includes("veille")
      ? [idea("Voir les annonces", "du moment", "Ouvre les annonces")]
      : []),
    ...(bids
      ? [
          idea(
            "Voir le coffre-fort",
            "et ses attestations",
            "Ouvre le coffre-fort",
          ),
        ]
      : []),
  ];
  if (!crm) return bidIdeas;
  return bids ? [...crmIdeas.slice(0, 3), bid] : crmIdeas;
}

// ---------- the answers ----------------------------------------------------------------------

/** The answer to the last question, when it was made but never arrived here (connection cut,
 * page reloaded): `known` answers are already on the screen. */
export function answerTo(
  history: Turn[],
  known: number,
  question: string,
): Turn | null {
  const [asked, answer] = history.slice(-2);
  const answers = history.filter((t) => t.kind === "assistant").length;
  return answer?.kind === "assistant" &&
    asked.kind === "user" &&
    asked.text === question &&
    answers > known
    ? answer
    : null;
}

/** An address the assistant may open: a screen of Pilao, never another site. */
export function inApp(href: string | null): string | null {
  return href && /^\/(?![/\\])/.test(href) ? href : null;
}

const ICONS: Record<string, IconName> = {
  client: "clients",
  quote: "quotes",
  contract: "contracts",
  project: "projects",
  order: "orders",
  invoice: "invoice",
  bid: "bids",
  agent: "team",
  product: "stock",
  notice: "tenders",
};

export function kindIcon(kind: string): IconName {
  return ICONS[kind] ?? "documents";
}

/** Where a draft of the assistant is deleted, and the list to go back to from its page. */
export function removal(
  card: AssistantCard,
): { path: string; list: string } | null {
  if (!card.draft) return null;
  if (card.kind === "quote")
    return { path: `/crm/quotes/${card.id}`, list: "/crm/devis" };
  if (card.kind === "invoice")
    return { path: `/crm/invoices/${card.id}`, list: "/crm/factures" };
  return null;
}

// ---------- the memory of the tab --------------------------------------------------------------

const KEY = "pilao_assistant";
export type Memory = { conversation: string | null; open: boolean };
const NEW: Memory = { conversation: null, open: false };

/** The conversation of this account in this tab: another account never finds it. */
export function recall(user: string): Memory {
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(KEY) ?? "null") as
      (Memory & { user: string }) | null;
    if (kept?.user !== user) return NEW;
    return { conversation: kept.conversation ?? null, open: !!kept.open };
  } catch {
    return NEW;
  }
}

export function remember(user: string, memory: Memory): void {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ user, ...memory }));
  } catch {
    // no storage: the conversation only lives as long as the page
  }
}

/** On signing out. */
export function forget(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    // nothing was kept
  }
}
