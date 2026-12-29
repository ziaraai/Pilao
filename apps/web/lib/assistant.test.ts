import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  answersIn,
  answerTo,
  awaitedFile,
  deskIdeas,
  forget,
  ideas,
  inApp,
  kindIcon,
  lastAnswer,
  lastSaid,
  news,
  outside,
  byDay,
  recall,
  ringing,
  remember,
  removal,
  shared,
  type AssistantCard,
  type Turn,
  doingWords,
  type Doing,
} from "./assistant";
import type { Desk } from "./desk";

const card = (kind: string, draft = false): AssistantCard => ({
  kind,
  id: "11111111-1111-4111-8111-111111111111",
  title: "Vitres",
  detail: "Brouillon",
  href: "/crm/devis/11111111-1111-4111-8111-111111111111",
  draft,
});

describe("the reminders and the earlier conversations", () => {
  it("shows the reminders whose time has come, until they are closed", () => {
    const [came, closed, later] = ["a", "b", "c"].map((id) => ({
      id,
      text: id,
      when: "",
      due: id !== "c",
      href: null,
    }));
    expect(ringing([came, closed, later], ["b"])).toEqual([came]);
  });

  it("names the days, in Paris", () => {
    const at = (id: string, when: string) => ({ id, title: id, at: when });
    const talks = [
      at("a", "2026-12-24T08:00:00Z"),
      at("b", "2026-12-23T23:30:00Z"), // already the 24th in Paris
      at("c", "2026-12-23T09:00:00Z"),
      at("d", "2026-12-12T09:00:00Z"),
    ];
    const groups = byDay(talks, new Date("2026-12-24T10:00:00Z"));
    expect(groups.map((g) => [g.day, g.talks.map((t) => t.id)])).toEqual([
      ["Aujourd'hui", ["a", "b"]],
      ["Hier", ["c"]],
      ["12 décembre", ["d"]],
    ]);
  });
});

describe("ideas", () => {
  const texts = (modules: string[], prices: boolean) =>
    ideas(modules, prices).map((i) => `${i.label} ${i.detail}`);

  it("gives four ideas the account can really ask", () => {
    expect(texts(["crm", "assistant"], true)).toEqual([
      "Ouvrir un devis celui d'un client",
      "Faire un devis en brouillon",
      "Suivre les impayés de ce mois",
      "Voir le planning de demain",
    ]);
    expect(texts(["veille", "reponse", "assistant"], true)).toEqual([
      "Ouvrir un dossier d'appel d'offres",
      "Dates limites des 7 prochains jours",
      "Voir les annonces du moment",
      "Voir le coffre-fort et ses attestations",
    ]);
  });

  it("never speaks of prices to an account that does not see them", () => {
    const all = ideas(["crm", "reponse", "assistant"], false);
    expect(all).toHaveLength(4);
    expect(JSON.stringify(all)).not.toMatch(/devis|facture|impayé|prix/i);
  });

  it("mixes both workspaces, and leaves an unfinished idea to be completed", () => {
    const both = ideas(["crm", "reponse", "veille", "assistant"], true);
    expect(both).toHaveLength(4);
    expect(both.map((i) => i.label)).toContain("Ouvrir un dossier");
    for (const idea of both) expect(idea.text.endsWith(" ")).toBe(!idea.sent);
  });

  it("speaks of the open dossier, to whom has the module", () => {
    const page = "/dossiers/6765a18b-daaa-4a11-8b11-0a0a0a0a0687?onglet=prix";
    const here = ideas(["crm", "reponse", "assistant"], true, page);
    expect(here.map((i) => i.label)).toContain("Résumer ce dossier");
    for (const idea of here) expect(idea.text.endsWith(" ")).toBe(!idea.sent);
    expect(ideas(["crm", "assistant"], true, page)[0].label).toBe(
      "Ouvrir un devis",
    );
  });

  it("follows what is on the desk: the memoir, the chapter, the passage touched", () => {
    const desk = (changes: Partial<Desk>): Desk => ({
      bid: "b1",
      step: "memoire",
      chapter: null,
      about: null,
      ...changes,
    });
    const labels = (changes: Partial<Desk>) =>
      deskIdeas(desk(changes)).map((i) => i.label);
    const chapter = { id: "c1", title: "3. Matériel" };
    expect(labels({})).toEqual([
      "Qu'est-ce qu'il reste à faire ?",
      "Ajoute la fiche de notre machine",
    ]);
    expect(labels({ chapter })).toEqual(["Ajoute…", "Raccourcis ce chapitre"]);
    expect(labels({ chapter, about: "Le matériel reste sur place." })).toEqual([
      "Dis-le plus simplement",
      "Raccourcis",
      "Enlève ce passage",
    ]);
    expect(labels({ step: "analyse" })).toEqual([
      "Quels sont les risques ?",
      "On y va ou pas ?",
    ]);
    expect(labels({ step: "analyse", about: "Visite le 12 janvier" })).toEqual([
      "Explique-moi",
      "Ce n'est pas juste",
    ]);
    // what is unfinished waits for the person's words
    for (const about of [null, "Le matériel"])
      for (const step of ["memoire", "analyse"] as const)
        for (const idea of deskIdeas(desk({ step, about, chapter })))
          expect(idea.text.endsWith(" ")).toBe(!idea.sent);
  });

  it("still proposes something with one module only", () => {
    expect(ideas(["veille", "assistant"], true).length).toBeGreaterThan(0);
  });
});

describe("lastAnswer", () => {
  it("is what the assistant said last, never a question", () => {
    const said = (kind: Turn["kind"], text: string): Turn => ({
      kind,
      text,
      cards: [],
    });
    expect(lastAnswer([])).toBeNull();
    expect(lastAnswer([said("user", "Raccourcis")])).toBeNull();
    expect(
      lastAnswer([said("assistant", "C'est fait."), said("user", "Merci")]),
    ).toBe("C'est fait.");
  });
});

describe("doingWords", () => {
  it("says what the person waits for", () => {
    expect(doingWords(null)).toBe("Je cherche…");
    expect(doingWords("web")).toBe("Je cherche sur Internet…");
    expect(doingWords("reading")).toBe("Je lis ce que j'ai trouvé…");
    expect(doingWords("later" as Doing)).toBe("Je cherche…"); // a newer server
  });
});

describe("answerTo", () => {
  const user = (text: string): Turn => ({ kind: "user", text, cards: [] });
  const said = (text: string): Turn => ({ kind: "assistant", text, cards: [] });

  it("finds the answer that arrived while the connection was cut", () => {
    const turns = [user("A"), said("a"), user("B"), said("b")];
    expect(answerTo(turns, 1, "B")).toEqual(said("b"));
  });

  it("knows an unanswered question, and an older one with the same words", () => {
    expect(answerTo([user("A"), said("a"), user("B")], 1, "B")).toBeNull();
    // the server never got the second « A »: the first answer is not its answer
    expect(answerTo([user("A"), said("a")], 1, "A")).toBeNull();
    expect(answerTo([], 0, "A")).toBeNull();
  });
});

describe("what Pilao tells by itself (ADR-077)", () => {
  const user: Turn = { kind: "user", text: "Relance l'analyse", cards: [] };
  const said: Turn = { id: "1", kind: "assistant", text: "Lancée.", cards: [] };
  const told: Turn = {
    id: "2",
    kind: "assistant",
    text: "L'analyse est refaite.",
    cards: [],
    follow: true,
    open: "/dossiers/1?onglet=analyse",
  };

  it("answers no question", () => {
    const next: Turn = { kind: "user", text: "Et après ?", cards: [] };
    expect(answersIn([user, said, told])).toBe(1);
    expect(lastSaid([user, said, next, told])).toEqual(next);
    expect(answerTo([user, said, next, told], 1, "Et après ?")).toBeNull();
    const answer: Turn = { ...said, id: "3", text: "Rien." };
    const all = [user, said, next, told, answer];
    expect(answerTo(all, 1, "Et après ?")).toEqual(answer);
  });

  it("is shown once", () => {
    expect(news([user, said, told], [user, said])).toEqual([told]);
    expect(news([user, said, told], [user, said, told])).toEqual([]);
  });

  it("opens only a file that was waited for", () => {
    expect(awaitedFile([told])).toBeNull();
    const file = { ...told, open: "/fichier/9" };
    expect(awaitedFile([told, file])).toBe("/fichier/9");
    expect(awaitedFile([{ ...told, open: null }])).toBeNull();
  });
});

describe("inApp", () => {
  it("only opens a screen of Pilao", () => {
    expect(inApp("/crm/devis/1?x=2")).toBe("/crm/devis/1?x=2");
    for (const bad of [null, "", "https://a.fr", "//a.fr", "/\\a.fr", "crm"])
      expect(inApp(bad)).toBeNull();
  });
});

describe("outside", () => {
  it("only links to a page of the web", () => {
    expect(outside("https://a.fr/x")).toBe("https://a.fr/x");
    expect(outside("http://a.fr")).toBe("http://a.fr");
    for (const bad of [
      null,
      "",
      "/crm",
      "javascript:alert(1)",
      "data:text/html,x",
      "https:/a",
    ])
      expect(outside(bad)).toBeNull();
    expect(kindIcon("web")).toBe("web");
  });
});

describe("a draft", () => {
  it("sends a personal link made at the click", () => {
    const quote = shared({ ...card("share"), id: "q1", detail: "D-2026-0012" });
    expect(quote?.path).toBe("/crm/quotes/q1/link");
    expect(quote?.message("https://x/d/t")).toContain("D-2026-0012");
    const agent = shared({
      ...card("agent_link"),
      id: "a1",
      detail: "Karim Benali",
    });
    expect(agent?.path).toBe("/crm/agents/a1/link");
    expect(agent?.message("https://x/a/t")).toMatch(/^Bonjour Karim, /);
    expect(shared(card("quote"))).toBeNull();
  });

  it("is removed at its own address, and leaves its page for the list", () => {
    const quote = card("quote", true);
    expect(removal(quote)).toEqual({
      path: `/crm/quotes/${quote.id}`,
      list: "/crm/devis",
    });
    expect(removal(card("invoice", true))?.list).toBe("/crm/factures");
    expect(removal(card("order", true))).toEqual({
      path: `/crm/orders/${card("order").id}`,
      list: "/crm/commandes",
    });
    expect(removal(card("quote"))).toBeNull(); // no longer a draft
    expect(removal(card("client", true))).toBeNull();
  });

  it("has the icon of its kind", () => {
    expect(kindIcon("quote")).toBe("quotes");
    expect(kindIcon("supplier")).toBe("orders");
    expect(kindIcon("autre")).toBe("documents");
  });
});

describe("the memory of the tab", () => {
  let store: Record<string, string>;
  beforeEach(() => {
    store = {};
    vi.stubGlobal("window", {
      sessionStorage: {
        getItem: (k: string) => store[k] ?? null,
        setItem: (k: string, v: string) => void (store[k] = v),
        removeItem: (k: string) => void delete store[k],
      },
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("keeps the conversation of one account only", () => {
    remember("ana", { conversation: "c1", open: true });
    expect(recall("ana")).toEqual({ conversation: "c1", open: true });
    expect(recall("bob")).toEqual({ conversation: null, open: false });
    forget();
    expect(recall("ana")).toEqual({ conversation: null, open: false });
  });

  it("begins a new day on a new conversation", () => {
    vi.useFakeTimers({ now: new Date("2026-12-24T22:30:00Z") }); // 23:30 in Paris
    remember("ana", { conversation: "c1", open: true });
    vi.setSystemTime(new Date("2026-12-24T22:50:00Z"));
    expect(recall("ana").conversation).toBe("c1");
    vi.setSystemTime(new Date("2026-12-24T23:10:00Z"));
    expect(recall("ana")).toEqual({ conversation: null, open: true });
    vi.useRealTimers();
  });

  it("survives a broken or forbidden storage", () => {
    store.pilao_assistant = "{oops";
    expect(recall("ana")).toEqual({ conversation: null, open: false });
    vi.stubGlobal("window", {
      get sessionStorage(): never {
        throw new Error("denied");
      },
    });
    expect(recall("ana")).toEqual({ conversation: null, open: false });
    expect(() =>
      remember("ana", { conversation: "c", open: true }),
    ).not.toThrow();
  });
});
