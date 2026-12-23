import { describe, expect, it } from "vitest";

import { deadlineTexts } from "@/lib/deadline";
import type { DeadlineNote } from "@/lib/types";

const FIRST = "2026-12-24T11:00:00Z";
const LATER = "2027-01-15T11:00:00Z";
const SOURCE = { file: "Report.pdf", page: 1, dce_file_id: "f1" };
const note = (more: Partial<DeadlineNote>): DeadlineNote => ({
  state: "moved",
  by: "dce",
  former: FIRST,
  read: null,
  source: SOURCE,
  ...more,
});
const bid = (deadline: DeadlineNote | null, deadline_at = LATER) => ({
  deadline_at,
  deadline,
  status: "in_progress",
});

describe("deadlineTexts", () => {
  it("says the postponement and the former date, one click to put it back", () => {
    const t = deadlineTexts(bid(note({})));
    expect(t?.title).toBe("Date limite reportée au 15 janvier 2027 à 12:00");
    expect(t?.text).toContain("Lu dans le DCE. Avant : 24 décembre 2026");
    expect(t?.actions).toEqual([
      { take: "former", label: "Remettre le 24 décembre 2026" },
    ]);
  });

  it("says where the new date comes from", () => {
    expect(deadlineTexts(bid(note({ by: "comment" })))?.text).toContain(
      "D'après votre commentaire",
    );
    expect(deadlineTexts(bid(note({ by: "platform" })))?.text).toContain(
      "plateforme",
    );
    expect(
      deadlineTexts(bid(note({ by: "platform", former: LATER }), FIRST))?.title,
    ).toContain("avancée");
  });

  it("lets the user choose when the DCE says otherwise", () => {
    const t = deadlineTexts(
      bid(note({ state: "differs", by: "platform", read: LATER }), FIRST),
    );
    expect(t?.tone).toBe("warning");
    expect(t?.title).toContain("15 janvier 2027");
    expect(t?.text).toContain("la date affichée par la plateforme");
    expect(t?.actions.map((a) => a.take)).toEqual(["dce", "current"]);
  });

  it("gives the times when only the time changes", () => {
    const t = deadlineTexts(
      bid(note({ state: "differs", read: "2026-12-24T16:00:00Z" }), FIRST),
    );
    expect(t?.actions[0].label).toContain("17:00");
  });

  it("is silent without a note, or once the offer is gone", () => {
    expect(deadlineTexts(bid(null))).toBeNull();
    expect(deadlineTexts({ ...bid(note({})), status: "submitted" })).toBeNull();
  });
});
