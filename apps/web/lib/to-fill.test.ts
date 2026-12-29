import { describe, expect, it } from "vitest";

import {
  asksToKeep,
  countsOf,
  isPromise,
  leftText,
  nextTheme,
  openTheme,
  proposalText,
  shownThemes,
  toAccept,
  whereText,
} from "@/lib/to-fill";
import type { ToFillRow } from "@/lib/types";

function row(over: Partial<ToFillRow>): ToFillRow {
  return {
    key: "deputy",
    theme: "team",
    label: "Suppléant du responsable",
    state: "todo",
    value: null,
    origin: null,
    help: null,
    example: null,
    form: "words",
    change: null,
    keep_in: "Profil, encadrement",
    kept: null,
    warning: null,
    asked: null,
    sections: [],
    markers: [],
    documents: [],
    kind: null,
    fill: null,
    ...over,
  };
}

const PROMISE = row({
  key: "promise:rework:24 h",
  theme: "commitments",
  state: "ask",
  value: "Une prestation mal faite est reprise sous 24 heures.",
  origin: "memoir",
});

describe("the table « À remplir »", () => {
  it("groups the rows by theme and counts what is done and left in each", () => {
    const rows = [
      row({ key: "site_manager", state: "ok", value: "Ana Silva" }),
      row({}),
      row({ key: "agents", state: "ask", value: "6 agents" }),
      row({ key: "training:sst", theme: "trainings", state: "ok" }),
    ];
    expect(shownThemes(rows, null, new Set())).toMatchObject([
      { theme: "team", title: "Équipe", total: 3, done: 1, left: 2 },
      { theme: "trainings", title: "Attestations", total: 1, done: 1, left: 0 },
    ]);
    expect(countsOf(rows)).toEqual({ ok: 2, todo: 1, ask: 1 });
  });

  it("shows one state, and the row just answered until the choice changes", () => {
    const rows = [
      row({ key: "site_manager", state: "ok" }),
      row({}),
      row({ key: "training:sst", theme: "trainings", state: "ok" }),
    ];
    const keys = (filter: "todo" | "ok" | null, touched: string[]) =>
      shownThemes(rows, filter, new Set(touched)).flatMap((t) =>
        t.rows.map((r) => r.key),
      );
    expect(keys("todo", [])).toEqual(["deputy"]);
    expect(keys("todo", ["site_manager"])).toEqual(["site_manager", "deputy"]);
    expect(keys("ok", [])).toEqual(["site_manager", "training:sst"]);
  });

  it("counts the whole theme, even with one state chosen", () => {
    const rows = [row({ key: "site_manager", state: "ok" }), row({})];
    const [team] = shownThemes(rows, "todo", new Set());
    expect(team).toMatchObject({ total: 2, done: 1, left: 1 });
    expect(team.rows).toHaveLength(1);
  });

  it("opens the first tab with something to do, then stays where the person is", () => {
    const rows = [
      row({ key: "site_manager", state: "ok" }),
      row({ key: "references", theme: "references" }),
      row({ key: "legal_form", theme: "company" }),
    ];
    const shown = shownThemes(rows, null, new Set());
    expect(openTheme(shown, null)?.theme).toBe("references");
    expect(openTheme(shown, "team")?.theme).toBe("team"); // complete, still theirs
    // the state chosen above left nothing in this tab: the first one that has some
    const todo = shownThemes(rows, "todo", new Set());
    expect(openTheme(todo, "team")?.theme).toBe("references");
    const ok = shownThemes(rows.slice(0, 1), null, new Set());
    expect(openTheme(ok, null)?.theme).toBe("team"); // nothing to do: the first
    expect(openTheme([], "team")).toBeNull();
  });

  it("leads to the next tab with something to do, and back to those passed over", () => {
    const rows = [
      row({}),
      row({ key: "training:sst", theme: "trainings", state: "ok" }),
      row({ key: "references", theme: "references" }),
      row({ key: "legal_form", theme: "company", state: "ok" }),
    ];
    const shown = shownThemes(rows, null, new Set());
    expect(nextTheme(shown, "team")?.theme).toBe("references");
    expect(nextTheme(shown, "references")?.theme).toBe("team");
    expect(nextTheme(shown.slice(0, 2), "team")).toBeNull(); // only this one is left
    // among what is already filled there is nothing to go on with
    const filled = shownThemes(
      [...rows, row({ key: "contact:1", theme: "references", state: "ok" })],
      "ok",
      new Set(),
    );
    expect(filled.map((t) => t.theme)).toContain("references");
    expect(nextTheme(filled, "trainings")).toBeNull();
  });

  it("asks to keep an answer of this dossier, once", () => {
    const said = { state: "ok", value: "Paul Girard", origin: "dossier" };
    expect(asksToKeep(row({ ...said } as Partial<ToFillRow>))).toBe(true);
    const only = { ...said, kept: false } as Partial<ToFillRow>;
    expect(asksToKeep(row(only))).toBe(false);
    expect(asksToKeep(row({ ...only, kept: null, keep_in: null }))).toBe(false);
    // what comes from the profile is kept already
    expect(asksToKeep(row({ state: "ok", origin: "profile" }))).toBe(false);
  });

  it("says where a value comes from, or where it went", () => {
    const ok = { state: "ok", value: "x" } as const;
    expect(whereText(row({ ...ok, origin: "stock" }))).toBe(
      "Vient de : CRM, stock",
    );
    expect(whereText(row({ ...ok, origin: "profile", kept: true }))).toBe(
      "Gardé : Profil, encadrement",
    );
    expect(whereText(row({ ...ok, origin: "dossier", kept: false }))).toBe(
      "Ce dossier seulement",
    );
  });

  it("asks what each proposal needs: a promise, an agreement, a value", () => {
    expect(isPromise(PROMISE)).toBe(true);
    expect(proposalText(PROMISE)).toEqual({
      question: "Vous acceptez de tenir cet engagement ?",
      action: "J'accepte",
    });
    const contact = row({ key: "contact:1", state: "ask", value: "Mme Roux" });
    expect(proposalText(contact).action).toBe("Ce client est d'accord");
    const known = row({ state: "ask", value: "Paul", origin: "profile" });
    expect(proposalText(known)).toEqual({
      question: "Votre profil le dit maintenant. Le mémoire le demande encore.",
      action: "Écrire dans le mémoire",
    });
    const here = row({ state: "ask", value: "Paul", origin: "dossier" });
    expect(proposalText(here).question).toBe(
      "Vous avez répondu. Le mémoire le demande encore.",
    );
  });

  it("accepts all the promises at once, never the rest", () => {
    const other = { ...PROMISE, key: "promise:replacement:4 h" };
    const contact = row({ key: "contact:1", state: "ask", value: "Mme Roux" });
    expect(toAccept([PROMISE, other, contact, row({})])).toEqual([
      PROMISE.key,
      other.key,
    ]);
    expect(toAccept([PROMISE])).toEqual([]); // its own button is enough
  });

  it("names the chapters where the former answer is still written", () => {
    expect(leftText([])).toBeNull();
    expect(leftText(["Moyens humains"])).toBe(
      "Vous avez corrigé à la main « Moyens humains » : l'ancienne réponse y est encore. Relisez ce chapitre.",
    );
    expect(leftText(["A", "B"])).toContain("« A » et « B »");
  });
});
