import { describe, expect, it } from "vitest";

import {
  DESK_PROGRAM_URL,
  deskKeyLine,
  archivePath,
  askedNotice,
  deadlineLabel,
  downloadText,
  fileSize,
  folderOf,
  groupFiles,
  handRows,
  nameOf,
  notSeen,
  noticePath,
  openNotice,
  reasonOf,
  sizeLabel,
  waitingSince,
} from "./dce-library";
import type { AdminDceFile, AdminDceNotice } from "./types";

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
    started: false,
    files: 0,
    rank: "later",
    dossiers: 0,
    viewers: 0,
    proposed: 0,
    ...over,
  } satisfies AdminDceNotice;
}

const piece = (
  kind: AdminDceFile["kind"],
  path: string,
  received = true,
): AdminDceFile => ({
  id: path,
  kind,
  path,
  size_bytes: 1,
  note: null,
  received,
});

describe("Tous les DCE", () => {
  it("opens the first notice, or the one chosen", () => {
    const rows = [notice("a"), notice("b"), notice("c")];
    expect(openNotice(rows, null).current?.id).toBe("a");
    expect(openNotice(rows, null).rest.map((r) => r.id)).toEqual(["b", "c"]);
    expect(openNotice(rows, "b").current?.id).toBe("b");
    expect(openNotice(rows, "b").rest.map((r) => r.id)).toEqual(["a", "c"]);
    expect(openNotice(rows, "gone").current?.id).toBe("a");
    expect(openNotice([], null)).toEqual({ current: null, rest: [] });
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

  it("puts the files of a DCE under their type, in the order they are read", () => {
    const files = [
      piece("rc", "Pièces/RC.pdf"),
      piece("cctp", "Lot 1/CCTP.pdf"),
      piece("cctp", "Lot 2/CCTP.pdf"),
      piece("dpgf", "DPGF.xlsx"),
      piece("plan", "Plans/niveau 1.dwg"),
    ];
    expect(groupFiles(files).map((g) => [g.label, g.files.length])).toEqual([
      ["Règlement de la consultation (RC)", 1],
      ["CCTP", 2],
      ["DPGF", 1],
      ["Plans", 1],
    ]);
    expect(nameOf("Lot 1/Pièces/CCTP.pdf")).toBe("CCTP.pdf");
    expect(folderOf("Lot 1/Pièces/CCTP.pdf")).toBe("Lot 1/Pièces");
    expect(folderOf("RC.pdf")).toBe("");
  });

  it("says which of the main pieces it did not recognise", () => {
    expect(notSeen([])).toEqual([]);
    expect(notSeen([piece("other", "a.pdf")])).toEqual([
      "RC",
      "CCTP",
      "fichier de prix",
    ]);
    const files = [
      piece("rc", "RC.pdf"),
      piece("bpu", "BPU.xlsx"),
      piece("cctp", "CCTP.pdf", false), // its name only: a password
    ];
    expect(notSeen(files)).toEqual(["CCTP"]);
  });

  it("writes the size of a file as a computer does", () => {
    expect(fileSize(0)).toBe("0 Ko");
    expect(fileSize(300)).toBe("1 Ko");
    expect(fileSize(348_160)).toBe("340 Ko");
    expect(fileSize(12_900_000)).toBe("12,3 Mo");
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

describe("Programme pour Windows", () => {
  it("dit où en est la clé, sans jamais la montrer", () => {
    expect(deskKeyLine({ created_at: null, used_at: null })).toBe(
      "Aucune clé pour le moment.",
    );
    const made = "2026-12-28T09:30:00Z";
    expect(deskKeyLine({ created_at: made, used_at: null })).toMatch(
      /^Clé créée le 28\/12.*10:30\. Pas encore utilisée\.$/,
    );
    expect(
      deskKeyLine({ created_at: made, used_at: "2026-12-28T11:05:00Z" }),
    ).toMatch(/Utilisée pour la dernière fois le 28\/12.*12:05\.$/);
  });

  it("se télécharge toujours à la même adresse", () => {
    expect(DESK_PROGRAM_URL).toMatch(/^https:\/\/.*\/Pilao-DCE\.exe$/);
  });
});
