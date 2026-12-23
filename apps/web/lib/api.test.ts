import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, apiDone, validationFields } from "./api";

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
