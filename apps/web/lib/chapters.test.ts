import { describe, expect, it } from "vitest";

import {
  memoirLine,
  nextToRead,
  numbered,
  pendingChanges,
  pointedChapter,
  pointsLeft,
  pointsOf,
  shownChanges,
  stateOf,
  summaryOf,
  wordDiff,
} from "@/lib/chapters";
import type { ChapterFlag, MemoirComment, MemoirSection } from "@/lib/types";

const TEXT = `## 1. Moyens

Nous mettons **deux agents** sur le site. Ils arrivent à 7 h.

En cas d'oubli, nous revenons sous 45 minutes.

- [À COMPLÉTER : marque de l'autolaveuse] pour le hall
- 48 chantiers suivis par Ecolab

Le reste suit.`;

const flag = (changes: Partial<ChapterFlag>): ChapterFlag => ({
  type: "to_complete",
  text: "marque de l'autolaveuse",
  term: null,
  key: "marque de l autolaveuse",
  ...changes,
});
const PROMISE = "En cas d'oubli, nous revenons sous 45 minutes.";
const promise = flag({
  type: "commitment",
  text: PROMISE,
  term: PROMISE,
  key: "promise:delay:45 min",
});
const number = (term: string) =>
  flag({ type: "number", text: `${term} — absent`, term, key: null });

const section = (changes: Partial<MemoirSection> = {}): MemoirSection => ({
  id: "s1",
  position: 1,
  title: "1. Moyens",
  requirement_refs: [],
  criterion_ref: null,
  criterion_weight: null,
  word_budget: 300,
  status: "ready",
  content_md: TEXT,
  error: null,
  flags: [],
  sources: [],
  covered_refs: [],
  edited_by_user: false,
  revision: 1,
  read: false,
  relaunch_free: false,
  comments: [],
  ...changes,
});

const comment = (changes: Partial<MemoirComment> = {}): MemoirComment => ({
  id: "c1",
  text: "en 30 minutes",
  passage: "En cas d'oubli, nous revenons sous 1 heure.",
  place: 2,
  status: "done",
  error: null,
  outcome: "changed",
  answer: "C'est écrit.",
  new_text: [PROMISE],
  old_text: ["En cas d'oubli, nous revenons sous 1 heure."],
  can_undo: true,
  undone: false,
  kept: false,
  created_at: "2026-12-29T09:00:00Z",
  ...changes,
});

describe("the points to see in a chapter", () => {
  it("are what is missing, what is promised, what is not known, each at its passage", () => {
    const points = pointsOf(
      section({
        flags: [
          flag({}),
          promise,
          number("48"),
          flag({ type: "name", text: "Ecolab", term: "Ecolab", key: null }),
        ],
      }),
    );
    expect(points.map((p) => [p.kind, p.place])).toEqual([
      ["promise", 2],
      ["missing", 3],
      ["check", 4],
    ]);
    expect(points[1]).toMatchObject({
      key: "marque de l autolaveuse",
      text: "marque de l'autolaveuse",
    });
    expect(points[2].terms).toEqual(["48", "Ecolab"]); // one question for one passage
  });

  it("asks once what is written twice, and nothing of a promise without a figure", () => {
    const soft = flag({
      type: "commitment",
      text: "Nous garantissons la qualité.",
      term: "Nous garantissons la qualité.",
      key: null,
    });
    const points = pointsOf(
      section({
        flags: [
          flag({}),
          flag({ text: "Marque de l’autolaveuse" }),
          soft,
          flag({ type: "length", text: "trop long", key: null }),
        ],
      }),
    );
    expect(points).toHaveLength(1);
  });

  it("asks a promise and its figures together", () => {
    const [only, ...others] = pointsOf(
      section({ flags: [promise, number("45")] }),
    );
    expect(only).toMatchObject({ kind: "promise", terms: ["45"] });
    expect(others).toEqual([]);
  });

  it("keeps a point whose words are not found in the text", () => {
    const [lost] = pointsOf(
      section({ flags: [{ ...promise, term: "Autre phrase sous 2 jours." }] }),
    );
    expect(lost.place).toBeNull();
  });

  it("counts once what two chapters ask, and nothing in a chapter being written", () => {
    const two = [
      section({ flags: [flag({}), number("48")] }),
      section({ id: "s2", flags: [flag({}), number("48")] }),
      section({ id: "s3", status: "generating", flags: [flag({})] }),
    ];
    // a figure is right in its own chapter: said again in the other
    expect(pointsLeft(two)).toBe(3);
  });
});

describe("a chapter in the list", () => {
  it("is summed up by its first sentence, without its marks", () => {
    expect(summaryOf(section())).toBe("Nous mettons deux agents sur le site.");
    expect(
      summaryOf(
        section({
          content_md:
            "## Titre\n\n### Équipe\n\n- [À COMPLÉTER : nom] dirige l'équipe. Et le reste.",
        }),
      ),
    ).toBe("… dirige l'équipe.");
    expect(
      summaryOf(
        section({ content_md: "## T\n\nAvec l'appui de [À COMPLÉTER : nom]." }),
      ),
    ).toBe("Avec l'appui de…");
    expect(summaryOf(section({ content_md: null }))).toBe("");
    expect(
      summaryOf(
        section({
          content_md: "## T\n\n| Zone | Jour |\n|---|---|\n| Hall | 5 |",
        }),
      ),
    ).toBe("");
  });

  it("does not end a sentence at an abbreviation or at a figure", () => {
    const first = (text: string) =>
      summaryOf(section({ content_md: `## T\n\n${text}` }));
    expect(first("Le site mesure 1.200 m². Il est grand.")).toBe(
      "Le site mesure 1.200 m².",
    );
    expect(first("M. Durand dirige l'équipe. Il est là.")).toBe(
      "M. Durand dirige l'équipe.",
    );
  });

  it("shows the number of its title once", () => {
    expect(numbered("3. Matériel et produits", 2)).toEqual({
      mark: "3",
      name: "Matériel et produits",
    });
    expect(numbered("2.1 Moyens humains", 4)).toEqual({
      mark: "2.1",
      name: "Moyens humains",
    });
    expect(numbered("Méthode", 1)).toEqual({ mark: "2", name: "Méthode" });
    // a figure that is no number of chapter stays in the title
    expect(numbered("24 heures sur 24", 0)).toEqual({
      mark: "1",
      name: "24 heures sur 24",
    });
  });

  it("says where it stands", () => {
    const state = (changes: Partial<MemoirSection>) =>
      stateOf(section(changes));
    expect(state({ status: "pending" })).toBe("writing");
    expect(state({ status: "error" })).toBe("failed");
    expect(state({ flags: [flag({})] })).toBe("points");
    expect(state({ flags: [flag({})], read: true })).toBe("points");
    expect(state({ read: true })).toBe("read");
    expect(state({})).toBe("written");
    expect(state({ comments: [comment()] })).toBe("changed");
  });

  it("the first to see: what failed or asks something", () => {
    const all = [
      section({ id: "a", read: true }),
      section({ id: "b", flags: [flag({})] }),
      section({ id: "c", status: "error" }),
    ];
    expect(pointedChapter(all)?.id).toBe("b");
    expect(pointedChapter([all[0]])).toBeNull();
  });

  it("after « C'est bon »: the next one not read, then those before", () => {
    const all = [
      section({ id: "a" }),
      section({ id: "b" }),
      section({ id: "c", read: true }),
      section({ id: "d" }),
    ];
    expect(nextToRead(all, "b")?.id).toBe("d");
    expect(nextToRead(all, "d")?.id).toBe("a");
    expect(nextToRead([section({ id: "a" })], "a")).toBeNull();
    // one being written, or failed, is not for reading
    expect(
      nextToRead(
        [section({ id: "a" }), section({ id: "b", status: "error" })],
        "a",
      ),
    ).toBeNull();
  });

  it("the memoir in one line", () => {
    const line = (changes: object) =>
      memoirLine({
        sections: [section(), section()],
        estimated_pages: 14,
        max_pages: 20,
        ...changes,
      });
    expect(line({})).toBe("2 chapitres, 14 pages sur 20");
    expect(line({ max_pages: null })).toBe("2 chapitres, 14 pages");
    expect(line({ sections: [section()], estimated_pages: null })).toBe(
      "1 chapitre",
    );
    expect(line({ estimated_pages: 1, max_pages: null })).toBe(
      "2 chapitres, 1 page",
    );
  });
});

describe("what was changed, shown in the text", () => {
  it("until it is kept or taken back", () => {
    const some = (changes: Partial<MemoirComment>) =>
      pendingChanges(section({ comments: [comment(changes)] })).length;
    expect(some({})).toBe(1);
    expect(some({ kept: true })).toBe(0);
    expect(some({ undone: true })).toBe(0);
    expect(some({ outcome: "unchanged" })).toBe(0);
    expect(some({ status: "working", outcome: null })).toBe(0);
    // the passage was changed again since: there is nothing left to show
    expect(some({ new_text: ["Autre chose."] })).toBe(0);
  });

  it("the old words at the passage that holds the new ones", () => {
    const { at, removed } = shownChanges(section({ comments: [comment()] }));
    expect(at.get(2)).toMatchObject({
      old: "En cas d'oubli, nous revenons sous 1 heure.",
      last: true,
    });
    expect(removed).toEqual([]);
  });

  it("a passage added in several, and one taken out", () => {
    const added = comment({
      new_text: [
        "Nous mettons **deux agents** sur le site. Ils arrivent à 7 h.\n\nEn cas d'oubli, nous revenons sous 45 minutes.",
      ],
      old_text: [""],
    });
    const { at } = shownChanges(section({ comments: [added] }));
    expect([...at.keys()]).toEqual([1, 2]);
    expect(at.get(1)).toMatchObject({ old: "", last: false });
    expect(at.get(2)).toMatchObject({ old: "", last: true });

    const taken = comment({
      new_text: [""],
      old_text: ["Une phrase de trop."],
    });
    const shown = shownChanges(section({ comments: [taken] }));
    expect(shown.at.size).toBe(0);
    expect(shown.removed).toEqual([
      { comment: taken, old: ["Une phrase de trop."] },
    ]);
  });

  it("a passage changed twice shows the last change", () => {
    const again = comment({
      id: "c2",
      old_text: ["En cas d'oubli, nous revenons sous 2 heures."],
    });
    const { at } = shownChanges(section({ comments: [comment(), again] }));
    expect(at.get(2)?.comment.id).toBe("c2");
  });
});

describe("the words that changed", () => {
  const said = (old: string, now: string) =>
    wordDiff(old, now)
      .map((p) =>
        p.t === "same" ? p.v : p.t === "del" ? `-${p.v}-` : `+${p.v}+`,
      )
      .join("|");

  it("keeps what did not change", () => {
    expect(
      said("Nous revenons sous 1 heure.", "Nous revenons sous 30 minutes."),
    ).toBe("Nous revenons sous|-1 heure.-|+30 minutes.+");
  });

  it("without the marks of the text", () => {
    expect(said("- **Deux** agents", "- **Trois** agents")).toBe(
      "-Deux-|+Trois+|agents",
    );
    expect(said("1. [À COMPLÉTER : nombre] agents", "1. 12 agents")).toBe(
      "-[À COMPLÉTER : nombre]-|+12+|agents",
    );
  });

  it("all at once when almost nothing is left of the old words", () => {
    expect(
      said("Le hall est lavé chaque jour.", "Ecolab fournit les produits."),
    ).toBe("-Le hall est lavé chaque jour.-|+Ecolab fournit les produits.+");
    expect(said("", "Une phrase.")).toBe("+Une phrase.+");
  });
});
