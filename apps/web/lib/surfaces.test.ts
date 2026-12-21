import { describe, expect, it } from "vitest";

import {
  cadenceErrors,
  cadencesFromRows,
  confirmReread,
  decimalInput,
  estimateText,
  kindOptions,
  kindValue,
  lineOptions,
  missingEstimate,
  sameHours,
  saveQueue,
  surfacesSummary,
  zoneFromForm,
  zoneSource,
  zonesBySite,
} from "@/lib/surfaces";
import type { Estimate, Surfaces, Zone } from "@/lib/types";

/** The figures are grouped with no-break spaces. */
const plain = (text: string | null) => text?.replace(/\s/g, " ");

const zone = (over: Partial<Zone> = {}): Zone => ({
  id: "z1",
  site: "Gymnase A",
  room: "Salle de sport",
  kind: "Salles de sport",
  area: "900",
  frequency: "5 fois par semaine",
  passes: "260",
  line: "quotidien|gymnase a",
  file: "DCE/CCTP.pdf",
  page: 12,
  ...over,
});

const surfaces = (over: Partial<Surfaces> = {}): Surfaces => ({
  status: "ready",
  error: null,
  warnings: [],
  outdated: false,
  zones: [zone()],
  lines: [
    {
      ref: "quotidien|gymnase a",
      section: "quotidien",
      label: "Gymnase A",
      unit: "jour",
    },
  ],
  area: "900",
  year_hours: "390",
  incomplete: 0,
  missing_cadences: [],
  to_fill: 1,
  ...over,
});

const estimate = (over: Partial<Estimate> = {}): Estimate => ({
  hours: "2.5",
  basis: "par jour",
  detail: [],
  missing: [],
  ...over,
});

describe("decimalInput", () => {
  it("reads a French number", () => {
    expect(decimalInput("1 250,50", 10_000)).toBe("1250.50");
    expect(decimalInput("80", 100)).toBe("80");
    expect(decimalInput("12 450", 100_000)).toBe("12450"); // no-break space
    expect(decimalInput("900 m²", 10_000)).toBe("900");
    expect(decimalInput("  ", 100)).toBeNull();
  });
  it("refuses the rest", () => {
    for (const bad of ["0", "-3", "douze", "1,234", "1.2.3", "101"])
      expect(decimalInput(bad, 100)).toBe("invalid");
  });
});

describe("« Mes cadences »", () => {
  it("says what is wrong, line by line", () => {
    expect(
      cadenceErrors([
        { name: "Bureaux", rate: "250" },
        { name: " bureaux ", rate: "300" },
        { name: "", rate: "80" },
        { name: "Sanitaires", rate: "" },
        { name: "Parkings", rate: "0,05" },
        { name: "", rate: "" }, // an empty line is ignored
      ]),
    ).toEqual({
      1: "Ce type de local est déjà dans la liste.",
      2: "Indiquez le type de local.",
      3: "Indiquez les m² par heure (de 0,1 à 100 000).",
      4: "Indiquez les m² par heure (de 0,1 à 100 000).",
    });
    expect(
      cadenceErrors([
        { name: "Hall d'entrée", rate: "1" },
        { name: "hall  d'entree", rate: "2" },
      ]),
    ).toEqual({ 1: "Ce type de local est déjà dans la liste." });
  });
  it("sends the lines filled in", () => {
    expect(
      cadencesFromRows([
        { name: " Bureaux ", rate: "250,5" },
        { name: "", rate: "" },
      ]),
    ).toEqual([{ name: "Bureaux", m2_per_hour: "250.5" }]);
  });
});

describe("the table", () => {
  it("groups the zones by site, in order", () => {
    const zones = [
      zone({ id: "1", site: "B" }),
      zone({ id: "2", site: "" }),
      zone({ id: "3", site: "B" }),
    ];
    expect(zonesBySite(zones).map((g) => [g.site, g.zones.length])).toEqual([
      ["B", 2],
      ["", 1],
    ]);
  });
  it("sums up in one line", () => {
    expect(plain(surfacesSummary(surfaces()))).toBe(
      "1 zone · 900 m² à traiter · environ 390 h par an",
    );
    expect(
      plain(
        surfacesSummary(
          surfaces({
            zones: [zone(), zone({ id: "2" })],
            area: "12450.5",
            year_hours: "1620.25",
            incomplete: 2,
          }),
        ),
      ),
    ).toBe(
      "2 zones · 12 450,5 m² à traiter · environ 1 620 h par an · 2 zones à compléter",
    );
    expect(
      plain(surfacesSummary(surfaces({ year_hours: "0", incomplete: 1 }))),
    ).toBe("1 zone · 900 m² à traiter · 1 zone à compléter");
    expect(surfacesSummary(surfaces({ year_hours: "0.4" }))).toContain(
      "environ 0,4 h par an",
    );
  });
  it("says where a zone comes from", () => {
    expect(zoneSource(zone())).toBe("CCTP.pdf, p. 12");
    expect(zoneSource(zone({ file: null, page: null }))).toBe(
      "ajoutée à la main",
    );
  });
  it("offers the company's cadences first, then the other names", () => {
    const options = kindOptions(
      [{ name: "Salles de sport", m2_per_hour: "600" }],
      [zone(), zone({ kind: "Tribunes" }), zone({ kind: "sanitaires" })],
    );
    expect(options.mine).toEqual(["Salles de sport"]);
    expect(options.others.slice(0, 2)).toEqual(["Tribunes", "sanitaires"]);
    expect(options.others).toContain("Bureaux");
    expect(options.others).not.toContain("Sanitaires"); // the same, already there
  });
  it("shows the type chosen whatever its spelling", () => {
    const options = kindOptions(
      [{ name: "Salles de sport", m2_per_hour: "600" }],
      [zone({ kind: "sanitaires" })],
    );
    expect(kindValue(options, "SALLES  de sport")).toBe("Salles de sport");
    expect(kindValue(options, "Sanitaires")).toBe("sanitaires");
    expect(kindValue(options, "")).toBe("");
  });
  it("keeps the tie to a line set aside since", () => {
    // the place first: a long list cuts the end
    expect(lineOptions(surfaces().lines, "quotidien|gymnase a")).toEqual([
      ["quotidien|gymnase a", "Gymnase A (jour) · quotidien"],
    ]);
    expect(lineOptions([], "x|y")).toEqual([
      ["x|y", "ligne qui n'est plus chiffrée"],
    ]);
    expect(lineOptions([], null)).toEqual([]);
  });
  it("warns before reading again, only when zones were read", () => {
    expect(confirmReread([zone({ file: null })])).toBeNull();
    expect(confirmReread([zone(), zone({ file: null })])).toContain(
      "vos corrections",
    );
  });
});

describe("a zone added by hand", () => {
  const form = {
    site: " Gymnase A ",
    room: "Hall",
    kind: "Bureaux",
    area: "60,5",
    passes: "",
    line: "",
  };
  it("is built from the form", () => {
    expect(zoneFromForm(form, "n1")).toEqual({
      id: "n1",
      site: "Gymnase A",
      room: "Hall",
      kind: "Bureaux",
      area: "60.5",
      frequency: "",
      passes: null,
      line: null,
      file: null,
      page: null,
    });
  });
  it("needs a room, a type and a surface", () => {
    expect(zoneFromForm({ ...form, room: " " }, "n")).toBe(
      "Indiquez le local ou la zone.",
    );
    expect(zoneFromForm({ ...form, kind: "" }, "n")).toBe(
      "Choisissez le type de local.",
    );
    expect(zoneFromForm({ ...form, area: "" }, "n")).toBe(
      "Indiquez la surface en m².",
    );
    expect(zoneFromForm({ ...form, passes: "abc" }, "n")).toBe(
      "Passages par an : un nombre, par exemple 260 pour 5 fois par semaine.",
    );
  });
});

describe("the proposal of a line", () => {
  it("says the hours and the unit understood", () => {
    expect(estimateText(estimate())).toBe("Proposé : 2,5 h par jour");
    expect(plain(estimateText(estimate({ hours: "1620.5", basis: "" })))).toBe(
      "Proposé : 1 620,5 h",
    );
    expect(estimateText(estimate({ hours: null }))).toBeNull();
  });
  it("says what is missing, shortly", () => {
    expect(
      missingEstimate(
        estimate({ hours: null, missing: ["cadence « Bureaux » à saisir"] }),
      ),
    ).toBe("Estimation : cadence « Bureaux » à saisir");
    expect(
      missingEstimate(estimate({ hours: null, missing: ["a", "b", "c", "d"] })),
    ).toBe("Estimation : a, b et 2 autres informations");
    expect(missingEstimate(estimate())).toBeNull();
  });
  it("compares hours whatever their writing", () => {
    expect(sameHours("2.50", "2.5")).toBe(true);
    expect(sameHours("2.51", "2.5")).toBe(false);
    expect(sameHours(null, "2.5")).toBe(false);
  });
});

describe("saveQueue", () => {
  function slow() {
    const calls: {
      value: string;
      done: (r: string) => void;
      fail: () => void;
    }[] = [];
    const send = (value: string) =>
      new Promise<string>((resolve, reject) =>
        calls.push({
          value,
          done: resolve,
          fail: () => reject(new Error("réseau")),
        }),
      );
    return { calls, send };
  }
  const tick = () => new Promise((r) => setTimeout(r, 0));

  it("sends one at a time and applies the last answer only", async () => {
    const { calls, send } = slow();
    const applied: string[] = [];
    const push = saveQueue(send, {
      done: (r) => applied.push(r),
      failed: () => applied.push("!"),
    });
    push("a");
    push("b");
    push("c");
    expect(calls.map((c) => c.value)).toEqual(["a"]);
    calls[0].done("A");
    await tick();
    expect(applied).toEqual([]); // « c » is waiting: the answer to « a » is old
    expect(calls.map((c) => c.value)).toEqual(["a", "c"]);
    calls[1].done("C");
    await tick();
    expect(applied).toEqual(["C"]);
    push("d");
    expect(calls).toHaveLength(3);
  });
  it("goes on after a failure", async () => {
    const { calls, send } = slow();
    const applied: string[] = [];
    const push = saveQueue(send, {
      done: (r) => applied.push(r),
      failed: (e) => applied.push((e as Error).message),
    });
    push("a");
    push("b");
    calls[0].fail();
    await tick();
    expect(applied).toEqual([]); // « b » holds everything « a » had: it is sent
    calls[1].fail();
    await tick();
    expect(applied).toEqual(["réseau"]);
    push("c");
    calls[2].done("C");
    await tick();
    expect(applied).toEqual(["réseau", "C"]);
  });
});
