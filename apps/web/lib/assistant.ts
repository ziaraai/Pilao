/**
 * The assistant's window (ADR-070): what it proposes to an account, what it remembers in the
 * tab, how an answer lost on the way is found again. The server decides everything else: which
 * records, which figures, which screen (ADR-069).
 */
import type { IconName } from "@/components/icon";
import { agentMessage } from "@/lib/crm-execution";
import type { Desk } from "@/lib/desk";
import { clientMessage } from "@/lib/quote-page";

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
  follow?: boolean; // the end of a work, told by itself: the answer to no question
  open?: string | null; // of a follow-up: the screen to look at
  about?: string | null; // of a question: the passage it speaks of (ADR-106)
};

export type AssistantAnswer = {
  conversation_id: string;
  id: string;
  text: string;
  open: string | null;
  cards: AssistantCard[];
  pending: boolean; // something it started is not over: its end will be told here
  changed: boolean; // something was written: the pages open are out of date
};

/** What the answer being made waits for: a search on the Internet, or what was found is read. */
export type Doing = "web" | "reading";

const DOING: Record<Doing, string> = {
  web: "Je cherche sur Internet…",
  reading: "Je lis ce que j'ai trouvé…",
};
export const doingWords = (doing: Doing | null) =>
  doing ? (DOING[doing] ?? "Je cherche…") : "Je cherche…";

export type AssistantHistory = {
  id: string;
  entries: Turn[];
  pending: boolean;
};

/** « Le point du jour » (ADR-086): what waits this morning, most pressing first. */
export type BriefLine = {
  kind: string;
  title: string;
  detail: string;
  href: string | null;
  id: string | null; // of a reminder
};
export type Brief = {
  day: string;
  lines: BriefLine[];
  more: number;
  more_href: string;
};

/** What the person asked to be told, to be known, and what was said before (ADR-087). */
export type Reminder = {
  id: string;
  text: string;
  when: string;
  due: boolean;
  href: string | null;
};
export type AssistantNote = { id: string; text: string };
export type PastTalk = { id: string; title: string; at: string };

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

/** Beside the memoir or the analysis (ADR-106): what can be said of what is open, or of the
 * passage just touched. Without a detail: they are said in one touch, like words. */
export function deskIdeas({ step, chapter, about }: Desk): Idea[] {
  const say = (label: string, text = label) => idea(label, "", text);
  if (step === "analyse")
    return about
      ? [
          say("Explique-moi"),
          say("Ce n'est pas juste", "Ce n'est pas juste : "),
        ]
      : [say("Quels sont les risques ?"), say("On y va ou pas ?")];
  if (about)
    return [
      say("Dis-le plus simplement"),
      say("Raccourcis", "Raccourcis ce passage"),
      say("Enlève ce passage"),
    ];
  return chapter
    ? [
        say("Ajoute…", "Ajoute dans ce chapitre : "),
        say("Raccourcis ce chapitre"),
      ]
    : [
        say("Qu'est-ce qu'il reste à faire ?"),
        say(
          "Ajoute la fiche de notre machine",
          "Ajoute la fiche de notre machine : ",
        ),
      ];
}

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

/** The last thing said by one or the other: what Pilao tells by itself comes beside. */
export function lastSaid(turns: Turn[]): Turn | undefined {
  return turns.findLast((t) => !t.follow);
}

/** Its last words, for the bar at the foot of a small screen. */
export function lastAnswer(turns: Turn[]): string | null {
  return turns.findLast((t) => t.kind === "assistant")?.text ?? null;
}

export function answersIn(turns: Turn[]): number {
  return turns.filter((t) => t.kind === "assistant" && !t.follow).length;
}

/** What Pilao told by itself since. */
export function news(history: Turn[], shown: Turn[]): Turn[] {
  const known = new Set(shown.map((t) => t.id));
  return history.filter((t) => t.follow && !known.has(t.id));
}

/** A file asked for, ready at last: it opens by itself, the rest waits for a click. */
export function awaitedFile(turns: Turn[]): string | null {
  const found = turns.findLast((t) => t.open?.startsWith("/fichier/"));
  return inApp(found?.open ?? null);
}

/** The answer to the last question, when it was made but never arrived here (connection cut,
 * page reloaded): `known` answers are already on the screen. */
export function answerTo(
  history: Turn[],
  known: number,
  question: string,
): Turn | null {
  const [asked, answer] = history.filter((t) => !t.follow).slice(-2);
  return answer?.kind === "assistant" &&
    asked.kind === "user" &&
    asked.text === question &&
    answersIn(history) > known
    ? answer
    : null;
}

/** An address the assistant may open: a screen of Pilao, never another site. */
export function inApp(href: string | null): string | null {
  return href && /^\/(?![/\\])/.test(href) ? href : null;
}

/** A page found on the Internet (ADR-088): it opens apart, Pilao stays where it is. */
export function outside(href: string | null): string | null {
  return href && /^https?:\/\/[^/]/i.test(href) ? href : null;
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
  supplier: "orders",
  notice: "tenders",
  import: "quotes",
  web: "web",
};

export function kindIcon(kind: string): IconName {
  return ICONS[kind] ?? "documents";
}

const BRIEF_ICONS: Record<string, IconName> = {
  reminder: "bell",
  urgent: "todo",
  soon: "todo",
  visits: "planning",
  visit_without_agent: "planning",
  visit_not_clocked: "planning",
  notices: "tenders",
  invoice_late: "invoice",
  invoice_ready: "invoice",
  project_to_invoice: "invoice",
  quote_follow_up: "quotes",
  quote_expiring: "quotes",
  quote_accepted: "quotes",
  quote_refused: "quotes",
  quote_question: "quotes",
  client_request: "requests",
  contract_notice: "contracts",
  won_without_contract: "contracts",
  order_late: "orders",
  stock_to_order: "stock",
  stock_to_count: "stock",
  missing_without_visit: "stock",
};

export function briefIcon(kind: string): IconName {
  return BRIEF_ICONS[kind] ?? "todo";
}

/** The reminder to show above the bubble: its time has come, and it was not closed here. */
export function ringing(all: Reminder[], closed: string[]): Reminder[] {
  return all.filter((r) => r.due && !closed.includes(r.id));
}

const DAY = new Intl.DateTimeFormat("fr-CA", { timeZone: "Europe/Paris" }); // AAAA-MM-JJ
const LONG_DAY = new Intl.DateTimeFormat("fr-FR", {
  timeZone: "Europe/Paris",
  day: "numeric",
  month: "long",
});
const dayOf = (at: Date) => DAY.format(at);
/** Today in Paris: « 2026-12-24 ». */
export const today = () => dayOf(new Date());

/** The earlier conversations by day: « Aujourd'hui », « Hier », « 12 décembre ». */
export function byDay(
  talks: PastTalk[],
  now = new Date(),
): { day: string; talks: PastTalk[] }[] {
  const current = dayOf(now);
  const yesterday = dayOf(new Date(now.getTime() - 24 * 3600 * 1000));
  const groups: { day: string; talks: PastTalk[] }[] = [];
  for (const talk of talks) {
    const at = new Date(talk.at);
    const key = dayOf(at);
    const day =
      key === current
        ? "Aujourd'hui"
        : key === yesterday
          ? "Hier"
          : LONG_DAY.format(at);
    const last = groups.at(-1);
    if (last?.day === day) last.talks.push(talk);
    else groups.push({ day, talks: [talk] });
  }
  return groups;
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
  if (card.kind === "order")
    return { path: `/crm/orders/${card.id}`, list: "/crm/commandes" };
  return null;
}

/** A personal link to send (a quote's to the client, an agent's): made at the click, never
 * written in the conversation. */
export function shared(card: AssistantCard): {
  path: string;
  send: string;
  see: string;
  message: (url: string) => string;
} | null {
  if (card.kind === "share")
    return {
      path: `/crm/quotes/${card.id}/link`,
      send: "Envoyer par SMS ou WhatsApp",
      see: "Voir le devis",
      message: (url) => clientMessage(card.detail, url),
    };
  if (card.kind === "agent_link")
    return {
      path: `/crm/agents/${card.id}/link`,
      send: "Envoyer son lien",
      see: "Voir sa fiche",
      message: (url) => agentMessage(card.detail, url),
    };
  return null;
}

// ---------- the memory of the tab --------------------------------------------------------------

const KEY = "pilao_assistant";
export type Memory = { conversation: string | null; open: boolean };
const NEW: Memory = { conversation: null, open: false };

/** The conversation of this account in this tab: another account never finds it. A new day
 * begins with « Le point du jour »: yesterday's is among the earlier ones. */
export function recall(user: string): Memory {
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(KEY) ?? "null") as
      (Memory & { user: string; day?: string }) | null;
    if (kept?.user !== user) return NEW;
    return {
      conversation: kept.day === today() ? (kept.conversation ?? null) : null,
      open: !!kept.open,
    };
  } catch {
    return NEW;
  }
}

export function remember(user: string, memory: Memory): void {
  try {
    window.sessionStorage.setItem(
      KEY,
      JSON.stringify({ user, ...memory, day: today() }),
    );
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
