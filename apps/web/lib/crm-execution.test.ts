import { describe, expect, it } from "vitest";

import {
  dayText,
  PROJECT_FILTERS,
  PROJECT_STATUS_LABELS,
  VISIT_STATE_LABELS,
  WEEKDAY_LABELS,
  durationText,
  linkMessage,
  mapsHref,
  mondayOf,
  parseDuration,
  projectsPath,
  scheduleSummary,
  visitTone,
  smsHref,
  weekDays,
  whatsappHref,
} from "@/lib/crm-execution";

describe("durations", () => {
  it("reads and writes a duration", () => {
    expect(durationText(45)).toBe("45 min");
    expect(durationText(120)).toBe("2 h");
    expect(durationText(90)).toBe("1 h 30");
    expect(parseDuration("1,5")).toBe(90);
    expect(parseDuration("1h30")).toBe(90);
    expect(parseDuration("45 min")).toBe(45);
    expect(parseDuration("2 h")).toBe(120);
    expect(parseDuration("")).toBeNull();
    expect(parseDuration("bientôt")).toBeNull();
  });
});

describe("sending the agent's link", () => {
  it("writes the message and the addresses", () => {
    const text = linkMessage("Karim", "https://app.pilao.pro/a/x");
    expect(text).toContain("Bonjour Karim");
    expect(text).toContain("https://app.pilao.pro/a/x");
    expect(smsHref("06 12 34 56 78", "t")).toMatch(/^sms:0612345678\?&body=/);
    expect(smsHref(null, "a b")).toBe("sms:?&body=a%20b");
    expect(whatsappHref("a b")).toBe("https://wa.me/?text=a%20b");
    expect(mapsHref("12 rue des Lilas, Lyon")).toBe(
      "https://www.google.com/maps/search/?api=1&query=12%20rue%20des%20Lilas%2C%20Lyon",
    );
  });
});

describe("labels and filters", () => {
  it("names the states", () => {
    expect(VISIT_STATE_LABELS.late).toBe("En retard");
    expect(VISIT_STATE_LABELS.in_progress).toBe("En cours");
    expect(PROJECT_STATUS_LABELS.done).toBe("Terminé");
    expect(WEEKDAY_LABELS).toEqual([
      "Lundi",
      "Mardi",
      "Mercredi",
      "Jeudi",
      "Vendredi",
      "Samedi",
      "Dimanche",
    ]);
  });

  it("filters the works", () => {
    expect(PROJECT_FILTERS.map((f) => f.id)[0]).toBe("tous");
    expect(projectsPath("tous")).toBe("/crm/projects");
    expect(projectsPath("termines")).toBe("/crm/projects?status=done");
    expect(projectsPath("inconnu")).toBe("/crm/projects");
  });
});

describe("weeks", () => {
  it("finds the Monday and the days of a week", () => {
    expect(mondayOf("2027-01-14")).toBe("2027-01-11");
    expect(mondayOf("2027-01-11")).toBe("2027-01-11");
    expect(mondayOf("2027-01-17")).toBe("2027-01-11");
    expect(mondayOf("2027-03-31")).toBe("2027-03-29"); // across the clock change
    const days = weekDays("2027-01-11");
    expect(days.length).toBe(7);
    expect(days[6]).toBe("2027-01-17");
    expect(weekDays("2026-12-28")[4]).toBe("2027-01-01");
  });
});

describe("scheduleSummary", () => {
  const slot = (
    weekday: number,
    start_time: string,
    duration_minutes: number,
  ) => ({
    weekday,
    start_time,
    duration_minutes,
    agent_ids: [],
  });

  it("says when nothing is planned", () => {
    expect(scheduleSummary([], 1)).toBe("Aucun passage prévu.");
  });

  it("groups the days that share an hour and a length", () => {
    expect(
      scheduleSummary([slot(3, "07:00:00", 120), slot(0, "07:00:00", 120)], 1),
    ).toBe("Lun. et jeu. à 07:00, 2 h");
  });

  it("keeps different hours apart and says the weeks", () => {
    expect(
      scheduleSummary(
        [
          slot(0, "07:00:00", 90),
          slot(2, "07:00:00", 90),
          slot(4, "18:30:00", 45),
        ],
        2,
      ),
    ).toBe(
      "Toutes les 2 semaines : lun. et mer. à 07:00, 1 h 30 ; ven. à 18:30, 45 min",
    );
  });
});

describe("visitTone", () => {
  it("gives each state its colour", () => {
    expect(visitTone("late")).toBe("danger");
    expect(visitTone("done")).toBe("ok");
    expect(visitTone("in_progress")).toBe("info");
    expect(visitTone("upcoming")).toBe("neutral");
    expect(visitTone("cancelled")).toBe("neutral");
  });
});

describe("dayText", () => {
  it("says a calendar day shortly, whatever the time zone", () => {
    expect(dayText("2026-12-21")).toBe("lun. 21 déc.");
    expect(dayText("2027-03-28")).toBe("dim. 28 mars");
  });
});
