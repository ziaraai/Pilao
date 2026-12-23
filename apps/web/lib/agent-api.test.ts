import { afterEach, describe, expect, it, vi } from "vitest";

import { agentApi } from "./agent-api";
import { ApiError } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("agentApi", () => {
  it("calls the agent's routes without any cookie", async () => {
    const fetch = vi.fn(
      async () => new Response(JSON.stringify({ agent_name: "Karim" })),
    );
    vi.stubGlobal("fetch", fetch);
    await agentApi("tok/en", "/visits/v1/arrive", { json: { at: "x" } });
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/agent\/tok%2Fen\/visits\/v1\/arrive$/);
    expect(init.credentials).toBe("omit");
    expect(init.method).toBe("POST");
    expect(init.cache).toBe("no-store");
  });

  it("gives the API's sentence for a closed link", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              error: {
                code: "link_closed",
                message: "Ce lien ne fonctionne plus.",
              },
            }),
            { status: 404 },
          ),
      ),
    );
    const err = await agentApi("t", "").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe("link_closed");
  });

  it("tells a lost network apart (status 0)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const err = await agentApi("t", "").catch((e: unknown) => e);
    expect((err as ApiError).status).toBe(0);
  });

  it("an answer cut on a bad network is a lost network, never an empty page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: () => Promise.reject(new TypeError("network error")),
      })),
    );
    const err = await agentApi("t", "").catch((e: unknown) => e);
    expect((err as ApiError).status).toBe(0);
  });
});
