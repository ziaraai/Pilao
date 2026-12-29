import { describe, expect, it } from "vitest";

import { essentials, lineOfComment, opinionOf } from "@/lib/essentials";
import type { Note } from "@/lib/notes";
import type { AnalysisComment } from "@/lib/types";

const note = (key: string, changes: Partial<Note> = {}): Note => ({
  key,
  label: key,
  text: `texte ${key}`,
  tone: "neutral",
  source: null,
  ...changes,
});

describe("the analysis in five lines", () => {
  const all = [
    "avis",
    "objet",
    "lots",
    "montant",
    "duree",
    "date",
    "visite",
    "questions",
    "criteres",
    "memoire",
    "pieces",
    "bloquant-0",
    "attention-1",
    "a-noter",
  ].map((key) => note(key));

  it("puts every note in one line, but the opinion which is the title", () => {
    const groups = essentials(all);
    expect(groups.map((g) => [g.title, g.notes.map((n) => n.key)])).toEqual([
      ["Ce qu'il faut faire", ["objet", "lots", "montant", "duree"]],
      ["Comment on vous note", ["criteres", "memoire"]],
      ["Ce qu'il faut envoyer", ["pieces"]],
      ["Les dates", ["date", "visite", "questions"]],
      ["À surveiller", ["bloquant-0", "attention-1", "a-noter"]],
    ]);
    const shown = groups.flatMap((g) => g.notes.map((n) => n.key));
    expect(new Set(shown).size).toBe(all.length - 1);
  });

  it("leaves out a line with nothing to say", () => {
    expect(essentials([note("avis"), note("date")]).map((g) => g.id)).toEqual([
      "dates",
    ]);
  });

  it("loses no note: one it does not know goes with what to do", () => {
    expect(essentials([note("nouveau")])[0].notes[0].key).toBe("nouveau");
  });

  it("sums up a line by its first note", () => {
    const [todo] = essentials([
      note("objet", { text: "Nettoyage de 3 écoles" }),
      note("duree", { text: "4 ans" }),
    ]);
    expect(todo.summary).toBe("Nettoyage de 3 écoles");
  });

  it("counts what to watch, and what blocks first", () => {
    const watch = (keys: string[]) =>
      essentials(
        keys.map((key) =>
          note(key, { text: `le texte de ${key}`, tone: "warning" }),
        ),
      )[0];
    expect(watch(["bloquant-0", "attention-1"]).badge).toEqual({
      label: "2 points",
      tone: "danger",
    });
    expect(watch(["attention-1"]).badge).toEqual({
      label: "1 point",
      tone: "warning",
    });
    expect(watch(["a-noter"]).badge).toBeUndefined();
  });

  it("a line in red or in orange says it closed", () => {
    const [send] = essentials([note("pieces", { tone: "danger" })]);
    expect(send.badge).toEqual({ label: "à voir", tone: "danger" });
    const [dates] = essentials([
      note("date"),
      note("visite", { tone: "warning" }),
    ]);
    expect(dates.badge).toEqual({ label: "à voir", tone: "warning" });
  });
});

describe("the opinion, in a sentence", () => {
  const opinion = (
    verdict: string,
    factors: { label: string; status: string; detail: string }[],
  ) =>
    opinionOf({
      go_no_go: { score: 62, verdict, factors, disclaimer: "Avis indicatif." },
    });

  it("says yes, and what fits", () => {
    expect(
      opinion("go", [
        {
          label: "Métier",
          status: "ok",
          detail: "Correspond à votre activité (nettoyage).",
        },
        { label: "Délai", status: "ok", detail: "20 jours pour répondre." },
      ]),
    ).toEqual({
      title: "Ce marché est pour vous",
      reason: "Correspond à votre activité (nettoyage).",
      score: 62,
      tone: "ok",
    });
  });

  it("keeps to what fits when the answer is yes", () => {
    expect(
      opinion("go", [
        { label: "Pièces", status: "warning", detail: "Kbis à renouveler." },
        { label: "Métier", status: "ok", detail: "Correspond." },
      ])?.reason,
    ).toBe("Correspond.");
  });

  it("says first what blocks, then what worries", () => {
    const factors = [
      { label: "Métier", status: "ok", detail: "Correspond." },
      {
        label: "Visite",
        status: "warning",
        detail: "Visite obligatoire : à planifier.",
      },
      {
        label: "Délai",
        status: "blocking",
        detail: "La date limite de remise est dépassée.",
      },
    ];
    expect(opinion("no_go", factors)).toMatchObject({
      title: "Ce marché n'est pas pour vous",
      reason: "La date limite de remise est dépassée.",
      tone: "danger",
    });
    expect(opinion("to_study", factors.slice(0, 2))).toMatchObject({
      title: "Ce marché est à étudier",
      reason: "Visite obligatoire : à planifier.",
      tone: "warning",
    });
  });

  it("says nothing without an opinion", () => {
    expect(opinionOf({ go_no_go: null })).toBeNull();
  });
});

describe("a comment opens the line that carries it", () => {
  const rows = essentials([
    note("date", { point: "submission_deadline" }),
    note("attention-0", { point: "watch_points", item: "Pénalités" }),
  ]);
  const said = (changes: Partial<AnalysisComment>) =>
    lineOfComment(rows, {
      point: "watch_points",
      item: "Pénalités",
      shown_item: "Pénalités",
      ...changes,
    } as AnalysisComment);

  it("under its note", () => {
    expect(said({})).toBe("watch");
    expect(
      said({ point: "submission_deadline", item: null, shown_item: null }),
    ).toBe("dates");
  });

  it("with the others when no note carries it", () => {
    expect(said({ point: "all", item: null, shown_item: null })).toBe(
      "comments",
    );
    expect(said({ shown_item: null })).toBe("comments"); // its item left the analysis
  });
});
