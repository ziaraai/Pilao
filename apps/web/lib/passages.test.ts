import { describe, expect, it } from "vitest";

import {
  becameOf,
  grouped,
  missingIn,
  passages,
  placeOf,
  withPassage,
} from "@/lib/passages";
import type { MemoirComment } from "@/lib/types";

// the same chapter as tests/domain/test_passages.py on the server
const CHAPTER = `## 1. Moyens

Nous intervenons à 7 h.
Deux agents sont présents.

### Équipe

- Une cheffe d'équipe
- [À COMPLÉTER : nombre d'agents] agents

| Zone | Fréquence |
|---|---|
| Hall | 5 fois |

Le reste suit.`;

const comment = (changes: Partial<MemoirComment> = {}): MemoirComment => ({
  id: "1",
  text: "12 agents",
  passage: "- [À COMPLÉTER : nombre d'agents] agents",
  place: 4,
  status: "done",
  error: null,
  outcome: "changed",
  answer: "J'ai écrit vos 12 agents.",
  new_text: ["- 12 agents"],
  old_text: ["- [À COMPLÉTER : nombre d'agents] agents"],
  can_undo: true,
  undone: false,
  kept: false,
  created_at: "2026-12-24T09:00:00Z",
  ...changes,
});

describe("passages", () => {
  it("cuts a chapter as the server does", () => {
    const found = passages(CHAPTER);
    expect(found.map((p) => p.shape)).toEqual([
      "title",
      "paragraph",
      "heading",
      "item",
      "item",
      "table",
      "paragraph",
    ]);
    expect(found[1].text).toBe(
      "Nous intervenons à 7 h.\nDeux agents sont présents.",
    );
    expect(found[5].text.endsWith("| Hall | 5 fois |")).toBe(true);
    expect(passages("")).toEqual([]);
  });

  it("keeps the lines of a list together", () => {
    const groups = grouped(passages(CHAPTER));
    expect(groups.map((g) => g.length)).toEqual([1, 1, 1, 2, 1, 1]);
    expect(grouped(passages("1. Un\n2. Deux\n- Trois"))).toHaveLength(2);
  });

  it("says what is missing", () => {
    expect(missingIn(passages(CHAPTER)[4].text)).toBe("nombre d'agents");
    expect(missingIn("Rien")).toBeNull();
  });

  it("writes one passage by hand, without the planned title", () => {
    const found = passages(CHAPTER);
    const body = withPassage(CHAPTER, found[1], "Nous intervenons à 6 h.\n");
    expect(body.startsWith("Nous intervenons à 6 h.\n\n### Équipe")).toBe(true);
    expect(withPassage(CHAPTER, found[3], "")).toContain(
      "### Équipe\n\n- [À COMPLÉTER",
    );
    expect(withPassage(CHAPTER, found[6], "")).toMatch(/5 fois \|$/);
  });

  it("shows a comment where its passage is now", () => {
    const now = passages(
      CHAPTER.replace(
        "- [À COMPLÉTER : nombre d'agents] agents",
        "- 12 agents",
      ),
    );
    expect(placeOf(comment(), now)).toBe(4);
    expect(placeOf(comment({ undone: true }), passages(CHAPTER))).toBe(4);
    expect(
      placeOf(comment({ status: "working", outcome: null }), now),
    ).toBeNull();
    expect(
      placeOf(comment({ passage: null, outcome: "unchanged" }), now),
    ).toBeNull();
    expect(placeOf(comment({ new_text: [""] }), now)).toBeNull(); // removed
  });

  it("says what each comment became", () => {
    expect(becameOf(comment())).toBe("J'ai écrit vos 12 agents.");
    expect(becameOf(comment({ undone: true }))).toBe("Correction annulée.");
    expect(becameOf(comment({ status: "error", error: "Trop tard." }))).toBe(
      "Trop tard.",
    );
  });
});
