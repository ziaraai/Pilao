import { describe, expect, it } from "vitest";

import {
  NUMBER_FORMS,
  counter,
  formKey,
  prefixProblem,
  writeNumber,
} from "./document-settings";

const DASH = {
  number_year: "yyyy",
  number_digits: 4,
  number_separator: "-",
} as const;

describe("the numbers of the documents", () => {
  it("are written as the server writes them", () => {
    expect(writeNumber(DASH, "D", 2027, 12)).toBe("D-2027-0012");
    expect(writeNumber({ ...DASH, number_year: "yy" }, "DEV", 2027, 1)).toBe(
      "DEV-27-0001",
    );
    expect(writeNumber({ ...DASH, number_year: "none" }, "FA", 2027, 118)).toBe(
      "FA-0118",
    );
    expect(writeNumber({ ...DASH, number_separator: "" }, "FA", 2027, 3)).toBe(
      "FA20270003",
    );
    expect(writeNumber({ ...DASH, number_digits: 3 }, "", 2027, 12345)).toBe(
      "2027-12345",
    );
  });

  it("refuse a prefix that would make two documents alike", () => {
    expect(prefixProblem("ENG-F", DASH)).toBeNull();
    expect(prefixProblem("", DASH)).toBeNull();
    expect(prefixProblem("F/", DASH)).toContain("lettres");
    expect(prefixProblem("ABCDEFGHIJK", DASH)).toContain("10");
    expect(prefixProblem("", { ...DASH, number_year: "none" })).toContain(
      "année",
    );
    expect(prefixProblem("F2", { ...DASH, number_separator: "" })).toContain(
      "tiret",
    );
  });

  it("start from a whole number", () => {
    expect(counter(" 118 ")).toBe(118);
    expect(counter("0")).toBeNull();
    expect(counter("12a")).toBeNull();
    expect(counter("")).toBeNull();
  });

  it("have one form per choice", () => {
    expect(new Set(NUMBER_FORMS.map(formKey)).size).toBe(6);
  });
});
