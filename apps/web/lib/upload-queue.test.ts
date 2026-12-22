import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import type { Progress } from "./big-upload";
import {
  type QueueDeps,
  elsewhere,
  notFromHere,
  uploadQueue,
} from "./upload-queue";
import type { AdminDceUpload } from "./types";

type Sending = {
  name: string;
  progress: (p: Progress) => void;
  start: (id: string) => void;
  arrive: (id: string) => void;
  refuse: (err: unknown) => void;
  signal: AbortSignal;
};

/** A server in the hands of the test: what is being sent, what it says of what has arrived. */
function setup() {
  const sending: Sending[] = [];
  const forgotten: string[] = [];
  let server: (
    notice: string,
  ) => Pick<AdminDceUpload, "id" | "status">[] = () => [];
  let tick: () => void = () => undefined;
  const deps: QueueDeps = {
    send: (notice, file, onProgress, signal, onStarted) =>
      new Promise((arrive, refuse) => {
        signal.addEventListener("abort", () => refuse(new Error("stop")));
        sending.push({
          name: `${notice}/${file.name}`,
          progress: onProgress,
          start: onStarted,
          arrive,
          refuse,
          signal,
        });
      }),
    read: async (notice) => server(notice) as AdminDceUpload[],
    forget: async (id) => void forgotten.push(id),
    wait: () => new Promise<void>((done) => (tick = done)),
  };
  const queue = uploadQueue(deps);
  const settle = () => new Promise((done) => setTimeout(done, 0));
  return {
    queue,
    sending,
    forgotten,
    settle,
    serverSays: (say: typeof server) => (server = say),
    tick: async () => {
      tick();
      await settle();
    },
    states: () => queue.read().transfers.map((t) => `${t.name} ${t.state}`),
  };
}

const file = (name: string, size = 4, at = 1) =>
  new File(["x".repeat(size)], name, { lastModified: at });
const notice = { id: "n1", title: "Crèches" };

describe("uploadQueue", () => {
  it("sends each file apart, two at a time, all on the notice they were dropped on", async () => {
    const { queue, sending, settle, states } = setup();
    queue.add(notice, [file("RC.pdf"), file("CCTP.pdf"), file("Plans.zip")]);
    queue.add({ id: "n2", title: "Écoles" }, [file("BPU.xlsx")]);
    expect(sending.map((s) => s.name)).toEqual(["n1/RC.pdf", "n1/CCTP.pdf"]);
    expect(states()).toEqual([
      "RC.pdf sending",
      "CCTP.pdf sending",
      "Plans.zip waiting",
      "BPU.xlsx waiting",
    ]);
    sending[0].arrive("u1");
    await settle();
    expect(sending.map((s) => s.name)).toEqual([
      "n1/RC.pdf",
      "n1/CCTP.pdf",
      "n1/Plans.zip",
    ]);
    expect(states()[0]).toBe("RC.pdf checking");
  });

  it("says how much of each file has gone, and when the connection is cut", () => {
    const { queue, sending } = setup();
    const total = 1_000_000;
    queue.add(notice, [file("Plans.zip", total)]);
    sending[0].progress({ sent: 400_000, total });
    expect(queue.read().transfers[0]).toMatchObject({ sent: 400_000 });
    sending[0].progress({ sent: 400_000, total, cut: true });
    expect(queue.read().transfers[0]).toMatchObject({
      sent: 400_000,
      cut: true,
    });
    sending[0].progress({ sent: 400_100, total });
    expect(queue.read().transfers[0].cut).toBe(false);
  });

  it("follows a file until it is in the DCE, or refused", async () => {
    const { queue, sending, settle, tick, serverSays, states, forgotten } =
      setup();
    queue.add(notice, [file("RC.pdf"), file("virus.pdf")]);
    sending[0].arrive("u1");
    sending[1].arrive("u2");
    await settle();
    serverSays(() => [
      { id: "u1", status: "checking" },
      { id: "u2", status: "checking" },
    ]);
    await tick();
    expect(states()).toEqual(["RC.pdf checking", "virus.pdf checking"]);
    expect(queue.read().filed).toBe(0);
    serverSays(() => [
      { id: "u2", status: "error", error: "un virus" } as AdminDceUpload,
    ]);
    await tick();
    expect(states()).toEqual(["virus.pdf error"]);
    expect(queue.read().transfers[0].error).toBe("un virus");
    expect(queue.read().filed).toBe(1); // the page reads the DCE again
    queue.dismiss(queue.read().transfers[0].key);
    expect(states()).toEqual([]);
    expect(forgotten).toEqual(["u2"]);
  });

  it("one file refused never stops the others", async () => {
    const { queue, sending, settle, states } = setup();
    queue.add(notice, [file("vide.pdf"), file("RC.pdf"), file("CCTP.pdf")]);
    sending[0].refuse(new ApiError(422, "empty", "« vide.pdf » est vide."));
    await settle();
    expect(states()).toEqual([
      "vide.pdf error",
      "RC.pdf sending",
      "CCTP.pdf sending",
    ]);
    expect(queue.read().transfers[0].error).toBe("« vide.pdf » est vide.");
  });

  it("does not send twice a file on its way; dropped again after a refusal, it is", async () => {
    const { queue, sending, settle, states } = setup();
    queue.add(notice, [file("RC.pdf")]);
    queue.add(notice, [file("RC.pdf")]);
    expect(sending).toHaveLength(1);
    sending[0].refuse(new ApiError(502, "x", "Réessayez."));
    await settle();
    queue.add(notice, [file("RC.pdf", 5, 2)]);
    expect(states()).toEqual(["RC.pdf sending"]);
    expect(sending).toHaveLength(2);
  });

  it("sends again a file the connection stopped, not one that was refused", async () => {
    const { queue, sending, settle, states } = setup();
    queue.add(notice, [file("RC.pdf"), file("virus.pdf")]);
    sending[0].refuse(new ApiError(502, "x", "Erreur inattendue (502)."));
    sending[1].refuse(new ApiError(413, "x", "Trop lourd."));
    await settle();
    const [rc, virus] = queue.read().transfers;
    expect([rc.again, virus.again]).toEqual([true, false]);
    queue.retry(virus.key);
    queue.retry(rc.key);
    expect(states()).toEqual(["RC.pdf sending", "virus.pdf error"]);
    expect(queue.read().transfers[0].error).toBeNull();
    expect(sending.map((s) => s.name)).toEqual([
      "n1/RC.pdf",
      "n1/virus.pdf",
      "n1/RC.pdf",
    ]);
  });

  it("tells apart the same name in two folders", () => {
    const { queue, states } = setup();
    const inFolder = (path: string) => {
      const f = file("DPGF.xlsx");
      Object.defineProperty(f, "webkitRelativePath", { value: path });
      return f;
    };
    queue.add(notice, [
      inFolder("Lot 1/DPGF.xlsx"),
      inFolder("Lot 2/DPGF.xlsx"),
    ]);
    expect(states()).toEqual([
      "Lot 1/DPGF.xlsx sending",
      "Lot 2/DPGF.xlsx sending",
    ]);
  });

  it("cancels a file, on its way or waiting", async () => {
    const { queue, sending, settle, states } = setup();
    queue.add(notice, [file("a.pdf"), file("b.pdf"), file("c.pdf")]);
    const [a, , c] = queue.read().transfers;
    queue.dismiss(c.key);
    queue.dismiss(a.key);
    await settle();
    expect(sending[0].signal.aborted).toBe(true);
    expect(states()).toEqual(["b.pdf sending"]);
    expect(sending).toHaveLength(2);
  });
});

describe("notFromHere", () => {
  const said = (id: string, status: AdminDceUpload["status"], name: string) =>
    ({
      id,
      tender_id: "n1",
      title: "Crèches",
      filename: name,
      status,
    }) as AdminDceUpload;

  it("never shows again a refusal that was closed, whatever the page read before", async () => {
    const { queue, sending, settle, serverSays, tick } = setup();
    queue.add(notice, [file("DCE.zip")]);
    sending[0].arrive("u1");
    await settle();
    serverSays(() => [{ id: "u1", status: "error" }]);
    await tick();
    const read = [said("u1", "error", "DCE.zip"), said("u7", "error", "x.pdf")];
    expect(notFromHere(queue.read(), read).map((u) => u.id)).toEqual(["u7"]);
    queue.dismiss(queue.read().transfers[0].key);
    expect(notFromHere(queue.read(), read).map((u) => u.id)).toEqual(["u7"]);
    // left by another page
    queue.forget("u7");
    expect(notFromHere(queue.read(), read)).toEqual([]);
  });

  it("nor a file on its way, given up, filed or sent again", async () => {
    const { queue, sending, settle, forgotten, tick } = setup();
    queue.add(notice, [file("a.pdf"), file("b.pdf")]);
    const [a] = queue.read().transfers;
    const read = [
      said("ua", "receiving", "a.pdf"),
      said("ub", "receiving", "b.pdf"),
    ];
    expect(notFromHere(queue.read(), read)).toEqual([]); // by its name, its number not known yet
    sending[0].start("ua");
    sending[1].start("ub");
    queue.dismiss(a.key);
    await settle();
    expect(notFromHere(queue.read(), read)).toEqual([]);
    expect(forgotten).toEqual([]); // the sending itself removes its parts
    sending[1].arrive("ub");
    await settle();
    await tick(); // in the DCE
    expect(queue.read().transfers).toEqual([]);
    expect(
      notFromHere(queue.read(), [said("ub", "checking", "b.pdf")]),
    ).toEqual([]);

    queue.add(notice, [file("c.pdf")]);
    sending[2].start("uc");
    sending[2].refuse(new ApiError(422, "x", "Refusé."));
    await settle();
    queue.add(notice, [file("c.pdf", 9)]); // the right one this time
    expect(notFromHere(queue.read(), [said("uc", "error", "c.pdf")])).toEqual(
      [],
    );
  });

  it("forgets on the server what the connection stopped, once closed", async () => {
    const { queue, sending, settle, forgotten } = setup();
    queue.add(notice, [file("Plans.zip")]);
    sending[0].start("u1");
    sending[0].refuse(new ApiError(502, "x", "Réessayez."));
    await settle();
    queue.dismiss(queue.read().transfers[0].key);
    expect(forgotten).toEqual(["u1"]);
  });

  it("nor a file given up before the server has answered", async () => {
    const { queue, sending } = setup();
    queue.add(notice, [file("a.pdf")]);
    queue.dismiss(queue.read().transfers[0].key);
    sending[0].start("ua");
    expect(
      notFromHere(queue.read(), [said("ua", "receiving", "a.pdf")]),
    ).toEqual([]);
  });
});

describe("elsewhere", () => {
  it("sums up what goes on for the notices that are not open", () => {
    const { queue, sending } = setup();
    queue.add(notice, [file("RC.pdf", 200_000), file("Plans.zip", 300)]);
    queue.add({ id: "n2", title: "Écoles" }, [file("BPU.xlsx", 50)]);
    sending[0].progress({ sent: 100_000, total: 200_000 });
    const left = [
      {
        id: "u9",
        tender_id: "n3",
        title: "Musée",
        filename: "DCE.zip",
        status: "error",
        error: "abîmé",
      } as AdminDceUpload,
      {
        id: "u10",
        tender_id: "n3",
        title: "Musée",
        filename: "Plans.zip",
        status: "receiving",
      } as AdminDceUpload,
      {
        id: "u11", // the one this page is sending
        tender_id: "n1",
        title: "Crèches",
        filename: "RC.pdf",
        status: "receiving",
      } as AdminDceUpload,
    ];
    expect(elsewhere(queue.read(), left, "n2")).toEqual([
      {
        id: "n1",
        title: "Crèches",
        sending: 2,
        checking: 0,
        sent: 100_000,
        total: 200_300,
        cut: false,
        refused: [],
      },
      {
        id: "n3",
        title: "Musée",
        sending: 0,
        checking: 0,
        sent: 0,
        total: 0,
        cut: false,
        refused: ["DCE.zip : abîmé", "Plans.zip : envoi interrompu"],
      },
    ]);
  });
});
