/**
 * The pages opened by a personal link, without account (the agent's, ADR-059; a client's quote,
 * ADR-093) call their own public routes: no session, no cookie (`credentials: "omit"`), nothing
 * cached. The token in the address is the only key.
 */
import { API_URL, ApiError, validationMessage } from "@/lib/api";

export async function linkApi<T>(
  path: string,
  options: { method?: string; json?: unknown } = {},
): Promise<T> {
  const { json, method = json !== undefined ? "POST" : "GET" } = options;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      credentials: "omit",
      cache: "no-store",
      headers:
        json !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: json !== undefined ? JSON.stringify(json) : undefined,
    });
  } catch {
    throw noNetwork();
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const body = data as {
      error?: { code: string; message: string };
      detail?: unknown;
    } | null;
    if (body?.error)
      throw new ApiError(res.status, body.error.code, body.error.message);
    if (res.status === 422)
      throw new ApiError(422, "validation", validationMessage(body?.detail));
    throw new ApiError(
      res.status,
      "unexpected",
      "Une erreur est survenue. Réessayez dans un instant.",
    );
  }
  if (data === null) throw noNetwork(); // cut on the way: every answer has a body
  return data as T;
}

function noNetwork(): ApiError {
  return new ApiError(0, "network", "Pas de réseau pour le moment.");
}
