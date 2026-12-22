import { describe, expect, it } from "vitest";

import {
  type Upload,
  archivePath,
  askedNotice,
  deadlineLabel,
  downloadText,
  handRows,
  noticePath,
  queue,
  reasonOf,
  sendingCount,
  sizeLabel,
  waitingSince,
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
    rank: "later",
    dossiers: 0,
    viewers: 0,
    proposed: 0,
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

  it("opens the robot's notice too when it is the one chosen", () => {
    const d = { manual: [notice("a")], robot: [notice("r"), notice("s")] };
    expect(handRows(d, "s").map((r) => r.id)).toEqual(["s", "a"]);
    expect(handRows(d, "a").map((r) => r.id)).toEqual(["a"]);
    expect(handRows(d, null).map((r) => r.id)).toEqual(["a"]);
  });

  it("says why a notice comes first", () => {
    const why = (over: Partial<AdminDceNotice>) => reasonOf(notice("a", over));
    expect(why({ rank: "urgent", dossiers: 2, viewers: 4 })).toBe(
      "Dans 2 dossiers clients",
    );
    expect(why({ rank: "urgent", dossiers: 1 })).toBe("Dans 1 dossier client");
    expect(why({ rank: "asked", viewers: 5, proposed: 3 })).toBe(
      "Consultée par 5 entreprises",
    );
    expect(why({ rank: "asked", viewers: 1 })).toBe(
      "Consultée par 1 entreprise",
    );
    expect(why({ rank: "proposed", proposed: 3 })).toBe(
      "Proposée à 3 entreprises",
    );
    expect(why({ rank: "late", viewers: 5 })).toBe("Ferme bientôt");
    expect(why({ rank: "later" })).toBeNull();
  });

  it("says since when a client waits", () => {
    const now = new Date("2026-12-22T12:00:00Z");
    const since = (iso: string) => waitingSince(iso, now);
    expect(since("2026-12-22T11:59:40Z")).toBe("depuis 1 min");
    expect(since("2026-12-22T11:20:00Z")).toBe("depuis 40 min");
    expect(since("2026-12-22T10:00:00Z")).toBe("depuis 2 h");
    expect(since("2026-12-20T13:00:00Z")).toBe("depuis 47 h");
    expect(since("2026-12-20T11:00:00Z")).toBe("depuis 2 jours");
    expect(since("2026-12-22T12:00:30Z")).toBe("depuis 1 min"); // clocks differ a little
  });

  it("goes from the bell to the notice", () => {
    const path = noticePath({ id: "0a-1", trade: "works" });
    expect(path).toBe("/admin/dce?metier=works&annonce=0a-1");
    expect(askedNotice(new URLSearchParams(path.split("?")[1]))).toEqual({
      trade: "works",
      id: "0a-1",
    });
    expect(askedNotice(new URLSearchParams("metier=plomberie"))).toBeNull();
    expect(
      askedNotice(new URLSearchParams("metier=plomberie&annonce=x")),
    ).toEqual({ trade: "cleaning", id: "x" });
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
