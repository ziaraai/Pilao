import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { partsOf, sendInParts, sendingLabel } from "./big-upload";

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
  });
});

describe("sendInParts", () => {
  const calls: { method: string; path: string; body: unknown }[] = [];
  let answers: (() => Response)[] = [];
  const ok = (status: number, body?: unknown) =>
    new Response(body === undefined ? null : JSON.stringify(body), { status });

  beforeEach(() => {
    calls.length = 0;
    answers = [];
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      const body =
        init.body instanceof Blob ? await init.body.text() : init.body;
      calls.push({
        method: init.method ?? "GET",
        path: url.replace("http://localhost:8000", ""),
        body,
      });
      const next = answers.shift();
      if (next) return next();
      if (init.method === "POST" && url.endsWith("/uploads"))
        return ok(201, { id: "u1", part_bytes: 4 });
      return init.method === "PUT" ? ok(204) : ok(202, null);
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  const files = [new File(["abcdef"], "RC.pdf"), new File(["xyz"], "plan.dwg")];
  const seen: number[] = [];
  const send = () => {
    seen.length = 0;
    return sendInParts({
      start: "/notice/1/uploads",
      root: "/uploads",
      files,
      json: { mode: "new" },
      onProgress: (p) => seen.push(p.sent),
      wait: async () => undefined,
    });
  };

  it("announces the files, sends every part, then finishes", async () => {
    await send();
    expect(JSON.parse(String(calls[0].body))).toEqual({
      files: [
        { name: "RC.pdf", size: 6 },
        { name: "plan.dwg", size: 3 },
      ],
      mode: "new",
    });
    expect(
      calls.slice(1).map((c) => `${c.method} ${c.path} ${c.body ?? ""}`.trim()),
    ).toEqual([
      "PUT /uploads/u1/parts/0 abcd",
      "PUT /uploads/u1/parts/1 ef",
      "PUT /uploads/u1/parts/2 xyz",
      "POST /uploads/u1/complete",
    ]);
    expect(seen).toEqual([0, 4, 6, 9]);
  });

  it("sends again a part that was cut, not the whole deposit", async () => {
    answers = [
      () => ok(201, { id: "u1", part_bytes: 4 }),
      () => {
        throw new TypeError("network");
      },
      () => ok(502),
    ];
    await send();
    expect(calls.filter((c) => c.path.endsWith("/parts/0"))).toHaveLength(3);
    expect(calls.filter((c) => c.path.endsWith("/parts/1"))).toHaveLength(1);
  });

  it("says why the deposit is refused, before anything is sent", async () => {
    answers = [
      () =>
        ok(413, {
          error: { code: "file_too_large", message: "Ce dépôt fait 1,3 Go." },
        }),
    ];
    await expect(send()).rejects.toThrow("Ce dépôt fait 1,3 Go.");
    expect(calls).toHaveLength(1);
  });

  it("gives up after a refusal or too many cuts, and leaves nothing behind", async () => {
    answers = [
      () => ok(201, { id: "u1", part_bytes: 4 }),
      () => ok(409, { error: { code: "already_sent", message: "Terminé." } }),
    ];
    await expect(send()).rejects.toThrow("Terminé.");
    expect(calls.at(-1)).toMatchObject({
      method: "DELETE",
      path: "/uploads/u1",
    });
    answers = [
      () => ok(201, { id: "u1", part_bytes: 4 }),
      ...Array.from({ length: 9 }, () => () => ok(502)),
    ];
    calls.length = 0;
    await expect(send()).rejects.toThrow();
    expect(calls.filter((c) => c.path.endsWith("/parts/0"))).toHaveLength(5);
  });
});
