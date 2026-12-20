import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiDone, validationFields } from "./api";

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
