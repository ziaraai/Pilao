import { describe, expect, it } from "vitest";

import {
  asksToKeep,
  countsOf,
  isPromise,
  leftText,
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
  it("groups the rows by theme and says what is left in each", () => {
    const rows = [
      row({ key: "site_manager", state: "ok", value: "Ana Silva" }),
      row({}),
      row({ key: "agents", state: "ask", value: "6 agents" }),
      row({ key: "training:sst", theme: "trainings", state: "ok" }),
    ];
    expect(shownThemes(rows, null, new Set())).toMatchObject([
      { theme: "team", title: "Équipe", left: "2 à faire" },
      { theme: "trainings", title: "Attestations", left: "complet" },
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
