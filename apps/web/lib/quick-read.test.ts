import { describe, expect, it } from "vitest";

import { filledIn, notesFor, readsIn, startOf, stateText } from "./quick-read";
import type { ProfileRead } from "./types";

const file = (name: string, type = "") => ({ name, type });

const read: ProfileRead = {
  id: "r1",
  kind: "equipment",
  status: "ready",
  error: null,
  file_id: "f1",
  filename: "plaque.jpg",
  mime: "image/jpeg",
  photo: true,
  kept: false,
  created_at: "2026-12-27T10:00:00Z",
  values: { name: "Autolaveuse Nilfisk SC351", brand: "Nilfisk", noise_db: 66 },
  notes: [
    { on: "file", text: "Lu sur une photo : vérifiez." },
    { on: "noise_db", text: "Le fichier dit 66." },
  ],
  same: {
    id: "e1",
    name: "Autolaveuse",
    in_stock: false,
    values: {
      name: "Autolaveuse",
      brand: "Nilfisk",
      quantity: 2,
      noise_db: 66,
    },
    notes: [],
  },
};

describe("a photo or a file read for the profile (ADR-101)", () => {
  it("takes each machine and each product by itself, the photos of a CV together", () => {
    const files = [
      file("a.jpg", "image/jpeg"),
      file("b.jpg", "image/jpeg"),
      file("c.pdf"),
    ];
    expect(readsIn("equipment", files)).toEqual([
      [files[0]],
      [files[1]],
      [files[2]],
    ]);
    expect(readsIn("person", files)).toEqual([
      [files[0], files[1]],
      [files[2]],
    ]);
  });

  it("starts from what was read, or from the line it completes", () => {
    expect(startOf(read, true)).toBe(read.same?.values);
    expect(startOf(read, false)).toBe(read.values);
    expect(startOf({ ...read, same: null }, true)).toBe(read.values);
  });

  it("says each check beside its field, and the one of the whole file above", () => {
    expect(notesFor(read, false)).toEqual({
      file: "Lu sur une photo : vérifiez.",
      noise_db: "Le fichier dit 66.",
    });
    expect(notesFor(read, true)).toEqual({});
  });

  it("fills the holes of an article, and says what differs", () => {
    const { values, notes } = filledIn(
      {
        name: "",
        brand: "Tork",
        model: "",
        sheet_file_id: "old",
        noise_db: "",
      },
      {
        ...read,
        values: {
          name: "Sani Plus",
          brand: "TORK",
          model: "42",
          sheet_file_id: "new",
          sheet_date: "2026-01-05",
        },
        notes: [{ on: "file", text: "Vérifiez." }],
      },
    );
    expect(values).toEqual({
      name: "Sani Plus",
      brand: "Tork",
      model: "42",
      sheet_file_id: "new",
      noise_db: "",
    });
    expect(notes).toEqual({ file: "Vérifiez." });
    expect(filledIn({ noise_db: "70" }, read)).toEqual({
      values: { noise_db: "70" },
      notes: {
        file: "Lu sur une photo : vérifiez.",
        noise_db: "Le fichier dit : 66.",
      },
    });
  });

  it("tells where the reading stands", () => {
    expect(stateText({ ...read, status: "reading" })).toBe(
      "Lecture de plaque.jpg…",
    );
    expect(stateText(read)).toBe("Autolaveuse Nilfisk SC351");
    expect(stateText({ ...read, values: {} })).toBe("plaque.jpg");
    expect(stateText({ ...read, status: "error", error: "Illisible." })).toBe(
      "plaque.jpg : Illisible.",
    );
  });
});
