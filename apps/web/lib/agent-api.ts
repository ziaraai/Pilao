/** The agent's page (`/a/[token]`, ADR-059): its own public routes. */
import { linkApi } from "@/lib/link-api";

export function agentApi<T>(
  token: string,
  path: string,
  options: { method?: string; json?: unknown } = {},
): Promise<T> {
  return linkApi<T>(`/agent/${encodeURIComponent(token)}${path}`, options);
}
