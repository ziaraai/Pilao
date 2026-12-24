import { describe, expect, it } from "vitest";

import {
  fileCard,
  join,
  type Joined,
  joinedName,
  questionWith,
  toDeposit,
} from "@/lib/assistant-files";

const file = (name: string, type = "", size = 3) =>
  new File(["x".repeat(size)], name, { type });
const photo = (name: string) => file(name, "image/jpeg");
const names = (joined: Joined[]) =>
  joined.map((j) => j.files.map((f) => f.name));

describe("the quotes joined to a question", () => {
  it("makes one quote of the photos, one of every other file", () => {
    const { joined, refused } = join(
      [],
      [photo("a.jpg"), file("devis.xlsx"), photo("b.jpg"), file("x.pdf")],
    );
    expect(names(joined)).toEqual([
      ["a.jpg", "b.jpg"],
      ["devis.xlsx"],
      ["x.pdf"],
    ]);
    expect(refused).toBeNull();
    expect(joined.map(joinedName)).toEqual(["2 photos", "devis.xlsx", "x.pdf"]);
  });

  it("adds a photo taken afterwards to the same quote", () => {
    const first = join([], [photo("a.jpg")]).joined;
    expect(names(join(first, [photo("b.jpg")]).joined)).toEqual([
      ["a.jpg", "b.jpg"],
    ]);
  });

  it("does not touch a quote already deposited", () => {
    const sent = {
      files: [photo("a.jpg")],
      card: fileCard({ id: "1", filename: "a" }),
    };
    const { joined } = join([sent], [photo("b.jpg")]);
    expect(names(joined)).toEqual([["a.jpg"], ["b.jpg"]]);
    expect(toDeposit(joined)).toBe(1);
  });

  it("does not take the same file twice", () => {
    const first = join([], [file("devis.xlsx")]).joined;
    expect(join(first, [file("devis.xlsx")]).joined).toHaveLength(1);
    expect(join(first, [file("devis.xlsx", "", 9)]).joined).toHaveLength(2);
  });

  it("says what it cannot take", () => {
    const { joined, refused } = join([], [file("film.mov", "video/mp4")]);
    expect(joined).toEqual([]);
    expect(refused).toContain("« film.mov » ne se lit pas");
    const many = Array.from({ length: 7 }, (_, i) => file(`${i}.pdf`));
    const full = join([], many);
    expect(full.joined).toHaveLength(5);
    expect(full.refused).toBe("5 devis au plus à la fois.");
  });

  it("asks to read what comes without a word", () => {
    expect(questionWith("  ", 1)).toBe("Lis ce devis.");
    expect(questionWith("", 2)).toBe("Lis ces devis.");
    expect(questionWith(" enregistre-le ", 1)).toBe("enregistre-le");
    expect(questionWith(" ", 0)).toBe("");
  });
});
