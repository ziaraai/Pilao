import { describe, expect, it } from "vitest";

import {
  countdown,
  countTabs,
  inTab,
  matchesBid,
  progressOf,
  tabOf,
} from "./bids";
import type { BidItem } from "./types";

const NOW = new Date("2026-12-28T10:00:00Z");

function bid(fields: Partial<BidItem>): BidItem {
  return {
    id: fields.title ?? "x",
    kind: "tender",
    title: "Écoles",
    buyer_name: "Ville de Lyon",
    reference: "26SERV02",
    deadline_at: null,
    status: "to_review",
    archived_at: null,
    done: [],
    next_step: "Déposer le DCE",
    waiting: false,
    ...fields,
  } as BidItem;
}

describe("the tabs of the list", () => {
  it("puts each dossier in one tab", () => {
    expect(tabOf(bid({ status: "to_review" }))).toBe("en-cours");
    expect(tabOf(bid({ status: "in_progress" }))).toBe("en-cours");
    expect(tabOf(bid({ status: "submitted" }))).toBe("deposes");
    for (const status of ["won", "lost", "dropped"])
      expect(tabOf(bid({ status }))).toBe("termines");
    expect(tabOf(bid({ status: "won", archived_at: "2026-12-01" }))).toBe(
      "archives",
    );
  });

  it("counts what matches the words, in every tab", () => {
    const bids = [
      bid({ title: "Écoles" }),
      bid({ title: "Mairie", status: "submitted" }),
      bid({ title: "Crèches", archived_at: "2026-12-01" }),
    ];
    expect(countTabs(bids, "")).toEqual({
      "en-cours": 1,
      deposes: 1,
      termines: 0,
      archives: 1,
    });
    expect(countTabs(bids, "mairie").deposes).toBe(1);
    expect(countTabs(bids, "mairie")["en-cours"]).toBe(0);
  });

  it("finds a dossier by its title, its buyer or its reference", () => {
    expect(matchesBid("ecoles lyon", bid({}))).toBe(true);
    expect(matchesBid("26serv02", bid({}))).toBe(true);
    expect(matchesBid("gymnase", bid({}))).toBe(false);
  });
});

describe("the order of a tab", () => {
  it("puts the nearest date first, the undated after, the passed dates apart", () => {
    const { rows, passed } = inTab(
      [
        bid({ title: "Passé hier", deadline_at: "2026-12-27T11:00:00Z" }),
        bid({ title: "Sans date" }),
        bid({ title: "Dans un mois", deadline_at: "2027-01-28T11:00:00Z" }),
        bid({ title: "Demain", deadline_at: "2026-12-29T11:00:00Z" }),
        bid({ title: "Passé en août", deadline_at: "2026-08-01T11:00:00Z" }),
      ],
      "en-cours",
      "",
      NOW,
    );
    expect(rows.map((b) => b.title)).toEqual([
      "Demain",
      "Dans un mois",
      "Sans date",
    ]);
    expect(passed.map((b) => b.title)).toEqual(["Passé hier", "Passé en août"]);
  });

  it("puts the latest first where the work is over", () => {
    const old = "2026-08-01T11:00:00Z";
    const recent = "2026-12-20T11:00:00Z";
    const sent = inTab(
      [
        bid({ title: "Août", status: "submitted", deadline_at: old }),
        bid({ title: "Décembre", status: "submitted", deadline_at: recent }),
      ],
      "deposes",
      "",
      NOW,
    );
    expect(sent.rows.map((b) => b.title)).toEqual(["Décembre", "Août"]);
    expect(sent.passed).toEqual([]); // its date is passed, as it should be
    const aside = inTab(
      [
        bid({ title: "Avant", archived_at: old }),
        bid({ title: "Après", archived_at: recent }),
      ],
      "archives",
      "",
      NOW,
    );
    expect(aside.rows.map((b) => b.title)).toEqual(["Après", "Avant"]);
  });
});

describe("the days left", () => {
  const at = (deadline_at: string | null, more: Partial<BidItem> = {}) =>
    countdown(bid({ deadline_at, ...more }), NOW);

  it("counts in days of Paris, and warns when it is near", () => {
    expect(at("2026-12-28T17:00:00Z")).toEqual({
      text: "Aujourd'hui",
      tone: "danger",
    });
    expect(at("2026-12-29T07:00:00Z")).toEqual({
      text: "Demain",
      tone: "danger",
    });
    expect(at("2027-01-05T11:00:00Z")).toEqual({
      text: "8 jours",
      tone: "warning",
    });
    expect(at("2027-02-05T11:00:00Z")).toEqual({
      text: "39 jours",
      tone: "neutral",
    });
  });

  it("says when the date is passed, even this morning", () => {
    expect(at("2026-12-28T09:00:00Z")).toEqual({
      text: "Date passée",
      tone: "danger",
    });
  });

  it("counts nothing once the answer is sent, the work over or put aside", () => {
    expect(at(null)).toBeNull();
    for (const status of ["submitted", "won", "lost", "dropped"])
      expect(at("2027-01-05T11:00:00Z", { status })).toBeNull();
    expect(
      at("2027-01-05T11:00:00Z", { archived_at: "2026-12-01" }),
    ).toBeNull();
  });
});

describe("where a dossier stands", () => {
  it("says the steps done and what comes next", () => {
    expect(
      progressOf(bid({ done: ["dce"], next_step: "Relancer l'analyse" })),
    ).toEqual({ done: 1, total: 4, text: "À faire : relancer l'analyse" });
    expect(
      progressOf(
        bid({
          done: ["dce", "analysis"],
          next_step: "Rédaction du mémoire en cours",
          waiting: true,
        }),
      ),
    ).toEqual({
      done: 2,
      total: 4,
      text: "Pilao y travaille : rédaction du mémoire en cours",
    });
  });

  it("keeps the capital letters of a name, not of a sentence", () => {
    expect(progressOf(bid({})).text).toBe("À faire : déposer le DCE");
  });

  it("says nothing to do once it is over", () => {
    const over = bid({ status: "won", next_step: null, done: ["dce"] });
    expect(progressOf(over).text).toBeNull();
  });
});
