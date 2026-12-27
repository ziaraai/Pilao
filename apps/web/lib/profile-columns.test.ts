import { describe, expect, it } from "vitest";

import {
  CERTIFICATION_COLUMNS,
  EQUIPMENT_COLUMNS,
  FACT_COLUMNS,
  HUMAN_RESOURCE_COLUMNS,
  PERSON_COLUMNS,
  PRODUCT_COLUMNS,
  REFERENCE_COLUMNS,
} from "@/lib/profile-columns";

describe("the fields of the profile's lists", () => {
  it("each show an example in grey where something is typed", () => {
    for (const c of [
      ...HUMAN_RESOURCE_COLUMNS,
      ...EQUIPMENT_COLUMNS,
      ...CERTIFICATION_COLUMNS,
      ...PERSON_COLUMNS,
      ...PRODUCT_COLUMNS,
      ...REFERENCE_COLUMNS,
      ...FACT_COLUMNS,
    ].filter(
      (c) => !["date", "choice", "check", "file"].includes(c.type ?? ""),
    ))
      expect(c.placeholder, c.label).toMatch(/^ex\. /);
  });

  it("say what « Précisions » means", () => {
    const precisions = HUMAN_RESOURCE_COLUMNS.find(
      (c) => c.key === "description",
    );
    expect(precisions?.placeholder).toBe("ex. CQP, temps partiel");
    expect(precisions?.hint).toBe(
      "diplômes, habilitations, temps de travail, ancienneté : Pilao les reprend dans le mémoire.",
    );
  });
});
