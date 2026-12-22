import { describe, expect, it } from "vitest";

import {
  type Upload,
  archivePath,
  deadlineLabel,
  downloadText,
  queue,
  sendingCount,
  sizeLabel,
} from "./dce-library";
import type { AdminDceNotice } from "./types";

function notice(id: string, over: Partial<AdminDceNotice> = {}) {
  return {
    id,
    title: `Nettoyage ${id}`,
    buyer_name: "Lyon",
    reference: null,
    published_at: null,
    deadline_at: null,
    site: "AWS (marches-publics.info)",
    page_url: "https://www.marches-publics.info/x",
    notice_url: null,
    guide: [],
    message: null,
    origin: null,
    filename: null,
    size_bytes: null,
    fetched_at: null,
    downloaded: false,
    ...over,
  } satisfies AdminDceNotice;
}

const upload = (state: Upload["state"]): Upload => ({
  title: "Nettoyage",
  filename: "DCE.zip",
  state,
  error: null,
});

describe("Tous les DCE", () => {
  it("opens the first notice, or the one chosen", () => {
    const rows = [notice("a"), notice("b"), notice("c")];
    expect(queue(rows, {}, null).current?.id).toBe("a");
    expect(queue(rows, {}, null).rest.map((r) => r.id)).toEqual(["b", "c"]);
    expect(queue(rows, {}, "b").current?.id).toBe("b");
    expect(queue(rows, {}, "b").rest.map((r) => r.id)).toEqual(["a", "c"]);
    expect(queue(rows, {}, "gone").current?.id).toBe("a");
    expect(queue([], {}, null)).toEqual({ current: null, rest: [] });
  });

  it("goes on to the next notice while a DCE is being sent", () => {
    const rows = [notice("a"), notice("b"), notice("c")];
    expect(queue(rows, { a: upload("sending") }, "a").current?.id).toBe("b");
    expect(queue(rows, { a: upload("sent") }, null).current?.id).toBe("b");
    // refused by the server: the notice comes back in the list
    expect(queue(rows, { a: upload("error") }, null).current?.id).toBe("a");
    expect(sendingCount({ a: upload("sending"), b: upload("sent") })).toBe(1);
  });

  it("says how long is left", () => {
    const now = new Date("2026-12-22T09:00:00Z");
    expect(deadlineLabel(null, now)).toEqual({
      text: "Sans date limite",
      urgent: false,
    });
    expect(deadlineLabel("2026-12-22T17:00:00Z", now)).toEqual({
      text: "22/12/2026 18:00 (aujourd'hui)",
      urgent: true,
    });
    expect(deadlineLabel("2026-12-22T23:30:00Z", now).text).toBe(
      "23/12/2026 00:30 (demain)",
    );
    expect(deadlineLabel("2026-12-26T11:00:00Z", now)).toEqual({
      text: "26/12/2026 12:00 (4 jours)",
      urgent: false,
    });
    expect(deadlineLabel("2026-12-20T11:00:00Z", now)).toEqual({
      text: "20/12/2026 12:00 (passée)",
      urgent: false,
    });
  });

  it("writes sizes and the download button", () => {
    expect(sizeLabel(0)).toBe("0 Mo");
    expect(sizeLabel(9000)).toBe("0,1 Mo");
    expect(sizeLabel(12_900_000)).toBe("12,3 Mo");
    expect(sizeLabel(2_576_980_378)).toBe("2,4 Go");
    expect(downloadText(0, 0, true)).toBe("Télécharger la liste");
    expect(downloadText(5, 0, true)).toBe("Télécharger la liste");
    expect(downloadText(5, 1, true)).toBe("Télécharger 1 DCE");
    expect(downloadText(5, 1, false)).toBe("Télécharger 5 DCE");
    expect(archivePath("cleaning", 30, true)).toBe(
      "/admin/dce-library/archive?trade=cleaning&days=30&only_new=true",
    );
  });
});
