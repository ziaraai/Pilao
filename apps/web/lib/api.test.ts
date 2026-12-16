import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiDone } from "./api";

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
