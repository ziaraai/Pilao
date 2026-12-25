import { afterEach, describe, expect, it, vi } from "vitest";

import {
  api,
  ApiError,
  apiDone,
  forgetReadings,
  validationFields,
} from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("apiDone", () => {
  it("tells a call answered 204 (no body) from a failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 204 })),
    );
    await expect(apiDone("/crm/notes/1", { method: "DELETE" })).resolves.toBe(
      true,
    );
  });

  it("still throws the API's own error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              error: { code: "not_found", message: "Introuvable." },
            }),
            { status: 404 },
          ),
      ),
    );
    await expect(
      apiDone("/crm/notes/1", { method: "DELETE" }),
    ).rejects.toBeInstanceOf(ApiError);
  });
});

describe("the same reading asked by several parts of a page", () => {
  const server = () => {
    let state = 0;
    const waiting: (() => void)[] = [];
    const fetched = vi.fn(async (_: string, init: RequestInit) => {
      const seen = init.method === "GET" ? { state, list: [1] } : null;
      if (init.method !== "GET") state += 1;
      await new Promise<void>((done) => waiting.push(done));
      return new Response(seen && JSON.stringify(seen), {
        status: seen ? 200 : 204,
      });
    });
    vi.stubGlobal("fetch", fetched);
    vi.stubGlobal("window", {});
    const answer = () => waiting.splice(0).forEach((done) => done());
    return { fetched, answer };
  };

  it("is asked once, each part has its own copy", async () => {
    const { fetched, answer } = server();
    const both = [api("/bids/1/analysis"), api("/bids/1/analysis")];
    const other = api("/bids/2/analysis");
    answer();
    const [one, two] = await Promise.all(both);
    await other;
    expect(fetched).toHaveBeenCalledTimes(2);
    expect(one).toEqual(two);
    expect(one).not.toBe(two);
    const again = api("/bids/1/analysis"); // the first is over: asked again
    answer();
    await again;
    expect(fetched).toHaveBeenCalledTimes(3);
  });

  it("is asked again once something was written", async () => {
    const { answer } = server();
    const before = api<{ state: number }>("/bids/1");
    const write = apiDone("/bids/1", { method: "PATCH", json: {} });
    const during = api<{ state: number }>("/bids/1");
    answer();
    await write;
    const after = api<{ state: number }>("/bids/1");
    answer();
    expect((await before).state).toBe(0);
    expect((await during).state).toBe(1);
    expect((await after).state).toBe(1);
  });

  it("a write that ends while a reading is under way", async () => {
    const { fetched, answer } = server();
    const write = apiDone("/bids/1", { method: "DELETE" });
    const during = api("/bids/1"); // may have been read before the write was done
    const done = write.then(() => api("/bids/1"));
    answer();
    await during;
    await write;
    await Promise.resolve();
    answer();
    await done;
    expect(fetched).toHaveBeenCalledTimes(3);
  });

  it("a failure is told to each part", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 500 })),
    );
    const both = [api("/dce-mail"), api("/dce-mail")];
    for (const one of await Promise.allSettled(both))
      expect(one).toMatchObject({ status: "rejected" });
  });

  it("is never shared outside of a browser", async () => {
    const { fetched, answer } = server();
    vi.stubGlobal("window", undefined);
    const both = [api("/auth/me"), api("/auth/me")];
    answer();
    await Promise.all(both);
    expect(fetched).toHaveBeenCalledTimes(2);
  });

  it("a part that leaves stops waiting, the others get their answer", async () => {
    const { fetched, answer } = server();
    const [one, two] = [new AbortController(), new AbortController()];
    const gone = api("/bids/1", { signal: one.signal });
    const stays = api("/bids/1", { signal: two.signal });
    one.abort();
    await expect(gone).rejects.toMatchObject({ name: "AbortError" });
    const sent = fetched.mock.calls[0][1].signal as AbortSignal;
    expect(sent.aborted).toBe(false);
    answer();
    await expect(stays).resolves.toMatchObject({ list: [1] });
    expect(fetched).toHaveBeenCalledTimes(1);
  });

  it("is stopped when nobody waits for it any more, then asked again", async () => {
    const { fetched, answer } = server();
    const one = new AbortController();
    const gone = api("/bids/1", { signal: one.signal });
    one.abort();
    await expect(gone).rejects.toMatchObject({ name: "AbortError" });
    expect((fetched.mock.calls[0][1].signal as AbortSignal).aborted).toBe(true);
    const again = api("/bids/1"); // the page came back
    answer();
    await again;
    expect(fetched).toHaveBeenCalledTimes(2);
    const late = api("/bids/1", { signal: one.signal }); // left before it was asked
    await expect(late).rejects.toMatchObject({ name: "AbortError" });
  });

  it("one asked a while ago is not shared, nor one from before the assistant wrote", async () => {
    vi.useFakeTimers();
    const { fetched, answer } = server();
    const all = [api("/bids/1")];
    vi.advanceTimersByTime(300);
    all.push(api("/bids/1"));
    forgetReadings();
    all.push(api("/bids/1"));
    vi.useRealTimers();
    answer();
    await Promise.all(all);
    expect(fetched).toHaveBeenCalledTimes(3);
  });
});

describe("an answer cut while it is read", () => {
  const cut = (error: Error, status = 200) =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: status < 400,
        status,
        text: () => Promise.reject(error),
      })),
    );

  it("asked again meanwhile: aborted, never an empty answer", async () => {
    cut(new DOMException("aborted", "AbortError"));
    await expect(api("/admin/audit")).rejects.toMatchObject({
      name: "AbortError",
    });
  });

  it("the connection lost: said, never an empty answer", async () => {
    cut(new TypeError("network error"));
    await expect(api("/admin/audit")).rejects.toMatchObject({
      code: "network",
    });
  });

  it("a refusal without a body keeps its status", async () => {
    cut(new TypeError("network error"), 502);
    await expect(api("/admin/audit")).rejects.toMatchObject({
      status: 502,
      code: "unexpected",
    });
  });
});

describe("an answer without a body", () => {
  it("accepted (202): nothing to read, and no failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("", { status: 202 })),
    );
    await expect(apiDone("/dce-uploads/1/finish")).resolves.toBe(true);
  });

  it("not JSON: a failure, never an empty answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>", { status: 200 })),
    );
    await expect(api("/me")).rejects.toMatchObject({ code: "unexpected" });
  });
});

describe("validationFields", () => {
  it("puts each refusal under its field", () => {
    expect(
      validationFields([
        { loc: ["body", "iban"], msg: "Value error, IBAN invalide." },
        {
          loc: ["body", "payment_days"],
          msg: "Input should be less than or equal to 60",
        },
      ]),
    ).toEqual({
      iban: "IBAN invalide.",
      payment_days: "Valeur trop grande.",
    });
    expect(validationFields(null)).toEqual({});
  });
});
