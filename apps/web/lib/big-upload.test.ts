import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import {
  type Progress,
  type PutPart,
  partsOf,
  sendInParts,
  sendingLabel,
} from "./big-upload";

describe("partsOf", () => {
  it("cuts each file, numbered through the whole deposit, like the server", () => {
    expect(partsOf([20, 5, 8], 8)).toEqual([
      { file: 0, start: 0, end: 8 },
      { file: 0, start: 8, end: 16 },
      { file: 0, start: 16, end: 20 },
      { file: 1, start: 0, end: 5 },
      { file: 2, start: 0, end: 8 },
    ]);
  });
});

describe("sendingLabel", () => {
  it("says how much has gone", () => {
    const mo = 1024 ** 2;
    expect(sendingLabel({ sent: 0, total: 177 * mo })).toBe("0 % de 177 Mo");
    expect(sendingLabel({ sent: 89 * mo, total: 177 * mo })).toBe(
      "50 % de 177 Mo",
    );
    expect(sendingLabel({ sent: 177 * mo - 1, total: 177 * mo })).toBe(
      "99 % de 177 Mo",
    );
    expect(sendingLabel({ sent: 89 * mo, total: 177 * mo, cut: true })).toBe(
      "50 % de 177 Mo, connexion coupée, Pilao réessaie",
    );
  });
});

describe("sendInParts", () => {
  const calls: string[] = [];
  const bodies: unknown[] = [];
  let started: () => Response;
  let ends: (() => Response)[] = []; // to « complete »: taken, or the next one here
  let answers: (() => void)[] = []; // to the parts: nothing (taken), or what it throws
  const ok = (status: number, body?: unknown) =>
    new Response(body === undefined ? null : JSON.stringify(body), { status });
  const cut = () => {
    throw new ApiError(0, "network", "injoignable");
  };
  const refuse = (status: number) => () => {
    throw new ApiError(status, "code", `refus ${status}`);
  };

  beforeEach(() => {
    calls.length = bodies.length = 0;
    answers = [];
    ends = [];
    started = () => ok(201, { id: "u1", part_bytes: 4, received: [] });
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      const path = url.replace("http://localhost:8000", "");
      calls.push(`${init.method} ${path}`);
      if (init.body) bodies.push(JSON.parse(String(init.body)));
      if (path.endsWith("/uploads")) return started();
      const end = path.endsWith("/complete") ? ends.shift() : undefined;
      return end ? end() : ok(202, null);
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  const files = [
    new File(["abcdef"], "RC.pdf", { lastModified: 17 }),
    new File(["xyz"], "plan.dwg", { lastModified: 18 }),
  ];
  let seen: Progress[] = [];
  const waits: number[] = [];
  const put: PutPart = async (path, raw, onSent) => {
    calls.push(`PUT ${path} ${await raw.text()}`);
    onSent(2);
    answers.shift()?.();
  };
  const send = (more: Partial<Parameters<typeof sendInParts>[0]> = {}) => {
    seen = [];
    waits.length = 0;
    return sendInParts({
      start: "/notice/1/uploads",
      root: "/uploads",
      files,
      json: { mode: "new" },
      onProgress: (p) => seen.push(p),
      put,
      wait: async (ms) => void waits.push(ms),
      ...more,
    });
  };

  it("announces the files, sends every part, then finishes", async () => {
    const started: string[] = [];
    const onStarted = (id: string) =>
      void started.push(`${id} ${calls.length}`);
    expect(await send({ onStarted })).toBe("u1");
    expect(started).toEqual(["u1 1"]); // its number is known before the first part
    expect(bodies[0]).toEqual({
      files: [
        { name: "RC.pdf", size: 6, modified: 17 },
        { name: "plan.dwg", size: 3, modified: 18 },
      ],
      mode: "new",
    });
    expect(calls).toEqual([
      "POST /notice/1/uploads",
      "PUT /uploads/u1/parts/0 abcd",
      "PUT /uploads/u1/parts/1 ef",
      "PUT /uploads/u1/parts/2 xyz",
      "POST /uploads/u1/complete",
    ]);
  });

  it("says how much has gone inside a part, and of each file", async () => {
    await send();
    expect(seen.map((p) => p.sent)).toEqual([0, 0, 2, 4, 6, 6, 8, 9]);
    expect(seen[6].files).toEqual([
      { name: "RC.pdf", size: 6, sent: 6 },
      { name: "plan.dwg", size: 3, sent: 2 },
    ]);
  });

  it("keeps trying a part while the connection is cut, and says so", async () => {
    answers = Array.from({ length: 30 }, () => cut);
    await send();
    expect(calls.filter((c) => c.includes("/parts/0"))).toHaveLength(31);
    expect(calls.filter((c) => c.includes("/parts/1"))).toHaveLength(1);
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
    expect(waits.slice(0, 5)).toEqual([1000, 3000, 8000, 20000, 20000]);
    expect(seen.some((p) => p.cut)).toBe(true);
    expect(seen.at(-1)).toMatchObject({ sent: 9, total: 9, cut: false });
  });

  it("goes on where it stopped: the parts already there are not sent", async () => {
    started = () => ok(201, { id: "u1", part_bytes: 4, received: [0] });
    await send();
    expect(calls.filter((c) => c.startsWith("PUT"))).toEqual([
      "PUT /uploads/u1/parts/1 ef",
      "PUT /uploads/u1/parts/2 xyz",
    ]);
    expect(seen[1].sent).toBe(4);
  });

  it("has arrived when only the last answer was lost", async () => {
    const lost = () => {
      throw new TypeError("Failed to fetch");
    };
    const gone = () => ok(404, { error: { code: "not_found", message: "?" } });
    ends = [lost, gone]; // already checked and put in the DCE
    expect(await send()).toBe("u1");
    // not taken by the server: said at once, and it can be sent again
    ends = [
      () => ok(503, { error: { code: "queue_unavailable", message: "File…" } }),
      gone,
    ];
    await expect(send()).rejects.toThrow("File…");
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
  });

  it("says why the deposit is refused, before anything is sent", async () => {
    started = () =>
      ok(413, {
        error: { code: "file_too_large", message: "Ce dépôt fait 1,3 Go." },
      });
    await expect(send()).rejects.toThrow("Ce dépôt fait 1,3 Go.");
    expect(calls).toHaveLength(1);
  });

  it("stops at a refusal and leaves nothing behind", async () => {
    answers = [refuse(409)];
    await expect(send()).rejects.toThrow("refus 409");
    expect(calls.at(-1)).toBe("DELETE /uploads/u1");
  });

  it("keeps what has gone when the server is down for long, or the session over", async () => {
    answers = Array.from({ length: 50 }, () => refuse(502));
    await expect(send()).rejects.toThrow("refus 502");
    expect(calls.filter((c) => c.includes("/parts/0"))).toHaveLength(12);
    answers = [refuse(401)];
    await expect(send()).rejects.toThrow("refus 401");
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
  });

  it("stops when it is asked to", async () => {
    const stop = new AbortController();
    answers = [
      () => {
        stop.abort();
        cut();
      },
    ];
    await expect(send({ signal: stop.signal })).rejects.toThrow();
    expect(calls.at(-1)).toBe("DELETE /uploads/u1");
    expect(calls.filter((c) => c.startsWith("PUT"))).toHaveLength(1);
  });

  it("says that a file moved on the computer, not that the connection is cut", async () => {
    const moved = new File(["abc"], "RC.pdf");
    moved.slice = () =>
      ({
        arrayBuffer: () => Promise.reject(new DOMException("gone")),
      }) as unknown as Blob;
    await expect(send({ files: [moved] })).rejects.toThrow(
      "« RC.pdf » a changé de place",
    );
  });
});
