import { describe, expect, it } from "vitest";

import {
  fileCard,
  join,
  type Joined,
  joinedName,
  questionWith,
} from "@/lib/assistant-files";

const file = (name: string, type = "", size = 3) =>
  new File(["x".repeat(size)], name, { type });
const photo = (name: string) => file(name, "image/jpeg");
const names = (joined: Joined[]) =>
  joined.map((j) => j.files.map((f) => f.name));

describe("the files joined to a question", () => {
  it("makes one paper of the photos, one of every other file", () => {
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

  it("adds a photo taken afterwards to the same paper", () => {
    const first = join([], [photo("a.jpg")]).joined;
    expect(names(join(first, [photo("b.jpg")]).joined)).toEqual([
      ["a.jpg", "b.jpg"],
    ]);
  });

  it("does not touch a file already sent", () => {
    const sent = {
      files: [photo("a.jpg")],
      card: fileCard({
        id: "1",
        filename: "a",
        seen: "devis",
        href: "/fichier/2",
      }),
    };
    const { joined } = join([sent], [photo("b.jpg")]);
    expect(names(joined)).toEqual([["a.jpg"], ["b.jpg"]]);
    expect(joined[0].card?.detail).toBe("Devis");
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
    const many = Array.from({ length: 12 }, (_, i) => file(`${i}.pdf`));
    const full = join([], many);
    expect(full.joined).toHaveLength(10);
    expect(full.refused).toBe("10 fichiers au plus à la fois.");
  });

  it("takes a whole DCE, not one that is too heavy", () => {
    expect(names(join([], [file("DCE.zip")]).joined)).toEqual([["DCE.zip"]]);
    const plan = file("plans.zip");
    Object.defineProperty(plan, "size", { value: 80 * 1024 * 1024 });
    const { joined, refused } = join([], [plan]);
    expect(joined).toEqual([]);
    expect(refused).toContain("étape DCE");
  });

  it("says what comes without a word", () => {
    expect(questionWith("  ", 1)).toBe("Voici un fichier.");
    expect(questionWith("", 2)).toBe("Voici 2 fichiers.");
    expect(questionWith(" enregistre-le ", 1)).toBe("enregistre-le");
    expect(questionWith(" ", 0)).toBe("");
  });
});
