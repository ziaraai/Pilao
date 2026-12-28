import { describe, expect, it } from "vitest";

import type { CrmVisit } from "@/lib/types";

import {
  agentColours,
  agentDayTitle,
  OTHER_AGENT_COLOUR,
  monthGrid,
  monthOf,
  shiftMonth,
  dropSent,
  pendingFor,
  queuePress,
  readQueue,
  clockText,
  groupByAgent,
  parisInstant,
  dayText,
  PROJECT_FILTERS,
  PROJECT_STATUS_LABELS,
  VISIT_STATE_LABELS,
  WEEKDAY_LABELS,
  durationText,
  agentMessage,
  mapsHref,
  mondayOf,
  parseDuration,
  projectActions,
  projectsPath,
  scheduleSummary,
  visitTone,
  smsHref,
  weekDays,
  whatsappHref,
} from "@/lib/crm-execution";

const NONE = { q: "", from: "", to: "" };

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
    const text = agentMessage("Karim Benali", "https://app.pilao.pro/a/x");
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
    expect(PROJECT_FILTERS.map((f) => f.id)).toEqual([
      "en-cours",
      "termines",
      "annules",
      "tous",
    ]);
    expect(projectsPath({ filter: "en-cours", ...NONE })).toBe(
      "/crm/projects?status=open",
    );
    expect(projectsPath({ filter: "tous", ...NONE })).toBe("/crm/projects");
    expect(
      projectsPath({ filter: "termines", ...NONE, to: "2026-12-31" }),
    ).toBe("/crm/projects?status=done&to=2026-12-31");
    expect(projectsPath({ filter: "inconnu", ...NONE })).toBe("/crm/projects");
  });

  it("offers on a work what its state allows", () => {
    for (const status of ["planned", "in_progress"] as const)
      expect(projectActions(status)).toEqual([
        "edit",
        "finish",
        "cancel",
        "delete",
      ]);
    for (const status of ["done", "cancelled"] as const)
      expect(projectActions(status)).toEqual(["edit", "reopen", "delete"]);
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

describe("groupByAgent", () => {
  const agent = (id: string, name: string) => ({
    id,
    name,
    phone: null,
    qualification: null,
    hourly_cost_cents: null,
    archived: false,
    contract_type: null,
    has_link: false,
    link_created_at: null,
  });
  const visit = (id: string, day: string, agentIds: string[]) =>
    ({
      id,
      day,
      start_time: "07:00:00",
      agents: agentIds.map((a) => ({ agent_id: a, name: a })),
    }) as unknown as CrmVisit;

  it("puts each visit in the row of each of its agents, then « Sans agent »", () => {
    const rows = groupByAgent(
      [
        visit("v1", "2026-12-21", ["a", "b"]),
        visit("v2", "2026-12-22", []),
        visit("v3", "2026-12-22", ["b"]),
      ],
      [agent("a", "Karim"), agent("b", "Sofia"), agent("c", "Léa")],
    );
    expect(rows.map((r) => r.name)).toEqual([
      "Karim",
      "Sofia",
      "Léa",
      "Sans agent",
    ]);
    expect(rows[0].days["2026-12-21"].map((v) => v.id)).toEqual(["v1"]);
    expect(rows[1].days["2026-12-22"].map((v) => v.id)).toEqual(["v3"]);
    expect(rows[2].days).toEqual({});
    expect(rows[3].days["2026-12-22"].map((v) => v.id)).toEqual(["v2"]);
  });

  it("has no « Sans agent » row when every visit has one", () => {
    const rows = groupByAgent(
      [visit("v1", "2026-12-21", ["a"])],
      [agent("a", "Karim")],
    );
    expect(rows.map((r) => r.agentId)).toEqual(["a"]);
  });
});

describe("Paris clock times", () => {
  it("reads an instant as a Paris hour, in winter and in summer", () => {
    expect(clockText("2026-12-21T06:05:00Z")).toBe("07:05");
    expect(clockText("2026-07-01T05:05:00Z")).toBe("07:05");
    expect(clockText(null)).toBe("—");
  });

  it("turns a Paris day and hour into the UTC instant", () => {
    expect(parisInstant("2026-12-21", "07:05")).toBe(
      "2026-12-21T06:05:00.000Z",
    );
    expect(parisInstant("2026-07-01", "07:05")).toBe(
      "2026-07-01T05:05:00.000Z",
    );
    expect(parisInstant("2026-03-29", "03:30")).toBe(
      "2026-03-29T01:30:00.000Z",
    );
  });
});

describe("agentDayTitle", () => {
  it("names today, tomorrow and yesterday, then the plain date", () => {
    expect(agentDayTitle("2026-12-17", "2026-12-17")).toBe(
      "Aujourd'hui · jeudi 17 décembre",
    );
    expect(agentDayTitle("2026-12-18", "2026-12-17")).toBe(
      "Demain · vendredi 18 décembre",
    );
    expect(agentDayTitle("2026-12-16", "2026-12-17")).toBe(
      "Hier · mercredi 16 décembre",
    );
    expect(agentDayTitle("2026-12-19", "2026-12-17")).toBe(
      "samedi 19 décembre",
    );
  });
});

describe("the presses kept on the phone", () => {
  const arrive = {
    visitId: "v1",
    kind: "arrive" as const,
    at: "2026-12-17T06:02:00.000Z",
  };
  const leave = {
    visitId: "v1",
    kind: "leave" as const,
    at: "2026-12-17T08:01:00.000Z",
  };

  it("keeps the first time of a press made twice", () => {
    const q = queuePress(queuePress([], arrive), {
      ...arrive,
      at: "2026-12-17T06:09:00.000Z",
    });
    expect(q).toEqual([arrive]);
  });

  it("keeps the order and tells what waits for a visit", () => {
    const q = queuePress(queuePress([], arrive), leave);
    expect(pendingFor(q, "v1")).toEqual({ arrive: arrive.at, leave: leave.at });
    expect(pendingFor(q, "v2")).toEqual({ arrive: null, leave: null });
    expect(dropSent(q, arrive)).toEqual([leave]);
  });

  it("reads a stored queue, or nothing when it is unreadable", () => {
    expect(readQueue(JSON.stringify([arrive]))).toEqual([arrive]);
    expect(readQueue("not json")).toEqual([]);
    expect(readQueue(null)).toEqual([]);
    expect(readQueue(JSON.stringify([{ visitId: 3 }]))).toEqual([]);
  });
});

describe("month view", () => {
  it("lays out a month from Monday to Sunday", () => {
    const days = monthGrid("2027-02");
    expect(days.length).toBe(28);
    expect([days[0], days[27]]).toEqual(["2027-02-01", "2027-02-28"]);
    const march = monthGrid("2027-03");
    expect([march[0], march.length, march[march.length - 1]]).toEqual([
      "2027-03-01",
      35,
      "2027-04-04",
    ]);
    expect(monthGrid("2026-12")[0]).toBe("2026-11-30");
    expect(shiftMonth("2027-01", -1)).toBe("2026-12");
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
    expect(monthOf("2027-03-14")).toBe("2027-03");
  });
});

describe("agent colours", () => {
  it("gives each agent a colour in the team's order, grey past eight", () => {
    const ids = Array.from({ length: 9 }, (_, i) => `a${i}`);
    const colours = agentColours(ids);
    expect(colours.a0).toBe("#257de0");
    expect(colours.a1).toBe("#f47230");
    expect(new Set(ids.slice(0, 8).map((id) => colours[id])).size).toBe(8);
    expect(colours.a8).toBe(OTHER_AGENT_COLOUR);
  });
});
